"""阶段引擎（纯函数）：投票 → 加权聚合 → 阶段分类 → 置信度。

规则（架构 §4.3 / 设计 §8）：
- `vote_basis="absolute"` 走 `absolute_bands`（左闭右开）；
- `vote_basis="percentile"` 走五档分位带；
- 缺失指标**不记 0**：从分母剔除并重新归一化，同时降低覆盖率；
- `coverage < min_coverage` 或窗口过短 → `low`；覆盖率 < 0.8 或窗口 < 1095 天 → `medium`。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import pandas as pd

from btc_radar.domain.models import Confidence, IndicatorSpec, StageId, StageResult, Vote
from btc_radar.domain.percentile import percentile_band
from btc_radar.domain.weights import Band, WeightsConfig


def _matches(band: Band, value: float) -> bool:
    return not (
        (band.gte is not None and value < band.gte)
        or (band.lt is not None and value >= band.lt)
    )


def vote_for(
    spec: IndicatorSpec,
    value: float | None,
    percentile: float | None,
    cfg: WeightsConfig,
) -> int | None:
    """把指标当前值/分位映射为 -2..+2 的投票；缺失返回 None。"""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if spec.vote_basis == "absolute":
        indicator_cfg = cfg.indicators.get(spec.id)
        if indicator_cfg is None or not indicator_cfg.absolute_bands:
            return None
        numeric = float(value)
        for band in indicator_cfg.absolute_bands:
            if _matches(band, numeric):
                return int(band.vote)
        return None
    if percentile is None or (isinstance(percentile, float) and pd.isna(percentile)):
        return None
    return percentile_band(float(percentile), cfg.percentile_bands)


def aggregate(votes: Sequence[Vote], cfg: WeightsConfig) -> tuple[float, float]:
    """加权聚合。

    Returns:
        `(score, coverage)`；`score` 为有效指标加权平均（缺失不记 0），
        `coverage` = 有效权重 / 总权重。全部缺失时返回 `(0.0, 0.0)`。
    """
    total_weight = sum(v.weight for v in votes)
    # 把 weight/vote 成对收窄：过滤条件同时排除 None，避免后续再次解包可选值。
    active: list[tuple[float, int]] = [
        (v.weight, v.vote) for v in votes if v.vote is not None
    ]
    if not active or total_weight <= 0:
        return 0.0, 0.0
    active_weight = sum(weight for weight, _vote in active)
    if active_weight <= 0:  # pragma: no cover — weight>0 已由配置校验保证
        return 0.0, 0.0
    score = sum(weight * vote for weight, vote in active) / active_weight
    coverage = active_weight / total_weight
    return score, coverage


def apply_effective_weights(votes: Sequence[Vote]) -> tuple[Vote, ...]:
    """按有效权重重新归一化，并计算每项贡献（供前端展示）。"""
    active_weight = sum(v.weight for v in votes if v.vote is not None)
    result: list[Vote] = []
    for vote in votes:
        if vote.vote is None or active_weight <= 0:
            result.append(replace(vote, effective_weight=0.0, contribution=0.0))
            continue
        effective = vote.weight / active_weight
        result.append(
            replace(vote, effective_weight=effective, contribution=effective * float(vote.vote))
        )
    return tuple(result)


def classify(
    score: float,
    coverage: float,
    window_days: int,
    cfg: WeightsConfig,
    *,
    as_of: date,
    window_start: date,
    window_end: date,
    votes: Sequence[Vote] = (),
) -> StageResult:
    """按分界值与覆盖率判定阶段与置信度。"""
    boundaries = cfg.stage.boundaries
    if score <= boundaries.capitulation_max:
        stage: StageId = "capitulation"
    elif score <= boundaries.accumulation_max:
        stage = "accumulation"
    elif score <= boundaries.markup_max:
        stage = "markup"
    elif score <= boundaries.distribution_max:
        stage = "distribution"
    else:
        stage = "euphoria"

    reasons: list[str] = []
    if coverage < cfg.stage.min_coverage:
        reasons.append("low_coverage")
    if window_days < cfg.percentile.low_confidence_days:
        reasons.append("short_window")

    confidence: Confidence
    if reasons:
        confidence = "low"
    elif coverage < cfg.stage.medium_coverage:
        confidence = "medium"
        reasons.append("coverage_below_0_8")
    elif window_days < cfg.stage.medium_window_days:
        confidence = "medium"
        reasons.append("short_window")
    else:
        confidence = "high"

    return StageResult(
        stage=stage,
        score=score,
        confidence=confidence,
        confidence_reasons=tuple(reasons),
        coverage=coverage,
        as_of=as_of,
        window_start=window_start,
        window_end=window_end,
        window_days=window_days,
        votes=tuple(votes),
    )


def build_stage_result(
    votes: Sequence[Vote],
    cfg: WeightsConfig,
    *,
    as_of: date,
    window_start: date,
    window_end: date,
) -> StageResult:
    """一步完成：归一化权重 → 聚合 → 分类。"""
    effective = apply_effective_weights(votes)
    score, coverage = aggregate(effective, cfg)
    window_days = max(0, (window_end - window_start).days + 1)
    return classify(
        score,
        coverage,
        window_days,
        cfg,
        as_of=as_of,
        window_start=window_start,
        window_end=window_end,
        votes=effective,
    )
