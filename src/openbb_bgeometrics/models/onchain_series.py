"""BGeometrics 链上序列 Fetcher（一次调用可批量多序列）。"""

from __future__ import annotations

import datetime as dt
from typing import Any

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_bgeometrics.catalog import SERIES, get_series
from openbb_bgeometrics.models._client import get_json
from openbb_bgeometrics.parse import long_rows


class BgeometricsOnChainQueryParams(QueryParams):
    """查询参数：序列 ID 列表 + 日期窗口。"""

    series_ids: list[str] = Field(default_factory=list, description="序列 ID 列表（≤10）。")
    start_date: dt.date | None = Field(default=None, description="起始日期（UTC）。")
    end_date: dt.date | None = Field(default=None, description="结束日期（UTC）。")


class BgeometricsOnChainData(Data):
    """长表行：一个序列在某一天的值。"""

    series_id: str = Field(description="序列 ID。")
    date: dt.date = Field(description="UTC 自然日。")
    value: float = Field(description="指标值。")


class BgeometricsOnChainFetcher(
    Fetcher[BgeometricsOnChainQueryParams, list[BgeometricsOnChainData]]
):
    """批量拉取 BGeometrics 序列（每序列一次请求）。"""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> BgeometricsOnChainQueryParams:
        query = BgeometricsOnChainQueryParams(**params)
        if not query.series_ids:
            query.series_ids = list(SERIES)
        return query

    @staticmethod
    async def aextract_data(
        query: BgeometricsOnChainQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> Any:
        key = (credentials or {}).get("bgeometrics_api_key")
        payloads: dict[str, Any] = {}
        for series_id in query.series_ids:
            definition = get_series(series_id)
            payloads[series_id] = await get_json(definition.resolved_endpoint(), key, {})
        return payloads

    @staticmethod
    def transform_data(
        query: BgeometricsOnChainQueryParams,
        data: Any,
        **kwargs: Any,
    ) -> list[BgeometricsOnChainData]:
        if not isinstance(data, dict):
            raise OpenBBError("[bgeometrics:schema] expected_mapping")
        rows: list[dict[str, Any]] = []
        for series_id in query.series_ids:
            definition = get_series(series_id)
            rows.extend(
                long_rows(
                    data.get(series_id),
                    series_id,
                    definition.field,
                    start=query.start_date,
                    end=query.end_date,
                )
            )
        if not rows:
            raise EmptyDataError()
        return [BgeometricsOnChainData.model_validate(row) for row in rows]
