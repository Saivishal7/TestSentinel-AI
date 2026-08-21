"""Queries over test runs and their executions.

Reference: docs/10_API_SPECIFICATION.md sections 8, 9, 10
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import (
    AnalysisStatus,
    ExecutionStatus,
    Failure,
    TestExecution,
    TestRun,
    TestRunStatus,
)
from app.repositories.base import apply_search, paginate
from app.schemas.common import Page


def _base_statement() -> Select:
    # Suite and environment are shown alongside every run, so load them with
    # the run rather than emitting a query per row.
    return select(TestRun).options(
        joinedload(TestRun.suite), joinedload(TestRun.environment)
    )


def list_test_runs(
    session: Session,
    *,
    page: int,
    page_size: int,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    status: TestRunStatus | None = None,
    analysis_status: AnalysisStatus | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
) -> Page:
    """Most recent runs first, filtered by the supplied criteria."""
    statement = _base_statement()

    if suite_id is not None:
        statement = statement.where(TestRun.suite_id == suite_id)
    if framework is not None:
        statement = statement.where(TestRun.framework == framework)
    if status is not None:
        statement = statement.where(TestRun.status == status)
    if analysis_status is not None:
        statement = statement.where(TestRun.analysis_status == analysis_status)
    if date_from is not None:
        statement = statement.where(TestRun.created_at >= date_from)
    if date_to is not None:
        statement = statement.where(TestRun.created_at <= date_to)

    statement = apply_search(
        statement, search, [TestRun.name, TestRun.external_run_id]
    )
    # Most recently executed first. started_at is what the source reported and
    # is what the Test Runs table shows as Date/Time; runs whose source gave no
    # start time fall back to ingestion time. The id is a stable tie-breaker so
    # paging stays deterministic when timestamps collide.
    statement = statement.order_by(
        func.coalesce(TestRun.started_at, TestRun.created_at).desc(),
        TestRun.id.desc(),
    )

    return paginate(session, statement, page=page, page_size=page_size)


def get_test_run(session: Session, run_id: uuid.UUID) -> TestRun | None:
    statement = _base_statement().where(TestRun.id == run_id)
    return session.execute(statement).unique().scalar_one_or_none()


def list_run_executions(
    session: Session,
    run_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
    status: ExecutionStatus | None = None,
    test_case_id: uuid.UUID | None = None,
    failure_only: bool = False,
) -> Page:
    """Executions belonging to one run, in the order the source reported."""
    statement = (
        select(TestExecution)
        .where(TestExecution.test_run_id == run_id)
        .options(
            joinedload(TestExecution.test_case),
            joinedload(TestExecution.test_run),
            selectinload(TestExecution.failure),
        )
    )

    if status is not None:
        statement = statement.where(TestExecution.status == status)
    if test_case_id is not None:
        statement = statement.where(TestExecution.test_case_id == test_case_id)
    if failure_only:
        # A Failure row is what makes an execution triageable, which is not
        # the same question as "did it have FAIL status".
        statement = statement.where(
            TestExecution.id.in_(select(Failure.test_execution_id))
        )

    statement = statement.order_by(
        TestExecution.sequence_index, TestExecution.executed_at
    )
    return paginate(session, statement, page=page, page_size=page_size)
