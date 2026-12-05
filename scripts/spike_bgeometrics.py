"""一次性确认 BGeometrics 免费档端点 slug（T05 遗留验证项）。

默认**完全离线**：只打印将要探测的 slug 计划，不发任何 HTTP 请求、不改文档。
只有显式传 ``--allow-network`` 才会发起真实请求；脚本硬上限 3 次请求
（免费档 10 req/h，避免一次运行吃掉当天配额）。

slug 来源优先级：``config/indicators.yaml`` 的 ``bgeometrics.slugs`` >
环境变量 ``BGEOMETRICS_ENDPOINT_<ID>`` > ``openbb_bgeometrics.catalog.SERIES``。
注意：运行期 provider 只认 catalog + 环境变量；若通过 config 覆盖，需同步
回 catalog/环境变量，否则实测结果与线上采集不一致（脚本会打印该提醒）。

用法：
    uv run python scripts/spike_bgeometrics.py                    # dry-run
    uv run python scripts/spike_bgeometrics.py --allow-network     # ≤3 次真实请求
    uv run python scripts/spike_bgeometrics.py --allow-network --series sopr puell
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from openbb_bgeometrics.catalog import SERIES  # noqa: E402 — 需先插入 src 路径
from openbb_bgeometrics.parse import series_points  # noqa: E402

DEFAULT_CONFIG = ROOT / "config" / "indicators.yaml"
DEFAULT_DOC = ROOT / "docs" / "indicators.md"
DEFAULT_BASE_URL = "https://bitcoin-data.com/api/v1"
MAX_REQUESTS = 3
TIMEOUT_S = 10.0
BEGIN = "<!-- BGEOMETRICS_SPIKE_BEGIN -->"
END = "<!-- BGEOMETRICS_SPIKE_END -->"


@dataclass(frozen=True, slots=True)
class Series:
    id: str
    endpoint: str
    field: str | None
    priority: int
    note: str
    origin: str


@dataclass(frozen=True, slots=True)
class Result:
    series: Series
    status: str
    http_code: int | None
    fields: tuple[str, ...]
    sample: dict[str, Any] | None
    rows: int
    parsed: int
    detail: str


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def load_series(config_path: Path) -> tuple[str, list[Series]]:
    """读取 slug 配置：config 覆盖 > 环境变量 > catalog 默认值。"""
    config = _read_yaml(config_path)
    block = config.get("bgeometrics") or {}
    overrides = block.get("slugs") or {}
    base_url = str(block.get("base_url") or DEFAULT_BASE_URL).rstrip("/")

    series: list[Series] = []
    for sid, definition in SERIES.items():
        endpoint = definition.resolved_endpoint()
        origin = "env" if os.environ.get(definition.env_key(), "").strip() else "catalog"
        if sid in overrides:
            endpoint = "/" + str(overrides[sid]).lstrip("/")
            origin = "config"
        series.append(
            Series(
                id=sid,
                endpoint=endpoint,
                field=definition.field,
                priority=definition.priority,
                note=definition.note,
                origin=origin,
            )
        )
    return base_url, series


def select_series(all_series: list[Series], wanted: list[str] | None) -> list[Series]:
    """默认按优先级取前 3 个；显式指定也受硬上限约束。"""
    by_id = {item.id: item for item in all_series}
    if wanted:
        unknown = [sid for sid in wanted if sid not in by_id]
        if unknown:
            raise SystemExit(f"未知序列 ID: {unknown}；可选: {sorted(by_id)}")
        selected = [by_id[sid] for sid in dict.fromkeys(wanted)]
    else:
        selected = sorted(all_series, key=lambda item: item.priority)[:MAX_REQUESTS]

    if len(selected) > MAX_REQUESTS:
        print(
            f"[WARN] 硬上限 {MAX_REQUESTS} 次请求，已截断："
            f"{[item.id for item in selected[MAX_REQUESTS:]]}",
            file=sys.stderr,
        )
        selected = selected[:MAX_REQUESTS]
    return selected


def probe_one(client: httpx.Client, base_url: str, item: Series) -> Result:
    """单个 slug：校验 HTTP 状态与返回格式（字段名 / 可解析点数）。"""
    url = f"{base_url}{item.endpoint}"
    api_key = os.environ.get("BGEOMETRICS_API_KEY", "").strip()
    params = {"api_key": api_key} if api_key else None

    try:
        response = client.get(url, params=params, timeout=TIMEOUT_S)
    except httpx.HTTPError as exc:
        return Result(item, "ERROR", None, (), None, 0, 0, type(exc).__name__)

    code = response.status_code
    if code == 404:
        return Result(item, "404", code, (), None, 0, 0, "endpoint not found")
    if code == 429:
        return Result(item, "429", code, (), None, 0, 0, "rate limited (10 req/h)")
    if code >= 400:
        return Result(item, "ERROR", code, (), None, 0, 0, f"HTTP {code}")

    try:
        payload = response.json()
    except ValueError:
        return Result(item, "ERROR", code, (), None, 0, 0, "response is not JSON")

    rows: list[Any] = []
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        for key in ("data", "result", "results"):
            nested = payload.get(key)
            if isinstance(nested, list):
                rows = nested
                break

    if not rows:
        return Result(item, "ERROR", code, (), None, 0, 0, "empty / unexpected shape")

    first = rows[0] if isinstance(rows[0], dict) else {}
    fields = tuple(sorted(first)) if isinstance(first, dict) else ()
    parsed = len(series_points(payload, item.field))
    detail = "" if parsed else "no date/value parsed by openbb_bgeometrics.parse"
    return Result(item, "OK" if parsed else "ERROR", code, fields, first, len(rows), parsed, detail)


def _short(value: Any) -> str:
    text = str(value).replace("|", "\\|")
    return text[:60] + "…" if len(text) > 60 else text


def render_table(results: list[Result], base_url: str, config_path: Path) -> list[str]:
    """生成写入 docs/indicators.md 的验证记录段。"""
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "### BGeometrics 端点 slug 验证记录（自动生成）",
        "",
        f"- 探测时间：{stamp}",
        f"- Base URL：`{base_url}`",
        f"- 配置来源：`{config_path.relative_to(ROOT).as_posix()}`"
        " + 环境变量 + `openbb_bgeometrics.catalog.SERIES`",
        f"- 本次真实请求数：**{len(results)} / {MAX_REQUESTS}**（免费档 10 req/h，硬上限 3）",
        "",
        "| 序列 ID | 端点 slug | 来源 | 状态 | HTTP | 样本字段 | 首行样本 | 行数 | 可解析点数 |",
        "|---|---|---|---|---:|---|---|---:|---:|",
    ]
    for result in results:
        sample = _short(result.sample) if result.sample else "—"
        lines.append(
            f"| `{result.series.id}` | `{result.series.endpoint}` | {result.series.origin} "
            f"| **{result.status}** | {result.http_code if result.http_code else '—'} "
            f"| {', '.join(f'`{field}`' for field in result.fields) or '—'} "
            f"| {sample} | {result.rows} | {result.parsed} |"
        )
    lines.append("")
    lines.append("> 状态说明：OK = 200 且能被 `parse.py` 解析；404 = slug 不存在；"
                 "429 = 触发免费档限流；ERROR = 其他异常（详见脚本输出）。")
    return lines


def write_doc(path: Path, block: list[str]) -> None:
    """幂等替换 markers 之间的内容；无 markers 则追加。"""
    section = "\n".join(block)
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if BEGIN in text and END in text:
            before, rest = text.split(BEGIN, 1)
            _, after = rest.split(END, 1)
            text = before + BEGIN + "\n" + section + "\n" + END + after
        else:
            text = text.rstrip() + "\n\n" + BEGIN + "\n" + section + "\n" + END + "\n"
    else:
        text = "# 指标口径与验证记录\n\n" + BEGIN + "\n" + section + "\n" + END + "\n"
    path.write_text(text, encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-network",
        action="store_true",
        help="显式允许真实 HTTP 请求；不传则只做 dry-run（默认）",
    )
    parser.add_argument("--series", nargs="*", help="指定序列 ID，仍受 3 次硬上限约束")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="slug 配置文件")
    parser.add_argument("--doc", type=Path, default=DEFAULT_DOC, help="验证记录写入的文档")
    parser.add_argument("--no-write", action="store_true", help="只打印结果，不写文档")
    parser.add_argument("--base-url", default=None, help="覆盖 API base URL（一般不用）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    base_url, all_series = load_series(args.config)
    if args.base_url:
        base_url = args.base_url.rstrip("/")
    selected = select_series(all_series, args.series)

    print(f"计划探测 {len(selected)} 个 slug（base={base_url}）：")
    for item in selected:
        print(f"  - {item.id:<15} {item.endpoint:<25} 来源={item.origin}")

    if not args.allow_network:
        print("\n[dry-run] 未发起任何请求、未修改文档。确认后加 --allow-network 重试。")
        return 0

    if any(item.origin == "config" for item in selected):
        print(
            "\n[WARN] 有 slug 来自 config/indicators.yaml；运行期 provider 使用 "
            "catalog + 环境变量，请同步覆盖，否则实测与采集不一致。",
            file=sys.stderr,
        )

    results: list[Result] = []
    with httpx.Client(follow_redirects=True) as client:
        for item in selected:
            result = probe_one(client, base_url, item)
            results.append(result)
            print(
                f"  {item.id:<15} -> {result.status:<5} "
                f"HTTP={result.http_code or '—':<4} 解析点={result.parsed} "
                f"字段={','.join(result.fields) or '—'}"
                + (f"  ({result.detail})" if result.detail else "")
            )

    if not args.no_write:
        write_doc(args.doc, render_table(results, base_url, args.config))
        print(f"\n验证记录已写入 {args.doc}")

    return 0 if all(result.status == "OK" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
