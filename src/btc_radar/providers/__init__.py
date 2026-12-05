"""数据源层：内部 Protocol 契约 + 具体适配器。

对外只暴露契约与注册表；具体 provider 通过 ImportError 守卫可选依赖 openbb-core。
"""

from __future__ import annotations

from btc_radar.providers.base import (
    Capability,
    OnChainBatch,
    OnChainSource,
    PriceFrame,
    PriceSource,
    SeriesMeta,
    SourceHealth,
    SourceStatus,
)
from btc_radar.providers.errors import (
    SourceAuthError,
    SourceError,
    SourceRateLimited,
    SourceSchemaError,
    SourceUnavailable,
)

__all__ = [
    "Capability",
    "OnChainBatch",
    "OnChainSource",
    "PriceFrame",
    "PriceSource",
    "SeriesMeta",
    "SourceAuthError",
    "SourceError",
    "SourceHealth",
    "SourceRateLimited",
    "SourceSchemaError",
    "SourceStatus",
    "SourceUnavailable",
]
