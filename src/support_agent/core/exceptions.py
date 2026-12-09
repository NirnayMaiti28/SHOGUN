"""Typed application exception hierarchy for consistent error handling."""

from typing import Any


class AppError(Exception):
    """Base exception for all controlled application errors."""

    code: str = "APPLICATION_ERROR"
    status_code: int = 500
    default_message: str = "An application error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        # Internal diagnostic metadata for server logs only; never serialized to API clients.
        self.details = details or {}
        super().__init__(self.message)


class ConfigurationError(AppError):
    """Raised when environment or application configuration is invalid."""

    code = "CONFIGURATION_ERROR"
    status_code = 500
    default_message = "Application configuration is invalid."


class BadRequestError(AppError):
    """Raised when a client sends a malformed or semantically invalid request."""

    code = "BAD_REQUEST"
    status_code = 400
    default_message = "The request could not be processed."


class InputValidationError(AppError):
    """Raised when domain or input validation fails."""

    code = "VALIDATION_ERROR"
    status_code = 422
    default_message = "Input validation failed."


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    code = "NOT_FOUND"
    status_code = 404
    default_message = "The requested resource was not found."


class ServiceUnavailableError(AppError):
    """Raised when the service or a required dependency is not ready."""

    code = "SERVICE_UNAVAILABLE"
    status_code = 503
    default_message = "The service is temporarily unavailable."


class ExternalServiceError(AppError):
    """Raised when an upstream integration fails or times out."""

    code = "EXTERNAL_SERVICE_ERROR"
    status_code = 502
    default_message = "An upstream service encountered an error."
