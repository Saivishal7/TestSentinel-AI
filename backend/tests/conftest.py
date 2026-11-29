"""Shared test fixtures.

Tests set configuration explicitly through environment variables and run from a
scratch directory, so a developer's local backend/.env can never influence a
test result.

Two kinds of test coexist here:

* Tests without the ``db`` marker never touch PostgreSQL. They point
  DATABASE_URL at a closed port, which is what the readiness tests exercise.
* Tests marked ``@pytest.mark.db`` run against the dedicated ``testsentinel_test``
  database. A guard refuses to run them against anything else, so the
  development database can never be reached by a schema test.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

# A syntactically valid PostgreSQL URL pointing at a closed port. Connections
# against it fail, which is exactly what the readiness tests exercise.
UNREACHABLE_DATABASE_URL = (
    "postgresql+psycopg://testsentinel:testsentinel@127.0.0.1:59999/testsentinel_test"
)

#: The only database name the schema tests are permitted to touch.
REQUIRED_TEST_DATABASE_NAME = "testsentinel_test"

_MANAGED_ENV_VARS = (
    "APP_ENV", "DEBUG", "DEMO_MODE", "LOG_LEVEL", "DATABASE_URL",
    "BACKEND_HOST", "BACKEND_PORT", "CORS_ALLOWED_ORIGINS",
    "DATABASE_CONNECT_TIMEOUT_SECONDS",
    "AI_PROVIDER", "AI_MODEL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
    "GEMINI_API_KEY", "AI_MAX_OUTPUT_TOKENS", "AI_REQUEST_TIMEOUT_SECONDS",
    "JIRA_BASE_URL", "JIRA_PROJECT_KEY", "JIRA_USER_EMAIL", "JIRA_API_TOKEN",
    "JIRA_ISSUE_TYPE", "JIRA_REQUEST_TIMEOUT_SECONDS",
)

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _read_env_file_database_url() -> str | None:
    """Read DATABASE_URL out of backend/.env without importing settings."""
    env_file = BACKEND_DIR / ".env"
    if not env_file.exists():
        return None
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("DATABASE_URL="):
            return line.split("=", 1)[1].strip()
    return None


def resolve_test_database_url() -> str:
    """Return the URL of the dedicated test database.

    Explicit ``TESTSENTINEL_TEST_DATABASE_URL`` wins. Otherwise the development
    URL from backend/.env is reused with its database name swapped for
    ``testsentinel_test`` — never the development database itself.
    """
    explicit = os.environ.get("TESTSENTINEL_TEST_DATABASE_URL")
    if explicit:
        return _guard_test_database_url(explicit)

    development_url = _read_env_file_database_url()
    if not development_url:
        pytest.skip(
            "No test database configured. Set TESTSENTINEL_TEST_DATABASE_URL or "
            "create backend/.env with a DATABASE_URL."
        )
    derived = re.sub(r"/[^/?]+(\?|$)", rf"/{REQUIRED_TEST_DATABASE_NAME}\1", development_url)
    return _guard_test_database_url(derived)


def _guard_test_database_url(url: str) -> str:
    """Refuse any database other than the dedicated test database.

    This is a safety rail, not a convenience: schema tests create and drop
    tables, and must never be able to do that to real data.
    """
    database_name = url.rsplit("/", 1)[-1].split("?", 1)[0]
    if database_name != REQUIRED_TEST_DATABASE_NAME:
        raise RuntimeError(
            f"Refusing to run database tests against {database_name!r}. "
            f"Only {REQUIRED_TEST_DATABASE_NAME!r} is permitted."
        )
    return url


#: Test packages whose tests all require the live test database.
_DB_TEST_PACKAGES = ("tests/db", "tests/api")


def pytest_collection_modifyitems(items) -> None:
    """Mark every test under a database package with ``db``.

    Applied here rather than via ``pytestmark`` in each package's conftest,
    because a ``pytestmark`` defined in a conftest does not propagate to test
    modules - it would look applied while doing nothing.
    """
    for item in items:
        path = str(getattr(item, "fspath", "")).replace("\\", "/")
        if any(package in path for package in _DB_TEST_PACKAGES):
            item.add_marker(pytest.mark.db)


@pytest.fixture(autouse=True)
def clean_environment(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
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
    if request.node.get_closest_marker("db"):
        monkeypatch.setenv("DATABASE_URL", resolve_test_database_url())
        monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT_SECONDS", "5")
    else:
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
