"""阶段引擎：投票映射 / 加权聚合 / 分类与置信度。"""

from __future__ import annotations

from datetime import date

import pytest

from btc_radar.domain import registry
from btc_radar.domain.models import Vote
from btc_radar.domain.stage import (
    aggregate,
    apply_effective_weights,
    build_stage_result,
    classify,
    vote_for,
)
from btc_radar.domain.weights import WeightsConfig

AS_OF = date(2026, 12, 2)
WINDOW_START = date(2022, 12, 3)


def _vote(indicator_id: str, vote: int | None, weight: float) -> Vote:
    return Vote(
        indicator_id=indicator_id,
        value=1.0 if vote is not None else None,
        unit="ratio",
        percentile=0.5,
        percentile_window_days=400,
        vote=vote,
        vote_basis="percentile",
        weight=weight,
        effective_weight=weight,
        contribution=0.0,
        missing_reason=None if vote is not None else "fetch_failed",
    )


def test_absolute_vote_bands(weights_config: WeightsConfig) -> None:
    spec = registry.get("mvrv_z")
    assert vote_for(spec, -0.5, None, weights_config) == -2
    assert vote_for(spec, 0.0, None, weights_config) == -1
    assert vote_for(spec, 1.0, None, weights_config) == 0
    assert vote_for(spec, 2.99, None, weights_config) == 1
    assert vote_for(spec, 3.0, None, weights_config) == 2
    assert vote_for(spec, None, None, weights_config) is None


def test_percentile_vote_bands(weights_config: WeightsConfig) -> None:
    spec = registry.get("nupl")
    assert vote_for(spec, 0.1, 0.05, weights_config) == -2
    assert vote_for(spec, 0.1, 0.2, weights_config) == -1
    assert vote_for(spec, 0.1, 0.5, weights_config) == 0
    assert vote_for(spec, 0.1, 0.75, weights_config) == 1
    assert vote_for(spec, 0.1, 0.95, weights_config) == 2
    assert vote_for(spec, 0.1, None, weights_config) is None


def test_aggregate_ignores_missing_and_renormalizes() -> None:
    votes = [_vote("a", 2, 0.5), _vote("b", -2, 0.3), _vote("c", None, 0.2)]
    score, coverage = aggregate(votes, _config())
    assert score == pytest.approx((0.5 * 2 + 0.3 * -2) / 0.8)
    assert coverage == pytest.approx(0.8)


def test_aggregate_all_missing_returns_zero() -> None:
    votes = [_vote("a", None, 0.5), _vote("b", None, 0.5)]
    assert aggregate(votes, _config()) == (0.0, 0.0)


def test_effective_weights_and_contributions() -> None:
    votes = apply_effective_weights([_vote("a", 2, 0.5), _vote("b", None, 0.5)])
    assert votes[0].effective_weight == pytest.approx(1.0)
    assert votes[0].contribution == pytest.approx(2.0)
    assert votes[1].effective_weight == 0.0
    assert votes[1].contribution == 0.0


def test_missing_two_of_ten_keeps_score_scale(weights_config: WeightsConfig) -> None:
    votes = [
        _vote(spec.id, 1, weights_config.indicators[spec.id].weight)
        for spec in registry.card_specs()
    ]
    votes[0] = _vote(votes[0].indicator_id, None, votes[0].weight)
    votes[1] = _vote(votes[1].indicator_id, None, votes[1].weight)
    score, coverage = aggregate(votes, weights_config)
    assert score == pytest.approx(1.0)  # 缺失不记 0，仍为 +1
    assert coverage == pytest.approx(1.0 - votes[0].weight - votes[1].weight)


def test_weight_change_alters_score(weights_config: WeightsConfig) -> None:
    low = [_vote("a", 2, 0.15), _vote("b", 0, 0.85)]
    high = [_vote("a", 2, 0.30), _vote("b", 0, 0.70)]
    assert aggregate(low, weights_config)[0] == pytest.approx(0.3)
    assert aggregate(high, weights_config)[0] == pytest.approx(0.6)


def test_classify_stage_boundaries(weights_config: WeightsConfig) -> None:
    def stage_for(score: float) -> str:
        result = classify(
            score,
            1.0,
            1500,
            weights_config,
            as_of=AS_OF,
            window_start=WINDOW_START,
            window_end=AS_OF,
        )
        return result.stage

    assert stage_for(-1.5) == "capitulation"
    assert stage_for(-1.2) == "capitulation"
    assert stage_for(-1.19) == "accumulation"
    assert stage_for(0.0) == "markup"
    assert stage_for(0.36) == "distribution"
    assert stage_for(1.2) == "distribution"
    assert stage_for(1.21) == "euphoria"


def test_low_coverage_downgrades_confidence(weights_config: WeightsConfig) -> None:
    result = classify(
        0.5,
        0.5,
        1500,
        weights_config,
        as_of=AS_OF,
        window_start=WINDOW_START,
        window_end=AS_OF,
    )
    assert result.confidence == "low"
    assert result.confidence_reasons == ("low_coverage",)


def test_short_window_downgrades_confidence(weights_config: WeightsConfig) -> None:
    result = classify(
        0.5,
        1.0,
        500,
        weights_config,
        as_of=AS_OF,
        window_start=AS_OF,
        window_end=AS_OF,
    )
    assert result.confidence == "low"
    assert result.confidence_reasons == ("short_window",)


def test_medium_confidence_between_thresholds(weights_config: WeightsConfig) -> None:
    result = classify(
        0.5,
        0.85,
        1500,
        weights_config,
        as_of=AS_OF,
        window_start=WINDOW_START,
        window_end=AS_OF,
    )
    assert result.confidence == "high"

    result = classify(
        0.5,
        0.85,
        900,
        weights_config,
        as_of=AS_OF,
        window_start=WINDOW_START,
        window_end=AS_OF,
    )
    assert result.confidence == "medium"
    assert "short_window" in result.confidence_reasons


def test_build_stage_result_end_to_end(weights_config: WeightsConfig) -> None:
    votes = [
        _vote(spec.id, 0, weights_config.indicators[spec.id].weight)
        for spec in registry.card_specs()
    ]
    result = build_stage_result(
        votes, weights_config, as_of=AS_OF, window_start=WINDOW_START, window_end=AS_OF
    )
    assert result.stage == "markup"
    assert result.score == pytest.approx(0.0)
    assert result.coverage == pytest.approx(1.0)
    assert result.window_days == (AS_OF - WINDOW_START).days + 1


def _config() -> WeightsConfig:
    from btc_radar.config import PROJECT_ROOT
    from btc_radar.domain.weights import load_weights

    return load_weights(PROJECT_ROOT / "config" / "weights.yaml")
