"""EODHD 价格增强（可选，需 key）。

无 `EODHD_API_KEY` 时 `available()` 为 False，不会进入降级链。
状态码映射复用 `openbb_eodhd.eodhd_parse.classify_status` 的口径：
403 → 未覆盖/无权限（AuthError），401 → AuthError，402/429 → RateLimited。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime

import httpx
import pandas as pd

from btc_radar.providers._http import get_json
from btc_radar.providers.base import Capability, LivePrice, PriceFrame, SourceStatus
from btc_radar.providers.errors import SourceAuthError, SourceSchemaError
from openbb_eodhd.eodhd_parse import crypto_ohlcv_rows, crypto_symbol_code

BASE_URL = "https://eodhd.com/api"


class EodhdPriceSource:
    """`PriceSource` Protocol 实现（可选增强）。"""

    name = "eodhd"
    capabilities: frozenset[Capability] = frozenset({"price", "macro"})
    requires_key = True
    note = "optional enhancement, requires EODHD_API_KEY"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        timeout: float = 20.0,
        base_url: str = BASE_URL,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.base_url = base_url.rstrip("/")
        self._client_factory = client_factory
        self._last_success_at: datetime | None = None
        self._last_error: str | None = None

    def available(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def _client(self) -> httpx.AsyncClient:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.AsyncClient(timeout=self.timeout, follow_redirects=True)

    async def fetch_daily(self, symbol: str, start: date, end: date) -> PriceFrame:
        if not self.available():
            raise SourceAuthError(self.name, "missing_api_key", code="missing_key")
        code = crypto_symbol_code(symbol)
        params = {
            "api_token": self.api_key,
            "fmt": "json",
            "from": start.isoformat(),
            "to": end.isoformat(),
        }
        async with self._client() as client:
            payload = await get_json(client, self.name, f"{self.base_url}/eod/{code}", params=params)
        rows = crypto_ohlcv_rows(payload)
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

    async def fetch_live(self, symbol: str) -> LivePrice:
        """拉实时快照（EODHD `/real-time/<code>`，约 15–20 分钟延迟）。

        该调用独立于日线采集，供图表展示即时价；失败语义与 `fetch_daily` 一致。
        """
        if not self.available():
            raise SourceAuthError(self.name, "missing_api_key", code="missing_key")
        code = crypto_symbol_code(symbol)
        params = {"api_token": self.api_key, "fmt": "json"}
        async with self._client() as client:
            payload = await get_json(client, self.name, f"{self.base_url}/real-time/{code}", params=params)
        if not isinstance(payload, dict):
            raise SourceSchemaError(self.name, "expected_object")
        try:
            price = float(payload["close"])
        except (KeyError, TypeError, ValueError):
            raise SourceSchemaError(self.name, "missing_close") from None
        if not (price > 0):
            raise SourceSchemaError(self.name, "invalid_close")

        def _num(key: str) -> float | None:
            raw = payload.get(key)
            if raw is None:
                return None
            try:
                value = float(raw)
            except (TypeError, ValueError):
                return None
            return value if (value == value) else None  # 过滤 NaN

        ts = payload.get("timestamp")
        try:
            as_of = datetime.fromtimestamp(int(ts), tz=UTC) if ts is not None else None
        except (TypeError, ValueError, OSError):
            as_of = None
        self._last_success_at = datetime.now(UTC)
        self._last_error = None
        return LivePrice(
            symbol=symbol,
            price=price,
            previous_close=_num("previousClose"),
            change=_num("change"),
            change_p=_num("change_p"),
            as_of=as_of,
            source=self.name,
        )

    async def health(self) -> SourceStatus:
        if not self.available():
            return SourceStatus(
                name=self.name,
                capabilities=self.capabilities,
                requires_key=True,
                health="unconfigured",
                last_success_at=None,
                last_error=None,
                note=self.note,
            )
        return SourceStatus(
            name=self.name,
            capabilities=self.capabilities,
            requires_key=True,
            health="ok" if self._last_error is None else "stale",
            last_success_at=self._last_success_at,
            last_error=self._last_error,
            note=self.note,
        )
