# AccioJob AI Support Agent

AI-powered customer support agent built for the **AccioJob India AI Open** competition.

## Architecture Principles

- **Python 3.12+** with strict typing (`mypy --strict`) and `ruff` linting/formatting.
- **FastAPI + Pydantic v2 + Pydantic Settings** for validated HTTP interfaces and environment-based configuration.
- **No heavy agent frameworks** — explicit, inspectable pipeline across retrieval, tools, guardrails, and grounded synthesis.
- **Structured JSON logging** with per-request `request_id` and `correlation_id` context isolation (`contextvars`) and sensitive-field redaction.

## Project Structure

```text
├── .github/workflows/ci.yml     # CI pipeline (ruff, mypy, pytest)
├── data/knowledge_base/         # Knowledge base data directory (Phase 2+)
├── src/support_agent/
│   ├── main.py                  # FastAPI app factory & lifespan
│   ├── api/                     # HTTP routes & middleware
│   ├── core/                    # Settings, logging, exceptions
│   ├── domain/                  # Domain schemas (Phase 2+)
│   ├── llm/                     # LLM provider abstraction (Phase 3+)
│   ├── retrieval/               # Grounded retrieval engine (Phase 2+)
│   ├── tools/                   # Deterministic support tools (Phase 4+)
│   └── agent/                   # Support pipeline orchestration (Phase 4+)
└── tests/
    ├── unit/
    └── integration/
```

## Quick Start (Local Development)

> **Windows Note:** Ensure you use Python 3.12 via `uv` or `py -3.12` rather than the Microsoft Store `python` alias.

```powershell
# 1. Create virtual environment and install dependencies
uv sync --python 3.12 --dev

# 2. Copy environment template (optional for local overrides)
Copy-Item .env.example .env

# 3. Run quality checks and tests
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run pytest

# 4. Run the API server
uv run uvicorn support_agent.main:create_app --factory --host 127.0.0.1 --port 8000
```

## Health & Readiness Endpoints

- `GET /health` — Liveness probe reporting application name, version, and status.
- `GET /ready` — Readiness probe verifying runtime configuration and readiness checks without misreporting unchecked external services.
