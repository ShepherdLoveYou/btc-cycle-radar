"""上游链上指标注册（BGeometrics 序列直出，不做二次计算）。

这些指标的值直接来自 `indicator_series` 表（由采集层写入），因此 `compute=None`。
`sth_lth_rp` 是唯一例外：卡片主值 = `sth_rp / lth_rp` 比率，由纯函数合成。
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from btc_radar.domain.indicators._common import numeric_series, safe_divide
from btc_radar.domain.models import IndicatorSpec
from btc_radar.domain.registry import register_indicator


def compute_sth_lth_ratio(frame: pd.DataFrame, params: Mapping[str, object]) -> pd.Series:
    """短期持有者实现价 / 长期持有者实现价。"""
    sth = numeric_series(frame, "sth_rp")
    lth = numeric_series(frame, "lth_rp")
    result = safe_divide(sth, lth)
    result.name = "sth_lth_rp"
    return result


register_indicator(
    IndicatorSpec(
        id="mvrv_z",
        category="valuation",
        unit="zscore",
        precision=2,
        primary_source="bgeometrics",
        upstream_series="mvrv_z",
        compute=None,
        requires=(),
        min_days=365,
        vote_basis="absolute",
    )
)

register_indicator(
    IndicatorSpec(
        id="puell",
        category="valuation",
        unit="x",
        precision=2,
        primary_source="bgeometrics",
        upstream_series="puell",
        compute=None,
        requires=(),
        min_days=365,
        vote_basis="absolute",
    )
)

register_indicator(
    IndicatorSpec(
        id="sopr",
        category="profitability",
        unit="ratio",
        precision=2,
        primary_source="bgeometrics",
        upstream_series="sopr",
        compute=None,
        requires=(),
        min_days=365,
        vote_basis="absolute",
        sub_series=("overall", "sth", "lth"),
    )
)

register_indicator(
    IndicatorSpec(
        id="nupl",
        category="sentiment",
        unit="ratio",
        precision=2,
        primary_source="bgeometrics",
        upstream_series="nupl",
        compute=None,
        requires=(),
        min_days=365,
        vote_basis="percentile",
    )
)

register_indicator(
    IndicatorSpec(
        id="mvrv_ratio",
        category="valuation",
        unit="x",
        precision=2,
        primary_source="bgeometrics",
        upstream_series="mvrv",
        compute=None,
        requires=(),
        min_days=365,
        vote_basis="percentile",
    )
)

register_indicator(
    IndicatorSpec(
        id="realized_price",
        category="valuation",
        unit="usd",
        precision=0,
        primary_source="bgeometrics",
        upstream_series="realized_price",
        compute=None,
        requires=(),
        min_days=365,
        vote_basis="percentile",
    )
)

register_indicator(
    IndicatorSpec(
        id="sth_lth_rp",
        category="supply",
        unit="ratio",
        precision=2,
        primary_source="derived",
        upstream_series=None,
        compute=compute_sth_lth_ratio,
        requires=("sth_rp", "lth_rp"),
        min_days=365,
        vote_basis="percentile",
        sub_series=("sth_rp", "lth_rp"),
    )
)
