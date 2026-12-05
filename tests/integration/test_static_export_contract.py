"""静态导出契约测试：GitHub Pages 子路径部署不得出现绝对路径。

对应计划 Task 8。导出脚本通过 FastAPI TestClient 渲染真实页面，因此该测试同时
覆盖模板、i18n 与改写规则三者的联动。

注意：导出脚本要独占打开 `data/btc_radar.duckdb`。若本机正在跑 dev server
（`uvicorn btc_radar.main:app`），DuckDB 的写锁会让导出子进程直接失败——这属于
环境冲突而非代码回归，故先探测锁状态，被占用时 skip 并给出明确原因。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import duckdb
import pytest

from btc_radar.config import PROJECT_ROOT

OUT = Path(".tmp-export-contract")
DB_PATH = PROJECT_ROOT / "data" / "btc_radar.duckdb"


def _db_is_locked() -> bool:
    if not DB_PATH.is_file():
        return False
    try:
        conn = duckdb.connect(str(DB_PATH), read_only=True)
    except Exception:  # noqa: BLE001 - 任何打开失败都按「被占用」处理
        return True
    conn.close()
    return False


def test_static_export_is_relative_and_marked() -> None:
    if _db_is_locked():
        pytest.skip(f"{DB_PATH} 被其他进程占用（本地 dev server 在跑？），导出无法独占打开")
    result = subprocess.run(
        ["uv", "run", "python", "scripts/export_static.py", "--out", str(OUT)],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    try:
        index = (OUT / "index.html").read_text(encoding="utf-8")
        assert "BTC_RADAR_STATIC = true" in index
        assert 'href="/"' not in index
        assert 'src="/static/' not in index
        settings = (OUT / "settings.html").read_text(encoding="utf-8")
        assert 'href="/settings"' not in settings
        assert (OUT / "static" / "vendor" / "lightweight-charts.standalone.production.js").is_file()
        assert not (OUT / "static" / "vendor" / "chart.umd.min.js").exists()
    finally:
        for path in sorted(OUT.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        if OUT.exists():
            OUT.rmdir()
