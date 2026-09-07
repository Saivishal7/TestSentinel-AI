"""Queries and persistence for the flakiness engine.

Two responsibilities:

* read the PASS/FAIL history a calculation needs, without loading it all into
  memory (docs/08_FLAKINESS_ENGINE.md sections 36, 68);
* store and retrieve :class:`FlakinessResult` rows.

Every read uses ``app.history.ordering.chronological_order()`` - the same
ordering historical intelligence uses - so the sequence the engine scores is
by construction the sequence the timeline shows. Insertion order is never used
(section 54).

Reference: docs/08_FLAKINESS_ENGINE.md sections 36, 38, 54, 55, 61, 68, 70
           docs/06_DATA_MODEL.md section 34
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    ExecutionStatus,
    FlakinessLevel,
    FlakinessResult,
    FlakinessTrend,
    TestCase,
    TestExecution,
)
from app.flakiness.calculator import LongTermTotals
from app.history.ordering import VALID_EXECUTION_STATUSES, chronological_order
from app.repositories.base import apply_search, paginate
from app.schemas.common import Page

#: Executions whose outcome the engine may score, as a list for SQL ``IN``.
_VALID = sorted(VALID_EXECUTION_STATUSES, key=lambda status: status.value)


def _valid_executions_of(test_case_id: uuid.UUID, *, is_demo_data: bool) -> Select:
    """This test case's PASS/FAIL executions, within one data scope."""
    return select(TestExecution).where(
        TestExecution.test_case_id == test_case_id,
        TestExecution.is_demo_data.is_(is_demo_data),
        TestExecution.status.in_(_VALID),
    )


# ---------------------------------------------------------------------------
# Long-term aggregate
# ---------------------------------------------------------------------------


def long_term_totals(
    session: Session, test_case_id: uuid.UUID, *, is_demo_data: bool
) -> LongTermTotals:
    """Counts and transitions over the complete valid history, in one query.

    Transitions are counted in SQL with ``LAG`` over the canonical ordering,
    so a test with ten thousand executions costs the same memory as one with
    ten and no history is ever truncated to make the sum affordable
    (docs/08_FLAKINESS_ENGINE.md section 36).

    The window's ORDER BY is the same three-column key used everywhere else;
    a different order here would silently produce a different transition
    count.
    """
    previous_status = (
        func.lag(TestExecution.status)
        .over(
            order_by=(
                TestExecution.executed_at,
                TestExecution.sequence_index,
                TestExecution.id,
            )
        )
        .label("previous_status")
    )

    ordered = (
        select(TestExecution.status.label("status"), previous_status)
        .where(
            TestExecution.test_case_id == test_case_id,
            TestExecution.is_demo_data.is_(is_demo_data),
            TestExecution.status.in_(_VALID),
        )
        .subquery()
    )

    row = session.execute(
        select(
            func.count().label("total"),
            func.count()
            .filter(ordered.c.status == ExecutionStatus.PASS)
            .label("passed"),
            func.count()
            .filter(ordered.c.status == ExecutionStatus.FAIL)
            .label("failed"),
            func.count()
            .filter(
                ordered.c.previous_status.is_not(None),
                ordered.c.previous_status != ordered.c.status,
            )
            .label("transitions"),
        ).select_from(ordered)
    ).one()

    return LongTermTotals(
        total_valid_executions=row.total,
        passed_executions=row.passed,
        failed_executions=row.failed,
        transition_count=row.transitions,
    )


# ---------------------------------------------------------------------------
# Bounded windows
# ---------------------------------------------------------------------------


def valid_status_window(
    session: Session,
    test_case_id: uuid.UUID,
    *,
    is_demo_data: bool,
    limit: int,
    offset: int = 0,
) -> list[ExecutionStatus]:
    """The latest ``limit`` PASS/FAIL outcomes, oldest-first.

    ``offset`` steps further back: 0 gives the most recent window, ``limit``
    gives the window immediately before it - which is what makes two
    comparable windows available for the trend (section 15).

    Only the status column is selected. Fetched newest-first so the limit
    takes the *latest* outcomes, then reversed, because a sequence only reads
    correctly forwards.
    """
    if limit <= 0:
        return []

    statement = (
        select(TestExecution.status)
        .where(
            TestExecution.test_case_id == test_case_id,
            TestExecution.is_demo_data.is_(is_demo_data),
            TestExecution.status.in_(_VALID),
        )
        .order_by(*chronological_order(newest_first=True))
        .limit(limit)
        .offset(offset)
    )
    newest_first = list(session.execute(statement).scalars())
    return list(reversed(newest_first))


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def get_current_result(
    session: Session, test_case_id: uuid.UUID
) -> FlakinessResult | None:
    """The one result currently marked as authoritative for this test case."""
    return session.execute(
        select(FlakinessResult).where(
            FlakinessResult.test_case_id == test_case_id,
            FlakinessResult.is_current.is_(True),
        )
    ).scalar_one_or_none()


