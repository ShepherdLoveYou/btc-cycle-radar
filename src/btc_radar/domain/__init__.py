"""领域层：纯函数（指标计算、分位、投票、阶段判定）。

**禁止** import `openbb_core` / `duckdb` / `httpx` / `aiohttp` / `fastapi`（CI 有 grep 断言）。
"""

from __future__ import annotations

from btc_radar.domain.errors import ConfigInvalid, DomainError, IndicatorNotFound, InsufficientData
from btc_radar.domain.models import (
    Confidence,
    IndicatorPoint,
    IndicatorSpec,
    StageId,
    StageResult,
    Vote,
    Window,
)

__all__ = [
    "Confidence",
    "ConfigInvalid",
    "DomainError",
    "IndicatorNotFound",
    "IndicatorPoint",
    "IndicatorSpec",
    "InsufficientData",
    "StageId",
    "StageResult",
    "Vote",
    "Window",
]
