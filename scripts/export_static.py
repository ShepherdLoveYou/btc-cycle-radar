"""将已刷新的 DuckDB 快照导出为 GitHub Pages 可直接托管的静态站点。

用法::

    uv run python scripts/export_static.py
    uv run python scripts/export_static.py --out /tmp/site-test
    uv run python scripts/export_static.py --out /tmp/site-test --data-dir /tmp/seed-data

设计要点：
- 只读取本地 DuckDB，**不触发 ingest、不发网络请求**（实时价端点以零凭证构造，
  返回 ``data: null``，前端自动回退到日线收盘价）；
- 通过 FastAPI ``TestClient`` 调用真实路由，保证静态 JSON 与在线 API 契约一致；
- ``--out`` 可指向任意目录，便于 QA 在临时目录校验；
- 渲染出的 HTML 会注入 ``window.BTC_RADAR_STATIC`` 并把绝对路径改写为相对路径，
  使页面在 Pages 子路径（``/<repo>/``）下也能正确加载资源。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402 — 需先插入 src 路径

from btc_radar import __version__  # noqa: E402
from btc_radar.api.app import create_app  # noqa: E402
from btc_radar.config import Settings  # noqa: E402

LANGS: tuple[str, ...] = ("zh", "en")
RANGES: tuple[str, ...] = ("1y", "3y", "all")
STATIC_MARKER = "<script>window.BTC_RADAR_STATIC = true;</script>"
DEFAULT_OUT = ROOT / "site"

# 基础 JSON 端点：API 路径 → 输出相对路径（相对 --out 目录）。
BASE_JSON_TARGETS: tuple[tuple[str, str], ...] = (
    ("/api/v1/snapshot", "data/snapshot.json"),
    ("/api/v1/stage", "data/stage.json"),
    ("/api/v1/indicators", "data/indicators.json"),
    ("/api/v1/overview/chart?range=1y", "data/chart_1y.json"),
    ("/api/v1/overview/chart?range=3y", "data/chart_3y.json"),
    ("/api/v1/overview/chart?range=all", "data/chart_all.json"),
    ("/api/v1/live-price", "data/live-price.json"),
    ("/api/v1/sources", "data/sources.json"),
    ("/api/v1/config", "data/config.json"),
    ("/api/v1/i18n/zh", "data/i18n_zh.json"),
    ("/api/v1/i18n/en", "data/i18n_en.json"),
)


def _safe_stem(indicator_id: str) -> str:
    """把指标 ID 规范化成文件名片段，与前端 ``fileStem()`` 保持一致。"""
    return re.sub(r"[^A-Za-z0-9_-]", "_", indicator_id)


def _write_json(path: Path, payload: Any) -> None:
    """以 UTF-8 紧凑格式写入 JSON（不回显任何凭证）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def _staticize_html(html: str) -> str:
    """注入静态标记，并把站点内的绝对路径改写成相对路径。

    Args:
        html: Jinja2 已渲染的 HTML。

    Returns:
        可直接落到 ``<out>/index.html`` 等文件的 HTML 字符串。
    """
    result = html
    # 在 <head> 开头注入，必须早于 type="module" 的 app.js。
    result = re.sub(
        r"(<head[^>]*>)",
        lambda match: f"{match.group(1)}\n  {STATIC_MARKER}",
        result,
        count=1,
    )
    # 静态资源与站内链接：所有页面同在输出根目录，相对路径一致。
    result = re.sub(r"([\"'])/static/", r"\1static/", result)
    result = result.replace('href="/"', 'href="index.html"')
    result = result.replace('href="/settings"', 'href="settings.html"')
    return result


def _clean_output(out_dir: Path) -> None:
    """清理上次导出的产物，保证多次运行幂等（不触碰目录里的其他文件）。"""
    for name in ("data", "static"):
        target = out_dir / name
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    for path in out_dir.glob("indicator_*.html"):
        if path.is_file():
            path.unlink()
    for name in ("index.html", "settings.html", "build-info.json"):
        target = out_dir / name
        if target.is_file():
            target.unlink()


def _fetch_json(
    client: TestClient,
    url: str,
    rel_path: str,
    out_dir: Path,
    manifest: list[tuple[str, int]],
) -> Any:
    """GET 一个 JSON 端点并落盘，返回解析后的载荷。"""
    response = client.get(url)
    response.raise_for_status()
    payload: Any = response.json()
    destination = out_dir / rel_path
    _write_json(destination, payload)
    manifest.append((rel_path, destination.stat().st_size))
    return payload


