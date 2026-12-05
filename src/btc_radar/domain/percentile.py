"""扩展窗口分位（P0-03 / P0-09）。

口径（架构 §7.5）：
- 窗口 = `[序列起点, 当前点]`，仅用当前点及之前的数据（无未来函数）；
- 有效样本 < `min_days` 时返回 NaN（不足 365 天不算分位）；
- 分位 = 窗口内 `<= 当前值` 的比例，取值 [0, 1]。
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

DEFAULT_MIN_DAYS = 365


def expanding_percentile(series: pd.Series, min_days: int = DEFAULT_MIN_DAYS) -> pd.Series:
    """返回每个时点的扩展窗口分位（0..1），样本不足处为 NaN。"""
    if series is None or len(series) == 0:
        return pd.Series(dtype="float64")
    clean = pd.Series(series, dtype="float64").dropna().sort_index()
    if clean.empty:
        return pd.Series(dtype="float64")
    ranks = clean.expanding(min_periods=max(1, int(min_days))).rank(pct=True, method="max")
    return ranks.astype("float64")


def latest_percentile(series: pd.Series, min_days: int = DEFAULT_MIN_DAYS) -> float | None:
    """当前点（最后一个有效值）的分位；不足 `min_days` → None。"""
    ranks = expanding_percentile(series, min_days)
    if ranks.empty:
        return None
    value = ranks.dropna()
    if value.empty:
        return None
    return float(value.iloc[-1])


def sample_days(series: pd.Series) -> int:
    """有效样本天数。"""
    if series is None:
        return 0
    return int(pd.Series(series).dropna().shape[0])


def percentile_band(percentile: float, bands: Mapping[str, int]) -> int:
    """把 0..1 的分位映射到 -2..+2。

    `bands` 形如 `{"p10": -2, "p30": -1, "p70": 0, "p90": 1}`：
    低于 p10 → -2，[p10,p30) → -1，[p30,p70) → 0，[p70,p90) → +1，≥p90 → 最后一个档 +1（即 +2）。
    """
    parsed: list[tuple[float, int]] = []
    for key, vote in bands.items():
        threshold = _parse_threshold(key)
        parsed.append((threshold, int(vote)))
    parsed.sort()
    for threshold, vote in parsed:
        if percentile < threshold:
            return vote
    return parsed[-1][1] + 1


def _parse_threshold(key: str) -> float:
    """`p10` → 0.10；也接受 `0.1` 形式的键。"""
    text = str(key).strip().lower()
    if text.startswith("p"):
        text = text[1:]
    value = float(text)
    if value > 1.0:
        value /= 100.0
    return value


def percentile_series_from_window(values: pd.Series, window: int | None = None) -> pd.Series:
    """滚动窗口分位（P2 预留；`window=None` 时等价扩展窗口）。"""
    clean = pd.Series(values, dtype="float64").dropna().sort_index()
    if clean.empty:
        return pd.Series(dtype="float64")
    if window is None:
        return clean.expanding(min_periods=1).rank(pct=True, method="max")
    return clean.rolling(window=window, min_periods=max(1, window // 2)).rank(
        pct=True, method="max"
    )


def quantile_bands(series: pd.Series, quantiles: tuple[float, ...] = (0.1, 0.3, 0.7, 0.9)) -> dict[str, float]:
    """历史分位带数值（详情页背景带用）。"""
    clean = pd.Series(series, dtype="float64").dropna()
    if clean.empty:
        return {f"p{int(q * 100)}": float("nan") for q in quantiles}
    return {f"p{int(q * 100)}": float(np.nanquantile(clean, q)) for q in quantiles}
