"""Unit tests for environment-based configuration and validation."""

from pathlib import Path

import pytest

from support_agent.core.config import (
    Environment,
    LLMProviderType,
    LogLevel,
    Settings,
    load_settings,
)
from support_agent.core.exceptions import ConfigurationError

_ENV_KEYS = (
    "APP_NAME",
    "APP_VERSION",
    "ENVIRONMENT",
    "LOG_LEVEL",
    "API_PREFIX",
    "HOST",
    "PORT",
    "LLM_PROVIDER",
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_TIMEOUT_SECONDS",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.mark.unit
def test_default_settings() -> None:
    settings = load_settings(env_file=None)

    assert settings.app_name == "AccioJob AI Support Agent"
    assert settings.app_version == "0.1.0"
    assert settings.environment == Environment.DEVELOPMENT
    assert settings.log_level == LogLevel.INFO
    assert settings.api_prefix == "/api/v1"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.llm_provider == LLMProviderType.MOCK
    assert settings.llm_api_key is None
    assert settings.llm_base_url is None
    assert settings.llm_model is None
    assert settings.llm_timeout_seconds == 30.0


@pytest.mark.unit
def test_environment_variable_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "Custom Support Bot")
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    monkeypatch.setenv("ENVIRONMENT", "STAGING")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("API_PREFIX", "/api/v2")
    monkeypatch.setenv("PORT", "9090")
    monkeypatch.setenv("LLM_PROVIDER", "OPENAI")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-placeholder-value-123456")
    monkeypatch.setenv("LLM_MODEL", "gpt-test")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "15.5")

    settings = load_settings(env_file=None)

    assert settings.app_name == "Custom Support Bot"
    assert settings.app_version == "1.2.3"
    assert settings.environment == Environment.STAGING
    assert settings.log_level == LogLevel.DEBUG
    assert settings.api_prefix == "/api/v2"
    assert settings.port == 9090
    assert settings.llm_provider == LLMProviderType.OPENAI
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "sk-test-placeholder-value-123456"
    assert settings.llm_model == "gpt-test"
    assert settings.llm_timeout_seconds == 15.5


@pytest.mark.unit
def test_dotenv_file_loading(tmp_path: Path) -> None:
    env_path = tmp_path / ".env.test"
    env_path.write_text(
        "APP_NAME=Dotenv Agent\nLOG_LEVEL=WARNING\nLLM_API_KEY=\n",
        encoding="utf-8",
    )

    settings = load_settings(env_file=str(env_path))

    assert settings.app_name == "Dotenv Agent"
    assert settings.log_level == LogLevel.WARNING
    assert settings.llm_api_key is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("env_overrides", "expected_field"),
    [
        ({"PORT": "70000"}, "port"),
        ({"PORT": "0"}, "port"),
        ({"API_PREFIX": "api/v1"}, "api_prefix"),
        ({"API_PREFIX": "/api/v1/"}, "api_prefix"),
        ({"LOG_LEVEL": "VERBOSE"}, "log_level"),
        ({"ENVIRONMENT": "local"}, "environment"),
        ({"LLM_BASE_URL": "ftp://invalid.local"}, "llm_base_url"),
        ({"LLM_TIMEOUT_SECONDS": "-5"}, "llm_timeout_seconds"),
        ({"LLM_PROVIDER": "custom"}, "llm_base_url is required"),
    ],
)
def test_invalid_configuration_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch,
    env_overrides: dict[str, str],
    expected_field: str,
) -> None:
    for key, val in env_overrides.items():
        monkeypatch.setenv(key, val)

    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(env_file=None)

    assert exc_info.value.code == "CONFIGURATION_ERROR"
    assert expected_field in exc_info.value.message


@pytest.mark.unit
def test_production_non_mock_requires_key_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")

    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(env_file=None)

    assert "llm_api_key is required in production" in exc_info.value.message

    monkeypatch.setenv("LLM_API_KEY", "secret-should-never-appear-in-error")
    with pytest.raises(ConfigurationError) as exc_info_model:
        load_settings(env_file=None)

    assert "llm_model is required in production" in exc_info_model.value.message
    assert "secret-should-never-appear-in-error" not in exc_info_model.value.message

    monkeypatch.setenv("LLM_MODEL", "gemini-test")
    valid = Settings(_env_file=None)
    assert valid.environment == Environment.PRODUCTION
    assert valid.llm_model == "gemini-test"
