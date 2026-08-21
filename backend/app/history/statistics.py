"""Deterministic historical statistics.

Pure computation over counts that came from persisted TestExecution rows. No
database, no network, no LLM - given the same counts these functions always
return the same numbers, which is what makes the historical view reproducible
and auditable (docs/08_FLAKINESS_ENGINE.md sections 47, 49, 69).

WHICH STATUSES PARTICIPATE
--------------------------
Every status is counted, and each metric states its own denominator:

    total_executions        every persisted execution, all six statuses
    total_valid_executions  PASS + FAIL only (docs/08 section 6)
    passed / failed         PASS / FAIL
    skipped / blocked       SKIPPED / BLOCKED, excluded from rates
    errored / unknown       ERROR / UNKNOWN, excluded from rates
    pass_rate               passed    / total_valid_executions x 100
    failure_rate            failed    / total_valid_executions x 100

The rate denominator is the valid-execution count, exactly as
docs/08_FLAKINESS_ENGINE.md section 19 defines failure rate. With no valid
executions both rates are ``None`` rather than 0.0 - "no data" and "zero
percent" are different facts and must not be conflated.

NOT COMPUTED HERE
-----------------
Flakiness score, transition count, flakiness level, recent flakiness
classification and trend all belong to the flakiness engine in Phase 6. This
module deliberately stops short of them (docs/15 section 14).

Reference: docs/08_FLAKINESS_ENGINE.md sections 6, 13, 19, 47
           docs/13_TESTING_AND_ACCEPTANCE.md section 39
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from app.db.models import ExecutionStatus
from app.history.ordering import VALID_EXECUTION_STATUSES

#: Rates are reported to two decimal places, matching the worked examples in
#: docs/08_FLAKINESS_ENGINE.md sections 13 and 39 (48.98%, 66.67%).
RATE_DECIMAL_PLACES = 2


def percentage(part: int, whole: int) -> float | None:
    """``part / whole`` as a percentage, or ``None`` when there is no whole.

    Returning ``None`` for an empty denominator is deliberate: a test with no
    valid executions has an unknown pass rate, not a pass rate of zero.
    """
    if whole <= 0:
        return None
    return round(part / whole * 100, RATE_DECIMAL_PLACES)


@dataclass(frozen=True, slots=True)
class ExecutionStatistics:
    """Counts and rates over one set of persisted executions.

    Frozen because these are a statement about data that has already been
    read. Recomputing is cheap; mutating a result would make it impossible to
    say which executions a number came from.
    """

    total_executions: int
    total_valid_executions: int
    passed: int
    failed: int
    skipped: int
    blocked: int
    errored: int
    unknown: int
    pass_rate: float | None
    failure_rate: float | None

    @property
    def has_history(self) -> bool:
        """Whether any execution at all has been persisted."""
        return self.total_executions > 0


def statistics_from_status_counts(
    counts: Mapping[ExecutionStatus, int],
) -> ExecutionStatistics:
    """Build statistics from a per-status tally.

    The input is what a ``GROUP BY status`` aggregate returns, so the whole
    history never has to be loaded into memory to produce these numbers
    (docs/08_FLAKINESS_ENGINE.md sections 36, 68).

    A status missing from the mapping counts as zero. Nothing is inferred: an
    absent status means no execution had it, not that the value is unknown.
    """
    by_status = {status: int(counts.get(status, 0)) for status in ExecutionStatus}

    passed = by_status[ExecutionStatus.PASS]
    failed = by_status[ExecutionStatus.FAIL]
    valid = sum(by_status[status] for status in VALID_EXECUTION_STATUSES)

    return ExecutionStatistics(
        total_executions=sum(by_status.values()),
        total_valid_executions=valid,
        passed=passed,
        failed=failed,
        skipped=by_status[ExecutionStatus.SKIPPED],
        blocked=by_status[ExecutionStatus.BLOCKED],
        errored=by_status[ExecutionStatus.ERROR],
        unknown=by_status[ExecutionStatus.UNKNOWN],
        pass_rate=percentage(passed, valid),
        failure_rate=percentage(failed, valid),
    )


def statistics_from_statuses(
    statuses: list[ExecutionStatus],
) -> ExecutionStatistics:
    """Build statistics from an explicit status sequence.

    Used for a bounded window that has already been loaded - the recent
    window, for example - where tallying in Python avoids a second round trip.
    For unbounded history use :func:`statistics_from_status_counts` with a
    database aggregate instead.
    """
    counts: dict[ExecutionStatus, int] = {}
    for status in statuses:
        counts[status] = counts.get(status, 0) + 1
    return statistics_from_status_counts(counts)
