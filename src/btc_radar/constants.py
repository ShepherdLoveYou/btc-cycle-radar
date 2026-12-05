"""跨模块共享常量（阶段、类别、单位、信号、精度）。

这里是「唯一真源」：API / 领域层 / 前端约定都引用这些字面量，禁止各自硬编码。
"""

from __future__ import annotations

from typing import Final

# ---- 阶段（固定五值，顺序即分数升序）----
STAGES: Final[tuple[str, ...]] = (
    "capitulation",
    "accumulation",
    "markup",
    "distribution",
    "euphoria",
)
STAGE_ZH: Final[dict[str, str]] = {
    "capitulation": "深度底部",
    "accumulation": "积累",
    "markup": "扩张",
    "distribution": "派发",
    "euphoria": "狂热",
}
STAGE_EN: Final[dict[str, str]] = {
    "capitulation": "Capitulation",
    "accumulation": "Accumulation",
    "markup": "Markup",
    "distribution": "Distribution",
    "euphoria": "Euphoria",
}

# ---- 指标类别 ----
CATEGORIES: Final[tuple[str, ...]] = (
    "valuation",
    "profitability",
    "supply",
    "price_tech",
    "sentiment",
)

# ---- 单位 ----
UNITS: Final[tuple[str, ...]] = ("ratio", "usd", "zscore", "index", "percent", "x")

# ---- 投票依据 ----
VOTE_BASES: Final[tuple[str, ...]] = ("absolute", "percentile")

# ---- 信号（由 vote 派生）----
SIGNALS: Final[tuple[str, ...]] = ("undervalued", "neutral", "overvalued", "unknown")

# ---- 缺失原因 ----
MISSING_REASONS: Final[tuple[str, ...]] = (
    "not_configured",
    "insufficient_data",
    "fetch_failed",
)

# ---- 置信度 ----
CONFIDENCES: Final[tuple[str, ...]] = ("high", "medium", "low")
CONFIDENCE_REASONS: Final[tuple[str, ...]] = ("low_coverage", "short_window")

# ---- 数据源健康 ----
HEALTH_STATES: Final[tuple[str, ...]] = (
    "ok",
    "stale",
    "rate_limited",
    "unconfigured",
    "error",
)

# ---- 展示精度（架构 §7.5）----
PRECISION_RATIO: Final[int] = 2
PRECISION_USD_LARGE: Final[int] = 0
PRECISION_USD_SMALL: Final[int] = 2
PRECISION_PERCENT: Final[int] = 0
PRECISION_ZSCORE: Final[int] = 2
PRECISION_INDEX: Final[int] = 2
USD_LARGE_THRESHOLD: Final[float] = 1000.0

# ---- 分位带默认档（可被 weights.yaml 覆盖）----
DEFAULT_PERCENTILE_BANDS: Final[dict[str, float]] = {
    "p10": 0.10,
    "p30": 0.30,
    "p70": 0.70,
    "p90": 0.90,
}

# ---- 时间 ----
MIN_PERCENTILE_DAYS: Final[int] = 365
LOW_CONFIDENCE_WINDOW_DAYS: Final[int] = 730

# ---- 价格符号 ----
BTC_SYMBOL: Final[str] = "BTC-USD"

# ---- 序列化 ----
DATE_FORMAT: Final[str] = "%Y-%m-%d"


def signal_for_vote(vote: int | None) -> str:
    """vote → 方向标签（≤-1 低估，0 中性，≥1 高估，缺失 unknown）。"""
    if vote is None:
        return "unknown"
    if vote <= -1:
        return "undervalued"
    if vote >= 1:
        return "overvalued"
    return "neutral"
