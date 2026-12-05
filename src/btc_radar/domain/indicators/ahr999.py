"""AHR999 囤币指标（自建，仅依赖价格）。

公式（公开口径）：
    ahr999 = (P / MA200) × (P / fit(d))
    fit(d) = 10 ** (a + b × log10(d))，d = 距 anchor_date 的天数（最小 1）

`a` / `b` / `anchor_date` / `ma_window` 全部来自 `config/indicators.yaml`，代码内无魔法数字。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

import numpy as np
import pandas as pd

from btc_radar.domain.indicators._common import as_float, as_int, numeric_series, safe_divide, sma
from btc_radar.domain.models import IndicatorSpec
from btc_radar.domain.registry import register_indicator


def _as_date(value: object, default: date) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    return default


def fit_price(index: pd.DatetimeIndex, anchor: date, a: float, b: float) -> pd.Series:
    """指数拟合价：`10 ** (a + b * log10(days))`，days 以 1 为下限。"""
    days = np.asarray([max(1, (ts.date() - anchor).days) for ts in index], dtype="float64")
    exponent = a + b * np.log10(days)
    return pd.Series(10.0**exponent, index=index, dtype="float64")


def compute_ahr999(frame: pd.DataFrame, params: Mapping[str, object]) -> pd.Series:
    """计算 AHR999 序列。"""
    close = numeric_series(frame, "close")
    anchor = _as_date(params.get("anchor_date"), date(2009, 1, 3))
    a = as_float(params.get("a"), -17.01, "ahr999.a")
    b = as_float(params.get("b"), 5.84, "ahr999.b")
    window = as_int(params.get("ma_window"), 200, "ahr999.ma_window")
    ma = sma(close, window)
    fit = fit_price(close.index, anchor, a, b)
    ratio_ma = safe_divide(close, ma)
    ratio_fit = safe_divide(close, fit)
    result = ratio_ma * ratio_fit
    result.name = "ahr999"
    return result


register_indicator(
    IndicatorSpec(
        id="ahr999",
        category="valuation",
        unit="index",
        precision=2,
        primary_source="derived",
        upstream_series=None,
        compute=compute_ahr999,
        requires=("price",),
        min_days=200,
        vote_basis="absolute",
    )
)
