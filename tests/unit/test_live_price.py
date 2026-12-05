"""实时价与价格链优先级测试（离线，不发真实请求）。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from btc_radar.api.app import create_app
from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.providers.base import LivePrice
from btc_radar.providers.registry import resolve_price_chain
from btc_radar.services.live_price import LivePriceService


class FakeSource:
    def __init__(self, value: float = 51_684.57) -> None:
        self.value = value
        self.calls = 0

    def available(self) -> bool:
        return True

    async def fetch_live(self, symbol: str) -> LivePrice:
        self.calls += 1
        return LivePrice(
            symbol=symbol,
            price=self.value,
            previous_close=58_867.99,
            change=-7_183.42,
            change_p=-12.2026,
            as_of=datetime(2026, 12, 3, 12, 54, tzinfo=UTC),
            source="eodhd",
        )


def test_chain_prefers_eodhd_when_key_present() -> None:
    assert resolve_price_chain(Settings(eodhd_api_key="dummy")) == ["eodhd", "mempool"]
    assert resolve_price_chain(Settings(eodhd_api_key=None)) == ["mempool"]


async def test_live_service_caches_within_ttl() -> None:
    service = LivePriceService(Settings(eodhd_api_key="dummy"), ttl_s=60)
    source = FakeSource()
    service._source = source  # type: ignore[assignment]
    first = await service.get()
    second = await service.get()
    assert first is not None and second is not None
    assert first.price.price == 51_684.57
    assert source.calls == 1
    assert second.stale is False


async def test_live_endpoint_returns_null_without_key() -> None:
    settings = Settings(eodhd_api_key=None, enable_ingest=False)
    store = DuckDBStore(":memory:").open()
    app = create_app(settings=settings, store=store, enable_ingest=False)
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/live-price")
    finally:
        store.close()
    assert response.status_code == 200
    assert response.json()["data"] is None


@pytest.mark.parametrize("value", [51_684.57, 52_000.0])
async def test_live_payload_shape(value: float) -> None:
    service = LivePriceService(Settings(eodhd_api_key="dummy"), ttl_s=60)
    source = FakeSource(value)
    service._source = source  # type: ignore[assignment]
    view = await service.get(force=True)
    assert view is not None
    payload = view.to_dict()
    assert payload["price"] == value
    assert payload["source"] == "eodhd"
    assert payload["stale"] is False
