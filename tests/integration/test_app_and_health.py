"""Integration tests for app lifecycle, health/readiness probes, tracing, and errors."""

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from support_agent.api.schemas import DependencyCheck
from support_agent.core.config import Environment, LLMProviderType, Settings
from support_agent.core.exceptions import BadRequestError
from support_agent.main import create_app


def _make_test_settings(
    *,
    llm_provider: LLMProviderType = LLMProviderType.MOCK,
    llm_api_key: str | None = None,
    llm_model: str | None = None,
) -> Settings:
    return Settings(
        _env_file=None,
        environment=Environment.TEST,
        llm_provider=llm_provider,
        llm_api_key=llm_api_key,
        llm_model=llm_model,
    )


@pytest.mark.integration
def test_package_imports_and_lifespan_startup_shutdown() -> None:
    import support_agent
    import support_agent.core
    import support_agent.main

    assert support_agent.__version__ == "0.1.0"
    assert hasattr(support_agent.main, "app")

    app = create_app(_make_test_settings())
    assert app.state.is_ready is False

    with TestClient(app) as client:
        assert app.state.is_ready is True
        response = client.get("/health")
        assert response.status_code == 200

    assert app.state.is_ready is False


@pytest.mark.integration
def test_health_endpoint_reports_liveness_even_when_not_ready() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.is_ready = False

        health_resp = client.get("/health")
        ready_resp = client.get("/ready")

        assert health_resp.status_code == 200
        assert health_resp.json() == {
            "status": "ok",
            "app_name": "AccioJob AI Support Agent",
            "version": "0.1.0",
            "environment": "test",
        }
        assert ready_resp.status_code == 503
        assert ready_resp.json()["status"] == "not_ready"
        assert ready_resp.json()["checks"]["lifecycle"]["status"] == "not_ready"


@pytest.mark.integration
def test_readiness_in_mock_mode() -> None:
    app = create_app(_make_test_settings(llm_provider=LLMProviderType.MOCK))
    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["lifecycle"]["status"] == "ready"
    assert body["checks"]["configuration"]["status"] == "ready"
    assert body["checks"]["llm_provider"]["status"] == "ready"


@pytest.mark.integration
def test_readiness_does_not_pretend_unchecked_external_llm_is_healthy() -> None:
    unconfigured_app = create_app(
        _make_test_settings(llm_provider=LLMProviderType.OPENAI, llm_api_key=None, llm_model=None)
    )
    with TestClient(unconfigured_app) as client:
        resp_unconfigured = client.get("/ready")

    assert resp_unconfigured.status_code == 503
    assert resp_unconfigured.json()["status"] == "not_ready"
    assert resp_unconfigured.json()["checks"]["llm_provider"]["status"] == "not_configured"

    unchecked_app = create_app(
        _make_test_settings(
            llm_provider=LLMProviderType.OPENAI,
            llm_api_key="sk-test-placeholder-123456",
            llm_model="gpt-test",
        )
    )
    with TestClient(unchecked_app) as client:
        resp_unchecked = client.get("/ready")

    assert resp_unchecked.status_code == 503
    assert resp_unchecked.json()["status"] == "not_ready"
    assert resp_unchecked.json()["checks"]["llm_provider"]["status"] == "not_ready"


@pytest.mark.integration
def test_readiness_succeeds_when_external_probe_verifies_dependency() -> None:
    app = create_app(
        _make_test_settings(
            llm_provider=LLMProviderType.GEMINI,
            llm_api_key="AIzaTestPlaceholderKey1234567890",
            llm_model="gemini-test",
        )
    )

    async def verified_probe(_settings: Settings) -> DependencyCheck:
        return DependencyCheck(status="ready", detail="Verified test probe.")

    app.state.llm_readiness_probe = verified_probe

    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["checks"]["llm_provider"] == {
        "status": "ready",
        "detail": "Verified test probe.",
    }


@pytest.mark.integration
def test_request_id_propagation_and_sanitization() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        # 1. Generated automatically when missing
        resp_auto = client.get("/health")
        assert resp_auto.status_code == 200
        auto_req_id = resp_auto.headers.get("X-Request-ID")
        assert auto_req_id is not None and len(auto_req_id) == 32
        assert resp_auto.headers.get("X-Correlation-ID") == auto_req_id

        # 2. Valid incoming headers are preserved
        resp_valid = client.get(
            "/health",
            headers={"X-Request-ID": "client-req-001", "X-Correlation-ID": "trace-abc_99"},
        )
        assert resp_valid.headers["X-Request-ID"] == "client-req-001"
        assert resp_valid.headers["X-Correlation-ID"] == "trace-abc_99"

        # 3. Malformed/unsafe header is replaced cleanly
        resp_unsafe = client.get(
            "/health",
            headers={"X-Request-ID": "bad id with spaces!"},
        )
        replaced_id = resp_unsafe.headers["X-Request-ID"]
        assert replaced_id != "bad id with spaces!"
        assert len(replaced_id) == 32


@pytest.mark.integration
def test_consistent_error_responses_and_no_stack_trace_leakage() -> None:
    app = create_app(_make_test_settings())
    test_router = APIRouter()

    class _ItemPayload(BaseModel):
        count: int

    @test_router.get("/_test/app-error")
    async def trigger_app_error() -> None:
        raise BadRequestError(
            "Invalid support query parameter.",
            details={"internal_secret": "do-not-expose"},
        )

    @test_router.post("/_test/validation")
    async def trigger_validation(payload: _ItemPayload) -> dict[str, int]:
        return {"count": payload.count}

    @test_router.get("/_test/unhandled")
    async def trigger_unhandled() -> None:
        raise RuntimeError("sensitive internal db connection string")

    app.include_router(test_router)

    with TestClient(app, raise_server_exceptions=False) as client:
        # 404 Not Found
        resp_404 = client.get("/nonexistent-endpoint", headers={"X-Request-ID": "err-404"})
        assert resp_404.status_code == 404
        assert resp_404.headers["X-Request-ID"] == "err-404"
        assert resp_404.json() == {
            "error": {
                "code": "NOT_FOUND",
                "message": "Not Found",
                "request_id": "err-404",
            }
        }

        # Controlled AppError
        resp_app = client.get("/_test/app-error", headers={"X-Request-ID": "err-app"})
        assert resp_app.status_code == 400
        assert resp_app.json() == {
            "error": {
                "code": "BAD_REQUEST",
                "message": "Invalid support query parameter.",
                "request_id": "err-app",
            }
        }
        assert "do-not-expose" not in resp_app.text

        # Schema Validation Error (must not echo invalid input values)
        resp_val = client.post(
            "/_test/validation",
            json={"count": "secret-invalid-input"},
            headers={"X-Request-ID": "err-val"},
        )
        assert resp_val.status_code == 422
        assert resp_val.json() == {
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed.",
                "request_id": "err-val",
            }
        }
        assert "secret-invalid-input" not in resp_val.text

        # Unhandled 500 Internal Server Error
        resp_500 = client.get("/_test/unhandled", headers={"X-Request-ID": "err-500"})
        assert resp_500.status_code == 500
        assert resp_500.headers["X-Request-ID"] == "err-500"
        assert resp_500.json() == {
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected internal error occurred.",
                "request_id": "err-500",
            }
        }
        assert "RuntimeError" not in resp_500.text
        assert "sensitive internal db" not in resp_500.text
