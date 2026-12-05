"""Mayer Multiple（自建，仅依赖价格）：P / SMA200。"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from btc_radar.domain.indicators._common import as_int, numeric_series, safe_divide, sma
from btc_radar.domain.models import IndicatorSpec
from btc_radar.domain.registry import register_indicator


def compute_mayer(frame: pd.DataFrame, params: Mapping[str, object]) -> pd.Series:
    """计算 Mayer Multiple；前 `window-1` 个点为 NaN。"""
    close = numeric_series(frame, "close")
    window = as_int(params.get("ma_window"), 200, "mayer.ma_window")
    result = safe_divide(close, sma(close, window))
    result.name = "mayer"
    return result


register_indicator(
    IndicatorSpec(
        id="mayer",
        category="price_tech",
        unit="x",
        precision=2,
        primary_source="derived",
        upstream_series=None,
        compute=compute_mayer,
        requires=("price",),
        min_days=200,
        vote_basis="absolute",
    )
)
