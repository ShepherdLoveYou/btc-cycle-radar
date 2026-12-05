"""结构化日志：单行 JSON，字段固定（架构 §7.3）。

字段：ts / level / logger / event / source / endpoint / status_code / latency_ms /
cache_hit / rows / indicator_id / request_id / error。

脱敏硬规则：`error` 只放「异常类名 + 短码」，绝不放 URL 或响应正文。
"""

from __future__ import annotations

import json
import logging
import sys
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

REQUEST_ID: ContextVar[str] = ContextVar("request_id", default="-")

EVENTS = frozenset(
    {
        "upstream_request",
        "cache_read",
        "cache_write",
        "ingest_start",
        "ingest_end",
        "stage_computed",
        "config_reload",
        "request",
        "startup",
        "refresh",
    }
)


def new_request_id() -> str:
    """生成一个短请求 ID（透传到下游日志）。"""
    return uuid.uuid4().hex[:16]


def set_request_id(request_id: str) -> None:
    REQUEST_ID.set(request_id)


def get_request_id() -> str:
    return REQUEST_ID.get()


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class JsonFormatter(logging.Formatter):
    """把 LogRecord 渲染成单行 JSON。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": _utc_now_iso(),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", "log"),
            "source": getattr(record, "source", None),
            "endpoint": getattr(record, "endpoint", None),
            "status_code": getattr(record, "status_code", None),
            "latency_ms": getattr(record, "latency_ms", None),
            "cache_hit": bool(getattr(record, "cache_hit", False)),
            "rows": getattr(record, "rows", None),
            "indicator_id": getattr(record, "indicator_id", None),
            "request_id": getattr(record, "request_id", None) or REQUEST_ID.get(),
            "error": getattr(record, "error", None),
        }
        if record.getMessage():
            payload["message"] = record.getMessage()
        if record.exc_info:
            # 只保留异常类名，避免把上游 URL / 响应正文写进日志
            exc_type = record.exc_info[0]
            payload["error"] = payload["error"] or (
                exc_type.__name__ if exc_type is not None else "Exception"
            )
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging(level: str = "INFO") -> None:
    """配置根 logger（幂等，可重复调用）。"""
    root = logging.getLogger()
    root.setLevel(level.upper())
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    # 降低第三方噪声
    for noisy in ("httpx", "httpcore", "uvicorn.access", "asyncio"):
        logging.getLogger(noisy).setLevel(max(logging.WARNING, logging.getLogger(noisy).level))


def get_logger(name: str) -> logging.Logger:
    """获取模块 logger（不重复配置 handler）。"""
    return logging.getLogger(name)


def log_event(logger: logging.Logger, event: str, /, level: int = logging.INFO, **fields: Any) -> None:
    """以固定字段输出一条结构化事件。"""
    if event not in EVENTS:
        event = "log"
    logger.log(level, "", extra={"event": event, **fields})
