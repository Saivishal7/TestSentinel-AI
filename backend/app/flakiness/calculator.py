"""The flakiness formula, as pure deterministic functions.

THE FORMULA
-----------
::

    Flakiness Score = transitions / possible_transitions x 100

    transitions          adjacent pairs in the valid sequence with
                         different outcomes
    possible_transitions valid_executions - 1

A transition is PASS->FAIL or FAIL->PASS. PASS->PASS and FAIL->FAIL are not
(docs/08_FLAKINESS_ENGINE.md section 7).

WHICH EXECUTIONS COUNT
----------------------
Only PASS and FAIL. SKIPPED, BLOCKED, ERROR and UNKNOWN are removed from the
sequence *before* transitions are counted, so::

    PASS ERROR FAIL SKIPPED PASS   ->   PASS FAIL PASS

is a three-element sequence with two transitions, not a five-element one. The
excluded statuses stay fully visible through historical intelligence; they
simply cannot establish that a test alternated between passing and failing.

FAILURE RATE IS NOT FLAKINESS
-----------------------------
``failure_rate = failed / valid x 100`` is computed separately and never
substituted for the score. Ten consecutive failures are a 100% failure rate
and 0% flakiness: consistently broken, not flaky
(docs/08_FLAKINESS_ENGINE.md sections 9, 19, 33).

LEVELS
------
::

    0-19.99   LOW        40-59.99   HIGH
    20-39.99  MODERATE   60-100     CRITICAL

These four bands are the documented classification
(docs/08_FLAKINESS_ENGINE.md section 10). Section 30 additionally lists a
STABLE status, but no score band is ever defined for it; this engine therefore
never produces ``FlakinessLevel.STABLE``. The enum value survives for schema
compatibility - see :func:`classify_level`.

Reference: docs/08_FLAKINESS_ENGINE.md sections 5, 6, 7, 9, 10, 14, 15, 19,
                                        30, 33, 35, 37, 49
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Sequence

from app.db.models import ExecutionStatus, FlakinessLevel, FlakinessTrend

# Outcomes that participate in the flakiness calculation. Imported from
# historical intelligence rather than restated here, so the pass/fail sequence
# the engine scores is by construction the same one the timeline displays.
from app.history.ordering import VALID_EXECUTION_STATUSES

#: Version of this methodology. Persisted with every result so a stored row
#: stays interpretable if the formula ever changes
#: (docs/08_FLAKINESS_ENGINE.md sections 37, 70).
CALCULATION_VERSION = "1.0"

#: Percentages are reported to two decimal places, matching the worked
#: examples in docs/08_FLAKINESS_ENGINE.md sections 13 and 39 (48.98%, 33.33%)
#: and the Numeric(5, 2) columns they are stored in.
_CENTS = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class LevelThresholds:
    """Lower bounds of the MODERATE, HIGH and CRITICAL bands.

    Configurable without touching the data model, as section 10 requires.
    A score below ``moderate`` is LOW.
    """

    moderate: Decimal = Decimal("20")
    high: Decimal = Decimal("40")
    critical: Decimal = Decimal("60")

    def __post_init__(self) -> None:
        if not (0 < self.moderate < self.high < self.critical <= 100):
            raise ValueError(
                "Flakiness level thresholds must increase strictly and stay "
                f"within (0, 100]: got {self.moderate}, {self.high}, "
                f"{self.critical}."
            )


@dataclass(frozen=True, slots=True)
class FlakinessConfig:
    """Everything that can vary between deployments.

    Held together in one object so a calculation can state exactly what
    configuration produced it (docs/08_FLAKINESS_ENGINE.md section 69).
    """

    minimum_valid_executions: int = 5
    recent_window: int = 10
    thresholds: LevelThresholds = LevelThresholds()


@dataclass(frozen=True, slots=True)
class LongTermTotals:
    """Aggregate counts over the complete valid history.

    Accepted as a plain tally so the caller may produce it with a database
    aggregate instead of loading every execution
    (docs/08_FLAKINESS_ENGINE.md section 36).
    """

    total_valid_executions: int
    passed_executions: int
    failed_executions: int
    transition_count: int

    @property
    def possible_transitions(self) -> int:
        """One fewer than the number of valid executions, never negative."""
        return max(self.total_valid_executions - 1, 0)


@dataclass(frozen=True, slots=True)
class FlakinessAssessment:
    """One complete, self-explaining flakiness result.

    Frozen: a result is a statement about a history that has already been
    read. The counts travel with the score so the number is never unexplained
    (docs/08_FLAKINESS_ENGINE.md sections 13, 46).
    """

    # -- Long-term window ------------------------------------------------
    total_valid_executions: int
    passed_executions: int
    failed_executions: int
    transition_count: int
    possible_transitions: int
    failure_rate: Decimal | None
    flakiness_score: Decimal | None
    flakiness_level: FlakinessLevel

    # -- Recent window ---------------------------------------------------
    recent_execution_count: int | None
    recent_transition_count: int | None
    recent_flakiness_score: Decimal | None

    trend: FlakinessTrend
    calculation_version: str
    calculated_at: datetime
    test_case_id: uuid.UUID | None = None

    @property
    def has_sufficient_history(self) -> bool:
        """Whether enough valid executions existed to classify stability."""
        return self.flakiness_level is not FlakinessLevel.INSUFFICIENT_HISTORY


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


def valid_statuses_only(
    statuses: Sequence[ExecutionStatus],
) -> list[ExecutionStatus]:
    """Drop everything that is not PASS or FAIL, preserving order.

    Filtering happens before transitions are counted, never after: an ERROR
    sitting between two passes must not manufacture two transitions out of
    what was really a stable run.
    """
    return [status for status in statuses if status in VALID_EXECUTION_STATUSES]


def count_transitions(statuses: Sequence[ExecutionStatus]) -> int:
    """Adjacent pairs whose outcome differs.

    The sequence must already be filtered and in chronological order; this
    function makes no ordering decisions of its own.
    """
    return sum(
        1
        for earlier, later in zip(statuses, statuses[1:])
        if earlier is not later
    )


def percentage(part: int, whole: int) -> Decimal | None:
    """``part / whole`` as a percentage to two decimals.

    ``None`` when the denominator is zero: a test with no valid executions has
    an unknown rate, not a rate of zero. Conflating the two would let an
    untested test appear perfectly stable.
    """
    if whole <= 0:
        return None
    return (Decimal(part) / Decimal(whole) * 100).quantize(
        _CENTS, rounding=ROUND_HALF_UP
    )


def classify_level(
    score: Decimal | None, thresholds: LevelThresholds | None = None
) -> FlakinessLevel:
    """Map a flakiness score onto its documented band.

    Classification uses the rounded score - the same value that is stored and
    displayed - so a user can never see a score and a level that disagree.

    ``FlakinessLevel.STABLE`` is never returned. Section 30 lists it among the
    statuses but section 10 defines no band for it, and inventing one would
    mean inventing product behaviour. The enum member is retained so the
    PostgreSQL type and any existing row stay valid.
    """
    if score is None:
        return FlakinessLevel.INSUFFICIENT_HISTORY

    bands = thresholds or LevelThresholds()
    if score < bands.moderate:
        return FlakinessLevel.LOW
    if score < bands.high:
        return FlakinessLevel.MODERATE
    if score < bands.critical:
        return FlakinessLevel.HIGH
    return FlakinessLevel.CRITICAL


# ---------------------------------------------------------------------------
# Trend
# ---------------------------------------------------------------------------


#: Bands ordered from most stable to least, so two levels can be compared.
_LEVEL_SEVERITY: dict[FlakinessLevel, int] = {
    FlakinessLevel.LOW: 0,
    FlakinessLevel.MODERATE: 1,
    FlakinessLevel.HIGH: 2,
    FlakinessLevel.CRITICAL: 3,
}


def determine_trend(
    recent_score: Decimal | None,
    previous_score: Decimal | None,
    thresholds: LevelThresholds | None = None,
) -> FlakinessTrend:
    """Compare two equal-sized windows and say which way stability moved.

    DERIVED RULE. Section 15 requires the four trend values and says detection
    must use "comparable execution windows", but never defines what counts as
    a meaningful change. Comparing the two windows' documented *levels* is the
    derivation that introduces no new number: both of the document's own trend
    examples are band crossings - 15% to 55% is LOW to HIGH (section 15), and
    12% / 20% / 43% / 68% walks LOW, MODERATE, HIGH, CRITICAL (section 61).

    A change within one band is reported as STABLE rather than as a direction,
    which keeps ordinary noise from being presented as a trend.

    ``INSUFFICIENT_DATA`` whenever either window is missing - the system must
    not claim a trend it cannot support (section 15).
    """
    if recent_score is None or previous_score is None:
        return FlakinessTrend.INSUFFICIENT_DATA

    recent_level = _LEVEL_SEVERITY[classify_level(recent_score, thresholds)]
    previous_level = _LEVEL_SEVERITY[classify_level(previous_score, thresholds)]

    if recent_level > previous_level:
        return FlakinessTrend.WORSENING
    if recent_level < previous_level:
        return FlakinessTrend.IMPROVING
    return FlakinessTrend.STABLE


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------


def calculate(
    totals: LongTermTotals,
    *,
    recent_statuses: Sequence[ExecutionStatus],
    previous_window_statuses: Sequence[ExecutionStatus] | None = None,
    config: FlakinessConfig | None = None,
    calculated_at: datetime,
    test_case_id: uuid.UUID | None = None,
) -> FlakinessAssessment:
    """Build a complete assessment from aggregate totals and bounded windows.

    ``totals`` may come from a database aggregate; the two window sequences
    are short by construction. Nothing here needs the full history in memory.

    Below the configured minimum the level is INSUFFICIENT_HISTORY and every
    score is ``None`` - but the counts and the failure rate are still
    reported, because the raw history remains legitimate information even when
    a stability claim is not (docs/08_FLAKINESS_ENGINE.md section 5).
    """
    settings = config or FlakinessConfig()

    failure_rate = percentage(
        totals.failed_executions, totals.total_valid_executions
    )

    if totals.total_valid_executions < settings.minimum_valid_executions:
        return FlakinessAssessment(
            total_valid_executions=totals.total_valid_executions,
            passed_executions=totals.passed_executions,
            failed_executions=totals.failed_executions,
            transition_count=totals.transition_count,
            possible_transitions=totals.possible_transitions,
            failure_rate=failure_rate,
            flakiness_score=None,
            flakiness_level=FlakinessLevel.INSUFFICIENT_HISTORY,
            recent_execution_count=None,
            recent_transition_count=None,
            recent_flakiness_score=None,
            trend=FlakinessTrend.INSUFFICIENT_DATA,
            calculation_version=CALCULATION_VERSION,
            calculated_at=calculated_at,
            test_case_id=test_case_id,
        )

    score = percentage(totals.transition_count, totals.possible_transitions)

    recent = valid_statuses_only(recent_statuses)
    recent_transitions = count_transitions(recent)
    recent_score = percentage(recent_transitions, max(len(recent) - 1, 0))

    previous_score: Decimal | None = None
    if previous_window_statuses is not None:
        previous = valid_statuses_only(previous_window_statuses)
        # Only equal-sized windows are comparable (section 15).
        if len(previous) == len(recent):
            previous_score = percentage(
                count_transitions(previous), max(len(previous) - 1, 0)
            )

    return FlakinessAssessment(
        total_valid_executions=totals.total_valid_executions,
        passed_executions=totals.passed_executions,
        failed_executions=totals.failed_executions,
        transition_count=totals.transition_count,
        possible_transitions=totals.possible_transitions,
        failure_rate=failure_rate,
        flakiness_score=score,
        flakiness_level=classify_level(score, settings.thresholds),
        recent_execution_count=len(recent),
        recent_transition_count=recent_transitions,
        recent_flakiness_score=recent_score,
        trend=determine_trend(recent_score, previous_score, settings.thresholds),
        calculation_version=CALCULATION_VERSION,
        calculated_at=calculated_at,
        test_case_id=test_case_id,
    )


def calculate_from_statuses(
    statuses: Sequence[ExecutionStatus],
    *,
    config: FlakinessConfig | None = None,
    calculated_at: datetime | None = None,
    test_case_id: uuid.UUID | None = None,
) -> FlakinessAssessment:
    """Assess a complete chronological status sequence.

    The convenient entry point: filtering, tallying and window slicing are all
    derived from the one sequence. Used for tests and for any history already
    held in memory. Callers with large histories should use :func:`calculate`
    with a database aggregate instead.

    The sequence must be oldest-first. This function does not sort - ordering
    is decided once, in ``app.history.ordering``.
    """
    settings = config or FlakinessConfig()
    valid = valid_statuses_only(statuses)

    totals = LongTermTotals(
        total_valid_executions=len(valid),
        passed_executions=sum(1 for s in valid if s is ExecutionStatus.PASS),
        failed_executions=sum(1 for s in valid if s is ExecutionStatus.FAIL),
        transition_count=count_transitions(valid),
    )

    window = min(settings.recent_window, len(valid))
    recent = valid[len(valid) - window :] if window else []
    # A previous window is comparable only when a full one exists behind the
    # recent one; otherwise the trend stays INSUFFICIENT_DATA.
    previous = (
        valid[len(valid) - 2 * window : len(valid) - window]
        if window and len(valid) >= 2 * window
        else None
    )

    return calculate(
        totals,
        recent_statuses=recent,
        previous_window_statuses=previous,
        config=settings,
        calculated_at=calculated_at or datetime.now(tz=None).astimezone(),
        test_case_id=test_case_id,
    )
