"""mempool.space 响应解析（纯函数：不 import openbb、不发网络）。

mempool 的 `/api/v1/historical-price` 在不带参数时返回**全量历史**（逐小时点，倒序），
形状为 `{"prices": [{"time": <unix>, "USD": 123.4, ...}, ...], "exchangeRates": {...}}`；
也兼容 `[[<unix>, <price>], ...]` 的二元组形式。这里统一聚合成 UTC 日频 OHLCV。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

SENTINEL_VALUES: frozenset[float] = frozenset({-1.0})
"""mempool 对缺失汇率用 -1 作为哨兵，必须过滤掉。"""


def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    if number in SENTINEL_VALUES or number <= 0:
        return None
    return number


def _utc_date(timestamp: float) -> date:
    return datetime.fromtimestamp(timestamp, tz=UTC).date()


def iter_points(payload: Any, currency: str = "USD") -> Iterator[tuple[int, float]]:
    """遍历 `(unix 秒, 价格)`，跳过哨兵与非法值。"""
    if isinstance(payload, dict):
        prices = payload.get("prices") or []
    elif isinstance(payload, list):
        prices = payload
    else:
        return
    for item in prices:
        if isinstance(item, dict):
            raw_ts = item.get("time", item.get("timestamp"))
            raw_price = item.get(currency, item.get("price", item.get("value")))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            raw_ts, raw_price = item[0], item[1]
        else:
            continue
        try:
            timestamp = int(raw_ts)
        except (TypeError, ValueError):
            continue
        price = _to_float(raw_price)
        if price is None:
            continue
        yield timestamp, price


def daily_closes(payload: Any, currency: str = "USD") -> dict[date, float]:
    """按 UTC 自然日聚合，取当日最后一个点作为收盘价。"""
    latest: dict[date, tuple[int, float]] = {}
    for timestamp, price in iter_points(payload, currency):
        day = _utc_date(timestamp)
        current = latest.get(day)
        if current is None or timestamp >= current[0]:
            latest[day] = (timestamp, price)
    return {day: value for day, (_, value) in sorted(latest.items())}


def crypto_ohlcv_rows(
    payload: Any,
    currency: str = "USD",
    start: date | None = None,
    end: date | None = None,
) -> list[dict[str, Any]]:
    """mempool JSON → 日频 OHLCV 行（open/high/low 取当日收盘价，volume 为 None）。"""
    rows: list[dict[str, Any]] = []
    for day, close in daily_closes(payload, currency).items():
        if start is not None and day < start:
            continue
        if end is not None and day > end:
            continue
        rows.append(
            {
                "date": day,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": None,
            }
        )
    return rows


def latest_price(payload: Any, currency: str = "USD") -> float | None:
    """`/api/v1/prices` → 最新价。"""
    if not isinstance(payload, dict):
        return None
    return _to_float(payload.get(currency))
