"""指标注册表（US-7 的实现机制）。

- `register_indicator`：注册（重复 ID 直接抛错，防止静默覆盖）。
- `discover`：自动 import `domain/indicators/` 下所有非私有模块，触发注册。
- 上层（API / 快照 / 前端）全部通过本模块遍历指标，**不硬编码任何指标 ID**。
"""

from __future__ import annotations

import importlib
import pkgutil
import sys
from collections.abc import Sequence

from btc_radar.constants import CATEGORIES
from btc_radar.domain.errors import IndicatorNotFound
from btc_radar.domain.models import IndicatorSpec

_REGISTRY: dict[str, IndicatorSpec] = {}
_DISCOVERED = False


def register_indicator(spec: IndicatorSpec) -> IndicatorSpec:
    """注册一个指标；重复 ID 抛 `ValueError`。"""
    if spec.id in _REGISTRY:
        raise ValueError(f"indicator already registered: {spec.id}")
    _REGISTRY[spec.id] = spec
    return spec


def discover() -> None:
    """自动发现并导入 `btc_radar.domain.indicators` 下的全部公开模块（幂等）。"""
    global _DISCOVERED
    if _DISCOVERED:
        return
    from btc_radar.domain import indicators as pkg

    for module_info in pkgutil.iter_modules(pkg.__path__):
        if module_info.name.startswith("_"):
            continue
        importlib.import_module(f"{pkg.__name__}.{module_info.name}")
    _DISCOVERED = True


def clear() -> None:
    """测试辅助：清空注册表，并卸载指标模块以便 `discover()` 重新执行注册。"""
    global _DISCOVERED
    _REGISTRY.clear()
    _DISCOVERED = False
    for name in [m for m in sys.modules if m.startswith("btc_radar.domain.indicators.")]:
        del sys.modules[name]


def get(indicator_id: str) -> IndicatorSpec:
    """按 ID 取指标；未注册抛 `IndicatorNotFound`。"""
    discover()
    spec = _REGISTRY.get(indicator_id)
    if spec is None:
        raise IndicatorNotFound(indicator_id, sorted(_REGISTRY))
    return spec


def has(indicator_id: str) -> bool:
    discover()
    return indicator_id in _REGISTRY


def all_specs() -> Sequence[IndicatorSpec]:
    """全部指标，稳定排序（category 顺序 → id）。"""
    discover()
    order = {name: i for i, name in enumerate(CATEGORIES)}
    return tuple(sorted(_REGISTRY.values(), key=lambda s: (order.get(s.category, 99), s.id)))


def card_specs() -> Sequence[IndicatorSpec]:
    """总览卡片指标（`is_primary_card=True`），稳定排序（category → id）。"""
    return tuple(s for s in all_specs() if s.is_primary_card)


def registered_ids() -> Sequence[str]:
    discover()
    return tuple(_REGISTRY)


def topological_order() -> Sequence[IndicatorSpec]:
    """按 `requires` 拓扑排序（仅考虑指标间依赖，原始序列名忽略）。"""
    discover()
    specs = list(_REGISTRY.values())
    ids = {s.id for s in specs}
    deps = {s.id: tuple(r for r in s.requires if r in ids) for s in specs}
    ordered: list[IndicatorSpec] = []
    remaining = dict(deps)
    while remaining:
        ready = [sid for sid, needs in remaining.items() if all(n not in remaining for n in needs)]
        if not ready:
            raise RuntimeError(f"指标依赖存在环: {sorted(remaining)}")
        for sid in ready:
            ordered.append(_REGISTRY[sid])
            remaining.pop(sid)
    return tuple(ordered)
