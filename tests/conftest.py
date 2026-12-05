"""pytest 共享 fixture：FakeSource、临时 DuckDB、合成历史数据、冻结 today。

全部离线：不联网、不需要任何 API key。
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import PROJECT_ROOT, Settings
from btc_radar.domain import registry
from btc_radar.domain.weights import WeightsConfig, load_indicator_params, load_weights
from btc_radar.providers.base import (
    Capability,
    OnChainBatch,
    PriceFrame,
    SeriesMeta,
    SourceStatus,
)
from btc_radar.providers.errors import SourceError
from tests.helpers.seed import build_onchain_frame, build_price_frame

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 2)


# --------------------------------------------------------------------------- Fake sources
class FakePriceSource:
    """满足 `PriceSource` Protocol 的假数据源。"""

    name = "mempool"
    capabilities: frozenset[Capability] = frozenset({"price"})
    requires_key = False

    def __init__(
        self,
        frame: pd.DataFrame | None = None,
        *,
        error: SourceError | None = None,
        name: str = "mempool",
    ) -> None:
        self.frame = frame
        self.error = error
        self.name = name
        self.calls: list[tuple[str, date, date]] = []

    def available(self) -> bool:
        return True

    async def fetch_daily(self, symbol: str, start: date, end: date) -> PriceFrame:
        self.calls.append((symbol, start, end))
        if self.error is not None:
            raise self.error
        frame = self.frame
        if frame is None:
            frame = build_price_frame()
        subset = frame[(frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))]
        return PriceFrame(
            symbol=symbol,
            frame=subset,
            source=self.name,
            fetched_at=datetime.now(UTC),
            stale=False,
        )

    async def health(self) -> SourceStatus:
        return SourceStatus(
            name=self.name,
            capabilities=self.capabilities,
            requires_key=False,
            health="ok" if self.error is None else "error",
            last_error=None if self.error is None else self.error.code,
            note="fake",
        )


class FakeOnChainSource:
    """满足 `OnChainSource` Protocol 的假数据源。"""

    name = "bgeometrics"
    capabilities: frozenset[Capability] = frozenset({"onchain"})
    requires_key = False

    def __init__(
        self,
        frame: pd.DataFrame | None = None,
        *,
        error: SourceError | None = None,
        missing: dict[str, str] | None = None,
    ) -> None:
        self.frame = frame if frame is not None else build_onchain_frame()
        self.error = error
        self.missing = missing or {}
        self.calls: list[tuple[list[str], date, date]] = []

    def available(self) -> bool:
        return True

    def series(self) -> dict[str, SeriesMeta]:
        return {
            series_id: SeriesMeta(id=series_id, endpoint=f"/{series_id}", priority=index)
            for index, series_id in enumerate(self.frame.columns)
        }

    async def fetch_series(
        self, series_ids: Sequence[str], start: date, end: date
    ) -> OnChainBatch:
        self.calls.append((list(series_ids), start, end))
        if self.error is not None:
            raise self.error
        subset = self.frame[
            (self.frame.index >= pd.Timestamp(start)) & (self.frame.index <= pd.Timestamp(end))
        ]
        return OnChainBatch(
            frame=subset,
            source=self.name,
            fetched_at=datetime.now(UTC),
            missing=self.missing,
            stale=False,
        )

    async def health(self) -> SourceStatus:
        return SourceStatus(
            name=self.name,
            capabilities=self.capabilities,
            requires_key=False,
            health="ok" if self.error is None else "rate_limited",
            last_error=None if self.error is None else self.error.code,
            note="fake",
        )


# --------------------------------------------------------------------------- fixtures
# 合成历史构造器已移至 tests/helpers/seed.py 并从上方导入；
# 保留 re-export 以兼容 `from tests.conftest import build_price_frame` 的旧写法。
@pytest.fixture(scope="session")
def weights_config() -> WeightsConfig:
    registry.discover()
    return load_weights(
        PROJECT_ROOT / "config" / "weights.yaml",
        [spec.id for spec in registry.card_specs()],
    )


@pytest.fixture(scope="session")
def indicator_params() -> dict[str, dict[str, object]]:
    return load_indicator_params(PROJECT_ROOT / "config" / "indicators.yaml")


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        weights_path=PROJECT_ROOT / "config" / "weights.yaml",
        indicators_config_path=PROJECT_ROOT / "config" / "indicators.yaml",
        enable_ingest=False,
        demo_mode=False,
        # 显式隔离环境凭证：项目根目录的 .env 可能因本地部署填了真实 key，
        # 测试必须保持零凭证基线，避免结果随开发者机器而变化。
        eodhd_api_key=None,
        bgeometrics_api_key=None,
    )


@pytest.fixture()
def store() -> DuckDBStore:
    db = DuckDBStore(":memory:").open()
    yield db
    db.close()


@pytest.fixture()
def price_frame() -> pd.DataFrame:
    return build_price_frame()


@pytest.fixture()
def onchain_frame(price_frame: pd.DataFrame) -> pd.DataFrame:
    return build_onchain_frame(price_frame)


@pytest.fixture()
def seeded_store(
    store: DuckDBStore, price_frame: pd.DataFrame, onchain_frame: pd.DataFrame
) -> DuckDBStore:
    """同步 fixture：在事件循环外预置价格与链上数据，便于 sync TestClient 使用。"""

    async def _seed() -> None:
        await store.upsert_price(price_frame, "BTC-USD", "mempool", datetime.now(UTC))
        await store.upsert_indicator(onchain_frame, source="bgeometrics")

    asyncio.run(_seed())
    return store


@pytest.fixture()
def client(seeded_store: DuckDBStore, settings: Settings) -> TestClient:
    from btc_radar.api.app import create_app

    app = create_app(settings=settings, store=seeded_store, enable_ingest=False)
    with TestClient(app) as test_client:
        yield test_client
