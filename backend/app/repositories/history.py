"""Queries behind historical intelligence.

Every query here reads persisted TestExecution / Failure / Evidence rows. None
of them reads a stored summary, and none of them writes anything: history is
reconstructed from the source records every time it is asked for
(docs/06_DATA_MODEL.md section 33; docs/10_API_SPECIFICATION.md section 60).

Three properties are deliberate throughout:

* **Bounded memory.** Counts come from ``GROUP BY`` aggregates and streaks from
  ``COUNT``, so a test with ten thousand executions costs the same as one with
  ten. Only explicitly limited windows load rows
  (docs/08_FLAKINESS_ENGINE.md sections 36, 68).
* **One ordering rule.** Everything orders by
  ``(executed_at, sequence_index, id)`` via ``app.history.ordering``, never by
  insertion order (docs/08_FLAKINESS_ENGINE.md sections 54, 55).
* **No demo/real mixing.** Every query takes an explicit ``is_demo_data``
  scope. There is no query here that can silently blend seeded demonstration
  rows into a production number (docs/10_API_SPECIFICATION.md section 64).

Reference: docs/05_SYSTEM_ARCHITECTURE.md section 12
           docs/06_DATA_MODEL.md sections 33, 54
           docs/08_FLAKINESS_ENGINE.md sections 6, 36, 54, 55, 68
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, func, select, tuple_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import (
    Environment,
    Evidence,
    ExecutionStatus,
    Failure,
    TestCase,
    TestExecution,
    TestRun,
)
from app.history.ordering import VALID_EXECUTION_STATUSES, chronological_order

#: The chronological position of one execution, as the database compares it.
_ORDER_COLUMNS = (
    TestExecution.executed_at,
    TestExecution.sequence_index,
    TestExecution.id,
)


def _executions_of(test_case_id: uuid.UUID, *, is_demo_data: bool) -> Select:
    """Base statement: this test case's executions, within one data scope."""
    return select(TestExecution).where(
        TestExecution.test_case_id == test_case_id,
        TestExecution.is_demo_data.is_(is_demo_data),
    )


# ---------------------------------------------------------------------------
# Aggregates - constant memory regardless of history size
# ---------------------------------------------------------------------------


def status_counts(
    session: Session, test_case_id: uuid.UUID, *, is_demo_data: bool
) -> dict[ExecutionStatus, int]:
    """Executions per status for one test case.

    A single aggregate. This is what the statistics module turns into counts
    and rates, so the whole history is never materialised to count it.
    """
    rows = session.execute(
        select(TestExecution.status, func.count())
        .where(
            TestExecution.test_case_id == test_case_id,
            TestExecution.is_demo_data.is_(is_demo_data),
        )
        .group_by(TestExecution.status)
    ).all()
    return {status: count for status, count in rows}


def count_executions_in_other_scope(
    session: Session, test_case_id: uuid.UUID, *, is_demo_data: bool
) -> int:
    """How many of this test's executions the current scope leaves out.

    Reported alongside the statistics so an excluded row is visible rather
    than silently dropped. In a healthy database this is zero: a demo test
    case has demo executions and a real one has real executions.
    """
    return session.execute(
        select(func.count())
        .select_from(TestExecution)
        .where(
            TestExecution.test_case_id == test_case_id,
            TestExecution.is_demo_data.is_(not is_demo_data),
        )
    ).scalar_one()


def count_failures(
    session: Session, test_case_id: uuid.UUID, *, is_demo_data: bool
) -> int:
    """Total persisted failures for one test case."""
    return session.execute(
        select(func.count())
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(
            TestExecution.test_case_id == test_case_id,
            TestExecution.is_demo_data.is_(is_demo_data),
        )
    ).scalar_one()


# ---------------------------------------------------------------------------
# Boundary executions - the ends of the timeline
# ---------------------------------------------------------------------------


def boundary_execution(
    session: Session,
    test_case_id: uuid.UUID,
    *,
    is_demo_data: bool,
    newest_first: bool,
    statuses: Sequence[ExecutionStatus] | None = None,
) -> TestExecution | None:
    """The first or last execution, optionally restricted to some statuses.

    One indexed row, not a scan: ``ix_test_executions_case_executed_at``
    already orders by ``(test_case_id, executed_at, sequence_index)``.
    """
    statement = _executions_of(test_case_id, is_demo_data=is_demo_data).options(
        joinedload(TestExecution.test_run)
    )
    if statuses is not None:
        statement = statement.where(TestExecution.status.in_(list(statuses)))
    statement = statement.order_by(*chronological_order(newest_first=newest_first))
    return session.execute(statement.limit(1)).unique().scalar_one_or_none()


