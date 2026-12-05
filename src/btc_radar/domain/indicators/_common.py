"""派生指标公共工具（纯 pandas，无 I/O）。"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd


def require_columns(frame: pd.DataFrame, columns: Sequence[str]) -> None:
    """校验 DataFrame 具备所需列，缺失时抛 `ValueError`（含缺失列名）。"""
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise ValueError(f"缺少列: {missing}")


def numeric_series(frame: pd.DataFrame, column: str) -> pd.Series:
    """取一列为 float64，按索引升序。"""
    require_columns(frame, [column])
    series = pd.Series(frame[column], dtype="float64")
    return series.sort_index()


def sma(series: pd.Series, window: int) -> pd.Series:
    """简单移动平均；前 `window-1` 个点为 NaN（`min_periods=window`）。"""
    if window < 1:
        raise ValueError("window 必须 >= 1")
    return series.rolling(window=window, min_periods=window).mean()


def safe_divide(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    """逐点安全除法：分母为 0 或 NaN → NaN（不用 0 做哨兵）。"""
    result = numerator / denominator.replace(0.0, np.nan)
    return result.replace([np.inf, -np.inf], np.nan)
