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

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import TestCase, TestExecution
from app.history.ordering import chronological_order
from app.history.statistics import statistics_from_status_counts
from app.repositories import history as history_repo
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
    session: Session, test_case_id: uuid.UUID, *, is_demo_data: bool = False
) -> dict[str, int | float | None]:
    """Execution tallies and rates for one test case.

    Plain counts over source rows, plus the pass and failure rates that
    docs/10_API_SPECIFICATION.md section 14.2 lists on the test case response.
    Deliberately not a flakiness calculation - that belongs to the engine in
    Phase 6.

    Statuses are reported individually rather than lumped into an "other"
    bucket: which non-pass outcome occurred matters, and the six documented
    statuses account for the total exactly.
    """
    counts = history_repo.status_counts(
        session, test_case_id, is_demo_data=is_demo_data
    )
    statistics = statistics_from_status_counts(counts)
    return {
        "total_executions": statistics.total_executions,
        "total_valid_executions": statistics.total_valid_executions,
        "passed": statistics.passed,
        "failed": statistics.failed,
        "skipped": statistics.skipped,
        "blocked": statistics.blocked,
        "errored": statistics.errored,
        "unknown": statistics.unknown,
        "pass_rate": statistics.pass_rate,
        "failure_rate": statistics.failure_rate,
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

    Ordering comes from ``app.history.ordering`` so this endpoint and the
    historical intelligence service can never disagree about what "before"
    means. The execution id closes the key: without it, executions sharing a
    timestamp and sequence index could come back in a different order each
    time, which would also let OFFSET pagination repeat or skip a row.
    """
    statement = (
        select(TestExecution)
        .where(TestExecution.test_case_id == test_case_id)
        .options(
            joinedload(TestExecution.test_run),
            joinedload(TestExecution.test_case),
            selectinload(TestExecution.failure),
        )
        .order_by(*chronological_order(newest_first=newest_first))
    )

    return paginate(session, statement, page=page, page_size=page_size)