def count_executions_after(
    session: Session,
    test_case_id: uuid.UUID,
    *,
    is_demo_data: bool,
    status: ExecutionStatus,
    after: TestExecution | None,
) -> int:
    """Executions with this status that came after ``after`` chronologically.

    This is how the consecutive streaks are computed without loading the tail
    of the history. Everything after the most recent PASS that is a FAIL *is*
    the current failure streak, because no PASS can lie between them; the same
    argument holds for passes after the most recent FAIL. When ``after`` is
    None the whole history qualifies.
    """
    statement = (
        select(func.count())
        .select_from(TestExecution)
        .where(
            TestExecution.test_case_id == test_case_id,
            TestExecution.is_demo_data.is_(is_demo_data),
            TestExecution.status == status,
        )
    )
    if after is not None:
        statement = statement.where(
            tuple_(*_ORDER_COLUMNS)
            > tuple_(after.executed_at, after.sequence_index, after.id)
        )
    return session.execute(statement).scalar_one()


def previous_execution(
    session: Session, execution: TestExecution
) -> TestExecution | None:
    """The execution immediately before this one, for the same test case.

    Used to answer "did the outcome change?" without loading the history
    around it.
    """
    statement = (
        _executions_of(
            execution.test_case_id, is_demo_data=execution.is_demo_data
        )
        .options(joinedload(TestExecution.test_run))
        .where(
            tuple_(*_ORDER_COLUMNS)
            < tuple_(
                execution.executed_at, execution.sequence_index, execution.id
            )
        )
        .order_by(*chronological_order(newest_first=True))
        .limit(1)
    )
    return session.execute(statement).unique().scalar_one_or_none()


# ---------------------------------------------------------------------------
# Bounded windows
# ---------------------------------------------------------------------------


def recent_valid_executions(
    session: Session,
    test_case_id: uuid.UUID,
    *,
    is_demo_data: bool,
    limit: int,
) -> list[TestExecution]:
    """The latest ``limit`` PASS/FAIL executions, oldest-first.

    Restricted to valid outcomes because this window is the pass/fail sequence
    the flakiness engine will consume (docs/08_FLAKINESS_ENGINE.md sections 6,
    35). Fetched newest-first so the limit takes the *latest* executions, then
    reversed, because a sequence only reads correctly forwards.
    """
    statement = (
        _executions_of(test_case_id, is_demo_data=is_demo_data)
        .where(TestExecution.status.in_(list(VALID_EXECUTION_STATUSES)))
        .options(
            joinedload(TestExecution.test_run),
            # The timeline marks which points have a failure to open. Loaded
            # for the whole window in one extra query, not one per row.
            selectinload(TestExecution.failure),
        )
        .order_by(*chronological_order(newest_first=True))
        .limit(limit)
    )
    newest_first = list(session.execute(statement).unique().scalars())
    return list(reversed(newest_first))


def full_execution_timeline(
    session: Session,
    test_case_id: uuid.UUID,
    *,
    is_demo_data: bool,
    limit: int,
) -> list[TestExecution]:
    """The latest ``limit`` executions of any status, oldest-first.

    The timeline shows skipped and errored runs too, because hiding them would
    misrepresent what happened (docs/08_FLAKINESS_ENGINE.md section 6: other
    statuses "may remain visible as historical context").
    """
    statement = (
        _executions_of(test_case_id, is_demo_data=is_demo_data)
        .options(
            joinedload(TestExecution.test_run),
            selectinload(TestExecution.failure),
        )
        .order_by(*chronological_order(newest_first=True))
        .limit(limit)
    )
    newest_first = list(session.execute(statement).unique().scalars())
    return list(reversed(newest_first))


# ---------------------------------------------------------------------------
# Environment history
# ---------------------------------------------------------------------------


def environment_status_breakdown(
    session: Session, test_case_id: uuid.UUID, *, is_demo_data: bool
) -> list[tuple[uuid.UUID | None, ExecutionStatus, int, datetime, datetime]]:
    """Per-environment, per-status tallies with the window each spans.

    One aggregate. ``environment_id`` is nullable and stays that way: an
    execution whose report carried no environment is grouped under None rather
    than being assigned to one (docs/09_INGESTION_AND_PARSING.md section 22).
    """
    rows = session.execute(
        select(
            TestExecution.environment_id,
            TestExecution.status,
            func.count(),
            func.min(TestExecution.executed_at),
            func.max(TestExecution.executed_at),
        )
        .where(
            TestExecution.test_case_id == test_case_id,
            TestExecution.is_demo_data.is_(is_demo_data),
        )
        .group_by(TestExecution.environment_id, TestExecution.status)
    ).all()
    return [tuple(row) for row in rows]


