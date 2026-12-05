"""采集编排：降级链 + 按自然日幂等 + 部分失败隔离（P0-07 / P0-08）。

不变量：
1. 同一自然日第二次 `run_ingest` **零上游请求**（`force=True` 除外）；
2. 价格链失败自动降级，全部失败时保留缓存并标记 stale；
3. 单序列失败不影响其他序列落库；
4. 429 不抛 5xx：本轮返回 `IngestReport(partial=True)`，缓存兜底。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.constants import BTC_SYMBOL
from btc_radar.domain.compute import compute_indicators
from btc_radar.domain.registry import all_specs
from btc_radar.logging import get_logger, log_event
from btc_radar.providers.base import OnChainSource, PriceSource, SourceStatus
from btc_radar.providers.errors import SourceError, SourceRateLimited

logger = get_logger(__name__)

LAST_INGEST_DATE = "last_ingest_date"
LAST_INGEST_AT = "last_ingest_at"


@dataclass(slots=True)
class IngestReport:
    """一次采集的结果摘要。"""

    started_at: datetime
    finished_at: datetime | None = None
    skipped: bool = False
    price_source: str | None = None
    price_rows: int = 0
    indicator_rows: int = 0
    partial: bool = False
    stale_ids: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    missing: dict[str, str] = field(default_factory=dict)

    @property
    def duration_ms(self) -> int:
        if self.finished_at is None:
            return 0
        return int((self.finished_at - self.started_at).total_seconds() * 1000)

    def to_dict(self) -> dict[str, object]:
        return {
            "skipped": self.skipped,
            "price_source": self.price_source,
            "price_rows": self.price_rows,
            "indicator_rows": self.indicator_rows,
            "partial": self.partial,
            "stale_ids": sorted(self.stale_ids),
            "errors": list(self.errors),
            "missing": dict(self.missing),
            "duration_ms": self.duration_ms,
        }


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _onchain_series_ids() -> list[str]:
    """注册表中所有需要上游链上序列的 ID（含子线）。"""
    ids: list[str] = []
    for spec in all_specs():
        if spec.upstream_series:
            ids.append(spec.upstream_series)
        for sub in spec.sub_series:
            if spec.id == "sopr":
                ids.append(f"sopr_{sub}" if sub != "overall" else "sopr")
            elif spec.id == "sth_lth_rp":
                ids.append(sub)
    return list(dict.fromkeys(ids))


async def _ingest_price(
    store: DuckDBStore,
    sources: list[PriceSource],
    settings: Settings,
    today: date,
    report: IngestReport,
) -> pd.DataFrame | None:
    """按降级链拉价格；成功即返回，全部失败返回 None。"""
    start = min(settings.price_history_start, today)
    for source in sources:
        started = time.perf_counter()
        try:
            frame = await source.fetch_daily(BTC_SYMBOL, start, today)
        except SourceError as exc:
            report.errors.append(f"{source.name}:{exc.code}")
            await store.log_fetch(
                source.name,
                "/historical-price",
                error=exc.code,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            status = SourceStatus(
                name=source.name,
                capabilities=source.capabilities,
                requires_key=source.requires_key,
                health="rate_limited" if isinstance(exc, SourceRateLimited) else "error",
                last_error=exc.code,
            )
            await store.update_source_state(status, success=False)
            log_event(
                logger,
                "upstream_request",
                source=source.name,
                endpoint="/historical-price",
                error=exc.code,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            continue
        rows = await store.upsert_price(frame.frame, BTC_SYMBOL, source.name, frame.fetched_at)
        latency = int((time.perf_counter() - started) * 1000)
        await store.log_fetch(
            source.name,
            "/historical-price",
            status_code=200,
            latency_ms=latency,
            rows=rows,
        )
        await store.update_source_state(
            SourceStatus(
                name=source.name,
                capabilities=source.capabilities,
                requires_key=source.requires_key,
                health="ok",
                last_success_at=frame.fetched_at,
            ),
            success=True,
        )
        log_event(
            logger,
            "upstream_request",
            source=source.name,
            endpoint="/historical-price",
            status_code=200,
            latency_ms=latency,
            rows=rows,
        )
        report.price_source = source.name
        report.price_rows = rows
        return frame.frame
    return None


async def _ingest_onchain(
    store: DuckDBStore,
    sources: list[OnChainSource],
    settings: Settings,
    today: date,
    report: IngestReport,
) -> pd.DataFrame:
    """拉链上序列；返回本轮成功写入的宽表（可能为空）。"""
    requested = _onchain_series_ids()
    start = min(settings.onchain_history_start, today)
    collected: dict[str, pd.Series] = {}
    for source in sources:
        supported = [sid for sid in requested if sid in source.series()]
        if not supported:
            continue
        started = time.perf_counter()
        try:
            batch = await source.fetch_series(supported, start, today)
        except SourceRateLimited as exc:
            report.partial = True
            report.errors.append(f"{source.name}:{exc.code}")
            report.stale_ids.extend(supported)
            await store.log_fetch(
                source.name,
                "/batch",
                error=exc.code,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            await store.update_source_state(
                SourceStatus(
                    name=source.name,
                    capabilities=source.capabilities,
                    requires_key=source.requires_key,
                    health="rate_limited",
                    last_error=exc.code,
                ),
                success=False,
            )
            continue
        except SourceError as exc:
            report.errors.append(f"{source.name}:{exc.code}")
            await store.update_source_state(
                SourceStatus(
                    name=source.name,
                    capabilities=source.capabilities,
                    requires_key=source.requires_key,
                    health="error",
                    last_error=exc.code,
                ),
                success=False,
            )
            continue

        rows_written = 0
        for series_id in batch.frame.columns:
            column = batch.frame[series_id].dropna()
            if column.empty:
                reason = batch.missing.get(series_id, "empty")
                report.missing[series_id] = reason
                await store.log_fetch(source.name, f"/{series_id}", error=reason, rows=0)
                continue
            written = await store.upsert_indicator(
                column.to_frame(series_id), source=source.name, is_derived=False
            )
            rows_written += written
            collected[series_id] = column
            await store.log_fetch(source.name, f"/{series_id}", status_code=200, rows=written)
        report.indicator_rows += rows_written
        for series_id, reason in batch.missing.items():
            report.missing.setdefault(series_id, reason)
        if batch.missing:
            report.partial = True
        health = "ok" if rows_written else "stale"
        await store.update_source_state(
            SourceStatus(
                name=source.name,
                capabilities=source.capabilities,
                requires_key=source.requires_key,
                health=health,
                last_success_at=batch.fetched_at if rows_written else None,
                last_error=next(iter(batch.missing.values()), None),
                requests_last_hour=getattr(source, "bucket", None).snapshot()
                if getattr(source, "bucket", None) is not None
                else 0,
            ),
            success=bool(rows_written),
        )
    if not collected:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="date"))
    frame = pd.DataFrame(collected)
    frame.index = pd.DatetimeIndex(frame.index).normalize()
    frame.index.name = "date"
    return frame.sort_index()


async def _persist_derived(
    store: DuckDBStore,
    inputs: pd.DataFrame,
    params: dict[str, dict[str, object]],
    report: IngestReport,
) -> None:
    """计算并落库派生指标（价格类 + 复合类）。"""
    if inputs.empty:
        return
    computed = compute_indicators(inputs, params)
    if computed.empty:
        return
    written = await store.upsert_indicator(computed, source="derived", is_derived=True)
    report.indicator_rows += written


async def run_ingest(
    store: DuckDBStore,
    settings: Settings,
    *,
    today: date | None = None,
    force: bool = False,
    price_sources: list[PriceSource] | None = None,
    onchain_sources: list[OnChainSource] | None = None,
    indicator_params: dict[str, dict[str, object]] | None = None,
    now: datetime | None = None,
) -> IngestReport:
    """执行一次采集（幂等：同一自然日只拉一次上游）。"""
    clock = now or _utc_now()
    today = today or clock.date()
    report = IngestReport(started_at=clock)

    if not force:
        last = await store.get_meta(LAST_INGEST_DATE)
        if last == today.isoformat():
            report.skipped = True
            # 幂等跳过时仍补齐派生指标（无上游请求）
            price = await store.read_price(BTC_SYMBOL)
            if not price.empty:
                onchain_ids = [s for s in _onchain_series_ids() if s not in price.columns]
                cached = await store.read_indicator(onchain_ids) if onchain_ids else pd.DataFrame()
                inputs = price.join(cached, how="left") if not cached.empty else price
                await _persist_derived(store, inputs, indicator_params or {}, report)
            report.finished_at = _utc_now()
            return report

    if price_sources is None or onchain_sources is None:
        from btc_radar.providers.registry import build_onchain_sources, build_price_sources

        price_sources = price_sources or build_price_sources(settings)
        onchain_sources = onchain_sources or build_onchain_sources(settings)

    log_event(logger, "ingest_start", rows=0)

    price_frame = await _ingest_price(store, price_sources, settings, today, report)
    if price_frame is None:
        cached = await store.read_price(BTC_SYMBOL)
        price_frame = None if cached.empty else cached
        if price_frame is not None:
            report.partial = True
            report.errors.append("price:cache_fallback")
    else:
        await store.set_meta("price_source", report.price_source or "")

    onchain_frame = await _ingest_onchain(store, onchain_sources, settings, today, report)
    if onchain_frame.empty:
        cached_onchain = await store.read_indicator(_onchain_series_ids())
        onchain_frame = cached_onchain

    inputs = _merge_inputs(price_frame, onchain_frame)
    await _persist_derived(store, inputs, indicator_params or {}, report)

    await store.set_meta(LAST_INGEST_DATE, today.isoformat())
    await store.set_meta(LAST_INGEST_AT, clock.isoformat())
    report.finished_at = _utc_now()
    log_event(
        logger,
        "ingest_end",
        rows=report.price_rows + report.indicator_rows,
        cache_hit=report.price_source is None,
        error=",".join(report.errors) if report.errors else None,
    )
    return report


def _merge_inputs(price: pd.DataFrame | None, onchain: pd.DataFrame | None) -> pd.DataFrame:
    """合并价格与链上宽表（按日期外连接）。"""
    frames = [f for f in (price, onchain) if f is not None and not f.empty]
    if not frames:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="date"))
    merged = frames[0]
    for frame in frames[1:]:
        merged = merged.join(frame, how="outer")
    return merged.sort_index()


def last_ingest_within(now: datetime, last: datetime | None, hours: int) -> bool:
    """`last` 是否在 `now` 之前 `hours` 小时内（用于刷新调度判定）。"""
    if last is None:
        return False
    if last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    return now - last < timedelta(hours=hours)
