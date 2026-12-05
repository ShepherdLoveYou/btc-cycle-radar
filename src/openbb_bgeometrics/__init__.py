"""BGeometrics OpenBB provider（链上，免 key，免费档 10 req/h）。

ImportError 守卫：未安装 `openbb-core` 时 `bgeometrics_provider` 为 None，
`openbb_bgeometrics.parse` 仍可独立使用。
"""

from __future__ import annotations

__all__ = ["bgeometrics_provider"]

try:  # pragma: no cover — 依赖安装情况在 CI 中固定
    from openbb_core.provider.abstract.provider import Provider

    from openbb_bgeometrics.models.onchain_series import BgeometricsOnChainFetcher

    bgeometrics_provider = Provider(
        name="bgeometrics",
        website="https://bitcoin-data.com",
        description=(
            "BGeometrics — free Bitcoin on-chain series (MVRV, MVRV Z-Score, SOPR, "
            "STH/LTH SOPR, realized price, STH/LTH realized price, Puell, NUPL). "
            "Free tier: 10 requests/hour, history from 2022-12-03."
        ),
        credentials=["api_key"],
        fetcher_dict={"OnChainSeries": BgeometricsOnChainFetcher},
    )
except ImportError:  # pragma: no cover — 降级路径
    bgeometrics_provider = None  # type: ignore[assignment]
