"""扩展窗口分位与分位带映射。"""

from __future__ import annotations

import pandas as pd
import pytest

from btc_radar.domain.percentile import (
    expanding_percentile,
    latest_percentile,
    percentile_band,
    percentile_series_from_window,
    quantile_bands,
    sample_days,
)


def _series(values: list[float], start: str = "2020-01-01") -> pd.Series:
    index = pd.date_range(start, periods=len(values), freq="D", name="date")
    return pd.Series(values, index=index, dtype="float64")


def test_insufficient_history_returns_none() -> None:
    series = _series([float(i) for i in range(364)])
    assert latest_percentile(series, min_days=365) is None


def test_increasing_series_percentile_is_one() -> None:
    series = _series([float(i) for i in range(400)])
    assert latest_percentile(series, min_days=365) == pytest.approx(1.0)


def test_percentile_matches_manual_calculation() -> None:
    values = [float(i) for i in range(1, 400)] + [200.0]
    series = _series(values)
    expected = sum(1 for value in values if value <= 200.0) / len(values)
    assert latest_percentile(series, min_days=365) == pytest.approx(expected)


def test_nan_is_ignored() -> None:
    values = [float(i) for i in range(400)]
    values[10] = float("nan")
    series = _series(values)
    ranks = expanding_percentile(series, min_days=365)
    assert ranks.iloc[-1] == pytest.approx(1.0)
    assert sample_days(series) == 399


def test_percentile_band_mapping() -> None:
    bands = {"p10": -2, "p30": -1, "p70": 0, "p90": 1}
    assert percentile_band(0.05, bands) == -2
    assert percentile_band(0.10, bands) == -1
    assert percentile_band(0.29, bands) == -1
    assert percentile_band(0.30, bands) == 0
    assert percentile_band(0.70, bands) == 1
    assert percentile_band(0.90, bands) == 2
    assert percentile_band(0.99, bands) == 2


def test_rolling_window_variant() -> None:
    series = _series([float(i) for i in range(100)])
    ranks = percentile_series_from_window(series, window=20)
    assert ranks.dropna().iloc[-1] == pytest.approx(1.0)


def test_quantile_bands() -> None:
    series = _series([float(i) for i in range(1, 101)])
    bands = quantile_bands(series)
    assert bands["p10"] == pytest.approx(10.9, abs=0.2)
    assert bands["p90"] == pytest.approx(90.1, abs=0.2)