def _fetch_html(
    client: TestClient,
    url: str,
    rel_path: str,
    out_dir: Path,
    manifest: list[tuple[str, int]],
) -> None:
    """GET 一个 HTML 页面，静态化后落盘。"""
    response = client.get(url)
    response.raise_for_status()
    destination = out_dir / rel_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(_staticize_html(response.text), encoding="utf-8")
    manifest.append((rel_path, destination.stat().st_size))


def export(out_dir: Path, data_dir: Path | None = None) -> dict[str, Any]:
    """执行完整导出，返回构建信息字典。

    Args:
        out_dir: 静态站点输出目录。
        data_dir: DuckDB 数据目录；``None`` 表示沿用 ``Settings`` 默认值。
            测试可指向临时目录，从而与开发服务器占用的默认库彻底隔离。
    """
    out_dir = out_dir.expanduser().resolve()
    _clean_output(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 零凭证：导出完全离线，且绝不把本地 .env 的 key 带进任何产物。
    settings_kwargs: dict[str, Any] = {
        "enable_ingest": False,
        "eodhd_api_key": None,
        "bgeometrics_api_key": None,
        "log_level": "WARNING",
    }
    if data_dir is not None:
        settings_kwargs["data_dir"] = data_dir.expanduser().resolve()
    settings = Settings(**settings_kwargs)
    settings.ensure_dirs()

    manifest: list[tuple[str, int]] = []
    app = create_app(settings=settings, enable_ingest=False)
    with TestClient(app) as client:
        payloads: dict[str, Any] = {}
        for url, rel_path in BASE_JSON_TARGETS:
            payloads[rel_path] = _fetch_json(client, url, rel_path, out_dir, manifest)

        indicator_payload = payloads["data/indicators.json"]
        indicator_ids = [str(item["id"]) for item in indicator_payload.get("data", [])]
        if not indicator_ids:
            raise SystemExit("指标注册表为空：请先运行 ingest 再导出静态站点")

        for indicator_id in indicator_ids:
            stem = _safe_stem(indicator_id)
            encoded = quote(indicator_id, safe="")
            _fetch_json(
                client,
                f"/api/v1/indicators/{encoded}",
                f"data/indicator_{stem}.json",
                out_dir,
                manifest,
            )
            for range_key in RANGES:
                _fetch_json(
                    client,
                    f"/api/v1/indicators/{encoded}/series?range={range_key}",
                    f"data/indicator_{stem}_series_{range_key}.json",
                    out_dir,
                    manifest,
                )

        _fetch_html(client, "/", "index.html", out_dir, manifest)
        _fetch_html(client, "/settings", "settings.html", out_dir, manifest)
        for indicator_id in indicator_ids:
            encoded = quote(indicator_id, safe="")
            _fetch_html(
                client,
                f"/indicator/{encoded}",
                f"indicator_{_safe_stem(indicator_id)}.html",
                out_dir,
                manifest,
            )

    static_source = ROOT / "static"
    if not static_source.is_dir():
        raise SystemExit(f"缺少静态资源目录: {static_source}")
    shutil.copytree(static_source, out_dir / "static", dirs_exist_ok=True)
    static_count = sum(1 for path in (out_dir / "static").rglob("*") if path.is_file())

    json_count = sum(1 for rel, _ in manifest if rel.startswith("data/"))
    html_count = len(manifest) - json_count
    build_info: dict[str, Any] = {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": os.environ.get("GITHUB_SHA", ""),
        "version": __version__,
        "generator": "scripts/export_static.py",
        "indicator_count": len(indicator_ids),
        "json_count": json_count,
        "html_count": html_count,
        "static_file_count": static_count,
        "file_count": len(manifest) + static_count + 1,  # +1 = build-info.json 自身
    }
    _write_json(out_dir / "build-info.json", build_info)
    return build_info


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：解析 ``--out``、导出并打印文件清单。"""
    parser = argparse.ArgumentParser(description="导出 GitHub Pages 静态快照")
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"输出目录（默认: {DEFAULT_OUT}）",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="DuckDB 数据目录（默认: Settings 的 DATA_DIR）",
    )
    args = parser.parse_args(argv)

    out_dir = args.out.expanduser().resolve()
    info = export(out_dir, args.data_dir)

    print(f"静态站点已导出: {out_dir}")
    for path in sorted(out_dir.rglob("*")):
        if path.is_file():
            rel = path.relative_to(out_dir).as_posix()
            print(f"  {rel:<58} {path.stat().st_size:>10,} bytes")
    print(
        "build-info: "
        f"built_at={info['built_at']} version={info['version']} "
        f"files={info['file_count']} indicators={info['indicator_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
