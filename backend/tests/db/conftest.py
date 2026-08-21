"""Fixtures for tests that exercise the real PostgreSQL schema.

Schema setup runs the actual Alembic migration rather than
``metadata.create_all``, so every test in this package is also evidence that
the migration produces a working database.

Each test runs inside a transaction that is rolled back afterwards, so tests
neither see nor leave behind each other's rows.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from tests.conftest import REQUIRED_TEST_DATABASE_NAME, resolve_test_database_url

@pytest.fixture(scope="session")
def test_database_url() -> str:
    return resolve_test_database_url()


@pytest.fixture(scope="session")
def migrated_engine(test_database_url: str) -> Iterator[Engine]:
    """Bring the test database to head via Alembic, then hand back an engine."""
    from alembic import command
    from alembic.config import Config

    from tests.conftest import BACKEND_DIR

    engine = create_engine(test_database_url, pool_pre_ping=True, future=True)

    # Confirm we really are pointed at the test database before any DDL.
    with engine.connect() as connection:
        actual = connection.execute(text("SELECT current_database()")).scalar_one()
    assert actual == REQUIRED_TEST_DATABASE_NAME, (
        f"Expected {REQUIRED_TEST_DATABASE_NAME}, connected to {actual}"
    )

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_database_url)

    command.upgrade(alembic_cfg, "head")

    # Confirm the migration actually landed in THIS database. env.py honours a
    # caller-supplied URL, and this proves it did rather than assuming so.
    with engine.connect() as connection:
        revision = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
    assert revision, "Migration did not run against the test database"

    yield engine
    engine.dispose()


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    """A session inside a transaction that is always rolled back."""
    connection = migrated_engine.connect()
    transaction = connection.begin()
    db_session = Session(bind=connection, expire_on_commit=False, future=True)
    try:
        yield db_session
    finally:
        db_session.close()
        transaction.rollback()
        connection.close()


# ---------------------------------------------------------------------------
# Factories
#
# Minimal valid object graphs. Values are obviously synthetic test data, not
# realistic-looking fixtures that could be mistaken for real test results.
# ---------------------------------------------------------------------------


def unique_suffix() -> str:
    return uuid.uuid4().hex[:12]


def make_suite(session: Session, **overrides):
    from app.db.models import TestSuite

    suffix = unique_suffix()
    suite = TestSuite(
        **{
            "name": f"test-suite-{suffix}",
            "framework": "JUNIT",
            **overrides,
        }
    )
    session.add(suite)
    session.flush()
    return suite


def make_test_case(session: Session, suite=None, **overrides):
    from app.db.models import TestCase

    suffix = unique_suffix()
    if suite is None:
        suite = make_suite(session)
    test_case = TestCase(
        **{
            "stable_test_identifier": f"junit::suite::test-{suffix}",
            "name": f"test_case_{suffix}",
            "suite_id": suite.id,
            "framework": "JUNIT",
            **overrides,
        }
    )
    session.add(test_case)
    session.flush()
    return test_case


def make_run(session: Session, suite=None, **overrides):
    from app.db.models import TestRun

    if suite is None:
        suite = make_suite(session)
    run = TestRun(
        **{
            "name": f"run-{unique_suffix()}",
            "suite_id": suite.id,
            "framework": "JUNIT",
            "source_format": "JUNIT_XML",
            "started_at": datetime.now(UTC),
            **overrides,
        }
    )
    session.add(run)
    session.flush()
    return run


def make_execution(session: Session, run=None, test_case=None, **overrides):
    from app.db.models import ExecutionStatus, TestExecution

    if run is None:
        run = make_run(session)
    if test_case is None:
        test_case = make_test_case(session)
    execution = TestExecution(
        **{
            "test_run_id": run.id,
            "test_case_id": test_case.id,
            "status": ExecutionStatus.FAIL,
            "executed_at": datetime.now(UTC),
            "sequence_index": 0,
            **overrides,
        }
    )
    session.add(execution)
    session.flush()
    return execution


def make_failure(session: Session, execution=None, **overrides):
    from app.db.models import Failure

    if execution is None:
        execution = make_execution(session)
    failure = Failure(
        **{
            "test_execution_id": execution.id,
            "raw_error_message": "synthetic test error",
            **overrides,
        }
    )
    session.add(failure)
    session.flush()
    return failure


def make_analysis(session: Session, failure=None, **overrides):
    from app.db.models import AIAnalysis, AIAnalysisStatus, FailureClassification

    if failure is None:
        failure = make_failure(session)
    fields = {
        "failure_id": failure.id,
        "analysis_version": 1,
        "status": AIAnalysisStatus.COMPLETED,
        "classification": FailureClassification.ENVIRONMENT_DATA_ISSUE,
        "confidence_score": 70,
        **overrides,
    }
    analysis = AIAnalysis(**fields)
    session.add(analysis)
    session.flush()
    return analysis


def make_execution_sequence(session: Session, statuses: list, test_case=None):
    """Create one execution per status, each in its own run, in order.

    Timestamps advance by one hour per step so historical ordering is
    unambiguous and independent of insertion order.
    """
    from app.db.models import ExecutionStatus

    if test_case is None:
        test_case = make_test_case(session)
    base = datetime.now(UTC) - timedelta(hours=len(statuses) + 1)
    executions = []
    for offset, status in enumerate(statuses):
        run = make_run(session)
        executions.append(
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=(
                    status if isinstance(status, ExecutionStatus)
                    else ExecutionStatus(status)
                ),
                executed_at=base + timedelta(hours=offset),
            )
        )
    return test_case, executions
