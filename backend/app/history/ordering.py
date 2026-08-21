"""The one definition of historical order, and of a valid execution.

Two rules live here because getting either of them wrong silently corrupts
every downstream conclusion, and because both must be identical in SQL and in
Python.

ORDERING
--------
An execution's chronological position is::

    (executed_at, sequence_index, id)

* ``executed_at`` is the normalized execution timestamp - the documented
  ordering key (docs/08_FLAKINESS_ENGINE.md section 54).
* ``sequence_index`` is the source-provided position within its run, which
  disambiguates executions that share a timestamp because the report gave no
  per-test times (section 54: "a reliable source-provided sequence number").
* ``id`` is the stable execution identifier, used only as the final
  tie-breaker when the two documented keys are equal (section 55: "timestamp
  + stable execution identifier").

Database insertion order is never used (section 54; docs/08 section 73.10).
The ``id`` component is a last-resort determinism guarantee, not the primary
ordering mechanism: without it, two executions with an identical timestamp and
sequence index could be returned in a different order by two runs of the same
query, which would also make OFFSET pagination unstable.

VALID EXECUTIONS
----------------
docs/08_FLAKINESS_ENGINE.md section 6 gives the valid outcome values
exhaustively as PASS and FAIL, and excludes SKIPPED, BLOCKED and UNKNOWN from
the primary pass/fail calculation. ERROR is not named in either list - see the
note on :data:`VALID_EXECUTION_STATUSES` below.

Reference: docs/08_FLAKINESS_ENGINE.md sections 6, 36, 54, 55
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, TypeVar

from sqlalchemy import UnaryExpression

from app.db.models import ExecutionStatus, TestExecution

#: Outcomes that participate in the primary pass/fail history.
#:
#: Taken literally from docs/08_FLAKINESS_ENGINE.md section 6, which lists the
#: valid outcome values as exactly PASS and FAIL.
#:
#: ERROR is deliberately NOT included. Section 6 names SKIPPED, BLOCKED and
#: UNKNOWN as excluded and does not mention ERROR at all, so no document states
#: which side it falls on. Treating an unlisted status as valid would silently
#: change the pass/fail sequence that Phase 6 computes flakiness from, so this
#: module follows the exhaustive list instead. ERROR executions remain fully
#: visible: they are counted separately, appear in the execution timeline, and
#: still produce Failure records during ingestion. The ambiguity is recorded in
#: the Phase 5 report rather than resolved here.
VALID_EXECUTION_STATUSES: frozenset[ExecutionStatus] = frozenset(
    {ExecutionStatus.PASS, ExecutionStatus.FAIL}
)

T = TypeVar("T")


def is_valid_execution_status(status: ExecutionStatus) -> bool:
    """Whether this outcome participates in the primary pass/fail history."""
    return status in VALID_EXECUTION_STATUSES


def execution_order_key(execution: TestExecution) -> tuple[Any, int, Any]:
    """The chronological sort key for one execution.

    The Python counterpart of :func:`chronological_order`. Both must produce
    the same sequence, so any test that sorts in memory is checking the same
    rule the database applies.
    """
    return (execution.executed_at, execution.sequence_index, execution.id)


def order_executions_chronologically(
    executions: Iterable[TestExecution],
) -> list[TestExecution]:
    """Sort executions oldest-first using the canonical key."""
    return sorted(executions, key=execution_order_key)


def chronological_order(*, newest_first: bool = False) -> Sequence[UnaryExpression]:
    """The ORDER BY clause every historical query must use.

    Returned as a sequence so callers spread it into ``order_by`` rather than
    reconstructing the columns - which is how the three keys stay in step
    across every query in the codebase.
    """
    columns = (
        TestExecution.executed_at,
        TestExecution.sequence_index,
        TestExecution.id,
    )
    if newest_first:
        return tuple(column.desc() for column in columns)
    return tuple(column.asc() for column in columns)
