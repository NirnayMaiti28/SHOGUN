"""FastAPI application factory and lifecycle management."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from support_agent.api.error_handlers import register_exception_handlers
from support_agent.api.health import router as health_router
from support_agent.api.middleware import RequestContextMiddleware
from support_agent.core.config import Settings, get_settings
from support_agent.core.logging import configure_logging

logger = logging.getLogger("support_agent.app")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings if settings is not None else get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.settings = resolved_settings
        application.state.is_ready = True
        logger.info(
            "Application started",
            extra={
                "app_name": resolved_settings.app_name,
                "version": resolved_settings.app_version,
                "environment": resolved_settings.environment.value,
                "llm_provider": resolved_settings.llm_provider.value,
            },
        )
        try:
            yield
        finally:
            application.state.is_ready = False
            logger.info("Application stopped")

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.is_ready = False

    register_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(health_router)

    return app


app = create_app()
