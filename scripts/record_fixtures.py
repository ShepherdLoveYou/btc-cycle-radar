"""开发期录制上游响应到 tests/fixtures/（仅开发用，测试默认不联网）。

默认 dry-run：只打印将要录制的目标，**不发请求、不改文件**。
传 ``--allow-network`` 才真正请求；录制结果裁剪到约 30 行后保存，
避免把整年历史塞进仓库（mempool 全量约 3.8 MB）。

用法：
    uv run python scripts/record_fixtures.py                          # dry-run
    uv run python scripts/record_fixtures.py --allow-network          # 三类全录
    uv run python scripts/record_fixtures.py --allow-network --source bgeometrics --series sopr mvrv
    uv run python scripts/record_fixtures.py --allow-network --rows 50

注意：BGeometrics 免费档 10 req/h，默认只录优先级最高的 3 个序列；
EODHD 需要 ``EODHD_API_KEY``，未配置则跳过（不影响其他源）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from openbb_bgeometrics.catalog import SERIES  # noqa: E402 — 需先插入 src 路径

DEFAULT_FIXTURES = ROOT / "tests" / "fixtures"
DEFAULT_ROWS = 30
MEMPOOL_URL = "https://mempool.space/api/v1/historical-price"
EODHD_URL = "https://eodhd.com/api/eod/BTC-USD.CC"
BGEO_URL = "https://bitcoin-data.com/api/v1"
TIMEOUT_S = 30.0


@dataclass(frozen=True, slots=True)
class Target:
    source: str
    label: str
    url: str
    params: dict[str, str]
    path: Path


def _bgeometrics_targets(fixtures: Path, series_ids: list[str]) -> list[Target]:
    by_id = SERIES
    if series_ids:
        unknown = [sid for sid in series_ids if sid not in by_id]
        if unknown:
            raise SystemExit(f"未知序列: {unknown}；可选: {sorted(by_id)}")
        selected = list(dict.fromkeys(series_ids))
    else:
        selected = [sid for sid, _ in sorted(by_id.items(), key=lambda kv: kv[1].priority)][:3]

    targets: list[Target] = []
    for sid in selected:
        definition = by_id[sid]
        endpoint = definition.resolved_endpoint()
        key = os.environ.get("BGEOMETRICS_API_KEY", "").strip()
        params = {"api_key": key} if key else {}
        targets.append(
            Target(
                source="bgeometrics",
                label=sid,
                url=f"{BGEO_URL}{endpoint}",
                params=params,
                path=fixtures / "bgeometrics" / f"{sid}.json",
            )
        )
    return targets


def build_targets(
    fixtures: Path, sources: list[str], series_ids: list[str]
) -> list[Target]:
    """按来源构造录制目标列表。"""
    targets: list[Target] = []
    if "mempool" in sources:
        targets.append(
            Target(
                source="mempool",
                label="historical_price_usd",
                url=MEMPOOL_URL,
                params={},
                path=fixtures / "mempool" / "historical_price_usd.json",
            )
        )
    if "bgeometrics" in sources:
        targets.extend(_bgeometrics_targets(fixtures, series_ids))

    if "eodhd" in sources:
        key = os.environ.get("EODHD_API_KEY", "").strip()
        if not key:
            print("[SKIP] eodhd: 未设置 EODHD_API_KEY")
        else:
            today = datetime.now(UTC).date()
            start = today.replace(year=today.year - 1)
            targets.append(
                Target(
                    source="eodhd",
                    label="btc_usd_cc_eod",
                    url=EODHD_URL,
                    params={
                        "api_token": key,
                        "fmt": "json",
                        "from": start.isoformat(),
                        "to": today.isoformat(),
                    },
                    path=fixtures / "eodhd" / "btc_usd_cc_eod.json",
                )
            )
    return targets


def trim(payload: Any, rows: int) -> Any:
    """裁剪到约 N 行：保留列表/字典外层结构，只截短其中的数组。"""
    if isinstance(payload, list):
        return payload[:rows]
    if isinstance(payload, dict):
        trimmed = dict(payload)
        for key, value in trimmed.items():
            if isinstance(value, list):
                trimmed[key] = value[:rows]
        return trimmed
    return payload


def record(client: httpx.Client, target: Target, rows: int) -> tuple[bool, str]:
    """单个目标：请求 → 裁剪 → 原子写盘。"""
    try:
        response = client.get(target.url, params=target.params or None, timeout=TIMEOUT_S)
    except httpx.HTTPError as exc:
        return False, f"{type(exc).__name__}"

    if response.status_code != 200:
        return False, f"HTTP {response.status_code}"

    try:
        payload = response.json()
    except ValueError:
        return False, "invalid JSON"

    trimmed = trim(payload, rows)
    target.path.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(trimmed, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(target.path)

    size = len(trimmed) if isinstance(trimmed, list) else sum(
        len(v) for v in trimmed.values() if isinstance(v, list)
    )
    return True, f"{size} rows → {target.path.relative_to(ROOT).as_posix()}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-network",
        action="store_true",
        help="显式允许真实 HTTP 请求；不传则只打印计划（默认）",
    )
    parser.add_argument(
        "--source",
        choices=("mempool", "bgeometrics", "eodhd", "all"),
        default="all",
        help="录制哪一类上游（默认 all）",
    )
    parser.add_argument("--series", nargs="*", help="bgeometrics 序列 ID（默认优先级前 3）")
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS, help=f"裁剪行数（默认 {DEFAULT_ROWS}）")
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not 1 <= args.rows <= 500:
        raise SystemExit("--rows 必须在 1..500 之间")

    sources = ["mempool", "bgeometrics", "eodhd"] if args.source == "all" else [args.source]
    targets = build_targets(args.fixtures_dir, sources, args.series or [])

    print(f"计划录制 {len(targets)} 份 fixture（每份 ≤ {args.rows} 行）：")
    for target in targets:
        print(f"  - [{target.source}] {target.label:<22} -> {target.path}")
    if not args.allow_network:
        print("\n[dry-run] 未发起任何请求、未修改文件。确认后加 --allow-network 重试。")
        return 0

    failures: list[str] = []
    with httpx.Client(follow_redirects=True) as client:
        for target in targets:
            ok, detail = record(client, target, args.rows)
            print(f"  {'OK  ' if ok else 'FAIL'} [{target.source}] {target.label}: {detail}")
            if not ok:
                failures.append(f"{target.source}/{target.label}: {detail}")

    if failures:
        print(f"\n{len(failures)} 个目标录制失败：", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print("\n全部 fixture 录制完成。测试默认不联网，请勿把 key 写入 fixture。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