def load_environments(
    session: Session, environment_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Environment]:
    """Fetch several environments at once.

    One query for the whole breakdown rather than one per group - the
    difference between a constant cost and an N+1.
    """
    if not environment_ids:
        return {}
    rows = session.execute(
        select(Environment).where(Environment.id.in_(list(environment_ids)))
    ).scalars()
    return {environment.id: environment for environment in rows}


# ---------------------------------------------------------------------------
# Failure history
# ---------------------------------------------------------------------------


def _failure_history_statement(*, is_demo_data: bool) -> Select:
    """Failures with the chain a historical view needs, eagerly loaded.

    Evidence is loaded with ``selectinload`` - one extra query for the whole
    page rather than one per failure.
    """
    return (
        select(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(TestExecution.is_demo_data.is_(is_demo_data))
        .options(
            joinedload(Failure.test_execution).joinedload(TestExecution.test_run),
            joinedload(Failure.test_execution).joinedload(TestExecution.test_case),
            joinedload(Failure.test_execution).joinedload(
                TestExecution.environment
            ),
            selectinload(Failure.evidence).load_only(
                Evidence.id,
                Evidence.evidence_type,
                Evidence.is_available,
                Evidence.file_reference,
                Evidence.failure_id,
            ),
        )
    )


def list_failure_history(
    session: Session,
    test_case_id: uuid.UUID,
    *,
    is_demo_data: bool,
    limit: int,
    exclude_failure_id: uuid.UUID | None = None,
) -> list[Failure]:
    """This test's previous failures, most recent first.

    ``exclude_failure_id`` removes the failure currently being investigated,
    so the caller never presents a failure as its own history
    (the current failure must stay distinguishable from historical ones).
    """
    statement = _failure_history_statement(is_demo_data=is_demo_data).where(
        TestExecution.test_case_id == test_case_id
    )
    if exclude_failure_id is not None:
        statement = statement.where(Failure.id != exclude_failure_id)
    statement = statement.order_by(*chronological_order(newest_first=True)).limit(
        limit
    )
    return list(session.execute(statement).unique().scalars())


def previous_failure_before(
    session: Session, failure: Failure, execution: TestExecution
) -> Failure | None:
    """The failure immediately preceding this one, for the same test case."""
    statement = (
        _failure_history_statement(is_demo_data=execution.is_demo_data)
        .where(
            TestExecution.test_case_id == execution.test_case_id,
            Failure.id != failure.id,
            tuple_(*_ORDER_COLUMNS)
            < tuple_(
                execution.executed_at, execution.sequence_index, execution.id
            ),
        )
        .order_by(*chronological_order(newest_first=True))
        .limit(1)
    )
    return session.execute(statement).unique().scalar_one_or_none()


def list_failures_with_signature(
    session: Session,
    signature_id: uuid.UUID,
    *,
    is_demo_data: bool,
    limit: int,
    exclude_failure_id: uuid.UUID | None = None,
    exclude_test_case_id: uuid.UUID | None = None,
) -> list[Failure]:
    """Failures sharing a persisted FailureSignature, most recent first.

    Signatures are written by Phase 8. Until then this returns nothing,
    because no failure has one - which is the correct answer, not a gap to be
    filled with a guess. The candidate pool is deliberately narrow: matching a
    persisted signature is a fact, whereas judging two failures similar is the
    clustering problem Phase 8 owns.
    """
    statement = _failure_history_statement(is_demo_data=is_demo_data).where(
        Failure.failure_signature_id == signature_id
    )
    if exclude_failure_id is not None:
        statement = statement.where(Failure.id != exclude_failure_id)
    if exclude_test_case_id is not None:
        statement = statement.where(
            TestExecution.test_case_id != exclude_test_case_id
        )
    statement = statement.order_by(*chronological_order(newest_first=True)).limit(
        limit
    )
    return list(session.execute(statement).unique().scalars())


def get_test_case(session: Session, test_case_id: uuid.UUID) -> TestCase | None:
    """Load a test case with its suite, for labelling a historical view."""
    return (
        session.execute(
            select(TestCase)
            .options(joinedload(TestCase.suite))
            .where(TestCase.id == test_case_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def get_execution_with_context(
    session: Session, execution_id: uuid.UUID
) -> TestExecution | None:
    """Load one execution together with its run, case and environment."""
    return (
        session.execute(
            select(TestExecution)
            .options(
                joinedload(TestExecution.test_run),
                joinedload(TestExecution.test_case),
                joinedload(TestExecution.environment),
            )
            .where(TestExecution.id == execution_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def run_framework(session: Session, run_id: uuid.UUID) -> tuple[str, str] | None:
    """The framework and source format of one run."""
    row = session.execute(
        select(TestRun.framework, TestRun.source_format).where(TestRun.id == run_id)
    ).one_or_none()
    return (row[0], row[1]) if row else None
