"""FastAPI 应用装配：中间件、异常处理器、静态挂载、模板引擎、lifespan。"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import RequestResponseEndpoint

from btc_radar import __version__
from btc_radar.api.errors import install_error_handlers
from btc_radar.api.routes_api import router as api_router
from btc_radar.api.routes_pages import router as pages_router
from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings, get_settings
from btc_radar.domain import registry
from btc_radar.domain.weights import load_indicator_params, load_weights
from btc_radar.logging import (
    configure_logging,
    get_logger,
    log_event,
    new_request_id,
    set_request_id,
)
from btc_radar.services.ingest import run_ingest
from btc_radar.services.live_price import LivePriceService
from btc_radar.services.refresh import RefreshScheduler
from btc_radar.services.snapshot import SnapshotService

logger = get_logger(__name__)


def _configure_templates(settings: Settings) -> Jinja2Templates:
    templates = Jinja2Templates(directory=str(settings.templates_dir))
    templates.env.globals["app_version"] = __version__
    return templates


def create_app(
    *,
    settings: Settings | None = None,
    store: DuckDBStore | None = None,
    enable_ingest: bool | None = None,
) -> FastAPI:
    """构造 FastAPI 应用。

    Args:
        settings: 覆盖默认配置（测试用）。
        store: 注入已打开的 DuckDBStore（测试用）；未注入时由 lifespan 创建并负责关闭。
        enable_ingest: 是否在启动时拉数（测试传 False，完全离线）。
    """
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)
    owns_store = store is None

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        app_settings.ensure_dirs()
        registry.discover()
        db = store or DuckDBStore(app_settings.db_path)
        db.open()
        application.state.store = db
        application.state.settings = app_settings

        weights = load_weights(
            app_settings.weights_path, [spec.id for spec in registry.card_specs()]
        )
        params = load_indicator_params(app_settings.indicators_config_path)
        service = SnapshotService(db, weights, params, app_settings)
        application.state.weights = weights
        application.state.indicator_params = params
        application.state.snapshot_service = service
        application.state.live_price_service = LivePriceService(app_settings)
        application.state.templates = _configure_templates(app_settings)

        log_event(
            logger,
            "startup",
            rows=len(weights.indicators),
            source=app_settings.db_path.as_posix(),
        )

        startup_task: asyncio.Task[None] | None = None
        scheduler: RefreshScheduler | None = None
        ingest_enabled = app_settings.enable_ingest if enable_ingest is None else enable_ingest
        if ingest_enabled:
            # 首轮采集完全后台化：页面可访问 ≠ 数据齐备，startup 立即放行。
            # ingest_startup_timeout_s 语义变为「后台采集任务超时」，不再阻塞就绪。
            async def _startup_ingest() -> None:
                try:
                    await asyncio.wait_for(
                        run_ingest(db, app_settings, indicator_params=params),
                        timeout=app_settings.ingest_startup_timeout_s,
                    )
                except TimeoutError:
                    log_event(logger, "ingest_end", error="startup_timeout")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 — 拉数失败不得阻止运行
                    log_event(logger, "ingest_end", error=type(exc).__name__)

            startup_task = asyncio.create_task(
                _startup_ingest(), name="btc-radar-startup-ingest"
            )
            # 持有引用，防止被 GC；测试/运维可通过 app.state 观察。
            application.state.startup_ingest_task = startup_task

            active_scheduler = RefreshScheduler(db, app_settings, indicator_params=params)
            scheduler = active_scheduler
            application.state.refresh = scheduler

            def _start_scheduler(task: asyncio.Task[None]) -> None:
                # 首轮采集结束后再开周期调度，避免两个 ingest 并发打爆免费档 10 req/h。
                if not task.cancelled() and task.exception() is None:
                    active_scheduler.start()

            startup_task.add_done_callback(_start_scheduler)

        try:
            yield
        finally:
            if startup_task is not None:
                startup_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await startup_task
            if scheduler is not None:
                await scheduler.stop()
            if owns_store:
                db.close()

    app = FastAPI(
        title=app_settings.app_name,
        version=__version__,
        description="BTC Cycle Radar — on-chain cycle dashboard (research only).",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = app_settings
    if store is not None:
        app.state.store = store
    app.state.templates = _configure_templates(app_settings)

    static_dir = Path(app_settings.static_dir)
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    install_error_handlers(app)
    app.include_router(api_router)
    app.include_router(pages_router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "version": __version__,
                "demo_mode": app_settings.demo_mode,
                "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        )

    @app.middleware("http")
    async def _observability(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request_id = new_request_id()
        set_request_id(request_id)
        started = time.perf_counter()
        response = await call_next(request)
        latency_ms = int((time.perf_counter() - started) * 1000)
        if app_settings.demo_mode:
            response.headers.setdefault("Cache-Control", app_settings.cache_control_demo)
        response.headers["X-Request-ID"] = request_id
        log_event(
            logger,
            "request",
            endpoint=request.url.path,
            status_code=response.status_code,
            latency_ms=latency_ms,
            cache_hit=False,
        )
        return response

    return app


__all__ = ["create_app"]
