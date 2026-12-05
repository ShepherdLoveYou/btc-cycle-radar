"""进程内后台刷新调度（P0-07 / Q5）。

策略：访问/定时检查「距上次成功采集是否 > 24h」，是则在后台执行一次 `run_ingest`；
页面永远先返回缓存，不被网络阻塞。DuckDB 单写者，因此只跑一个 asyncio 任务。
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime

from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings
from btc_radar.logging import get_logger, log_event
from btc_radar.services.ingest import LAST_INGEST_AT, LAST_INGEST_DATE, IngestReport, run_ingest

logger = get_logger(__name__)


class RefreshScheduler:
    """单实例后台刷新任务。"""

    def __init__(
        self,
        store: DuckDBStore,
        settings: Settings,
        *,
        indicator_params: dict[str, dict[str, object]] | None = None,
        interval_s: int | None = None,
        stale_after_hours: int | None = None,
    ) -> None:
        self.store = store
        self.settings = settings
        self.indicator_params = indicator_params or {}
        self.interval_s = interval_s or settings.refresh_check_interval_s
        self.stale_after_hours = stale_after_hours or settings.refresh_stale_after_hours
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self.last_report: IngestReport | None = None

    async def should_refresh(self, now: datetime | None = None) -> bool:
        """是否需要刷新：当天已采集或距上次成功 < N 小时 → False。"""
        current = now or datetime.now(UTC)
        last_date = await self.store.get_meta(LAST_INGEST_DATE)
        if last_date == current.date().isoformat():
            return False
        last_at_raw = await self.store.get_meta(LAST_INGEST_AT)
        if last_at_raw:
            try:
                last_at = datetime.fromisoformat(last_at_raw)
            except ValueError:
                return True
            if last_at.tzinfo is None:
                last_at = last_at.replace(tzinfo=UTC)
            age_hours = (current - last_at).total_seconds() / 3600.0
            if age_hours < self.stale_after_hours:
                return False
        return True

    async def tick(self, now: datetime | None = None) -> IngestReport | None:
        """检查并（必要时）执行一次采集；返回报告或 None。"""
        if not await self.should_refresh(now):
            return None
        log_event(logger, "refresh", source=None, rows=0)
        report = await run_ingest(
            self.store,
            self.settings,
            today=(now or datetime.now(UTC)).date(),
            indicator_params=self.indicator_params,
            now=now,
        )
        self.last_report = report
        return report

    def start(self) -> None:
        """启动后台循环（幂等）。"""
        if self._task is not None and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run_forever(), name="btc-radar-refresh")

    async def stop(self) -> None:
        """停止后台循环。"""
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run_forever(self) -> None:
        while not self._stop.is_set():
            try:
                await self.tick()
            except Exception as exc:  # noqa: BLE001 — 后台任务不得因单次失败退出
                log_event(logger, "refresh", error=type(exc).__name__)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval_s)
            except TimeoutError:
                continue
