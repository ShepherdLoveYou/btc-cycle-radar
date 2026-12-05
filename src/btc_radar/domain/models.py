"""领域层数据模型（dataclass，无 I/O、无第三方框架依赖）。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import pandas as pd

Category = Literal["valuation", "profitability", "supply", "price_tech", "sentiment"]
Unit = Literal["ratio", "usd", "zscore", "index", "percent", "x"]
StageId = Literal["capitulation", "accumulation", "markup", "distribution", "euphoria"]
VoteBasis = Literal["absolute", "percentile"]
Confidence = Literal["high", "medium", "low"]

ComputeFn = Callable[[pd.DataFrame, Mapping[str, object]], pd.Series]


@dataclass(frozen=True, slots=True)
class IndicatorSpec:
    """指标元数据 + 计算入口。

    Attributes:
        id: 唯一 ID（snake_case），同时是 API 路径段与 i18n 键中段。
        category: 指标类别。
        unit: 量纲。
        precision: 展示小数位。
        primary_source: `bgeometrics` | `derived` | `eodhd`。
        upstream_series: 上游序列 slug（派生指标为 None）。
        compute: 派生指标纯函数；上游指标为 None。
        requires: 依赖的上游序列/指标 ID（拓扑排序用）。
        min_days: 出值所需最少历史天数。
        vote_basis: 投票依据。
        is_primary_card: 是否出现在总览 10 卡。
        sub_series: 卡片内可切换的子线。
    """

    id: str
    category: Category
    unit: Unit
    precision: int
    primary_source: str
    upstream_series: str | None
    compute: ComputeFn | None
    requires: tuple[str, ...] = ()
    min_days: int = 365
    vote_basis: VoteBasis = "percentile"
    is_primary_card: bool = True
    sub_series: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Window:
    """分位/数据窗口。"""

    start: date
    end: date
    days: int


@dataclass(frozen=True, slots=True)
class IndicatorPoint:
    """单点序列值（对外序列化用）。"""

    d: date
    v: float | None


@dataclass(frozen=True, slots=True)
class Vote:
    """单个指标的投票明细（可解释性核心）。"""

    indicator_id: str
    value: float | None
    unit: Unit
    percentile: float | None
    percentile_window_days: int
    vote: int | None
    vote_basis: VoteBasis
    weight: float
    effective_weight: float
    contribution: float
    missing_reason: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "indicator_id": self.indicator_id,
            "value": self.value,
            "unit": self.unit,
            "percentile": self.percentile,
            "percentile_window_days": self.percentile_window_days,
            "vote": self.vote,
            "vote_basis": self.vote_basis,
            "weight": self.weight,
            "effective_weight": self.effective_weight,
            "contribution": self.contribution,
            "missing_reason": self.missing_reason,
        }


@dataclass(frozen=True, slots=True)
class StageResult:
    """阶段判定结果（含置信度与完整投票）。"""

    stage: StageId
    score: float
    confidence: Confidence
    confidence_reasons: tuple[str, ...]
    coverage: float
    as_of: date
    window_start: date
    window_end: date
    window_days: int
    votes: tuple[Vote, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.stage,
            "score": self.score,
            "confidence": self.confidence,
            "confidence_reasons": list(self.confidence_reasons),
            "coverage": self.coverage,
            "window": {
                "start": self.window_start,
                "end": self.window_end,
                "days": self.window_days,
            },
            "as_of": self.as_of,
            "votes": [v.to_dict() for v in self.votes],
        }
