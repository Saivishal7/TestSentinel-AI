"""The flakiness application service.

Orchestrates: read the history, run the deterministic formula, persist the
result, and answer queries about it. The formula itself lives in
``app.flakiness.calculator`` and nothing here re-implements any part of it.

WHAT THIS SERVICE DOES NOT DO
-----------------------------
It never decides *why* a test is unstable. A CRITICAL score is a statement
about PASS/FAIL behaviour and nothing more - not a test-script issue, not an
environment issue, not an application defect. Root-cause classification is the
AI's job in Phase 7 (docs/08_FLAKINESS_ENGINE.md sections 11, 40, 64).

It also makes no quarantine decision. Section 28 routes high flakiness to a
recommendation and then to human review; producing that recommendation is
Phase 9's work, and nothing here disables, modifies or flags a test.

FRESHNESS CONTRACT
------------------
``calculate`` computes without writing. ``recalculate`` computes and persists.
Reads never write: a GET returns the stored current result when one exists and
otherwise computes the identical answer on the fly, so an endpoint can neither
lie nor quietly mutate the database (docs/10_API_SPECIFICATION.md section 66).

Reference: docs/08_FLAKINESS_ENGINE.md sections 5, 35, 49, 50, 51, 61
           docs/05_SYSTEM_ARCHITECTURE.md section 26
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import FlakinessResult, TestCase
from app.flakiness.calculator import (
    FlakinessAssessment,
    FlakinessConfig,
    LevelThresholds,
    calculate,
)
from app.repositories import flakiness as flakiness_repo
from app.schemas.common import Page

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class CurrentAssessment:
    """A test case's flakiness answer, plus where the answer came from.

    ``is_persisted`` distinguishes the stored current result from one computed
    on demand. Both carry identical numbers - the calculation is deterministic
    - but a reader is entitled to know whether it is looking at a recorded
    result or a fresh one.
    """

    test_case: TestCase
    assessment: FlakinessAssessment
    is_persisted: bool


def _config_from_settings() -> FlakinessConfig:
    """Build the engine configuration from application settings.

    The minimum-history and recent-window values are shared with historical
    intelligence rather than duplicated, so the window the engine scores is
    always the window the timeline shows
    (docs/08_FLAKINESS_ENGINE.md sections 5, 35).
    """
    settings = get_settings()
    return FlakinessConfig(
        minimum_valid_executions=settings.history_minimum_valid_executions,
        recent_window=settings.history_recent_window,
        thresholds=LevelThresholds(
            moderate=settings.flakiness_moderate_threshold,
            high=settings.flakiness_high_threshold,
            critical=settings.flakiness_critical_threshold,
        ),
    )


class FlakinessService:
    """Calculate, persist and retrieve flakiness assessments."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._config = _config_from_settings()

    # -- calculation -----------------------------------------------------

    def calculate(self, test_case: TestCase) -> FlakinessAssessment:
        """Assess a test case from its persisted executions. Writes nothing.

        Three bounded reads: one aggregate over the whole valid history, and
        two short status windows for the recent score and the trend. The full
        history is never materialised.
        """
        scope = test_case.is_demo_data
        totals = flakiness_repo.long_term_totals(
            self._session, test_case.id, is_demo_data=scope
        )

        window = min(self._config.recent_window, totals.total_valid_executions)
        recent = flakiness_repo.valid_status_window(
            self._session, test_case.id, is_demo_data=scope, limit=window
        )
        # Comparable only when a full window of the same size sits behind the
        # recent one; otherwise the trend stays INSUFFICIENT_DATA.
        previous = None
        if window and totals.total_valid_executions >= 2 * window:
            previous = flakiness_repo.valid_status_window(
                self._session,
                test_case.id,
                is_demo_data=scope,
                limit=window,
                offset=window,
            )

        return calculate(
            totals,
            recent_statuses=recent,
            previous_window_statuses=previous,
            config=self._config,
            calculated_at=datetime.now(UTC),
            test_case_id=test_case.id,
        )

    # -- persistence -----------------------------------------------------

    def recalculate(self, test_case_id: uuid.UUID) -> FlakinessResult:
        """Recompute one test case and store the result as current.

        An unchanged assessment is not stored again. The formula is
        deterministic, so recalculating an unchanged history yields an
        identical row; inserting it would grow the result history without
        recording any change and would blur the trend record. This is the
        "avoid unnecessary recalculation" rule of section 50 applied to its
        output as well as its input.
        """
        test_case = self._require_test_case(test_case_id)
        assessment = self.calculate(test_case)

        existing = flakiness_repo.get_current_result(self._session, test_case_id)
        if existing is not None and _matches(existing, assessment):
            return existing

        flakiness_repo.demote_current_result(self._session, test_case_id)
        result = flakiness_repo.insert_result(
            self._session,
            test_case_id=test_case_id,
            assessment=assessment,
            is_demo_data=test_case.is_demo_data,
        )
        logger.info(
            "Recalculated flakiness",
            extra={
                "test_case_id": str(test_case_id),
                "flakiness_level": result.flakiness_level.value,
                "valid_executions": result.total_valid_executions,
                "calculation_version": result.calculation_version,
            },
        )
        return result

    def recalculate_for_run(self, run_id: uuid.UUID) -> list[FlakinessResult]:
        """Recompute every test case that executed in one run.

        Scoped deliberately: only tests whose history actually changed are
        touched, never the whole catalogue
        (docs/08_FLAKINESS_ENGINE.md sections 50, 51).
        """
        return [
            self.recalculate(test_case_id)
            for test_case_id in flakiness_repo.test_case_ids_in_run(
                self._session, run_id
            )
        ]

    # -- reads -----------------------------------------------------------

    def get_assessment(self, test_case_id: uuid.UUID) -> CurrentAssessment:
        """The current assessment for a test case, computing it if unstored.

        A stored result is returned as-is, carrying the version and timestamp
        of the calculation that produced it. With nothing stored the same
        deterministic calculation runs on the fly - the answer is identical,
        and no row is written by a read.
        """
        test_case = self._require_test_case(test_case_id)
        stored = flakiness_repo.get_current_result(self._session, test_case_id)
        if stored is not None:
            return CurrentAssessment(
                test_case=test_case,
                assessment=_to_assessment(stored),
                is_persisted=True,
            )
        return CurrentAssessment(
            test_case=test_case,
            assessment=self.calculate(test_case),
            is_persisted=False,
        )

    def list_flaky_tests(self, **filters) -> Page:
        return flakiness_repo.list_flaky_tests(self._session, **filters)

    def list_history(self, test_case_id: uuid.UUID) -> list[FlakinessResult]:
        self._require_test_case(test_case_id)
        return flakiness_repo.list_results_for_case(self._session, test_case_id)

    # -- helpers ---------------------------------------------------------

    def _require_test_case(self, test_case_id: uuid.UUID) -> TestCase:
        test_case = flakiness_repo.get_test_case(self._session, test_case_id)
        if test_case is None:
            raise NotFoundError(
                "The requested test case does not exist.",
                code="TEST_CASE_NOT_FOUND",
            )
        return test_case


