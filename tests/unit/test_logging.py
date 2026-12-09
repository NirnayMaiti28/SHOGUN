"""Unit tests for structured JSON logging, context isolation, and redaction."""

import asyncio
import json
import logging
from io import StringIO

import httpx
import pytest
from fastapi import FastAPI, Request

from support_agent.api.middleware import RequestContextMiddleware
from support_agent.core.config import LogLevel
from support_agent.core.logging import (
    REDACTED_VALUE,
    configure_logging,
    get_correlation_id,
    get_request_id,
    reset_request_context,
    set_request_context,
)


@pytest.mark.unit
def test_json_logging_includes_trace_and_redacts_sensitive_fields() -> None:
    stream = StringIO()
    logger = configure_logging(LogLevel.INFO, stream=stream)

    tokens = set_request_context(request_id="req-123", correlation_id="corr-456")
    try:
        logger.info(
            "Testing Bearer supersecrettoken123 and sk-abcdefghijklmnopqrstuvwxyz",
            extra={
                "method": "POST",
                "path": "/api/v1/chat",
                "api_key": "raw-secret-key",
                "password": "my-password",
                "request_body": {"message": "private user text"},
                "nested": {"email": "student@example.com", "safe_count": 2},
            },
        )
    finally:
        reset_request_context(tokens)

    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1

    payload = json.loads(lines[0])
    assert payload["level"] == "INFO"
    assert payload["request_id"] == "req-123"
    assert payload["correlation_id"] == "corr-456"
    assert payload["method"] == "POST"
    assert payload["path"] == "/api/v1/chat"
    assert payload["api_key"] == REDACTED_VALUE
    assert payload["password"] == REDACTED_VALUE
    assert payload["request_body"] == REDACTED_VALUE
    assert payload["nested"]["email"] == REDACTED_VALUE
    assert payload["nested"]["safe_count"] == 2
    assert "supersecrettoken123" not in payload["message"]
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in payload["message"]


@pytest.mark.unit
def test_concurrent_request_context_isolation_and_http_metadata() -> None:
    stream = StringIO()
    configure_logging(LogLevel.INFO, stream=stream)
    route_logger = logging.getLogger("support_agent.test_route")

    test_app = FastAPI()
    test_app.add_middleware(RequestContextMiddleware)

    @test_app.post("/echo-trace")
    async def echo_trace(request: Request) -> dict[str, str | None]:
        delay = float(request.headers.get("x-delay", "0.01"))
        await asyncio.sleep(delay)
        route_logger.info("Inside concurrent route")
        return {
            "request_id": get_request_id(),
            "correlation_id": get_correlation_id(),
        }

    async def run_concurrent_requests() -> list[httpx.Response]:
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            tasks = [
                client.post(
                    "/echo-trace",
                    headers={
                        "X-Request-ID": f"req-concurrent-{idx}",
                        "X-Correlation-ID": f"corr-concurrent-{idx}",
                        "X-Delay": "0.03" if idx % 2 == 0 else "0.005",
                        "Authorization": f"Bearer secret-token-{idx}",
                    },
                    json={"secret_user_prompt": f"sensitive-body-content-{idx}"},
                )
                for idx in range(6)
            ]
            return await asyncio.gather(*tasks)

    responses = asyncio.run(run_concurrent_requests())

    for idx, response in enumerate(responses):
        assert response.status_code == 200
        expected_req_id = f"req-concurrent-{idx}"
        expected_corr_id = f"corr-concurrent-{idx}"
        assert response.headers["X-Request-ID"] == expected_req_id
        assert response.headers["X-Correlation-ID"] == expected_corr_id
        assert response.json() == {
            "request_id": expected_req_id,
            "correlation_id": expected_corr_id,
        }

    # Verify outer context was cleanly reset after all requests completed.
    assert get_request_id() is None
    assert get_correlation_id() is None

    raw_logs = stream.getvalue()
    for idx in range(6):
        assert f"secret-token-{idx}" not in raw_logs
        assert f"sensitive-body-content-{idx}" not in raw_logs

    records = [json.loads(line) for line in raw_logs.splitlines() if line.strip()]
    http_records = [r for r in records if r["logger"] == "support_agent.http"]
    route_records = [r for r in records if r["logger"] == "support_agent.test_route"]

    assert len(http_records) == 6
    assert len(route_records) == 6

    for record in http_records:
        assert record["method"] == "POST"
        assert record["path"] == "/echo-trace"
        assert record["status_code"] == 200
        assert isinstance(record["duration_ms"], float)
        assert record["duration_ms"] >= 0.0

    # Ensure each request ID appears exactly once in HTTP completion logs and once in route logs.
    assert {r["request_id"] for r in http_records} == {f"req-concurrent-{i}" for i in range(6)}
    assert {r["request_id"] for r in route_records} == {f"req-concurrent-{i}" for i in range(6)}
