"""EODHD CryptoHistorical（本仓库新增，AGPL-3.0-only）。

来源 `/eod/{code}`，代码形如 `BTC-USD.CC`；`from` / `to` 以字符串传参。
解析在 `openbb_eodhd.eodhd_parse.crypto_ohlcv_rows`（纯函数，可离线单测）。
"""

from __future__ import annotations

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.crypto_historical import (
    CryptoHistoricalData,
    CryptoHistoricalQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError

from openbb_eodhd.eodhd_parse import crypto_ohlcv_rows, crypto_symbol_code
from openbb_eodhd.models._client import get_json


class EodhdCryptoHistoricalQueryParams(CryptoHistoricalQueryParams):
    """标准查询参数（symbol 会被标准模型规范化为大写去连字符，这里再还原为 `BTC-USD.CC`）。"""


class EodhdCryptoHistoricalData(CryptoHistoricalData):
    """标准 OHLCV 字段。"""


class EodhdCryptoHistoricalFetcher(
    Fetcher[EodhdCryptoHistoricalQueryParams, list[EodhdCryptoHistoricalData]]
):
    """EODHD `/eod/BTC-USD.CC` → 日频 OHLCV。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdCryptoHistoricalQueryParams:
        return EodhdCryptoHistoricalQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdCryptoHistoricalQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> Any:
        params: dict[str, Any] = {}
        if query.start_date:
            params["from"] = str(query.start_date)
        if query.end_date:
            params["to"] = str(query.end_date)
        return await get_json(
            f"eod/{crypto_symbol_code(query.symbol)}",
            (credentials or {}).get("eodhd_api_key"),
            params,
        )

    @staticmethod
    def transform_data(
        query: EodhdCryptoHistoricalQueryParams,
        data: Any,
        **kwargs: Any,
    ) -> list[EodhdCryptoHistoricalData]:
        rows = crypto_ohlcv_rows(data)
        if not rows:
            raise EmptyDataError()
        return [EodhdCryptoHistoricalData.model_validate(row) for row in rows]
