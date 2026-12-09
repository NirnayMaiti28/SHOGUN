"""Liveness and readiness probe endpoints."""

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from support_agent.api.schemas import DependencyCheck, HealthResponse, ReadinessResponse
from support_agent.core.config import LLMProviderType, Settings

router = APIRouter(tags=["probes"])

ReadinessProbe = Callable[[Settings], DependencyCheck | Awaitable[DependencyCheck]]


@router.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
async def health_check(request: Request) -> HealthResponse:
    """Return application liveness without checking external dependencies."""
    settings: Settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment.value,
    )


async def _check_llm_provider(request: Request, settings: Settings) -> DependencyCheck:
    if settings.llm_provider == LLMProviderType.MOCK:
        return DependencyCheck(
            status="ready",
            detail="Mock LLM provider active; no external dependency required.",
        )

    probe: ReadinessProbe | None = getattr(request.app.state, "llm_readiness_probe", None)
    if probe is not None:
        result = probe(settings)
        if isinstance(result, DependencyCheck):
            return result
        return await result

    if settings.llm_api_key is None or settings.llm_model is None:
        return DependencyCheck(
            status="not_configured",
            detail="External LLM provider credentials or model are not configured.",
        )

    return DependencyCheck(
        status="not_ready",
        detail="External LLM provider connectivity has not been verified.",
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_200_OK: {"model": ReadinessResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse},
    },
)
async def readiness_check(request: Request) -> JSONResponse:
    """Report application readiness; never claims unchecked external services are healthy."""
    settings: Settings | None = getattr(request.app.state, "settings", None)
    is_lifecycle_ready = bool(getattr(request.app.state, "is_ready", False))

    checks: dict[str, DependencyCheck] = {
        "lifecycle": DependencyCheck(
            status="ready" if is_lifecycle_ready else "not_ready",
            detail=(
                "Application startup completed."
                if is_lifecycle_ready
                else "Application is starting up or shutting down."
            ),
        ),
        "configuration": DependencyCheck(
            status="ready" if settings is not None else "not_ready",
            detail=(
                "Validated application configuration loaded."
                if settings is not None
                else "Application configuration is not loaded."
            ),
        ),
    }

    if settings is not None:
        checks["llm_provider"] = await _check_llm_provider(request, settings)
        app_name = settings.app_name
        app_version = settings.app_version
    else:
        checks["llm_provider"] = DependencyCheck(
            status="not_ready",
            detail="Cannot inspect LLM provider without loaded settings.",
        )
        app_name = "support-agent"
        app_version = "0.0.0"

    overall_ready = all(check.status == "ready" for check in checks.values())
    payload = ReadinessResponse(
        status="ready" if overall_ready else "not_ready",
        app_name=app_name,
        version=app_version,
        checks=checks,
    )
    http_status = status.HTTP_200_OK if overall_ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_status, content=payload.model_dump())
