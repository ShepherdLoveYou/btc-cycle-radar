"""HTTP 助手：统一状态码 → 领域异常映射（错误消息不含 URL）。

`providers/mempool.py` / `bgeometrics.py` / `eodhd.py` 共用，保证错误语义唯一。
"""

from __future__ import annotations

from typing import Any

import httpx

from btc_radar.providers.errors import (
    SourceAuthError,
    SourceRateLimited,
    SourceSchemaError,
    SourceUnavailable,
)


def raise_for_status(source: str, status: int, *, retry_after: int | None = None) -> None:
    """把上游 HTTP 状态码翻译为领域异常（2xx 直接返回）。"""
    if 200 <= status < 300:
        return
    if status == 429:
        raise SourceRateLimited(source, "HTTP 429", retry_after=retry_after)
    if status in (401, 403):
        raise SourceAuthError(source, f"HTTP {status}")
    if status == 402:
        raise SourceRateLimited(source, "HTTP 402", code="quota")
    raise SourceUnavailable(source, f"HTTP {status}")


async def get_json(
    client: httpx.AsyncClient,
    source: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
) -> Any:
    """GET 并解析 JSON；所有异常都收敛为 `SourceError` 子类（消息不含 URL）。"""
    try:
        response = await client.get(url, params=params)
    except httpx.TimeoutException:
        raise SourceUnavailable(source, "timeout", code="timeout") from None
    except httpx.HTTPError as exc:
        raise SourceUnavailable(source, type(exc).__name__) from None
    retry_after = None
    header = response.headers.get("Retry-After")
    if header and header.isdigit():
        retry_after = int(header)
    raise_for_status(source, response.status_code, retry_after=retry_after)
    try:
        return response.json()
    except ValueError:
        raise SourceSchemaError(source, "invalid_json") from None


def json_list(payload: Any, source: str) -> list[Any]:
    """确保上游返回列表，否则抛 `SourceSchemaError`。"""
    if isinstance(payload, list):
        return payload
    raise SourceSchemaError(source, "expected_list")
