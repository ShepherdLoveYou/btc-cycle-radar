"""派生指标包：导入本包即触发全部指标注册。

模块以 `_` 开头的视为私有工具，不参与自动发现（见 `domain/registry.discover`）。
"""

from __future__ import annotations

__all__ = ["ahr999", "ma200w", "mayer", "onchain"]
