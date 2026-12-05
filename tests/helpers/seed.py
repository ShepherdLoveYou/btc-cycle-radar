"""确定性合成历史数据构造器（从 ``tests/conftest.py`` 原样移出）。

这里只负责生成 pandas DataFrame，不依赖 pytest / FastAPI / DuckDB，
因此集成测试可以在临时目录里直接构造文件数据库，彻底摆脱对仓库
``data/*.duckdb`` 的依赖。函数行为与原 conftest 实现完全一致。
"""

from __future__ import annotations

import math
from datetime import date

import pandas as pd

#: 冻结的「今天」，保证所有测试的时间窗口可复现。
TODAY = date(2026, 12, 2)

#: 周期形状锚点（date, USD）。用于让历史校验点落在可解释的阶段上。
PRICE_ANCHORS: tuple[tuple[date, float], ...] = (
    (date(2018, 1, 1), 13000.0),
    (date(2018, 12, 15), 3200.0),
    (date(2019, 6, 25), 13000.0),
    (date(2020, 3, 13), 5000.0),
    (date(2021, 11, 10), 69000.0),
    (date(2022, 11, 21), 15700.0),
    (date(2023, 10, 1), 27000.0),
    (date(2024, 3, 14), 73000.0),
    (date(2024, 12, 17), 106000.0),
    (date(2025, 4, 8), 76000.0),
    (date(2025, 10, 6), 126000.0),
    (date(2026, 12, 2), 90000.0),
)


def build_price_frame(
    start: date = date(2018, 1, 1), end: date = TODAY
) -> pd.DataFrame:
    """按锚点做对数线性插值，生成确定性的日频价格（含轻微正弦噪声）。"""
    index = pd.date_range(start, end, freq="D", name="date")
    anchors = [item for item in PRICE_ANCHORS if item[0] <= end]
    closes: list[float] = []
    for i, day in enumerate(index):
        current = day.date()
        segment = 0
        for j in range(len(anchors) - 1):
            if anchors[j][0] <= current <= anchors[j + 1][0]:
                segment = j
                break
        left_day, left_price = anchors[segment]
        right_day, right_price = anchors[min(segment + 1, len(anchors) - 1)]
        span = max(1, (right_day - left_day).days)
        ratio = min(1.0, max(0.0, (current - left_day).days / span))
        log_price = math.log(left_price) + (math.log(right_price) - math.log(left_price)) * ratio
        noise = 1 + 0.015 * math.sin(i / 17.0)
        closes.append(math.exp(log_price) * noise)
    frame = pd.DataFrame(
        {
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1000.0] * len(closes),
        },
        index=index,
    )
    return frame


def build_onchain_frame(
    price: pd.DataFrame | None = None, start: date = date(2022, 12, 3)
) -> pd.DataFrame:
    """由价格派生一组与周期同步的链上序列（确定性，无随机数）。"""
    price = price if price is not None else build_price_frame()
    close = price["close"].astype(float)
    realized = close.ewm(span=200, adjust=False).mean()
    mvrv = close / realized
    mvrv_z = (close - realized) / close.rolling(365, min_periods=60).std()
    nupl = (close - realized) / close
    returns = close.pct_change().rolling(7, min_periods=1).mean().fillna(0.0)
    sopr = (1 + (returns * 25).clip(-0.09, 0.09)).clip(0.9, 1.12)
    sopr_sth = (1 + (returns * 40).clip(-0.12, 0.12)).clip(0.85, 1.2)
    sopr_lth = (1 + (returns * 8).clip(-0.04, 0.04)).clip(0.95, 1.1)
    sth_rp = close.ewm(span=30, adjust=False).mean()
    lth_rp = close.ewm(span=400, adjust=False).mean()
    puell = (close / close.rolling(365, min_periods=30).mean() * 1.2).clip(0.2, 6.0)
    frame = pd.DataFrame(
        {
            "mvrv": mvrv,
            "mvrv_z": mvrv_z,
            "nupl": nupl,
            "puell": puell,
            "realized_price": realized,
            "sopr": sopr,
            "sopr_sth": sopr_sth,
            "sopr_lth": sopr_lth,
            "sth_rp": sth_rp,
            "lth_rp": lth_rp,
        }
    )
    frame = frame[frame.index >= pd.Timestamp(start)]
    frame.index.name = "date"
    return frame
