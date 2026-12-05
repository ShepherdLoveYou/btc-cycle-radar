"""mempool.space Fetcher（OpenBB 标准模型）。"""

from __future__ import annotations

from datetime import date
from typing import Any

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.crypto_historical import (
    CryptoHistoricalData,
    CryptoHistoricalQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError

from openbb_mempool.parse import crypto_ohlcv_rows

BASE_URL = "https://mempool.space/api/v1/historical-price"


class MempoolCryptoHistoricalQueryParams(CryptoHistoricalQueryParams):
    """查询参数：symbol / start_date / end_date（symbol 仅用于命名，价格始终为 USD）。"""


class MempoolCryptoHistoricalData(CryptoHistoricalData):
    """标准 OHLCV 字段（volume 为 None：mempool 不提供成交量）。"""


class MempoolCryptoHistoricalFetcher(
    Fetcher[MempoolCryptoHistoricalQueryParams, list[MempoolCryptoHistoricalData]]
):
    """mempool.space 全量历史 → 日频 OHLCV。"""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MempoolCryptoHistoricalQueryParams:
        return MempoolCryptoHistoricalQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MempoolCryptoHistoricalQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> Any:
        """一次请求拿全量历史（约 3.8 MB）；错误消息只带类别，不含 URL。"""
        from openbb_core.provider.utils.helpers import amake_request

        async def _callback(response, _session):
            status = int(response.status)
            if status == 429:
                raise OpenBBError("[mempool:rate_limited] HTTP 429")
            if status in (401, 403):
                raise OpenBBError(f"[mempool:auth] HTTP {status}")
            if status >= 400:
                raise OpenBBError(f"[mempool:upstream] HTTP {status}")
            return await response.json()

        try:
            return await amake_request(
                BASE_URL,
                params={},
                response_callback=_callback,
                timeout=60,
            )
        except OpenBBError:
            raise
        except Exception as exc:  # noqa: BLE001 — 网络层异常字符串可能含 URL
            raise OpenBBError(f"[mempool:upstream] {type(exc).__name__}") from None

    @staticmethod
    def transform_data(
        query: MempoolCryptoHistoricalQueryParams,
        data: Any,
        **kwargs: Any,
    ) -> list[MempoolCryptoHistoricalData]:
        start: date | None = query.start_date if isinstance(query.start_date, date) else None
        end: date | None = query.end_date if isinstance(query.end_date, date) else None
        rows = crypto_ohlcv_rows(data, "USD", start=start, end=end)
        if not rows:
            raise EmptyDataError()
        return [MempoolCryptoHistoricalData.model_validate(row) for row in rows]
