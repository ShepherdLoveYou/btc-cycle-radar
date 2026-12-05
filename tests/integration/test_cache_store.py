"""DuckDB 缓存层：幂等、排序、持久化、并发写。"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from btc_radar.cache.schema import SCHEMA_VERSION
from btc_radar.cache.store import DuckDBStore


async def test_migrate_is_idempotent(store: DuckDBStore) -> None:
    assert await store.get_meta("schema_version") == SCHEMA_VERSION
    store.open()  # 再次 open 不报错
    assert await store.get_meta("schema_version") == SCHEMA_VERSION


async def test_price_upsert_is_idempotent(store: DuckDBStore, price_frame: pd.DataFrame) -> None:
    first = await store.upsert_price(price_frame, "BTC-USD", "mempool")
    second = await store.upsert_price(price_frame, "BTC-USD", "mempool")
    assert first == second == len(price_frame)
    frame = await store.read_price("BTC-USD")
    assert len(frame) == len(price_frame)
    assert frame.index.is_monotonic_increasing
    assert list(frame.columns) == ["open", "high", "low", "close", "volume"]


async def test_indicator_upsert_and_read(store: DuckDBStore, onchain_frame: pd.DataFrame) -> None:
    written = await store.upsert_indicator(onchain_frame, source="bgeometrics")
    assert written == onchain_frame.notna().sum().sum()
    await store.upsert_indicator(onchain_frame, source="bgeometrics")
    wide = await store.read_indicator(["mvrv_z", "sopr"])
    assert len(wide) == len(onchain_frame)
    assert list(wide.columns) == ["mvrv_z", "sopr"]
    assert wide["mvrv_z"].notna().all()


async def test_read_missing_indicator_returns_nan_column(store: DuckDBStore) -> None:
    wide = await store.read_indicator(["not_there"])
    assert wide.empty
    assert list(wide.columns) == ["not_there"]


async def test_persistence_across_reopen(tmp_path: Path, price_frame: pd.DataFrame) -> None:
    path = tmp_path / "cache.duckdb"
    store = DuckDBStore(path).open()
    await store.upsert_price(price_frame.iloc[-10:], "BTC-USD", "mempool")
    store.close()

    reopened = DuckDBStore(path).open()
    frame = await reopened.read_price("BTC-USD")
    assert len(frame) == 10
    reopened.close()


async def test_concurrent_writes_are_serialized(store: DuckDBStore) -> None:
    frames = [
        pd.DataFrame(
            {
                "open": [100.0 + i],
                "high": [101.0 + i],
                "low": [99.0 + i],
                "close": [100.5 + i],
                "volume": [1.0],
            },
            index=pd.DatetimeIndex([pd.Timestamp(date(2026, 1, 1)) + pd.Timedelta(days=i)]),
        )
        for i in range(10)
    ]
    results = await asyncio.gather(
        *(store.upsert_price(frame, "BTC-USD", "mempool") for frame in frames)
    )
    assert all(result == 1 for result in results)
    assert len(await store.read_price("BTC-USD")) == 10


async def test_meta_roundtrip(store: DuckDBStore) -> None:
    assert await store.get_meta("last_ingest_date") is None
    await store.set_meta("last_ingest_date", "2026-12-02")
    assert await store.get_meta("last_ingest_date") == "2026-12-02"


async def test_fetch_log_and_count(store: DuckDBStore) -> None:
    await store.log_fetch("bgeometrics", "/mvrv", status_code=200, rows=10)
    await store.log_fetch("bgeometrics", "/sopr", error="rate_limited")
    assert await store.count_fetch("bgeometrics") == 2
    assert await store.count_fetch("mempool") == 0
    rows = await store.fetch_log()
    assert len(rows) == 2


async def test_source_state_upsert(store: DuckDBStore) -> None:
    from btc_radar.providers.base import SourceStatus

    await store.update_source_state(
        SourceStatus(
            name="bgeometrics",
            capabilities=frozenset({"onchain"}),
            requires_key=False,
            health="ok",
            last_success_at=datetime.now(UTC),
        ),
        success=True,
    )
    state = await store.get_source_state("bgeometrics")
    assert state is not None
    assert state["health"] == "ok"
    assert state["last_success_at"] is not None


async def test_incompatible_schema_version_raises(tmp_path: Path) -> None:
    import duckdb

    path = tmp_path / "old.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE schema_meta (key VARCHAR PRIMARY KEY, value VARCHAR NOT NULL)")
    conn.execute("INSERT INTO schema_meta VALUES ('schema_version', '0')")
    conn.close()
    with pytest.raises(RuntimeError):
        DuckDBStore(path).open()
