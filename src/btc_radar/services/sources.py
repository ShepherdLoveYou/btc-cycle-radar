"""数据源健康聚合（P0-06）：合并「进程内 provider 状态」与「DuckDB 持久状态」。

对外只暴露能力、是否需要 key、健康与最近成功时间；**绝不回显凭证**。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.providers.base import OnChainSource, PriceSource, SourceHealth, SourceStatus
from btc_radar.providers.registry import build_onchain_sources, build_price_sources

SOURCE_NOTES: dict[str, str] = {
    "mempool": "free, history from 2010",
    "bgeometrics": "free tier 10 req/h, history from 2022-12-03",
    "eodhd": "optional enhancement, requires EODHD_API_KEY",
}

_HEALTH_VALUES: tuple[SourceHealth, ...] = (
    "ok",
    "stale",
    "rate_limited",
    "unconfigured",
    "error",
)


def _to_health(value: object, default: SourceHealth) -> SourceHealth:
    """把 DuckDB 里持久化的健康字符串收窄为 ``SourceHealth`` 字面量。

    未知值回退到 ``default``，避免外部篡改的库内容污染对外类型契约。
    """
    for candidate in _HEALTH_VALUES:
        if value == candidate:
            return candidate
    return default


def _parse_ts(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=value.tzinfo or UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed.replace(tzinfo=parsed.tzinfo or UTC)
    return None


async def collect_sources(store: DuckDBStore, settings: Settings) -> list[SourceStatus]:
    """返回按固定顺序（mempool → bgeometrics → eodhd）排列的数据源状态。"""
    price_sources: dict[str, PriceSource] = {
        source.name: source for source in build_price_sources(settings)
    }
    onchain_sources: dict[str, OnChainSource] = {
        source.name: source for source in build_onchain_sources(settings)
    }

    # eodhd 即使未配置也要展示（health=unconfigured）
    eodhd = None
    if "eodhd" not in price_sources:
        from btc_radar.providers.eodhd import EodhdPriceSource

        eodhd = EodhdPriceSource(api_key=settings.eodhd_api_key)

    providers: dict[str, PriceSource | OnChainSource] = {**price_sources, **onchain_sources}
    if eodhd is not None:
        providers["eodhd"] = eodhd

    persisted = {row["source"]: row for row in await store.list_source_state()}
    statuses: list[SourceStatus] = []
    for name in ("mempool", "bgeometrics", "eodhd"):
        provider = providers.get(name)
        if provider is None:
            continue
        health = await provider.health()
        row = persisted.get(name)
        last_success = health.last_success_at
        last_error = health.last_error
        requests = health.requests_last_hour
        state: SourceHealth = health.health
        if row is not None:
            last_success = _parse_ts(row.get("last_success_at")) or last_success
            last_error = last_error or row.get("last_error")
            requests = max(requests, int(row.get("requests_last_hour") or 0))
            if state == "ok" and row.get("health") in {"stale", "rate_limited", "error"}:
                state = _to_health(row["health"], state)
        statuses.append(
            SourceStatus(
                name=name,
                capabilities=health.capabilities,
                requires_key=health.requires_key,
                health=state,
                last_success_at=last_success,
                last_error=last_error,
                requests_last_hour=requests,
                note=health.note or SOURCE_NOTES.get(name),
            )
        )
    return statuses


def health_map(statuses: Sequence[SourceStatus]) -> dict[str, str]:
    """`{source: health}`，供快照判定 stale。"""
    return {status.name: status.health for status in statuses}
