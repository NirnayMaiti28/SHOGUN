"""Structured JSON logging with isolated per-request tracing context."""

import json
import logging
import re
import sys
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any, TextIO

from support_agent.core.config import LogLevel

_request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
_correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)

REDACTED_VALUE = "[REDACTED]"

SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "body",
        "cookie",
        "credentials",
        "email",
        "llm_api_key",
        "mobile",
        "passwd",
        "password",
        "phone",
        "raw_body",
        "request_body",
        "secret",
        "secret_key",
        "set_cookie",
        "token",
        "access_token",
        "refresh_token",
    }
)

_SECRET_TEXT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-~+/]+=*"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
)

_STANDARD_LOG_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


def set_request_context(
    *,
    request_id: str | None,
    correlation_id: str | None,
) -> tuple[Token[str | None], Token[str | None]]:
    """Bind request and correlation IDs to the current async/thread execution context."""
    req_token = _request_id_ctx.set(request_id)
    corr_token = _correlation_id_ctx.set(correlation_id)
    return req_token, corr_token


def reset_request_context(tokens: tuple[Token[str | None], Token[str | None]]) -> None:
    """Restore previous request and correlation IDs in the execution context."""
    req_token, corr_token = tokens
    _request_id_ctx.reset(req_token)
    _correlation_id_ctx.reset(corr_token)


def get_request_id() -> str | None:
    """Return the active request ID for the current execution context, if set."""
    return _request_id_ctx.get()


def get_correlation_id() -> str | None:
    """Return the active correlation ID for the current execution context, if set."""
    return _correlation_id_ctx.get()


def _redact_string(text: str) -> str:
    sanitized = text
    for pattern in _SECRET_TEXT_PATTERNS:
        replacement = (
            "Bearer [REDACTED]" if pattern.pattern.startswith("(?i)\\bBearer") else REDACTED_VALUE
        )
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def sanitize_value(value: Any, *, key: str | None = None) -> Any:
    """Recursively redact sensitive keys and credential-like strings from log payloads."""
    if key is not None and key.strip().lower() in SENSITIVE_KEYS:
        return REDACTED_VALUE
    if isinstance(value, dict):
        return {str(k): sanitize_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [sanitize_value(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    if isinstance(value, int | float | bool) or value is None:
        return value
    return _redact_string(str(value))


class JsonFormatter(logging.Formatter):
    """Single-line JSON log formatter with contextvars tracing and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact_string(record.getMessage()),
            "request_id": getattr(record, "request_id", None) or get_request_id(),
            "correlation_id": getattr(record, "correlation_id", None) or get_correlation_id(),
        }

        for key, raw_value in record.__dict__.items():
            if key in _STANDARD_LOG_RECORD_ATTRS or key in payload or key.startswith("_"):
                continue
            payload[key] = sanitize_value(raw_value, key=key)

        if record.exc_info:
            payload["exception"] = _redact_string(self.formatException(record.exc_info))

        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(
    level: LogLevel | str = LogLevel.INFO,
    *,
    stream: TextIO | None = None,
) -> logging.Logger:
    """Configure structured JSON logging for the application."""
    resolved_level = level.value if isinstance(level, LogLevel) else level.strip().upper()
    numeric_level = getattr(logging, resolved_level, logging.INFO)

    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.setFormatter(JsonFormatter())

    app_logger = logging.getLogger("support_agent")
    app_logger.handlers.clear()
    app_logger.addHandler(handler)
    app_logger.setLevel(numeric_level)
    app_logger.propagate = False

    return app_logger
