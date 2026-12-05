"""BGeometrics 响应解析（纯函数：不 import openbb、不发网络）。

上游形状（免费档）：
    [{"d": "2026-12-02", "unixTs": 1796169600, "mvrv": 1.83}, ...]

字段名随序列变化（如 `mvrv`、`sopr`、`nupl`），因此解析采用
「显式字段优先 + 首个数值字段兜底」的策略，并对 null / 缺失键容错。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from typing import Any

RESERVED_KEYS: frozenset[str] = frozenset({"d", "date", "unixTs", "timestamp", "time", "day"})


def _parse_date(item: Mapping[str, Any]) -> date | None:
    raw = item.get("d", item.get("date"))
    if isinstance(raw, str) and raw:
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
    for key in ("unixTs", "timestamp", "time"):
        raw_ts = item.get(key)
        if raw_ts is None:
            continue
        try:
            return datetime.fromtimestamp(int(raw_ts), tz=UTC).date()
        except (TypeError, ValueError, OSError):
            continue
    return None


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def pick_field(item: Mapping[str, Any], preferred: str | None = None) -> float | None:
    """按优先级取数值：显式字段 → 首个非保留键的数值字段。"""
    if preferred and preferred in item:
        value = _to_float(item.get(preferred))
        if value is not None:
            return value
    for key, raw in item.items():
        if key in RESERVED_KEYS:
            continue
        value = _to_float(raw)
        if value is not None:
            return value
    return None


def series_points(payload: Any, preferred_field: str | None = None) -> dict[date, float]:
    """上游列表 → `{date: value}`（同日重复取最后一个非空值）。"""
    if isinstance(payload, dict):
        for key in ("data", "result", "results"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
    if not isinstance(payload, list):
        return {}
    points: dict[date, float] = {}
    for item in payload:
        if not isinstance(item, Mapping):
            continue
        day = _parse_date(item)
        if day is None:
            continue
        value = pick_field(item, preferred_field)
        if value is None:
            continue
        points[day] = value
    return dict(sorted(points.items()))


def long_rows(
    payload: Any,
    series_id: str,
    preferred_field: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> list[dict[str, Any]]:
    """上游列表 → 长表行 `(series_id, date, value)`。"""
    rows: list[dict[str, Any]] = []
    for day, value in series_points(payload, preferred_field).items():
        if start is not None and day < start:
            continue
        if end is not None and day > end:
            continue
        rows.append({"series_id": series_id, "date": day, "value": value})
    return rows


def merge_series(payloads: Mapping[str, Any], fields: Mapping[str, str | None]) -> dict[date, dict[str, float]]:
    """多个序列 → `{date: {series_id: value}}`（便于组装宽表）。"""
    merged: dict[date, dict[str, float]] = {}
    for series_id, payload in payloads.items():
        for day, value in series_points(payload, fields.get(series_id)).items():
            merged.setdefault(day, {})[series_id] = value
    return dict(sorted(merged.items()))


def missing_ids(requested: Iterable[str], got: Iterable[str]) -> list[str]:
    """请求但未拿到的序列 ID。"""
    got_set = set(got)
    return [sid for sid in requested if sid not in got_set]
