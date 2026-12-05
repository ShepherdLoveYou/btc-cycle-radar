"""对外响应契约（Pydantic 模型）。

统一信封：
- 成功：`{"data": ..., "meta": {...}}`
- 失败：`{"error": {"type","message","detail"}, "meta": {...}}`
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class WindowOut(BaseModel):
    start: date | None = None
    end: date | None = None
    days: int = 0


class VoteOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    indicator_id: str
    value: float | None = None
    unit: str
    percentile: float | None = None
    percentile_window_days: int = 0
    vote: int | None = None
    vote_basis: str
    weight: float
    effective_weight: float
    contribution: float
    missing_reason: str | None = None


class StageOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    score: float
    confidence: Literal["high", "medium", "low"]
    confidence_reasons: list[str] = Field(default_factory=list)
    coverage: float
    window: WindowOut
    as_of: date
    votes: list[VoteOut] = Field(default_factory=list)


class CardOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    category: str
    unit: str
    precision: int
    value: float | None = None
    percentile: float | None = None
    percentile_window_days: int = 0
    vote: int | None = None
    signal: str
    weight: float
    effective_weight: float
    contribution: float
    as_of: date | None = None
    stale: bool = False
    missing_reason: str | None = None
    sub_series: list[str] = Field(default_factory=list)
    sub_values: dict[str, float | None] = Field(default_factory=dict)


class SourcesSummary(BaseModel):
    ok: int = 0
    stale: int = 0
    unconfigured: int = 0
    error: int = 0


class SnapshotData(BaseModel):
    stage: StageOut | None = None
    cards: list[CardOut] = Field(default_factory=list)
    sources_summary: SourcesSummary = Field(default_factory=SourcesSummary)


class MetaOut(BaseModel):
    as_of: date | None = None
    generated_at: datetime
    stale: bool = False
    config: dict[str, Any] | None = None
    i18n_lang_hint: str | None = None


class SnapshotResponse(BaseModel):
    data: SnapshotData
    meta: MetaOut


class StageResponse(BaseModel):
    data: StageOut
    meta: MetaOut


class SeriesPointOut(BaseModel):
    d: date
    v: float


class SeriesData(BaseModel):
    id: str
    unit: str
    precision: int
    range: str
    window: WindowOut
    source: str
    thresholds: dict[str, Any] | None = None
    percentile_band: dict[str, float] | None = None
    points: list[SeriesPointOut] = Field(default_factory=list)


class SeriesResponse(BaseModel):
    data: SeriesData
    meta: MetaOut


class OverviewSeriesOut(BaseModel):
    """总览价格图的一条序列（label 为 i18n key，前端翻译后显示）。"""

    id: str
    label: str
    unit: str
    points: list[SeriesPointOut] = Field(default_factory=list)


class OverviewChartData(BaseModel):
    range: str
    series: list[OverviewSeriesOut] = Field(default_factory=list)
    window: WindowOut


class OverviewChartResponse(BaseModel):
    data: OverviewChartData
    meta: MetaOut


class LivePriceOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    symbol: str
    price: float
    previous_close: float | None = None
    change: float | None = None
    change_p: float | None = None
    as_of: datetime | None = None
    source: str
    stale: bool = False
    fetched_at: datetime | None = None


class LivePriceResponse(BaseModel):
    data: LivePriceOut | None = None
    meta: MetaOut


class IndicatorMetaOut(BaseModel):
    id: str
    category: str
    unit: str
    precision: int
    primary_source: str
    upstream_series: str | None = None
    vote_basis: str
    min_days: int
    sub_series: list[str] = Field(default_factory=list)
    weight: float | None = None


class IndicatorListResponse(BaseModel):
    data: list[IndicatorMetaOut]
    meta: MetaOut


class IndicatorDetailResponse(BaseModel):
    data: dict[str, Any]
    meta: MetaOut


class SourceOut(BaseModel):
    name: str
    capabilities: list[str]
    requires_key: bool
    health: str
    last_success_at: datetime | None = None
    last_error: str | None = None
    requests_last_hour: int = 0
    note: str | None = None


class SourcesResponse(BaseModel):
    data: list[SourceOut]
    meta: MetaOut


class ConfigResponse(BaseModel):
    data: dict[str, Any]
    meta: MetaOut


class I18nResponse(BaseModel):
    data: dict[str, str]
    meta: MetaOut


class ErrorDetail(BaseModel):
    type: str
    message: str
    detail: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
    meta: MetaOut


class HealthResponse(BaseModel):
    status: str
    version: str
    demo_mode: bool = False
