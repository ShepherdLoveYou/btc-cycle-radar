"""数据源注册表：能力查询 + 降级链解析（OCP：新增源只加注册，不改上层）。

降级链：
- 价格：`eodhd`（配置了 key 时优先，付费/更及时）→ `mempool`（免 key 兜底）
- 链上：`bgeometrics`
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from btc_radar.config import Settings
from btc_radar.providers.base import OnChainSource, PriceSource

PriceFactory = Callable[[Settings], PriceSource]
OnChainFactory = Callable[[Settings], OnChainSource]

_PRICE_FACTORIES: dict[str, PriceFactory] = {}
_ONCHAIN_FACTORIES: dict[str, OnChainFactory] = {}
_PRICE_INSTANCES: dict[str, PriceSource] = {}
_ONCHAIN_INSTANCES: dict[str, OnChainSource] = {}
_BUILTINS_LOADED = False


def register_price_source(name: str, factory: PriceFactory) -> None:
    """注册价格源工厂（同名覆盖，便于测试注入）。"""
    _PRICE_FACTORIES[name] = factory


def register_onchain_source(name: str, factory: OnChainFactory) -> None:
    """注册链上源工厂。"""
    _ONCHAIN_FACTORIES[name] = factory


def _load_builtins() -> None:
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    from btc_radar.providers.bgeometrics import BgeometricsSource
    from btc_radar.providers.eodhd import EodhdPriceSource
    from btc_radar.providers.mempool import MempoolPriceSource

    register_price_source("mempool", lambda s: MempoolPriceSource(timeout=s.mempool_timeout_s))
    register_price_source(
        "eodhd", lambda s: EodhdPriceSource(api_key=s.eodhd_api_key, timeout=s.eodhd_timeout_s)
    )
    register_onchain_source(
        "bgeometrics",
        lambda s: BgeometricsSource(
            api_key=s.bgeometrics_api_key,
            hourly_limit=s.bgeometrics_hourly_limit,
            timeout=s.bgeometrics_timeout_s,
        ),
    )
    _BUILTINS_LOADED = True


def reset_registry() -> None:
    """测试辅助：清空注册并允许重新加载内置源。"""
    global _BUILTINS_LOADED
    _PRICE_FACTORIES.clear()
    _ONCHAIN_FACTORIES.clear()
    _PRICE_INSTANCES.clear()
    _ONCHAIN_INSTANCES.clear()
    _BUILTINS_LOADED = False


def price_source_names() -> Sequence[str]:
    _load_builtins()
    return tuple(_PRICE_FACTORIES)


def onchain_source_names() -> Sequence[str]:
    _load_builtins()
    return tuple(_ONCHAIN_FACTORIES)


def resolve_price_chain(settings: Settings) -> list[str]:
    """返回价格降级链的源名称。

    配置了 EODHD key 时 EODHD 优先（数据更及时），失败再降级 mempool；
    无 key → 只有 mempool。顺序变化不改变失败隔离/缓存兜底语义。
    """
    _load_builtins()
    chain: list[str] = []
    if settings.has_eodhd() and "eodhd" in _PRICE_FACTORIES:
        chain.append("eodhd")
    if "mempool" in _PRICE_FACTORIES:
        chain.append("mempool")
    return chain


def build_price_sources(settings: Settings) -> list[PriceSource]:
    """按降级链顺序构造价格源实例（仅包含 `available()` 为真的源）。"""
    _load_builtins()
    sources: list[PriceSource] = []
    for name in resolve_price_chain(settings):
        key = f"{name}:{settings.has_eodhd()}"
        source = _PRICE_INSTANCES.get(key)
        if source is None:
            source = _PRICE_FACTORIES[name](settings)
            _PRICE_INSTANCES[key] = source
        if source.available():
            sources.append(source)
    return sources


def build_onchain_sources(settings: Settings) -> list[OnChainSource]:
    """构造链上源实例（仅包含可用的源）。"""
    _load_builtins()
    sources: list[OnChainSource] = []
    for name in ("bgeometrics",):
        factory = _ONCHAIN_FACTORIES.get(name)
        if factory is None:
            continue
        key = f"{name}:{settings.bgeometrics_hourly_limit}:{bool(settings.bgeometrics_api_key)}"
        source = _ONCHAIN_INSTANCES.get(key)
        if source is None:
            source = factory(settings)
            _ONCHAIN_INSTANCES[key] = source
        if source.available():
            sources.append(source)
    return sources
