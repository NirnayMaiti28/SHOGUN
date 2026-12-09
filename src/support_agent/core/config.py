"""Central environment-based configuration powered by Pydantic Settings."""

from enum import StrEnum
from functools import lru_cache
from typing import Any

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from support_agent.core.exceptions import ConfigurationError


class Environment(StrEnum):
    """Supported runtime environments."""

    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"
    TEST = "test"


class LogLevel(StrEnum):
    """Supported logging levels."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LLMProviderType(StrEnum):
    """Supported LLM provider backends."""

    MOCK = "mock"
    GEMINI = "gemini"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    CUSTOM = "custom"


def _blank_to_none(value: Any) -> Any:
    """Convert blank strings from environment variables into None."""
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


class Settings(BaseSettings):
    """Validated application configuration loaded from environment and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="AccioJob AI Support Agent", min_length=1, max_length=120)
    app_version: str = Field(default="0.1.0", min_length=1, max_length=32)
    environment: Environment = Field(default=Environment.DEVELOPMENT)
    log_level: LogLevel = Field(default=LogLevel.INFO)
    api_prefix: str = Field(default="/api/v1")

    host: str = Field(default="127.0.0.1", min_length=1, max_length=255)
    port: int = Field(default=8000, ge=1, le=65535)

    llm_provider: LLMProviderType = Field(default=LLMProviderType.MOCK)
    llm_api_key: SecretStr | None = Field(default=None)
    llm_base_url: str | None = Field(default=None)
    llm_model: str | None = Field(default=None)
    llm_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)

    @field_validator("environment", "llm_provider", mode="before")
    @classmethod
    def _normalize_lowercase_enum(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("llm_api_key", "llm_base_url", "llm_model", mode="before")
    @classmethod
    def _normalize_optional_strings(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @field_validator("api_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped.startswith("/"):
            raise ValueError("api_prefix must start with '/'.")
        if len(stripped) > 1 and stripped.endswith("/"):
            raise ValueError("api_prefix must not end with '/' (except root '/').")
        if any(char.isspace() for char in stripped):
            raise ValueError("api_prefix must not contain whitespace.")
        return stripped

    @field_validator("llm_base_url")
    @classmethod
    def _validate_llm_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("llm_base_url must start with 'http://' or 'https://'.")
        return cleaned

    @model_validator(mode="after")
    def _validate_provider_requirements(self) -> "Settings":
        if self.llm_provider == LLMProviderType.CUSTOM and self.llm_base_url is None:
            raise ValueError("llm_base_url is required when llm_provider is 'custom'.")

        if self.environment == Environment.PRODUCTION and self.llm_provider != LLMProviderType.MOCK:
            if self.llm_api_key is None:
                raise ValueError(
                    "llm_api_key is required in production when llm_provider is not 'mock'."
                )
            if self.llm_model is None:
                raise ValueError(
                    "llm_model is required in production when llm_provider is not 'mock'."
                )
        return self


def load_settings(*, env_file: str | None = ".env") -> Settings:
    """Load and validate settings, raising ConfigurationError with safe diagnostics on failure."""
    try:
        if env_file is None:
            return Settings(_env_file=None)
        return Settings(_env_file=env_file)
    except ValidationError as exc:
        # Summarize failing fields and messages without echoing potentially sensitive input values.
        issues = [
            f"{'.'.join(str(part) for part in err['loc']) or 'settings'}: {err['msg']}"
            for err in exc.errors()
        ]
        summary = "; ".join(issues)
        raise ConfigurationError(
            f"Invalid configuration: {summary}",
            details={"error_count": len(issues)},
        ) from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from environment and `.env`."""
    return load_settings()
