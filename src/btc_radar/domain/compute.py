"""指标计算引擎（纯函数）：把价格/链上宽表喂给注册表中的 `compute` 函数。

领域层不感知 I/O；调用方（services）负责取数与落库。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pandas as pd

from btc_radar.domain import registry
from btc_radar.domain.models import IndicatorSpec

ParamsMap = Mapping[str, Mapping[str, object]]


def derived_specs() -> Sequence[IndicatorSpec]:
    """所有带 `compute` 的指标（派生指标 + 复合指标）。"""
    return tuple(spec for spec in registry.all_specs() if spec.compute is not None)


def compute_indicators(
    inputs: pd.DataFrame,
    params: ParamsMap | None = None,
    specs: Sequence[IndicatorSpec] | None = None,
) -> pd.DataFrame:
    """计算所有可计算的指标，返回宽表（index=date，columns=indicator_id）。

    依赖不满足的指标会被跳过（例如只有价格时无法计算 `sth_lth_rp`）。
    """
    params = params or {}
    candidates = specs if specs is not None else derived_specs()
    columns: dict[str, pd.Series] = {}
    for spec in candidates:
        if spec.compute is None:
            continue
        required = [name for name in spec.requires if name != "price"]
        if any(name not in inputs.columns for name in required):
            continue
        try:
            series = spec.compute(inputs, params.get(spec.id, {}))
        except (KeyError, ValueError):
            continue
        if series is None or len(series) == 0:
            continue
        columns[spec.id] = pd.Series(series, dtype="float64").sort_index()
    if not columns:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="date"))
    frame = pd.DataFrame(columns)
    frame.index = pd.DatetimeIndex(frame.index).normalize()
    frame.index.name = "date"
    return frame.sort_index()
