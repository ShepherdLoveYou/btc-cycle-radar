"""BTC Cycle Radar — 比特币链上周期分析面板。

顶层包只暴露版本信息与少量便捷入口，避免导入即产生副作用（无 I/O、无网络）。
"""

from __future__ import annotations

__version__ = "0.1.0"
__license__ = "AGPL-3.0-only"
__all__ = ["__version__", "__license__"]
