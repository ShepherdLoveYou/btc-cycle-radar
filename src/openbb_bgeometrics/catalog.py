"""BGeometrics 序列目录（端点 slug / 字段名 / 优先级）。

⚠️ 免费档端点命名未经全部实证（架构 §8-Q-A）：已知可用的是 `/mvrv` 与 `/sopr`。
其余序列使用最可能的 slug，并允许通过环境变量覆盖，无需改代码：

    BGEOMETRICS_ENDPOINT_MVRV_Z=/mvrv-zscore
    BGEOMETRICS_ENDPOINT_PUELL=/puell-multiple

运行 `scripts/spike_bgeometrics.py --allow-network` 可一次性确认并打印结果。
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SeriesDef:
    """单个上游序列的定义。"""

    id: str
    endpoint: str
    field: str | None
    priority: int
    unit: str
    note: str = ""

    def env_key(self) -> str:
        return f"BGEOMETRICS_ENDPOINT_{self.id.upper()}"

    def resolved_endpoint(self) -> str:
        """环境变量覆盖后的端点路径（以 `/` 开头）。"""
        override = os.environ.get(self.env_key(), "").strip()
        endpoint = override or self.endpoint
        return "/" + endpoint.lstrip("/")


SERIES: dict[str, SeriesDef] = {
    "mvrv_z": SeriesDef("mvrv_z", "/mvrv-zscore", None, 10, "zscore", "MVRV Z-Score"),
    "puell": SeriesDef("puell", "/puell-multiple", None, 11, "x", "Puell Multiple"),
    "sopr": SeriesDef("sopr", "/sopr", "sopr", 12, "ratio", "SOPR (overall)"),
    "mvrv": SeriesDef("mvrv", "/mvrv", "mvrv", 13, "x", "MVRV Ratio"),
    "nupl": SeriesDef("nupl", "/nupl", "nupl", 14, "ratio", "NUPL"),
    "realized_price": SeriesDef("realized_price", "/realized-price", None, 15, "usd", "Realized Price"),
    "sth_rp": SeriesDef("sth_rp", "/sth-realized-price", None, 16, "usd", "STH Realized Price"),
    "lth_rp": SeriesDef("lth_rp", "/lth-realized-price", None, 17, "usd", "LTH Realized Price"),
    "sopr_sth": SeriesDef("sopr_sth", "/sth-sopr", None, 18, "ratio", "SOPR (STH)"),
    "sopr_lth": SeriesDef("sopr_lth", "/lth-sopr", None, 19, "ratio", "SOPR (LTH)"),
}

#: 采集顺序（按优先级，核心绝对阈值指标优先，保证配额耗尽时先保住关键指标）
PRIORITY_ORDER: tuple[str, ...] = tuple(
    key for key, _ in sorted(SERIES.items(), key=lambda kv: kv[1].priority)
)


def get_series(series_id: str) -> SeriesDef:
    try:
        return SERIES[series_id]
    except KeyError as exc:
        raise KeyError(f"未知的 BGeometrics 序列: {series_id}") from exc
