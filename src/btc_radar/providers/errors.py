"""数据源异常分类（架构 §7.2）。

硬规则：这些异常在应用层被消化为缓存降级，**绝不以 4xx/5xx 透传给浏览器**。
异常消息只允许包含「类名 + 短码」，不得包含 URL、响应正文或凭证。
"""

from __future__ import annotations


class SourceError(Exception):
    """所有数据源异常的基类。"""

    def __init__(self, source: str, message: str = "", *, code: str | None = None) -> None:
        self.source = source
        self.code = code or "error"
        self.message = message
        self.short = f"[{source}:{self.code}]"
        super().__init__(f"{self.short} {message}".strip())


class SourceUnavailable(SourceError):
    """网络错误 / 5xx / 超时 / 空数据。"""

    def __init__(self, source: str, message: str = "", *, code: str = "unavailable") -> None:
        super().__init__(source, message, code=code)


class SourceRateLimited(SourceError):
    """429 / 配额耗尽。`retry_after` 单位秒。"""

    def __init__(
        self,
        source: str,
        message: str = "",
        *,
        retry_after: int | None = None,
        code: str = "rate_limited",
    ) -> None:
        super().__init__(source, message, code=code)
        self.retry_after = retry_after


class SourceAuthError(SourceError):
    """401 / 403 / key 无效或缺失。"""

    def __init__(self, source: str, message: str = "", *, code: str = "auth") -> None:
        super().__init__(source, message, code=code)


class SourceSchemaError(SourceError):
    """上游字段变更 / 解析失败。"""

    def __init__(self, source: str, message: str = "", *, code: str = "schema") -> None:
        super().__init__(source, message, code=code)
