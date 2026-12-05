"""依赖注入：从 `app.state` 取单例（settings / store / snapshot service / weights）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.domain.weights import WeightsConfig
from btc_radar.services.live_price import LivePriceService
from btc_radar.services.snapshot import SnapshotService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> DuckDBStore:
    return request.app.state.store


def get_snapshot_service(request: Request) -> SnapshotService:
    return request.app.state.snapshot_service


def get_weights(request: Request) -> WeightsConfig:
    return request.app.state.weights


def get_live_price_service(request: Request) -> LivePriceService:
    return request.app.state.live_price_service


SettingsDep = Annotated[Settings, Depends(get_settings)]
StoreDep = Annotated[DuckDBStore, Depends(get_store)]
ServiceDep = Annotated[SnapshotService, Depends(get_snapshot_service)]
WeightsDep = Annotated[WeightsConfig, Depends(get_weights)]
LivePriceDep = Annotated[LivePriceService, Depends(get_live_price_service)]
