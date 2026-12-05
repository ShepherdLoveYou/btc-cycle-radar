"""mempool.space OpenBB provider（免 key，价格）。

ImportError 守卫：未安装 `openbb-core` 时本包仍可作为纯 HTTP 客户端使用
（`openbb_mempool.parse` 不依赖 openbb），`mempool_provider` 退化为 None。
"""

from __future__ import annotations

__all__ = ["mempool_provider"]

try:  # pragma: no cover — 依赖安装情况在 CI 中固定
    from openbb_core.provider.abstract.provider import Provider

    from openbb_mempool.models.crypto_historical import MempoolCryptoHistoricalFetcher

    mempool_provider = Provider(
        name="mempool",
        website="https://mempool.space",
        description=(
            "mempool.space — free, key-less Bitcoin historical price (USD) and current price. "
            "History starts in 2010; daily bars are aggregated from hourly points."
        ),
        credentials=None,
        fetcher_dict={"CryptoHistorical": MempoolCryptoHistoricalFetcher},
    )
except ImportError:  # pragma: no cover — 降级路径
    mempool_provider = None  # type: ignore[assignment]
