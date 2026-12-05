"""异常 → HTTP 状态码映射（唯一真源）。

硬规则（架构 §7.2）：
- 路由内**禁止**手写 `HTTPException` 状态码，一律抛领域异常；
- 上游 429 永不以 429 传给浏览器（SourceError 在应用层已降级，不会到达这里）；
- 错误体固定为 `{"error": {"type","message","detail"}, "meta": {...}}`。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from btc_radar.domain.errors import (
    ConfigInvalid,
    DomainError,
    IndicatorNotFound,
    InsufficientData,
    InvalidParameter,
    NoDataAvailable,
)


class DemoReadOnly(Exception):
    """Demo 模式下调用写接口。"""


ERROR_STATUS: dict[type[Exception], int] = {
    IndicatorNotFound: 404,
    InvalidParameter: 400,
    ConfigInvalid: 500,
    InsufficientData: 200,
    NoDataAvailable: 503,
    DemoReadOnly: 403,
}

ERROR_TYPES: dict[type[Exception], str] = {
    IndicatorNotFound: "IndicatorNotFound",
    InvalidParameter: "InvalidParameter",
    ConfigInvalid: "ConfigInvalid",
    InsufficientData: "InsufficientData",
    NoDataAvailable: "NoDataAvailable",
    DemoReadOnly: "DemoReadOnly",
}


def _meta() -> dict[str, Any]:
    return {
        "as_of": None,
        "generated_at": datetime.now(UTC).isoformat(),
        "stale": False,
    }


def error_body(
    error_type: str, message: str, detail: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {"error": {"type": error_type, "message": message, "detail": detail}, "meta": _meta()}


def error_response(
    error_type: str,
    message: str,
    status_code: int,
    detail: dict[str, Any] | None = None,
) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_body(error_type, message, detail))


def status_for(exc: Exception) -> int:
    for exc_type, code in ERROR_STATUS.items():
        if isinstance(exc, exc_type):
            return code
    return 500


def type_for(exc: Exception) -> str:
    for exc_type, name in ERROR_TYPES.items():
        if isinstance(exc, exc_type):
            return name
    return "InternalError"


def install_error_handlers(app: FastAPI) -> None:
    """注册统一异常处理器。"""

    @app.exception_handler(IndicatorNotFound)
    async def _indicator_not_found(_request: Request, exc: IndicatorNotFound) -> JSONResponse:
        return error_response(
            "IndicatorNotFound",
            str(exc),
            404,
            {"available": list(exc.available)},
        )

    @app.exception_handler(InvalidParameter)
    async def _invalid_parameter(_request: Request, exc: InvalidParameter) -> JSONResponse:
        return error_response("InvalidParameter", str(exc), 400)

    @app.exception_handler(ConfigInvalid)
    async def _config_invalid(_request: Request, exc: ConfigInvalid) -> JSONResponse:
        return error_response("ConfigInvalid", "invalid configuration", 500, {"errors": list(exc.errors)})

    @app.exception_handler(NoDataAvailable)
    async def _no_data(_request: Request, exc: NoDataAvailable) -> JSONResponse:
        return error_response("NoDataAvailable", str(exc), 503)

    @app.exception_handler(DemoReadOnly)
    async def _demo_readonly(_request: Request, exc: DemoReadOnly) -> JSONResponse:
        return error_response("DemoReadOnly", str(exc), 403)

    @app.exception_handler(DomainError)
    async def _domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return error_response(type(exc).__name__, str(exc), status_for(exc))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        error_type = "NotFound" if exc.status_code == 404 else "HttpError"
        message = "not found" if exc.status_code == 404 else str(exc.detail)
        return error_response(error_type, message, exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        # 不泄露堆栈与内部细节；只回类名
        return error_response("InternalError", type(exc).__name__, 500)
