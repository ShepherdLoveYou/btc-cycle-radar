"""EODHD 加密 OHLCV 解析（vendored provider 的新增部分）。"""

from __future__ import annotations

import json
from pathlib import Path

from openbb_eodhd.eodhd_parse import crypto_ohlcv_rows, crypto_symbol_code

FIXTURES = Path(__file__).parents[1] / "fixtures" / "eodhd"


def test_crypto_symbol_code() -> None:
    assert crypto_symbol_code("BTC-USD") == "BTC-USD.CC"
    assert crypto_symbol_code("BTCUSD") == "BTC-USD.CC"
    assert crypto_symbol_code("BTC-USD.CC") == "BTC-USD.CC"


def test_crypto_rows_from_fixture() -> None:
    payload = json.loads((FIXTURES / "btc_usd_cc_eod.json").read_text(encoding="utf-8"))
    rows = crypto_ohlcv_rows(payload)
    assert len(rows) == 30
    assert rows == sorted(rows, key=lambda row: row["date"])
    assert set(rows[0]) == {"date", "open", "high", "low", "close", "volume"}
    assert rows[0]["close"] == payload[0]["adjusted_close"]


def test_close_fallback_when_adjusted_missing() -> None:
    rows = crypto_ohlcv_rows([{"date": "2026-12-02", "close": 100.0}])
    assert rows[0]["close"] == 100.0
    assert rows[0]["open"] is None


def test_invalid_rows_are_dropped() -> None:
    payload = [
        {"date": None, "close": 100.0},
        {"date": "2026-12-02", "close": None},
        {"date": "2026-12-03", "close": 101.0},
        "not-a-dict",
    ]
    rows = crypto_ohlcv_rows(payload)
    assert len(rows) == 1
    assert rows[0]["date"] == "2026-12-03"


def test_non_list_payload() -> None:
    assert crypto_ohlcv_rows({"error": "bad"}) == []
