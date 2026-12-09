"""Centralized FastAPI exception handlers returning safe, consistent error payloads."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from support_agent.api.schemas import ErrorDetail, ErrorResponse
from support_agent.core.exceptions import AppError
from support_agent.core.logging import get_correlation_id, get_request_id

logger = logging.getLogger("support_agent.errors")

_HTTP_CODE_MAP: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
}


def _resolve_trace_ids(request: Request) -> tuple[str | None, str | None]:
    request_id = get_request_id() or getattr(request.state, "request_id", None)
    correlation_id = get_correlation_id() or getattr(request.state, "correlation_id", None)
    return request_id, correlation_id


def _build_error_response(
    *,
    request: Request,
    code: str,
    message: str,
    status_code: int,
) -> JSONResponse:
    request_id, correlation_id = _resolve_trace_ids(request)
    headers: dict[str, str] = {}
    if request_id is not None:
        headers["X-Request-ID"] = request_id
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id

    payload = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=request_id,
        )
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(), headers=headers)


async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    """Handle typed application exceptions without exposing internal metadata."""
    request_id, correlation_id = _resolve_trace_ids(request)
    log_extra = {
        "error_code": exc.code,
        "status_code": exc.status_code,
        "details": exc.details,
        "request_id": request_id,
        "correlation_id": correlation_id,
    }
    if exc.status_code >= 500:
        logger.error("Application error: %s", exc.code, extra=log_extra)
    else:
        logger.warning("Client application error: %s", exc.code, extra=log_extra)

    return _build_error_response(
        request=request,
        code=exc.code,
        message=exc.message,
        status_code=exc.status_code,
    )


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Handle request schema validation failures without echoing raw input values."""
    request_id, correlation_id = _resolve_trace_ids(request)
    error_locations = [".".join(str(part) for part in err.get("loc", ())) for err in exc.errors()]
    logger.warning(
        "Request validation failed",
        extra={
            "error_code": "VALIDATION_ERROR",
            "fields": error_locations,
            "request_id": request_id,
            "correlation_id": correlation_id,
        },
    )
    return _build_error_response(
        request=request,
        code="VALIDATION_ERROR",
        message="Request validation failed.",
        status_code=422,
    )


async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Normalize Starlette/FastAPI HTTP exceptions into the standard error envelope."""
    request_id, correlation_id = _resolve_trace_ids(request)
    code = _HTTP_CODE_MAP.get(exc.status_code, "HTTP_ERROR")
    if exc.status_code < 500 and isinstance(exc.detail, str) and exc.detail.strip():
        safe_message = exc.detail
    elif exc.status_code == 404:
        safe_message = "The requested resource was not found."
    else:
        safe_message = "The request could not be completed."

    logger.warning(
        "HTTP exception handled",
        extra={
            "error_code": code,
            "status_code": exc.status_code,
            "request_id": request_id,
            "correlation_id": correlation_id,
        },
    )
    return _build_error_response(
        request=request,
        code=code,
        message=safe_message,
        status_code=exc.status_code,
    )


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Catch unhandled exceptions, log server-side, and return a safe 500 response."""
    request_id, correlation_id = _resolve_trace_ids(request)
    logger.exception(
        "Unhandled server exception",
        exc_info=exc,
        extra={
            "error_code": "INTERNAL_SERVER_ERROR",
            "status_code": 500,
            "request_id": request_id,
            "correlation_id": correlation_id,
        },
    )
    return _build_error_response(
        request=request,
        code="INTERNAL_SERVER_ERROR",
        message="An unexpected internal error occurred.",
        status_code=500,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized exception handlers on the FastAPI application."""
    app.add_exception_handler(AppError, handle_app_error)  # type: ignore[arg-type]
    app.add_exception_handler(
        RequestValidationError,
        handle_validation_error,  # type: ignore[arg-type]
    )
    app.add_exception_handler(
        StarletteHTTPException,
        handle_http_exception,  # type: ignore[arg-type]
    )
    app.add_exception_handler(Exception, handle_unexpected_error)
