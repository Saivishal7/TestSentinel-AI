"""Shared test fixtures.

Tests set configuration explicitly through environment variables and run from
a scratch directory, so a developer's local backend/.env can never influence a
test result. No test requires a live database.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

# A syntactically valid PostgreSQL URL pointing at a closed port. Connections
# against it fail, which is exactly what the readiness tests exercise.
UNREACHABLE_DATABASE_URL = (
    "postgresql+psycopg://testsentinel:testsentinel@127.0.0.1:59999/testsentinel_test"
)

_MANAGED_ENV_VARS = (
    "APP_ENV", "DEBUG", "DEMO_MODE", "LOG_LEVEL", "DATABASE_URL",
    "BACKEND_HOST", "BACKEND_PORT", "CORS_ALLOWED_ORIGINS",
    "DATABASE_CONNECT_TIMEOUT_SECONDS",
    "AI_PROVIDER", "AI_MODEL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
    "JIRA_BASE_URL", "JIRA_PROJECT_KEY",
)


@pytest.fixture(autouse=True)
def clean_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[None]:
    """Give every test a known, isolated configuration environment."""
    from app.core.config import reset_settings_cache
    from app.db.session import dispose_engine

    for name in _MANAGED_ENV_VARS:
        monkeypatch.delenv(name, raising=False)

    # Settings load `.env` relative to the working directory; an empty scratch
    # directory guarantees there is none to find.
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    # Keep the deliberate connection failures quick.
    monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT_SECONDS", "1")

    reset_settings_cache()
    dispose_engine()
    yield
    reset_settings_cache()
    dispose_engine()


@pytest.fixture
def client():
    """A TestClient over a freshly built application instance."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        yield test_client
