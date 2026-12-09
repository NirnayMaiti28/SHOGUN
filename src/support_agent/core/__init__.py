"""Core configuration, logging, and error handling utilities."""

from support_agent.core.config import Environment, LLMProviderType, LogLevel, Settings, get_settings
from support_agent.core.exceptions import (
    AppError,
    BadRequestError,
    ConfigurationError,
    ExternalServiceError,
    InputValidationError,
    NotFoundError,
    ServiceUnavailableError,
)
from support_agent.core.logging import configure_logging, get_correlation_id, get_request_id

__all__ = [
    "AppError",
    "BadRequestError",
    "ConfigurationError",
    "Environment",
    "ExternalServiceError",
    "InputValidationError",
    "LLMProviderType",
    "LogLevel",
    "NotFoundError",
    "ServiceUnavailableError",
    "Settings",
    "configure_logging",
    "get_correlation_id",
    "get_request_id",
    "get_settings",
]
