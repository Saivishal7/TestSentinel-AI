"""API schemas for the flakiness engine.

Every number here is produced by deterministic application logic from
persisted executions. None is estimated and none comes from a model
(docs/08_FLAKINESS_ENGINE.md section 47).

The response is deliberately self-explaining: the counts that produced the
score travel with it, so a UI can show the arithmetic rather than an
unexplained percentage - "12 failures in 50 valid executions, 24 transitions
across 49 possible, 48.98%" (section 46).

Two separations are load-bearing:

* **failure rate is not flakiness.** Separate fields, never merged. A test
  that fails every time has a 100% failure rate and a 0% flakiness score
  (sections 9, 19, 33).
* **level is not trend.** ``flakiness_level`` bands the current score;
  ``trend`` says which way stability moved between two comparable windows. A
  test can be HIGH and IMPROVING at once (section 15).

Reference: docs/08_FLAKINESS_ENGINE.md sections 13, 20, 38, 46, 65
           docs/10_API_SPECIFICATION.md sections 29, 30
           docs/11_FRONTEND_UI.md sections 30, 31
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import Field

from app.db.models.enums import FlakinessLevel, FlakinessTrend
from app.schemas.common import ApiModel
from app.schemas.resources import TestCaseSummary


class FlakinessAssessmentResponse(ApiModel):
    """One test case's current flakiness assessment.

    Backs `GET /api/v1/test-cases/{id}/flakiness` and the Flakiness Detail
    view (docs/11_FRONTEND_UI.md section 31).
    """

    test_case: TestCaseSummary

    # -- Long-term window: the complete valid history --------------------
    total_valid_executions: int = Field(
        ge=0,
        description=(
            "PASS + FAIL executions only. SKIPPED, BLOCKED, ERROR and UNKNOWN "
            "are excluded from this count and from both rates; they remain "
            "visible through the historical intelligence endpoints."
        ),
    )
    passed_executions: int = Field(ge=0)
    failed_executions: int = Field(ge=0)
    transition_count: int = Field(
        ge=0,
        description=(
            "Adjacent pairs in the PASS/FAIL sequence whose outcome differs."
        ),
    )
    possible_transitions: int = Field(
        ge=0, description="total_valid_executions - 1, never negative."
    )

    failure_rate: Decimal | None = Field(
        default=None,
        description=(
            "failed / total_valid_executions x 100. NOT a flakiness measure - "
            "a consistently failing test scores 100% here and 0% flakiness. "
            "Null when there are no valid executions."
        ),
    )
    flakiness_score: Decimal | None = Field(
        default=None,
        description=(
            "transition_count / possible_transitions x 100. Null when history "
            "is below the configured minimum - never a fabricated 0."
        ),
    )
    flakiness_level: FlakinessLevel = Field(
        description=(
            "Band of the score: LOW 0-19.99, MODERATE 20-39.99, HIGH "
            "40-59.99, CRITICAL 60-100, or INSUFFICIENT_HISTORY. A HIGH or "
            "CRITICAL level states that the test alternates between passing "
            "and failing; it does not identify a cause."
        )
    )

    # -- Recent window ---------------------------------------------------
    recent_execution_count: int | None = Field(
        default=None,
        description="Valid executions in the recent window, null when unassessed.",
    )
    recent_transition_count: int | None = None
    recent_flakiness_score: Decimal | None = Field(
        default=None,
        description=(
            "The same formula over the recent window only. Reported alongside "
            "the long-term score, never in place of it."
        ),
    )

    trend: FlakinessTrend = Field(
        description=(
            "Direction of change between two equal, adjacent windows: "
            "IMPROVING, STABLE, WORSENING, or INSUFFICIENT_DATA when no "
            "comparable earlier window exists. Distinct from flakiness_level."
        )
    )

    # -- Provenance ------------------------------------------------------
    minimum_valid_executions: int = Field(
        ge=1,
        description=(
            "Valid executions required before a stability claim is made "
            "(docs/08_FLAKINESS_ENGINE.md section 5)."
        ),
    )
    recent_window_size: int = Field(
        ge=1, description="Configured maximum size of the recent window."
    )
    calculation_version: str = Field(
        description=(
            "Methodology that produced these numbers, so a stored result "
            "stays interpretable if the formula changes."
        )
    )
    calculated_at: datetime
    is_persisted: bool = Field(
        description=(
            "True when this is the stored current result. False when it was "
            "computed on demand because none was stored - the numbers are "
            "identical either way, since the calculation is deterministic."
        )
    )
    is_demo_data: bool = Field(
        description=(
            "Whether this assessment describes seeded demonstration data. "
            "Demo and real executions are never mixed into one figure."
        )
    )


class FlakyTestListItem(ApiModel):
    """A row in the Flaky Tests table (docs/11_FRONTEND_UI.md section 30).

    Carries the counts as well as the score, so the list is readable without
    opening every test.
    """

    test_case: TestCaseSummary
    total_valid_executions: int = Field(ge=0)
    passed_executions: int = Field(ge=0)
    failed_executions: int = Field(ge=0)
    transition_count: int = Field(ge=0)
    possible_transitions: int = Field(ge=0)
    failure_rate: Decimal | None = None
    flakiness_score: Decimal | None = None
    flakiness_level: FlakinessLevel
    recent_flakiness_score: Decimal | None = None
    trend: FlakinessTrend
    calculation_version: str
    calculated_at: datetime
    is_demo_data: bool
