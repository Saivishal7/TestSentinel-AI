"""Queries over test cases and their execution history.

The execution-history query here is the access path the historical
intelligence service (Phase 5) and the flakiness engine (Phase 6) will build
on. It orders by the normalized execution timestamp with the sequence index as
tie-breaker, never by insertion order
(docs/08_FLAKINESS_ENGINE.md sections 54, 55).

Reference: docs/10_API_SPECIFICATION.md sections 14, 15
"""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import ExecutionStatus, TestCase, TestExecution
from app.repositories.base import apply_search, paginate
from app.schemas.common import Page


def _base_statement() -> Select:
    return select(TestCase).options(joinedload(TestCase.suite))


def list_test_cases(
    session: Session,
    *,
    page: int,
    page_size: int,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    search: str | None = None,
) -> Page:
    statement = _base_statement()

    if suite_id is not None:
        statement = statement.where(TestCase.suite_id == suite_id)
    if framework is not None:
        statement = statement.where(TestCase.framework == framework)

    statement = apply_search(
        statement, search, [TestCase.name, TestCase.stable_test_identifier]
    )
    statement = statement.order_by(TestCase.name, TestCase.id)

    return paginate(session, statement, page=page, page_size=page_size)


def get_test_case(session: Session, test_case_id: uuid.UUID) -> TestCase | None:
    statement = _base_statement().where(TestCase.id == test_case_id)
    return session.execute(statement).unique().scalar_one_or_none()


def get_execution_counts(
    session: Session, test_case_id: uuid.UUID
) -> dict[str, int]:
    """Count executions per status for one test case.

    Plain counts over source rows. Deliberately not a flakiness calculation -
    that belongs to the engine in Phase 6.
    """
    rows = session.execute(
        select(TestExecution.status, func.count())
        .where(TestExecution.test_case_id == test_case_id)
        .group_by(TestExecution.status)
    ).all()
    by_status = {status: count for status, count in rows}

    passed = by_status.get(ExecutionStatus.PASS, 0)
    failed = by_status.get(ExecutionStatus.FAIL, 0)
    skipped = by_status.get(ExecutionStatus.SKIPPED, 0)
    total = sum(by_status.values())
    return {
        "total_executions": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "other": total - passed - failed - skipped,
    }


def list_case_executions(
    session: Session,
    test_case_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
    newest_first: bool = True,
) -> Page:
    """Chronological execution history for one test case.

    This is the query behind the historical timeline
    (docs/11_FRONTEND_UI.md section 29). It is served by the
    ``ix_test_executions_case_executed_at`` index.
    """
    statement = (
        select(TestExecution)
        .where(TestExecution.test_case_id == test_case_id)
        .options(
            joinedload(TestExecution.test_run),
            joinedload(TestExecution.test_case),
            selectinload(TestExecution.failure),
        )
    )

    if newest_first:
        statement = statement.order_by(
            TestExecution.executed_at.desc(), TestExecution.sequence_index.desc()
        )
    else:
        statement = statement.order_by(
            TestExecution.executed_at, TestExecution.sequence_index
        )

    return paginate(session, statement, page=page, page_size=page_size)