#: Columns that define whether two assessments say the same thing. Timestamps
#: are excluded on purpose - a recalculation that changes nothing but the clock
#: is not a change worth recording.
_COMPARED_FIELDS = (
    "total_valid_executions",
    "passed_executions",
    "failed_executions",
    "transition_count",
    "possible_transitions",
    "failure_rate",
    "flakiness_score",
    "flakiness_level",
    "recent_execution_count",
    "recent_transition_count",
    "recent_flakiness_score",
    "trend",
    "calculation_version",
)


def _matches(stored: FlakinessResult, assessment: FlakinessAssessment) -> bool:
    """Whether a stored row already expresses this assessment."""
    return all(
        getattr(stored, field) == getattr(assessment, field)
        for field in _COMPARED_FIELDS
    )


def _to_assessment(result: FlakinessResult) -> FlakinessAssessment:
    """Present a stored row through the same shape a fresh calculation uses."""
    return FlakinessAssessment(
        total_valid_executions=result.total_valid_executions,
        passed_executions=result.passed_executions,
        failed_executions=result.failed_executions,
        transition_count=result.transition_count,
        possible_transitions=result.possible_transitions,
        failure_rate=result.failure_rate,
        flakiness_score=result.flakiness_score,
        flakiness_level=result.flakiness_level,
        recent_execution_count=result.recent_execution_count,
        recent_transition_count=result.recent_transition_count,
        recent_flakiness_score=result.recent_flakiness_score,
        trend=result.trend,
        calculation_version=result.calculation_version,
        calculated_at=result.calculated_at,
        test_case_id=result.test_case_id,
    )
