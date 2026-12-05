"""Provider 契约：`PriceSource` / `OnChainSource` Protocol 与传输数据类。

这是内部唯一契约（DIP）。领域层不感知任何具体数据源；应用层只依赖本文件。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, Protocol, runtime_checkable

import pandas as pd

Capability = Literal["price", "onchain", "macro"]
SourceHealth = Literal["ok", "stale", "rate_limited", "unconfigured", "error"]

PRICE_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume")


@dataclass(frozen=True, slots=True)
class SourceStatus:
    """数据源健康快照（对外只暴露能力与是否需要 key，绝不暴露凭证）。"""

    name: str
    capabilities: frozenset[Capability]
    requires_key: bool
    health: SourceHealth
    last_success_at: datetime | None = None
    last_error: str | None = None
    requests_last_hour: int = 0
    note: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "capabilities": sorted(self.capabilities),
            "requires_key": self.requires_key,
            "health": self.health,
            "last_success_at": self.last_success_at,
            "last_error": self.last_error,
            "requests_last_hour": self.requests_last_hour,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class PriceFrame:
    """日频 OHLCV；`frame.index` 为升序 UTC 日期索引。"""

    symbol: str
    frame: pd.DataFrame
    source: str
    fetched_at: datetime
    stale: bool = False

    def __post_init__(self) -> None:
        missing = [c for c in PRICE_COLUMNS if c not in self.frame.columns]
        if missing:
            raise ValueError(f"PriceFrame 缺少列: {missing}")


@dataclass(frozen=True, slots=True)
class LivePrice:
    """实时价格快照（与日线 PriceFrame 区分：可作为图表上的即时参考点）。"""

    symbol: str
    price: float
    previous_close: float | None = None
    change: float | None = None
    change_p: float | None = None
    as_of: datetime | None = None
    source: str = "eodhd"


@dataclass(frozen=True, slots=True)
class SeriesMeta:
    """上游链上序列的元信息（用于节流排序、字段映射与文档）。"""

    id: str
    endpoint: str
    field: str | None = None
    unit: str = "ratio"
    priority: int = 100
    note: str | None = None


@dataclass(frozen=True, slots=True)
class OnChainBatch:
    """链上序列宽表：index=date，columns=series_id。"""

    frame: pd.DataFrame
    source: str
    fetched_at: datetime
    missing: Mapping[str, str] = field(default_factory=dict)
    stale: bool = False


@runtime_checkable
class PriceSource(Protocol):
    """价格数据源契约。"""

    name: str
    capabilities: frozenset[Capability]
    requires_key: bool

    def available(self) -> bool:
        """当前配置下是否可用（缺 key → False）。"""
        ...

    async def fetch_daily(self, symbol: str, start: date, end: date) -> PriceFrame:
        """拉取 [start, end] 的日频 OHLCV。"""
        ...

    async def health(self) -> SourceStatus:
        """返回健康状态（不发请求，读本地状态）。"""
        ...


@runtime_checkable
class OnChainSource(Protocol):
    """链上数据源契约。"""

    name: str
    capabilities: frozenset[Capability]
    requires_key: bool

    def available(self) -> bool:
        ...

    def series(self) -> Mapping[str, SeriesMeta]:
        """声明支持的序列（含端点 slug 与字段名）。"""
        ...

    async def fetch_series(
        self, series_ids: Sequence[str], start: date, end: date
    ) -> OnChainBatch:
        """批量拉取多个序列，返回宽表；单序列失败写入 `missing`。"""
        ...

    async def health(self) -> SourceStatus:
        ...
