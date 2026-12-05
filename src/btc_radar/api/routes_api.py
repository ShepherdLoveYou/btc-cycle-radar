"""JSON API 路由（`/api/v1/*`）。

职责：参数白名单校验、序列化、状态码映射。**无业务逻辑**（全部在 services/）。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Query, Request

from btc_radar import __version__
from btc_radar.api.deps import LivePriceDep, ServiceDep, SettingsDep, StoreDep
from btc_radar.api.errors import DemoReadOnly
from btc_radar.api.schemas import (
    ConfigResponse,
    I18nResponse,
    IndicatorDetailResponse,
    IndicatorListResponse,
    LivePriceResponse,
    OverviewChartResponse,
    SeriesResponse,
    SnapshotResponse,
    SourcesResponse,
    StageResponse,
)
from btc_radar.domain import registry
from btc_radar.domain.errors import IndicatorNotFound, InvalidParameter, NoDataAvailable
from btc_radar.domain.weights import load_indicator_params, load_weights
from btc_radar.i18n import load_dict
from btc_radar.logging import get_logger, log_event
from btc_radar.services.sources import collect_sources, health_map

router = APIRouter(prefix="/api/v1", tags=["api"])
logger = get_logger(__name__)

RANGE_PATTERN = "^(1y|3y|all)$"


def _meta(
    *,
    as_of: date | None = None,
    stale: bool = False,
    config: dict[str, Any] | None = None,
    lang: str | None = None,
) -> dict[str, Any]:
    return {
        "as_of": as_of,
        "generated_at": datetime.now(UTC).isoformat(),
        "stale": stale,
        "config": config,
        "i18n_lang_hint": lang,
    }


@router.get("/snapshot", response_model=SnapshotResponse)
async def get_snapshot(
    service: ServiceDep, store: StoreDep, settings: SettingsDep
) -> dict[str, Any]:
    """总览快照：阶段 + 10 卡 + 投票 + 数据源摘要。"""
    statuses = await collect_sources(store, settings)
    view = await service.build(source_health=health_map(statuses))
    if view.stage is None:
        raise NoDataAvailable("no cached data yet; ingestion may still be running")
    return {
        "data": view.to_dict(),
        "meta": _meta(
            as_of=view.as_of,
            stale=view.stale,
            config={
                "weights_path": str(settings.weights_path),
                "indicator_count": len(service.config.indicators),
                "schema_version": service.config.schema_version,
            },
        ),
    }


@router.get("/stage", response_model=StageResponse)
async def get_stage(service: ServiceDep, store: StoreDep, settings: SettingsDep) -> dict[str, Any]:
    """阶段详情（snapshot.stage 展开，含投票明细）。"""
    statuses = await collect_sources(store, settings)
    view = await service.build(source_health=health_map(statuses))
    if view.stage is None:
        raise NoDataAvailable("no cached data yet")
    return {"data": view.stage.to_dict(), "meta": _meta(as_of=view.as_of, stale=view.stale)}


@router.get("/indicators", response_model=IndicatorListResponse)
async def list_indicators(service: ServiceDep, settings: SettingsDep) -> dict[str, Any]:
    """指标注册表元数据（前端据此生成卡片，不硬编码指标）。"""
    data = [service.indicator_meta(spec) for spec in registry.all_specs()]
    return {"data": data, "meta": _meta(config={"indicator_count": len(data)})}


@router.get("/indicators/{indicator_id}", response_model=IndicatorDetailResponse)
async def get_indicator(
    indicator_id: str,
    service: ServiceDep,
    store: StoreDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    """单指标元数据 + 当前卡片状态。"""
    spec = registry.get(indicator_id)
    statuses = await collect_sources(store, settings)
    view = await service.build(source_health=health_map(statuses))
    card = next((card for card in view.cards if card.id == spec.id), None)
    if card is None:  # pragma: no cover — 注册表与卡片集合一致
        raise IndicatorNotFound(indicator_id, [c.id for c in view.cards])
    return {
        "data": {"indicator": service.indicator_meta(spec), "card": card.to_dict()},
        "meta": _meta(as_of=view.as_of, stale=card.stale),
    }


@router.get("/indicators/{indicator_id}/series", response_model=SeriesResponse)
async def get_series(
    indicator_id: str,
    service: ServiceDep,
    range_key: str = Query(default="all", alias="range", pattern=RANGE_PATTERN),
    sub: str | None = Query(default=None),
) -> dict[str, Any]:
    """单指标时间序列（支持 1y / 3y / all 与子线）。"""
    spec = registry.get(indicator_id)
    if sub is not None and sub not in spec.sub_series:
        raise InvalidParameter(f"unknown sub series: {sub}")
    view = await service.series(spec.id, range_key=range_key, sub=sub)
    return {
        "data": view.to_dict(),
        "meta": _meta(as_of=view.window_end, stale=view.stale),
    }


@router.get("/overview/chart", response_model=OverviewChartResponse)
async def get_overview_chart(
    service: ServiceDep,
    range_key: str = Query(default="all", alias="range", pattern=RANGE_PATTERN),
) -> dict[str, Any]:
    """总览价格周期图：价格 + 4 条基准线，服务端按日期对齐（一次请求）。"""
    view = await service.overview_chart(range_key=range_key)
    return {"data": view.to_dict(), "meta": _meta(as_of=view.window_end, stale=view.stale)}


@router.get("/live-price", response_model=LivePriceResponse)
async def get_live_price(live: LivePriceDep) -> dict[str, Any]:
    """EODHD 实时价（带 60s 缓存）；未配置 key 时 `data=null`。"""
    view = await live.get()
    return {"data": view.to_dict() if view else None, "meta": _meta(stale=bool(view and view.stale))}


@router.get("/sources", response_model=SourcesResponse)
async def get_sources(store: StoreDep, settings: SettingsDep) -> dict[str, Any]:
    """数据源状态列表（能力 / 是否需 key / 健康 / 最近成功）。"""
    statuses = await collect_sources(store, settings)
    return {
        "data": [status.to_dict() for status in statuses],
        "meta": _meta(stale=any(status.health != "ok" for status in statuses)),
    }


@router.get("/config", response_model=ConfigResponse)
async def get_config(service: ServiceDep, settings: SettingsDep) -> dict[str, Any]:
    """当前生效配置摘要。"""
    summary = service.config_summary()
    summary["version"] = __version__
    return {"data": summary, "meta": _meta()}


@router.post("/config/reload", response_model=ConfigResponse)
async def reload_config(request: Request, service: ServiceDep, settings: SettingsDep) -> dict[str, Any]:
    """重载 `weights.yaml` 与 `indicators.yaml`（demo 模式 403）。"""
    if settings.demo_mode:
        raise DemoReadOnly("demo instance is read-only")
    expected = [spec.id for spec in registry.card_specs()]
    config = load_weights(settings.weights_path, expected)
    params = load_indicator_params(settings.indicators_config_path)
    request.app.state.weights = config
    request.app.state.indicator_params = params
    service.config = config
    service.indicator_params = params
    log_event(logger, "config_reload", rows=len(config.indicators))
    summary = service.config_summary()
    summary["version"] = __version__
    return {"data": summary, "meta": _meta()}


@router.get("/i18n/{lang}", response_model=I18nResponse)
async def get_i18n(lang: str) -> dict[str, Any]:
    """词典（zh 为真源；en 缺键回退中文）。"""
    if lang not in {"zh", "en"}:
        raise InvalidParameter(f"unsupported language: {lang}")
    return {"data": load_dict(lang), "meta": _meta(lang=lang)}
