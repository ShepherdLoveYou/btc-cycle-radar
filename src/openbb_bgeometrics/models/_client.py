"""BGeometrics 请求助手：统一 429/4xx 分类，错误消息不含 URL。"""

from __future__ import annotations

from typing import Any

from openbb_core.app.model.abstract.error import OpenBBError

BASE_URL = "https://bitcoin-data.com/api/v1"


async def get_json(path: str, key: str | None, params: dict[str, Any]) -> Any:
    """GET `{BASE_URL}/{path}`；失败抛带 `[bgeometrics:<cls>]` 前缀的 OpenBBError。"""
    from openbb_core.provider.utils.helpers import amake_request

    query = dict(params)
    if key:
        query["api_key"] = key

    async def _callback(response, _session):
        status = int(response.status)
        if status == 429:
            raise OpenBBError("[bgeometrics:rate_limited] HTTP 429")
        if status in (401, 403):
            raise OpenBBError(f"[bgeometrics:auth] HTTP {status}")
        if status >= 400:
            raise OpenBBError(f"[bgeometrics:upstream] HTTP {status}")
        return await response.json()

    try:
        return await amake_request(
            f"{BASE_URL}/{path.lstrip('/')}",
            params=query,
            response_callback=_callback,
            timeout=30,
        )
    except OpenBBError:
        raise
    except Exception as exc:  # noqa: BLE001 — 异常字符串可能含 URL
        raise OpenBBError(f"[bgeometrics:upstream] {type(exc).__name__}") from None
