"""pytest 共享 fixture：FakeSource、临时 DuckDB、合成历史数据、冻结 today。

全部离线：不联网、不需要任何 API key。
"""

from __future__ import annotations

import asyncio
import math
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


# --------------------------------------------------------------------------- synthetic history
#: 周期形状锚点（date, USD）。用于让历史校验点落在可解释的阶段上。
PRICE_ANCHORS: tuple[tuple[date, float], ...] = (
    (date(2018, 1, 1), 13000.0),
    (date(2018, 12, 15), 3200.0),
    (date(2019, 6, 25), 13000.0),
    (date(2020, 3, 13), 5000.0),
    (date(2021, 11, 10), 69000.0),
    (date(2022, 11, 21), 15700.0),
    (date(2023, 10, 1), 27000.0),
    (date(2024, 3, 14), 73000.0),
    (date(2024, 12, 17), 106000.0),
    (date(2025, 4, 8), 76000.0),
    (date(2025, 10, 6), 126000.0),
    (date(2026, 12, 2), 90000.0),
)


def build_price_frame(
    start: date = date(2018, 1, 1), end: date = TODAY
) -> pd.DataFrame:
    """按锚点做对数线性插值，生成确定性的日频价格（含轻微正弦噪声）。"""
    index = pd.date_range(start, end, freq="D", name="date")
    anchors = [item for item in PRICE_ANCHORS if item[0] <= end]
    closes: list[float] = []
    for i, day in enumerate(index):
        current = day.date()
        segment = 0
        for j in range(len(anchors) - 1):
            if anchors[j][0] <= current <= anchors[j + 1][0]:
                segment = j
                break
        left_day, left_price = anchors[segment]
        right_day, right_price = anchors[min(segment + 1, len(anchors) - 1)]
        span = max(1, (right_day - left_day).days)
        ratio = min(1.0, max(0.0, (current - left_day).days / span))
        log_price = math.log(left_price) + (math.log(right_price) - math.log(left_price)) * ratio
        noise = 1 + 0.015 * math.sin(i / 17.0)
        closes.append(math.exp(log_price) * noise)
    frame = pd.DataFrame(
        {
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1000.0] * len(closes),
        },
        index=index,
    )
    return frame


def build_onchain_frame(
    price: pd.DataFrame | None = None, start: date = date(2022, 12, 3)
) -> pd.DataFrame:
    """由价格派生一组与周期同步的链上序列（确定性，无随机数）。"""
    price = price if price is not None else build_price_frame()
    close = price["close"].astype(float)
    realized = close.ewm(span=200, adjust=False).mean()
    mvrv = close / realized
    mvrv_z = (close - realized) / close.rolling(365, min_periods=60).std()
    nupl = (close - realized) / close
    returns = close.pct_change().rolling(7, min_periods=1).mean().fillna(0.0)
    sopr = (1 + (returns * 25).clip(-0.09, 0.09)).clip(0.9, 1.12)
    sopr_sth = (1 + (returns * 40).clip(-0.12, 0.12)).clip(0.85, 1.2)
    sopr_lth = (1 + (returns * 8).clip(-0.04, 0.04)).clip(0.95, 1.1)
    sth_rp = close.ewm(span=30, adjust=False).mean()
    lth_rp = close.ewm(span=400, adjust=False).mean()
    puell = (close / close.rolling(365, min_periods=30).mean() * 1.2).clip(0.2, 6.0)
    frame = pd.DataFrame(
        {
            "mvrv": mvrv,
            "mvrv_z": mvrv_z,
            "nupl": nupl,
            "puell": puell,
            "realized_price": realized,
            "sopr": sopr,
            "sopr_sth": sopr_sth,
            "sopr_lth": sopr_lth,
            "sth_rp": sth_rp,
            "lth_rp": lth_rp,
        }
    )
    frame = frame[frame.index >= pd.Timestamp(start)]
    frame.index.name = "date"
    return frame


# --------------------------------------------------------------------------- fixtures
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
