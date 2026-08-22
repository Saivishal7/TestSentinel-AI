"""Fixtures for API tests that run against the real PostgreSQL test database.

The application under test is wired to the same connection the test uses, by
overriding the ``get_db`` dependency. That keeps every request inside one
transaction which is rolled back afterwards, so API tests neither commit rows
nor see each other's data - while still exercising real SQL against real
PostgreSQL.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

# Reuse the Phase 2 database fixtures and factories rather than duplicating
# them: identical setup, identical safety guard on the database name.
from tests.db.conftest import (  # noqa: F401
    make_analysis,
    make_execution,
    make_execution_sequence,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
    migrated_engine,
    test_database_url,
    unique_suffix,
)


@pytest.fixture
def api(migrated_engine: Engine) -> Iterator[tuple[TestClient, Session]]:
    """A TestClient plus the Session its requests run inside.

    Yields both so a test can seed rows through the ORM and immediately read
    them back through HTTP, within one rolled-back transaction.
    """
    from app.db.session import get_db
    from app.main import create_app

    connection = migrated_engine.connect()
    transaction = connection.begin()
    db_session = Session(bind=connection, expire_on_commit=False, future=True)

    application = create_app()

    def _override_get_db() -> Iterator[Session]:
        # Hand the request the test's session. Commits inside a request become
        # no-ops against the outer transaction, which is rolled back below.
        yield db_session

    application.dependency_overrides[get_db] = _override_get_db

    try:
        with TestClient(application, raise_server_exceptions=False) as client:
            yield client, db_session
    finally:
        application.dependency_overrides.clear()
        db_session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(api) -> TestClient:
    """Just the HTTP client, for tests that do not need to seed rows."""
    return api[0]


@pytest.fixture
def session(api) -> Session:
    """Just the session, for seeding rows the API will then read."""
    return api[1]
