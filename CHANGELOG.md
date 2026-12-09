# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- **Phase 1 — Project Foundation and Environment Setup:**
  - Initialized Git repository, `pyproject.toml` (Python 3.12, FastAPI, Pydantic Settings, HTTPX, Pytest, Ruff, Mypy), `.gitignore`, `.env.example`, and GitHub Actions CI workflow.
  - Implemented `support_agent.core.config` with Pydantic Settings validation and LLM configuration placeholders.
  - Implemented `support_agent.core.logging` with structured JSON logging, concurrent request context isolation (`contextvars`), and sensitive header/field redaction.
  - Implemented `support_agent.core.exceptions` and FastAPI exception handlers returning consistent, safe error payloads with `request_id`.
  - Implemented `GET /health` (liveness) and `GET /ready` (readiness) endpoints along with request-tracing middleware.
  - Added unit and integration tests covering configuration, logging isolation, sensitive data exclusion, error handling, startup, and health/readiness probes.
