"""mempool 解析（纯函数，无网络）。"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from openbb_mempool.parse import crypto_ohlcv_rows, daily_closes, latest_price

FIXTURES = Path(__file__).parents[1] / "fixtures"


def _payload() -> dict:
    return json.loads((FIXTURES / "mempool" / "historical_price_usd.json").read_text(encoding="utf-8"))


def test_daily_rows_aggregate_hourly_points() -> None:
    rows = crypto_ohlcv_rows(_payload())
    assert len(rows) == 10
    assert rows == sorted(rows, key=lambda row: row["date"])
    first = rows[0]
    assert set(first) == {"date", "open", "high", "low", "close", "volume"}
    assert isinstance(first["date"], date)
    assert first["volume"] is None
    assert first["close"] > 0


def test_sentinel_values_are_skipped() -> None:
    closes = daily_closes(_payload())
    assert all(value > 0 for value in closes.values())


def test_date_range_filter() -> None:
    rows = crypto_ohlcv_rows(_payload(), start=date(2026, 11, 25), end=date(2026, 11, 27))
    assert len(rows) == 3
    assert rows[0]["date"] == date(2026, 11, 25)


def test_tuple_payload_shape() -> None:
    payload = {"prices": [[1700000000, 37000.0], [1700086400, 37500.0]]}
    rows = crypto_ohlcv_rows(payload)
    assert len(rows) == 2
    assert rows[0]["close"] == 37000.0


def test_latest_price() -> None:
    assert latest_price({"time": 1, "USD": 43210}) == 43210.0
    assert latest_price({"time": 1, "USD": -1}) is None
    assert latest_price("nope") is None
