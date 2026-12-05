"""P0-10 最小历史验证：公认底部/顶部校验点。

数据全部由本地合成 fixture 生成（见 `tests/conftest.build_price_frame` /
`build_onchain_frame`），不联网、不需要 key。

已知限制：BGeometrics 免费档链上数据自 2022-12-03 起，因此 2022-11-21 的校验点
只能使用价格类指标（AHR999 / Mayer / 200W MA），覆盖率低 → 置信度 low。
"""

from __future__ import annotations

from datetime import date

import pytest

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.domain.weights import WeightsConfig
from btc_radar.services.snapshot import SnapshotService, SnapshotView


@pytest.fixture(scope="module")
def service() -> SnapshotService:
    import asyncio

    from tests.conftest import build_onchain_frame, build_price_frame

    price = build_price_frame()
    onchain = build_onchain_frame(price)
    store = DuckDBStore(":memory:").open()

    async def _seed() -> None:
        await store.upsert_price(price, "BTC-USD", "mempool")
        await store.upsert_indicator(onchain, source="bgeometrics")

    asyncio.run(_seed())
    settings = Settings(enable_ingest=False)
    config = _load_config()
    yield SnapshotService(store, config, _params(), settings)
    store.close()


def _load_config() -> WeightsConfig:
    from btc_radar.config import PROJECT_ROOT
    from btc_radar.domain import registry
    from btc_radar.domain.weights import load_weights

    registry.discover()
    return load_weights(
        PROJECT_ROOT / "config" / "weights.yaml", [spec.id for spec in registry.card_specs()]
    )


def _params() -> dict[str, dict[str, object]]:
    from btc_radar.config import PROJECT_ROOT
    from btc_radar.domain.weights import load_indicator_params

    return load_indicator_params(PROJECT_ROOT / "config" / "indicators.yaml")


async def _snapshot(service: SnapshotService, day: date) -> SnapshotView:
    return await service.build(as_of=day)


async def test_2022_11_bottom_is_capitulation_or_accumulation(service: SnapshotService) -> None:
    view = await _snapshot(service, date(2022, 11, 21))
    assert view.stage is not None
    actual = view.stage.stage
    assert actual in {"capitulation", "accumulation"}, (
        f"2022-11-21 期望 capitulation/accumulation，实际 {actual}（score={view.stage.score:.3f}）"
    )


async def test_2022_12_bottom_with_onchain_is_capitulation(service: SnapshotService) -> None:
    view = await _snapshot(service, date(2022, 12, 20))
    assert view.stage is not None
    assert view.stage.stage in {"capitulation", "accumulation"}, (
        f"2022-12-20 期望 capitulation/accumulation，实际 {view.stage.stage}"
        f"（score={view.stage.score:.3f}）"
    )


async def test_2024_03_high_is_markup_or_distribution(service: SnapshotService) -> None:
    view = await _snapshot(service, date(2024, 3, 14))
    assert view.stage is not None
    actual = view.stage.stage
    assert actual in {"markup", "distribution"}, (
        f"2024-03-14 期望 markup/distribution，实际 {actual}（score={view.stage.score:.3f}）"
    )


async def test_2018_12_price_indicators_vote_bearish(service: SnapshotService) -> None:
    view = await _snapshot(service, date(2018, 12, 15))
    cards = {card.id: card for card in view.cards}
    for indicator_id in ("ahr999", "mayer"):
        card = cards[indicator_id]
        assert card.vote is not None, f"{indicator_id} 在 2018-12-15 应有投票"
        assert card.vote <= -1, (
            f"{indicator_id} 在 2018-12-15 期望 vote <= -1，实际 {card.vote}（value={card.value}）"
        )
    # 200W MA 需要 1400 天历史，2018-12 尚不足
    assert cards["ma200w"].value is None
    assert cards["ma200w"].missing_reason == "insufficient_data"


async def test_2021_11_price_indicators_vote_bullish(service: SnapshotService) -> None:
    view = await _snapshot(service, date(2021, 11, 10))
    cards = {card.id: card for card in view.cards}
    for indicator_id in ("ahr999", "mayer"):
        card = cards[indicator_id]
        assert card.vote is not None, f"{indicator_id} 在 2021-11-10 应有投票"
        assert card.vote >= 1, (
            f"{indicator_id} 在 2021-11-10 期望 vote >= 1，实际 {card.vote}（value={card.value}）"
        )


async def test_confidence_low_when_coverage_is_low(service: SnapshotService) -> None:
    view = await _snapshot(service, date(2022, 11, 21))
    assert view.stage is not None
    assert view.stage.coverage < 0.6
    assert view.stage.confidence == "low"
    assert "low_coverage" in view.stage.confidence_reasons
