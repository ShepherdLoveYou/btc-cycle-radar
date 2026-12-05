"""快照与序列服务：读库 → 计算派生指标 → 分位 → 投票 → 阶段 → 视图模型。

无网络 I/O：只读 DuckDB 与纯函数计算，保证快照 API P95 < 300ms。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.constants import BTC_SYMBOL, signal_for_vote
from btc_radar.domain.compute import compute_indicators
from btc_radar.domain.indicators.ma200w import moving_average
from btc_radar.domain.models import IndicatorSpec, StageResult, Vote
from btc_radar.domain.percentile import latest_percentile, quantile_bands, sample_days
from btc_radar.domain.registry import all_specs, card_specs
from btc_radar.domain.stage import build_stage_result, vote_for
from btc_radar.domain.weights import WeightsConfig

RANGE_DAYS: dict[str, int | None] = {"1y": 365, "3y": 1095, "all": None}

# 总览价格图：序列 ID → (i18n key, 单位)。价格列取 `close`，其余按同名字段读取；
# `ma200w` 由 domain.indicators.ma200w.moving_average 计算绝对值（卡片里的 ma200w 是比率）。
OVERVIEW_SERIES: tuple[tuple[str, str, str], ...] = (
    ("price", "index.chart.series.price", "usd"),
    ("sth_rp", "index.chart.series.sth_rp", "usd"),
    ("lth_rp", "index.chart.series.lth_rp", "usd"),
    ("realized_price", "index.chart.series.realized_price", "usd"),
    ("ma200w", "index.chart.series.ma200w", "usd"),
)


@dataclass(slots=True)
class CardView:
    """总览页单张卡片。"""

    id: str
    category: str
    unit: str
    precision: int
    value: float | None
    percentile: float | None
    percentile_window_days: int
    vote: int | None
    signal: str
    weight: float
    effective_weight: float
    contribution: float
    as_of: date | None
    stale: bool
    missing_reason: str | None
    sub_series: tuple[str, ...] = ()
    sub_values: dict[str, float | None] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "id": self.id,
            "category": self.category,
            "unit": self.unit,
            "precision": self.precision,
            "value": self.value,
            "percentile": self.percentile,
            "percentile_window_days": self.percentile_window_days,
            "vote": self.vote,
            "signal": self.signal,
            "weight": self.weight,
            "effective_weight": self.effective_weight,
            "contribution": self.contribution,
            "as_of": self.as_of,
            "stale": self.stale,
            "missing_reason": self.missing_reason,
            "sub_series": list(self.sub_series),
        }
        if self.sub_values:
            payload["sub_values"] = self.sub_values
        return payload


@dataclass(slots=True)
class SnapshotView:
    """总览快照。"""

    stage: StageResult | None
    cards: tuple[CardView, ...]
    sources_summary: dict[str, int]
    as_of: date | None
    generated_at: datetime
    stale: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "stage": self.stage.to_dict() if self.stage else None,
            "cards": [card.to_dict() for card in self.cards],
            "sources_summary": self.sources_summary,
        }


@dataclass(slots=True)
class SeriesView:
    """单指标序列视图。"""

    id: str
    unit: str
    precision: int
    range: str
    window_start: date | None
    window_end: date | None
    window_days: int
    source: str
    thresholds: dict[str, object] | None
    percentile_band: dict[str, float] | None
    points: tuple[tuple[date, float], ...]
    stale: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "unit": self.unit,
            "precision": self.precision,
            "range": self.range,
            "window": {
                "start": self.window_start,
                "end": self.window_end,
                "days": self.window_days,
            },
            "source": self.source,
            "thresholds": self.thresholds,
            "percentile_band": self.percentile_band,
            "points": [{"d": d, "v": v} for d, v in self.points],
        }


@dataclass(slots=True)
class OverviewSeriesView:
    """总览价格图单条序列。"""

    id: str
    label: str
    unit: str
    points: tuple[tuple[date, float], ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "label": self.label,
            "unit": self.unit,
            "points": [{"d": d, "v": v} for d, v in self.points],
        }


@dataclass(slots=True)
class OverviewChartView:
    """总览价格图（价格 + 4 条成本基准线，日期对齐）。"""

    range: str
    series: tuple[OverviewSeriesView, ...]
    window_start: date | None
    window_end: date | None
    window_days: int
    stale: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "range": self.range,
            "series": [item.to_dict() for item in self.series],
            "window": {
                "start": self.window_start,
                "end": self.window_end,
                "days": self.window_days,
            },
        }


def _series_column(inputs: pd.DataFrame, spec: IndicatorSpec) -> pd.Series | None:
    """取指标对应的序列列（上游序列名可能与指标 ID 不同，如 mvrv_ratio → mvrv）。"""
    if spec.id in inputs.columns:
        return inputs[spec.id]
    if spec.upstream_series and spec.upstream_series in inputs.columns:
        return inputs[spec.upstream_series]
    return None


def sub_series_id(spec: IndicatorSpec, sub: str | None) -> str:
    """子线名称 → 存储中的序列 ID。"""
    if not sub:
        return spec.id
    if spec.id == "sopr":
        return "sopr" if sub == "overall" else f"sopr_{sub}"
    if spec.id == "sth_lth_rp":
        return sub
    return spec.id


def upstream_series_ids() -> list[str]:
    """注册表需要的全部上游序列 ID。"""
    ids: list[str] = []
    for spec in all_specs():
        if spec.upstream_series:
            ids.append(spec.upstream_series)
        for sub in spec.sub_series:
            ids.append(sub_series_id(spec, sub))
    return list(dict.fromkeys(ids))


class SnapshotService:
    """快照/序列读取与计算（进程内无状态，可安全并发只读）。"""

    def __init__(
        self,
        store: DuckDBStore,
        config: WeightsConfig,
        indicator_params: Mapping[str, dict[str, object]],
        settings: Settings,
    ) -> None:
        self.store = store
        self.config = config
        self.indicator_params = dict(indicator_params)
        self.settings = settings

    # ------------------------------------------------------------------ 数据准备
    async def _load_inputs(self, end: date | None = None) -> pd.DataFrame:
        price = await self.store.read_price(BTC_SYMBOL, end=end)
        onchain = await self.store.read_indicator(upstream_series_ids(), end=end)
        frames = [frame for frame in (price, onchain) if frame is not None and not frame.empty]
        if not frames:
            return pd.DataFrame(index=pd.DatetimeIndex([], name="date"))
        merged = frames[0]
        for frame in frames[1:]:
            merged = merged.join(frame, how="outer")
        computed = compute_indicators(merged, self.indicator_params)
        if not computed.empty:
            merged = merged.join(computed, how="left")
        merged = merged.sort_index()
        if end is not None:
            merged = merged[merged.index <= pd.Timestamp(end)]
        return merged

    # ------------------------------------------------------------------ 快照
    async def build(
        self,
        *,
        today: date | None = None,
        source_health: Mapping[str, str] | None = None,
        as_of: date | None = None,
    ) -> SnapshotView:
        today = today or datetime.now(UTC).date()
        inputs = await self._load_inputs(as_of)
        health = dict(source_health or {})
        specs = list(card_specs())

        raw_cards: list[tuple[CardView, Vote]] = []
        starts: list[date] = []
        for spec in specs:
            series = _series_column(inputs, spec)
            if series is not None and not series.dropna().empty:
                starts.append(series.dropna().index[0].date())
            raw_cards.append(self._build_card(spec, inputs, health, today))

        votes = [vote for _, vote in raw_cards]
        available = [card for card, _ in raw_cards if card.as_of is not None]
        stale = any(card.stale for card, _ in raw_cards)

        if not available:
            return SnapshotView(
                stage=None,
                cards=tuple(card for card, _ in raw_cards),
                sources_summary=self._summarize(health),
                as_of=None,
                generated_at=datetime.now(UTC),
                stale=stale,
            )

        as_of = max(card.as_of for card in available if card.as_of is not None)
        window_start = min(starts) if starts else as_of
        stage = build_stage_result(
            votes,
            self.config,
            as_of=as_of,
            window_start=window_start,
            window_end=as_of,
        )
        effective = {vote.indicator_id: vote for vote in stage.votes}
        cards: list[CardView] = []
        for card, _ in raw_cards:
            vote = effective.get(card.id)
            if vote is not None:
                card.effective_weight = vote.effective_weight
                card.contribution = vote.contribution
            cards.append(card)
        return SnapshotView(
            stage=stage,
            cards=tuple(cards),
            sources_summary=self._summarize(health),
            as_of=as_of,
            generated_at=datetime.now(UTC),
            stale=stale,
        )

    def _build_card(
        self,
        spec: IndicatorSpec,
        inputs: pd.DataFrame,
        health: Mapping[str, str],
        today: date,
    ) -> tuple[CardView, Vote]:
        weight = self.config.indicators[spec.id].weight
        series = _series_column(inputs, spec)
        value: float | None = None
        as_of: date | None = None
        percentile: float | None = None
        window_days = 0
        if series is not None:
            clean = pd.Series(series, dtype="float64").dropna()
            window_days = sample_days(clean)
            if not clean.empty:
                value = float(clean.iloc[-1])
                as_of = clean.index[-1].date()
                percentile = latest_percentile(clean, self.config.percentile.min_days)

        vote_value = vote_for(spec, value, percentile, self.config)
        missing_reason = self._missing_reason(spec, series, value, percentile, vote_value)
        source_state = health.get(spec.primary_source)
        stale = source_state in {"stale", "rate_limited", "error"}
        if as_of is not None and (today - as_of).days > 2:
            stale = True

        sub_values: dict[str, float | None] = {}
        for sub in spec.sub_series:
            sid = sub_series_id(spec, sub)
            if sid == spec.id:
                sub_values[sub] = value
                continue
            if sid in inputs.columns:
                clean_sub = pd.Series(inputs[sid], dtype="float64").dropna()
                sub_values[sub] = float(clean_sub.iloc[-1]) if not clean_sub.empty else None
            else:
                sub_values[sub] = None

        vote = Vote(
            indicator_id=spec.id,
            value=value,
            unit=spec.unit,
            percentile=percentile,
            percentile_window_days=window_days,
            vote=vote_value,
            vote_basis=spec.vote_basis,
            weight=weight,
            effective_weight=weight,
            contribution=0.0,
            missing_reason=missing_reason,
        )
        card = CardView(
            id=spec.id,
            category=spec.category,
            unit=spec.unit,
            precision=spec.precision,
            value=value,
            percentile=percentile,
            percentile_window_days=window_days,
            vote=vote_value,
            signal=signal_for_vote(vote_value),
            weight=weight,
            effective_weight=weight,
            contribution=0.0,
            as_of=as_of,
            stale=stale,
            missing_reason=missing_reason,
            sub_series=spec.sub_series,
            sub_values=sub_values,
        )
        return card, vote

    @staticmethod
    def _missing_reason(
        spec: IndicatorSpec,
        series: pd.Series | None,
        value: float | None,
        percentile: float | None,
        vote_value: int | None,
    ) -> str | None:
        if value is None:
            if series is not None:
                if not pd.Series(series).dropna().empty:
                    return "insufficient_data"
                if spec.compute is not None:
                    # 派生指标有输入但历史不足（如 200W MA 需 1400 天）
                    return "insufficient_data"
            return "fetch_failed"
        if spec.vote_basis == "percentile" and percentile is None:
            return "insufficient_data"
        if vote_value is None:
            return "insufficient_data"
        return None

    @staticmethod
    def _summarize(health: Mapping[str, str]) -> dict[str, int]:
        summary = {"ok": 0, "stale": 0, "unconfigured": 0, "error": 0}
        for state in health.values():
            if state == "ok":
                summary["ok"] += 1
            elif state == "unconfigured":
                summary["unconfigured"] += 1
            elif state in {"stale", "rate_limited"}:
                summary["stale"] += 1
            else:
                summary["error"] += 1
        return summary

    # ------------------------------------------------------------------ 序列
    async def series(
        self,
        indicator_id: str,
        *,
        range_key: str = "all",
        sub: str | None = None,
    ) -> SeriesView:
        spec = next(s for s in all_specs() if s.id == indicator_id)
        inputs = await self._load_inputs()
        target = sub_series_id(spec, sub) if sub else spec.id
        if target not in inputs.columns and spec.upstream_series:
            target = spec.upstream_series
        if target in inputs.columns:
            series = pd.Series(inputs[target], dtype="float64")
        else:
            series = pd.Series(dtype="float64")
        series = series.dropna().sort_index()

        days = RANGE_DAYS.get(range_key)
        if days is not None and not series.empty:
            cutoff = series.index.max() - timedelta(days=days)
            series = series[series.index >= cutoff]

        points: list[tuple[date, float]] = [
            (idx.date(), float(val)) for idx, val in series.items()
        ]
        window_start = points[0][0] if points else None
        window_end = points[-1][0] if points else None
        window_days = len(points)

        indicator_cfg = self.config.indicators.get(spec.id)
        thresholds: dict[str, object] | None = None
        if indicator_cfg is not None and indicator_cfg.absolute_bands:
            thresholds = {
                "bands": [
                    {"vote": band.vote, "gte": band.gte, "lt": band.lt}
                    for band in indicator_cfg.absolute_bands
                ]
            }
        percentile_band: dict[str, float] | None = None
        if spec.vote_basis == "percentile":
            full = pd.Series(
                inputs[target] if target in inputs.columns else [], dtype="float64"
            ).dropna()
            percentile_band = quantile_bands(full)

        return SeriesView(
            id=spec.id,
            unit=spec.unit,
            precision=spec.precision,
            range=range_key,
            window_start=window_start,
            window_end=window_end,
            window_days=window_days,
            source=spec.primary_source,
            thresholds=thresholds,
            percentile_band=percentile_band,
            points=tuple(points),
            stale=(
                window_end is not None
                and (datetime.now(UTC).date() - window_end).days > 2
            ),
        )

    async def overview_chart(self, *, range_key: str = "all") -> OverviewChartView:
        """总览价格图：价格日线 + 4 条成本基准线，按价格日期对齐。

        价格列不存在或为空时返回空序列（由 meta.stale 告知前端显示空态），
        基准线在缺失日期处不补 0，前端按日期跳过该点。
        """
        inputs = await self._load_inputs()
        price = (
            pd.Series(inputs["close"], dtype="float64").dropna().sort_index()
            if "close" in inputs.columns
            else pd.Series(dtype="float64")
        )
        days = RANGE_DAYS.get(range_key)
        if days is not None and not price.empty:
            cutoff = price.index.max() - timedelta(days=days)
            price = price[price.index >= cutoff]

        frame = pd.DataFrame(index=price.index)
        if not price.empty:
            frame["price"] = price
            for sid, _label, _unit in OVERVIEW_SERIES:
                if sid in {"price", "ma200w"} or sid not in inputs.columns:
                    continue
                frame[sid] = pd.Series(inputs[sid], dtype="float64").reindex(frame.index)
            try:
                ma200w = moving_average(inputs, self.indicator_params.get("ma200w", {}))
            except (KeyError, ValueError):
                ma200w = pd.Series(dtype="float64")
            frame["ma200w"] = ma200w.reindex(frame.index)

        series: list[OverviewSeriesView] = []
        for sid, label, unit in OVERVIEW_SERIES:
            if sid not in frame.columns:
                continue
            clean = frame[sid].dropna().sort_index()
            points = tuple((idx.date(), float(value)) for idx, value in clean.items())
            series.append(OverviewSeriesView(id=sid, label=label, unit=unit, points=points))

        window_start = price.index[0].date() if not price.empty else None
        window_end = price.index[-1].date() if not price.empty else None
        stale = price.empty or (
            window_end is not None and (datetime.now(UTC).date() - window_end).days > 2
        )
        return OverviewChartView(
            range=range_key,
            series=tuple(series),
            window_start=window_start,
            window_end=window_end,
            window_days=len(price),
            stale=stale,
        )

    # ------------------------------------------------------------------ 指标元数据
    def indicator_meta(self, spec: IndicatorSpec) -> dict[str, object]:
        indicator_cfg = self.config.indicators.get(spec.id)
        return {
            "id": spec.id,
            "category": spec.category,
            "unit": spec.unit,
            "precision": spec.precision,
            "primary_source": spec.primary_source,
            "upstream_series": spec.upstream_series,
            "vote_basis": spec.vote_basis,
            "min_days": spec.min_days,
            "sub_series": list(spec.sub_series),
            "weight": indicator_cfg.weight if indicator_cfg else None,
        }

    def config_summary(self) -> dict[str, object]:
        return {
            "weights_path": str(self.settings.weights_path),
            "indicators_path": str(self.settings.indicators_config_path),
            "indicator_count": len(self.config.indicators),
            "schema_version": self.config.schema_version,
            "percentile": {
                "window": self.config.percentile.window,
                "min_days": self.config.percentile.min_days,
                "low_confidence_days": self.config.percentile.low_confidence_days,
            },
            "stage": self.config.stage.model_dump(),
            "demo_mode": self.settings.demo_mode,
        }


def sorted_cards(cards: Sequence[CardView]) -> list[CardView]:
    """保持注册表顺序（供测试/前端一致性）。"""
    order = {spec.id: i for i, spec in enumerate(card_specs())}
    return sorted(cards, key=lambda card: order.get(card.id, 999))
