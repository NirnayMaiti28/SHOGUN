"""Pydantic response schemas for health, readiness, and error endpoints."""

from typing import Literal

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Publicly safe error details returned to API clients."""

    code: str = Field(..., description="Stable machine-readable error code.")
    message: str = Field(..., description="Safe human-readable error message.")
    request_id: str | None = Field(
        default=None,
        description="Request identifier for tracing and support correlation.",
    )


class ErrorResponse(BaseModel):
    """Standard envelope for all API error responses."""

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Liveness probe response payload."""

    status: Literal["ok"] = "ok"
    app_name: str
    version: str
    environment: str


class DependencyCheck(BaseModel):
    """Individual readiness check result."""

    status: Literal["ready", "not_ready", "not_configured"]
    detail: str


class ReadinessResponse(BaseModel):
    """Readiness probe response payload."""

    status: Literal["ready", "not_ready"]
    app_name: str
    version: str
    checks: dict[str, DependencyCheck]
