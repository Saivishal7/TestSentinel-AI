"""Queries over failures.

Phase 3 implements the filters that are plain predicates on the failure and
its execution chain. The documented filters that require joining to AI
analyses, human reviews or Jira records (confidence range, review status, Jira
status, flakiness level) are left to the phases that create that data, rather
than being stubbed now (docs/10_API_SPECIFICATION.md section 16).

Reference: docs/10_API_SPECIFICATION.md sections 16, 17
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    AnalysisStatus,
    Failure,
    FailureType,
    TestCase,
    TestExecution,
    TestRun,
)
from app.repositories.base import apply_search, paginate
from app.schemas.common import Page


def _base_statement() -> Select:
    # The failure list shows the test and run a failure came from, so the
    # chain is loaded eagerly rather than lazily per row.
    return select(Failure).options(
        joinedload(Failure.test_execution).joinedload(TestExecution.test_case),
        joinedload(Failure.test_execution).joinedload(TestExecution.test_run),
    )


def list_failures(
    session: Session,
    *,
    page: int,
    page_size: int,
    classification: FailureType | None = None,
    analysis_status: AnalysisStatus | None = None,
    test_case_id: uuid.UUID | None = None,
    test_run_id: uuid.UUID | None = None,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
) -> Page:
    """Most recent failures first, filtered by the supplied criteria."""
    statement = _base_statement()
    needs_execution_join = any(
        value is not None
        for value in (test_case_id, test_run_id, suite_id, framework)
    )
    if needs_execution_join:
        statement = statement.join(
            TestExecution, Failure.test_execution_id == TestExecution.id
        )

    if classification is not None:
        statement = statement.where(Failure.failure_type == classification)
    if analysis_status is not None:
        statement = statement.where(Failure.analysis_status == analysis_status)
    if test_case_id is not None:
        statement = statement.where(TestExecution.test_case_id == test_case_id)
    if test_run_id is not None:
        statement = statement.where(TestExecution.test_run_id == test_run_id)
    if suite_id is not None:
        statement = statement.join(
            TestCase, TestExecution.test_case_id == TestCase.id
        ).where(TestCase.suite_id == suite_id)
    if framework is not None:
        statement = statement.join(
            TestRun, TestExecution.test_run_id == TestRun.id
        ).where(TestRun.framework == framework)
    if date_from is not None:
        statement = statement.where(Failure.created_at >= date_from)
    if date_to is not None:
        statement = statement.where(Failure.created_at <= date_to)

    statement = apply_search(
        statement,
        search,
        [
            Failure.raw_error_message,
            Failure.normalized_error_message,
            Failure.exception_type,
        ],
    )
    statement = statement.order_by(Failure.created_at.desc(), Failure.id.desc())

    return paginate(session, statement, page=page, page_size=page_size)


def get_failure(session: Session, failure_id: uuid.UUID) -> Failure | None:
    statement = _base_statement().where(Failure.id == failure_id)
    return session.execute(statement).unique().scalar_one_or_none()
