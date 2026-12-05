"""领域异常（架构 §7.2）。

领域层不依赖 HTTP；这些异常由 `api/errors.py` 统一映射为状态码。
"""

from __future__ import annotations

from collections.abc import Sequence


class DomainError(Exception):
    """领域层异常基类。"""


class IndicatorNotFound(DomainError):
    """指标 ID 未注册（API 白名单校验失败 → 404）。"""

    def __init__(self, indicator_id: str, available: Sequence[str] = ()) -> None:
        self.indicator_id = indicator_id
        self.available = tuple(available)
        super().__init__(f"unknown indicator: {indicator_id}")


class ConfigInvalid(DomainError):
    """配置非法（YAML 缺键 / 权重和不为 1 / 区间重叠等）。`errors` 每条都含完整 YAML 路径。"""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = tuple(errors)
        super().__init__("; ".join(self.errors))


class InsufficientData(DomainError):
    """历史天数不足，无法计算分位或指标。"""

    def __init__(self, indicator_id: str, days: int, required: int) -> None:
        self.indicator_id = indicator_id
        self.days = days
        self.required = required
        super().__init__(
            f"insufficient data for {indicator_id}: {days} days < required {required}"
        )


class NoDataAvailable(DomainError):
    """无任何可用数据（无缓存且全部数据源失败）→ `/api/v1/snapshot` 返回 503。"""

    def __init__(self, message: str = "no data available") -> None:
        super().__init__(message)


class InvalidParameter(DomainError):
    """请求参数非法（未知 range / sub 等）→ 400。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
