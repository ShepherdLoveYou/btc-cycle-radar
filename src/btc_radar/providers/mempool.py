"""mempool.space 价格源（免 key，2010 至今全量历史）。

一次请求拿全量历史（约 3.8 MB），本地聚合为 UTC 日频 OHLCV。
若上游失败，异常交给 `services/ingest.py` 走降级链。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime

import httpx
import pandas as pd

from btc_radar.providers._http import get_json
from btc_radar.providers.base import Capability, PriceFrame, SourceStatus
from btc_radar.providers.errors import SourceSchemaError
from openbb_mempool.parse import crypto_ohlcv_rows

BASE_URL = "https://mempool.space/api/v1/historical-price"


class MempoolPriceSource:
    """`PriceSource` Protocol 实现。"""

    name = "mempool"
    capabilities: frozenset[Capability] = frozenset({"price"})
    requires_key = False
    note = "free, history from 2010"

    def __init__(
        self,
        *,
        timeout: float = 20.0,
        base_url: str = BASE_URL,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self.timeout = timeout
        self.base_url = base_url
        self._client_factory = client_factory
        self._last_success_at: datetime | None = None
        self._last_error: str | None = None

    def available(self) -> bool:
        return True

    def _client(self) -> httpx.AsyncClient:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.AsyncClient(timeout=self.timeout, follow_redirects=True)

    async def fetch_daily(self, symbol: str, start: date, end: date) -> PriceFrame:
        """拉取 [start, end] 的日频 OHLCV。"""
        async with self._client() as client:
            payload = await get_json(client, self.name, self.base_url)
        rows = crypto_ohlcv_rows(payload, "USD", start=start, end=end)
        if not rows:
            raise SourceSchemaError(self.name, "no_rows")
        frame = pd.DataFrame(rows)
        frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
        frame = frame.set_index("date").sort_index()
        frame = frame[["open", "high", "low", "close", "volume"]].astype("float64")
        self._last_success_at = datetime.now(UTC)
        self._last_error = None
        return PriceFrame(
            symbol=symbol,
            frame=frame,
            source=self.name,
            fetched_at=self._last_success_at,
            stale=False,
        )

    async def health(self) -> SourceStatus:
        return SourceStatus(
            name=self.name,
            capabilities=self.capabilities,
            requires_key=False,
            health="ok" if self._last_error is None else "stale",
            last_success_at=self._last_success_at,
            last_error=self._last_error,
            note=self.note,
        )
