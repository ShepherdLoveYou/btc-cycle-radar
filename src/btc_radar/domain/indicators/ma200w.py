"""200 周均线位置（自建，仅依赖价格）。

卡片主值 = `P / SMA1400`（比率，走分位投票）；详情页可画「价格 + MA200W」双线。
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from btc_radar.domain.indicators._common import as_int, numeric_series, safe_divide, sma
from btc_radar.domain.models import IndicatorSpec
from btc_radar.domain.registry import register_indicator

DEFAULT_WINDOW_DAYS = 1400


def compute_ma200w_ratio(frame: pd.DataFrame, params: Mapping[str, object]) -> pd.Series:
    """价格 / 200 周均线；前 `window-1` 个点为 NaN。"""
    close = numeric_series(frame, "close")
    window = as_int(params.get("ma_window"), DEFAULT_WINDOW_DAYS, "ma200w.ma_window")
    result = safe_divide(close, sma(close, window))
    result.name = "ma200w"
    return result


def moving_average(frame: pd.DataFrame, params: Mapping[str, object]) -> pd.Series:
    """详情页辅助线：200 周均线绝对值。"""
    close = numeric_series(frame, "close")
    window = as_int(params.get("ma_window"), DEFAULT_WINDOW_DAYS, "ma200w.ma_window")
    return sma(close, window)


register_indicator(
    IndicatorSpec(
        id="ma200w",
        category="price_tech",
        unit="ratio",
        precision=2,
        primary_source="derived",
        upstream_series=None,
        compute=compute_ma200w_ratio,
        requires=("price",),
        min_days=DEFAULT_WINDOW_DAYS,
        vote_basis="percentile",
    )
)
