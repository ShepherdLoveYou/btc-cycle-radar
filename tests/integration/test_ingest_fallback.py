"""采集编排：幂等、降级链、故障隔离、429 缓存兜底（P0-07 / P0-08）。"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.providers.errors import SourceRateLimited, SourceUnavailable
from btc_radar.services.ingest import LAST_INGEST_DATE, run_ingest
from btc_radar.services.refresh import RefreshScheduler
from tests.conftest import (
    FakeOnChainSource,
    FakePriceSource,
    build_onchain_frame,
    build_price_frame,
)

TODAY = date(2026, 12, 2)


def _settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path, enable_ingest=False)


async def test_run_ingest_persists_price_and_indicators(store: DuckDBStore, tmp_path) -> None:
    price_source = FakePriceSource()
    onchain_source = FakeOnChainSource()
    report = await run_ingest(
        store,
        _settings(tmp_path),
        today=TODAY,
        price_sources=[price_source],
        onchain_sources=[onchain_source],
        indicator_params={},
    )
    assert report.skipped is False
    assert report.price_source == "mempool"
    assert report.price_rows > 0
    assert report.indicator_rows > 0
    assert len(await store.read_price("BTC-USD")) == len(build_price_frame())
    assert await store.get_meta(LAST_INGEST_DATE) == TODAY.isoformat()


async def test_second_run_same_day_makes_no_upstream_calls(
    store: DuckDBStore, tmp_path
) -> None:
    price_source = FakePriceSource()
    onchain_source = FakeOnChainSource()
    await run_ingest(
        store,
        _settings(tmp_path),
        today=TODAY,
        price_sources=[price_source],
        onchain_sources=[onchain_source],
    )
    calls_before = (len(price_source.calls), len(onchain_source.calls))
    report = await run_ingest(
        store,
        _settings(tmp_path),
        today=TODAY,
        price_sources=[price_source],
        onchain_sources=[onchain_source],
    )
    assert report.skipped is True
    assert (len(price_source.calls), len(onchain_source.calls)) == calls_before
    assert await store.count_fetch("mempool") == 1


async def test_price_falls_back_to_eodhd(store: DuckDBStore, tmp_path) -> None:
    failing = FakePriceSource(error=SourceUnavailable("mempool", "HTTP 503"))
    eodhd = FakePriceSource(name="eodhd")
    report = await run_ingest(
        store,
        _settings(tmp_path),
        today=TODAY,
        price_sources=[failing, eodhd],
        onchain_sources=[FakeOnChainSource()],
    )
    assert report.price_source == "eodhd"
    assert any(error == "mempool:unavailable" for error in report.errors)
    assert len(eodhd.calls) == 1


async def test_rate_limited_onchain_falls_back_to_cache(
    store: DuckDBStore, tmp_path, price_frame, onchain_frame
) -> None:
    # 预置缓存（模拟前一天的成功采集）
    await store.upsert_price(price_frame, "BTC-USD", "mempool", datetime.now(UTC))
    await store.upsert_indicator(onchain_frame, source="bgeometrics")

    limited = FakeOnChainSource(error=SourceRateLimited("bgeometrics", "HTTP 429", retry_after=60))
    report = await run_ingest(
        store,
        _settings(tmp_path),
        today=TODAY,
        price_sources=[FakePriceSource()],
        onchain_sources=[limited],
    )
    assert report.partial is True
    assert report.stale_ids
    assert "bgeometrics:rate_limited" in report.errors
    # 缓存仍在，快照可读
    assert len(await store.read_indicator(["mvrv_z"])) > 0


async def test_single_series_failure_does_not_block_others(
    store: DuckDBStore, tmp_path, price_frame
) -> None:
    frame = build_onchain_frame(price_frame).drop(columns=["sopr"])
    source = FakeOnChainSource(frame=frame, missing={"sopr": "empty"})
    report = await run_ingest(
        store,
        _settings(tmp_path),
        today=TODAY,
        price_sources=[FakePriceSource()],
        onchain_sources=[source],
    )
    assert report.partial is True
    assert report.missing.get("sopr") == "empty"
    wide = await store.read_indicator(["mvrv_z", "sopr"])
    assert wide["mvrv_z"].notna().any()
    assert not wide["sopr"].notna().any()


async def test_refresh_should_refresh_respects_24h(store: DuckDBStore, tmp_path) -> None:
    scheduler = RefreshScheduler(store, _settings(tmp_path), interval_s=3600)
    now = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    assert await scheduler.should_refresh(now) is True

    await store.set_meta("last_ingest_at", (now - timedelta(hours=2)).isoformat())
    await store.set_meta(LAST_INGEST_DATE, "2026-12-01")
    assert await scheduler.should_refresh(now) is False

    await store.set_meta("last_ingest_at", (now - timedelta(hours=30)).isoformat())
    assert await scheduler.should_refresh(now) is True


async def test_refresh_skips_when_already_ingested_today(store: DuckDBStore, tmp_path) -> None:
    scheduler = RefreshScheduler(store, _settings(tmp_path))
    now = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    await store.set_meta(LAST_INGEST_DATE, "2026-12-02")
    assert await scheduler.should_refresh(now) is False


async def test_ingest_force_ignores_idempotency(store: DuckDBStore, tmp_path) -> None:
    source = FakePriceSource()
    onchain = FakeOnChainSource()
    settings = _settings(tmp_path)
    await run_ingest(store, settings, today=TODAY, price_sources=[source], onchain_sources=[onchain])
    await run_ingest(
        store,
        settings,
        today=TODAY,
        force=True,
        price_sources=[source],
        onchain_sources=[onchain],
    )
    assert len(source.calls) == 2


@pytest.mark.parametrize("bad_day", [date(2026, 11, 1)])
async def test_ingest_marks_meta_even_when_partial(
    store: DuckDBStore, tmp_path, bad_day
) -> None:
    report = await run_ingest(
        store,
        _settings(tmp_path),
        today=bad_day,
        price_sources=[FakePriceSource(error=SourceUnavailable("mempool", "down"))],
        onchain_sources=[FakeOnChainSource(error=SourceRateLimited("bgeometrics", "429"))],
    )
    assert report.partial is True
    assert await store.get_meta(LAST_INGEST_DATE) == bad_day.isoformat()
