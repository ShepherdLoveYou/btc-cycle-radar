"""BGeometrics 链上源（免 key，免费档 10 请求/小时）。

关键行为：
- 每个序列一次请求；请求前必须拿到 `TokenBucket` 配额；
- 429 → 指数退避（1s/2s/4s）后仍失败则**停止本轮**并把剩余序列标记为 `rate_limited`；
- 单个序列失败不影响其他序列（故障隔离），失败原因写入 `OnChainBatch.missing`。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from functools import partial
from typing import Any

import httpx
import pandas as pd

from btc_radar.providers._http import get_json
from btc_radar.providers.base import Capability, OnChainBatch, SeriesMeta, SourceStatus
from btc_radar.providers.errors import SourceError, SourceRateLimited
from btc_radar.providers.throttle import TokenBucket, with_backoff
from openbb_bgeometrics.catalog import PRIORITY_ORDER, SERIES, get_series
from openbb_bgeometrics.parse import series_points

BASE_URL = "https://bitcoin-data.com/api/v1"


class BgeometricsSource:
    """`OnChainSource` Protocol 实现。"""

    name = "bgeometrics"
    capabilities: frozenset[Capability] = frozenset({"onchain"})
    requires_key = False
    note = "free tier 10 req/h, history from 2022-12-03"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        hourly_limit: int = 10,
        timeout: float = 20.0,
        base_url: str = BASE_URL,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
        sleep: Callable[[float], asyncio.Future[None] | object] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.base_url = base_url.rstrip("/")
        self._client_factory = client_factory
        self._sleep = sleep
        self.bucket = TokenBucket(
            limit=hourly_limit, per_seconds=3600.0, clock=clock, source=self.name
        )
        self._last_success_at: datetime | None = None
        self._last_error: str | None = None

    def available(self) -> bool:
        return True

    def series(self) -> Mapping[str, SeriesMeta]:
        return {
            sid: SeriesMeta(
                id=definition.id,
                endpoint=definition.resolved_endpoint(),
                field=definition.field,
                unit=definition.unit,
                priority=definition.priority,
                note=definition.note,
            )
            for sid, definition in SERIES.items()
        }

    def _client(self) -> httpx.AsyncClient:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.AsyncClient(timeout=self.timeout, follow_redirects=True)

    def _ordered(self, series_ids: Sequence[str]) -> list[str]:
        priority = {sid: i for i, sid in enumerate(PRIORITY_ORDER)}
        return sorted(dict.fromkeys(series_ids), key=lambda sid: priority.get(sid, 999))

    async def fetch_series(
        self, series_ids: Sequence[str], start: date, end: date
    ) -> OnChainBatch:
        ordered = self._ordered(series_ids)
        fetched: dict[str, dict[date, float]] = {}
        missing: dict[str, str] = {}
        fetched_at = datetime.now(UTC)

        async with self._client() as client:
            for index, series_id in enumerate(ordered):
                try:
                    definition = get_series(series_id)
                except KeyError:
                    missing[series_id] = "unknown_series"
                    continue
                try:
                    path = definition.resolved_endpoint()

                    async def _fetch(target: str) -> Any:
                        return await get_json(
                            client, self.name, f"{self.base_url}{target}", params=self._params()
                        )

                    payload = await with_backoff(
                        partial(_fetch, path),
                        source=self.name,
                        sleep=self._sleep,  # type: ignore[arg-type]
                        # 每次 HTTP（含 429 重试）前都扣令牌，真实请求数不超 10/h。
                        before_attempt=self.bucket.acquire,
                    )
                except SourceRateLimited as exc:
                    reason = "budget_exhausted" if exc.code == "budget_exhausted" else "rate_limited"
                    missing[series_id] = reason
                    self._last_error = reason
                    for rest in ordered[index + 1 :]:
                        missing.setdefault(rest, reason)
                    if not fetched:
                        raise
                    break
                except SourceError as exc:
                    missing[series_id] = exc.code or "error"
                    self._last_error = exc.code
                    continue
                points = series_points(payload, definition.field)
                if not points:
                    missing[series_id] = "empty"
                    continue
                fetched[series_id] = {
                    day: value for day, value in points.items() if start <= day <= end
                }

        if fetched:
            self._last_success_at = fetched_at
        frame = self._build_frame(fetched, ordered)
        if not fetched and self._last_error is None:
            self._last_error = "no_data"
        return OnChainBatch(
            frame=frame,
            source=self.name,
            fetched_at=fetched_at,
            missing=missing,
            stale=False,
        )

    def _params(self) -> dict[str, str]:
        return {"api_key": self.api_key} if self.api_key else {}

    @staticmethod
    def _build_frame(fetched: Mapping[str, Mapping[date, float]], columns: Sequence[str]) -> pd.DataFrame:
        if not fetched:
            return pd.DataFrame(
                index=pd.DatetimeIndex([], name="date"), columns=list(columns), dtype="float64"
            )
        frame = pd.DataFrame({sid: pd.Series(dict(points)) for sid, points in fetched.items()})
        frame.index = pd.DatetimeIndex(pd.to_datetime(frame.index)).normalize()
        frame.index.name = "date"
        frame = frame.sort_index().reindex(columns=list(columns))
        return frame.astype("float64")

    async def health(self) -> SourceStatus:
        return SourceStatus(
            name=self.name,
            capabilities=self.capabilities,
            requires_key=False,
            health="ok" if self._last_error is None else "stale",
            last_success_at=self._last_success_at,
            last_error=self._last_error,
            requests_last_hour=self.bucket.snapshot(),
            note=self.note,
        )
