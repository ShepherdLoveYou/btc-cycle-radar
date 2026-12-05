"""静态导出契约测试：GitHub Pages 子路径部署不得出现绝对路径。

测试完全 hermetic：在 ``tmp_path`` 建文件 DuckDB → 写入种子数据 → 关闭连接 →
以 ``--data-dir`` 指向该临时目录运行导出脚本。无论 CI 空数据目录还是本地
dev server 占用默认库，测试都真实执行，**不 skip**。

导出脚本通过 FastAPI ``TestClient`` 渲染真实页面，因此该测试同时覆盖
模板、i18n 与路径改写规则三者的联动。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from btc_radar.cache.store import DuckDBStore
from tests.helpers.seed import build_onchain_frame, build_price_frame


def test_static_export_is_relative_and_marked(tmp_path: Path) -> None:
    """种子临时库导出：路径相对化 + vendor 完整 + stage 真的被读到。"""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = data_dir / "btc_radar.duckdb"
    store = DuckDBStore(db_path).open()
    price_frame = build_price_frame()
    onchain_frame = build_onchain_frame(price_frame)

    async def _seed() -> None:
        await store.upsert_price(price_frame, "BTC-USD", "mempool", datetime.now(UTC))
        await store.upsert_indicator(onchain_frame, source="bgeometrics")

    asyncio.run(_seed())
    # 关闭连接再交给子进程独占打开，彻底绕开 DuckDB 单写者限制。
    store.close()

    out = tmp_path / "site"
    # 负向对照：把 DATA_DIR 指向空目录。若 --data-dir 未生效，导出会因空库拿到
    # 503 而失败；这样本测试真正证明「读的是种子库」而不只是碰巧本地有数据。
    empty_dir = tmp_path / "empty-data"
    empty_dir.mkdir()
    env = {**os.environ, "DATA_DIR": str(empty_dir)}
    result = subprocess.run(
        [
            "uv",
            "run",
            "python",
            "scripts/export_static.py",
            "--out",
            str(out),
            "--data-dir",
            str(data_dir),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr

    index = (out / "index.html").read_text(encoding="utf-8")
    assert "BTC_RADAR_STATIC = true" in index
    assert 'href="/"' not in index
    assert 'src="/static/' not in index
    settings = (out / "settings.html").read_text(encoding="utf-8")
    assert 'href="/settings"' not in settings
    assert (out / "static" / "vendor" / "lightweight-charts.standalone.production.js").is_file()
    assert not (out / "static" / "vendor" / "chart.umd.min.js").exists()

    snapshot = json.loads((out / "data" / "snapshot.json").read_text(encoding="utf-8"))
    assert snapshot["data"]["stage"]["id"], "种子数据未被读取"
