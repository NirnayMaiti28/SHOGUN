"""ASGI middleware for request/correlation ID tracing and safe structured request logging."""

import logging
import re
import time
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from support_agent.core.logging import reset_request_context, set_request_context

logger = logging.getLogger("support_agent.http")

_SAFE_TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _extract_safe_header_id(
    headers: list[tuple[bytes, bytes]],
    header_name: bytes,
) -> str | None:
    """Extract and validate a tracing header value, returning None if absent or unsafe."""
    target = header_name.lower()
    for name, value in headers:
        if name.lower() == target:
            decoded = value.decode("latin-1").strip()
            if _SAFE_TRACE_ID_PATTERN.fullmatch(decoded):
                return decoded
            return None
    return None


class RequestContextMiddleware:
    """Pure ASGI middleware that binds isolated tracing context per HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw_headers: list[tuple[bytes, bytes]] = list(scope.get("headers", []))
        request_id = _extract_safe_header_id(raw_headers, b"x-request-id") or uuid4().hex
        correlation_id = _extract_safe_header_id(raw_headers, b"x-correlation-id") or request_id

        tokens = set_request_context(request_id=request_id, correlation_id=correlation_id)
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        state["correlation_id"] = correlation_id
        start_time = time.perf_counter()
        status_code = 500

        async def send_with_tracing(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = list(message.get("headers", []))
                headers = [
                    (k, v)
                    for k, v in headers
                    if k.lower() not in {b"x-request-id", b"x-correlation-id"}
                ]
                headers.append((b"x-request-id", request_id.encode("ascii")))
                headers.append((b"x-correlation-id", correlation_id.encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_tracing)
        finally:
            duration_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
            logger.info(
                "HTTP request processed",
                extra={
                    "method": scope.get("method", "UNKNOWN"),
                    "path": scope.get("path", "/"),
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            reset_request_context(tokens)