def list_results_for_case(
    session: Session, test_case_id: uuid.UUID
) -> list[FlakinessResult]:
    """Every stored result for a test case, newest first.

    Prior results are retained rather than overwritten: trend analysis and
    audit both need to see how a test's stability moved
    (docs/08_FLAKINESS_ENGINE.md sections 61, 70).
    """
    return list(
        session.execute(
            select(FlakinessResult)
            .where(FlakinessResult.test_case_id == test_case_id)
            .order_by(
                FlakinessResult.calculated_at.desc(), FlakinessResult.id.desc()
            )
        ).scalars()
    )


def demote_current_result(
    session: Session, current: FlakinessResult | None
) -> None:
    """Clear the current flag on an already-loaded result, then flush.

    The flush is required, not tidiness: ``uq_flakiness_results_one_current_
    per_case`` is a partial unique index evaluated per statement, so the old
    row must stop being current before a new current row is inserted.

    Takes the row rather than a test_case_id because its only caller has just
    read it. Looking it up again cost one extra SELECT per test case on every
    ingestion - 400 of them on a 400-test run - to fetch a row already in the
    identity map. ``None`` means there was nothing current to demote, which is
    the ordinary case the first time a test case is assessed.
    """
    if current is None:
        return
    current.is_current = False
    session.flush()


def insert_result(
    session: Session,
    *,
    test_case_id: uuid.UUID,
    assessment,
    is_demo_data: bool,
) -> FlakinessResult:
    """Store an assessment as the new current result."""
    result = FlakinessResult(
        test_case_id=test_case_id,
        is_current=True,
        total_valid_executions=assessment.total_valid_executions,
        passed_executions=assessment.passed_executions,
        failed_executions=assessment.failed_executions,
        transition_count=assessment.transition_count,
        possible_transitions=assessment.possible_transitions,
        failure_rate=assessment.failure_rate,
        flakiness_score=assessment.flakiness_score,
        flakiness_level=assessment.flakiness_level,
        recent_execution_count=assessment.recent_execution_count,
        recent_transition_count=assessment.recent_transition_count,
        recent_flakiness_score=assessment.recent_flakiness_score,
        trend=assessment.trend,
        calculation_version=assessment.calculation_version,
        calculated_at=assessment.calculated_at,
        is_demo_data=is_demo_data,
    )
    session.add(result)
    session.flush()
    return result


# ---------------------------------------------------------------------------
# Affected test cases and listing
# ---------------------------------------------------------------------------


def test_case_ids_in_run(session: Session, run_id: uuid.UUID) -> list[uuid.UUID]:
    """Distinct test cases that executed in one run.

    The recalculation scope after an ingestion: only tests whose history
    actually changed are affected (docs/08_FLAKINESS_ENGINE.md section 51).
    """
    return list(
        session.execute(
            select(TestExecution.test_case_id)
            .where(TestExecution.test_run_id == run_id)
            .distinct()
        ).scalars()
    )


def list_flaky_tests(
    session: Session,
    *,
    page: int,
    page_size: int,
    level: FlakinessLevel | None = None,
    trend: FlakinessTrend | None = None,
    min_score: Decimal | None = None,
    max_score: Decimal | None = None,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    search: str | None = None,
) -> Page:
    """Current flakiness results, least stable first.

    Only rows flagged current are listed, so a test appears once and with its
    latest assessment. Ordering puts the highest score first because this
    endpoint exists to surface tests needing attention
    (docs/10_API_SPECIFICATION.md section 30); NULL scores - tests without
    enough history - sort last rather than being hidden.
    """
    statement = (
        select(FlakinessResult)
        .join(TestCase, FlakinessResult.test_case_id == TestCase.id)
        .where(FlakinessResult.is_current.is_(True))
        .options(
            joinedload(FlakinessResult.test_case).joinedload(TestCase.suite)
        )
    )

    if level is not None:
        statement = statement.where(FlakinessResult.flakiness_level == level)
    if trend is not None:
        statement = statement.where(FlakinessResult.trend == trend)
    if min_score is not None:
        statement = statement.where(FlakinessResult.flakiness_score >= min_score)
    if max_score is not None:
        statement = statement.where(FlakinessResult.flakiness_score <= max_score)
    if suite_id is not None:
        statement = statement.where(TestCase.suite_id == suite_id)
    if framework is not None:
        statement = statement.where(TestCase.framework == framework)

    statement = apply_search(
        statement, search, [TestCase.name, TestCase.stable_test_identifier]
    )
    statement = statement.order_by(
        FlakinessResult.flakiness_score.desc().nullslast(),
        TestCase.name,
        FlakinessResult.id,
    )

    return paginate(session, statement, page=page, page_size=page_size)


def get_test_case(session: Session, test_case_id: uuid.UUID) -> TestCase | None:
    """Load a test case with its suite, for labelling a flakiness result."""
    return (
        session.execute(
            select(TestCase)
            .options(joinedload(TestCase.suite))
            .where(TestCase.id == test_case_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def count_valid_executions(
    session: Session, test_case_id: uuid.UUID, *, is_demo_data: bool
) -> int:
    """How many PASS/FAIL executions exist, without ordering them."""
    return session.execute(
        select(func.count()).select_from(
            _valid_executions_of(test_case_id, is_demo_data=is_demo_data).subquery()
        )
    ).scalar_one()
