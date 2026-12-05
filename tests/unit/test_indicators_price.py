"""AHR999 / Mayer / 200W MA 派生指标（纯函数）。"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from btc_radar.domain.indicators.ahr999 import compute_ahr999, fit_price
from btc_radar.domain.indicators.ma200w import compute_ma200w_ratio
from btc_radar.domain.indicators.mayer import compute_mayer

PARAMS = {
    "ahr999": {"anchor_date": "2009-01-03", "a": -17.01, "b": 5.84, "ma_window": 200},
    "mayer": {"ma_window": 200},
    "ma200w": {"ma_window": 1400},
}


def _frame(values: list[float], start: str = "2020-01-01") -> pd.DataFrame:
    index = pd.date_range(start, periods=len(values), freq="D", name="date")
    return pd.DataFrame({"close": values}, index=index)


def test_mayer_is_price_over_sma200() -> None:
    values = [100.0] * 200 + [200.0]
    result = compute_mayer(_frame(values), PARAMS["mayer"])
    assert math.isnan(result.iloc[198])
    assert result.iloc[199] == pytest.approx(1.0)
    # SMA200 包含当日值：(199*100 + 200) / 200 = 100.5
    assert result.iloc[200] == pytest.approx(200.0 / 100.5)


def test_ma200w_first_value_after_1400_days() -> None:
    values = [100.0] * 1400 + [200.0]
    result = compute_ma200w_ratio(_frame(values), PARAMS["ma200w"])
    assert result.iloc[:1399].isna().all()
    assert result.iloc[1399] == pytest.approx(1.0)
    assert result.iloc[1400] == pytest.approx(200.0 / ((1399 * 100.0 + 200.0) / 1400.0))


def test_ahr999_known_input_matches_manual_formula() -> None:
    values = [100.0] * 200
    frame = _frame(values)
    result = compute_ahr999(frame, PARAMS["ahr999"])
    day = frame.index[-1].date()
    days = (day - pd.Timestamp("2009-01-03").date()).days
    fit = 10 ** (-17.01 + 5.84 * math.log10(days))
    expected = (100.0 / 100.0) * (100.0 / fit)
    assert result.iloc[-1] == pytest.approx(expected, rel=1e-12)
    assert result.iloc[:199].isna().all()


def test_fit_price_is_monotonic_and_positive() -> None:
    index = pd.date_range("2020-01-01", periods=10, freq="365D")
    fit = fit_price(index, pd.Timestamp("2009-01-03").date(), -17.01, 5.84)
    assert (fit > 0).all()
    assert fit.is_monotonic_increasing


def test_ahr999_insufficient_window_is_nan() -> None:
    result = compute_ahr999(_frame([100.0] * 50), PARAMS["ahr999"])
    assert result.isna().all()
