"""API schemas for historical intelligence.

Every field here is derived from persisted TestExecution, Failure and Evidence
rows. Nothing is an AI summary, and nothing is a placeholder: where the data
does not exist the field is ``null`` and says so
(docs/16_CLAUDE_DEVELOPMENT_RULES.md sections 20, 28).

Two conventions carry product meaning:

* **References, not payloads.** Historical failures return evidence
  identifiers and availability flags rather than the artifacts themselves, so
  a history view stays small while the navigation path
  ``historical failure -> execution -> evidence`` remains intact
  (docs/06_DATA_MODEL.md section 11.3).
* **Correlation is not cause.** The environment breakdown and the related-
  failure candidates report what co-occurred. They never assert why
  (docs/07_AI_ARCHITECTURE.md section 18; docs/08_FLAKINESS_ENGINE.md
  sections 24, 56).

Reference: docs/10_API_SPECIFICATION.md sections 14, 15, 17, 60
           docs/11_FRONTEND_UI.md sections 29, 31, 35
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from app.db.models.enums import ExecutionStatus, EvidenceType, FailureType
from app.schemas.common import ApiModel
from app.schemas.resources import (
    EnvironmentSummary,
    TestCaseSummary,
    TestRunSummary,
)

# ---------------------------------------------------------------------------
# Scope
# ---------------------------------------------------------------------------


class HistoryScope(ApiModel):
    """Which rows produced these numbers.

    A historical view covers exactly one data scope. Demo and real executions
    are never blended into one figure, and anything the scope leaves out is
    counted here rather than silently discarded
    (docs/10_API_SPECIFICATION.md section 64).
    """

    is_demo_data: bool = Field(
        description=(
            "True when this history describes seeded demonstration data. "
            "The scope follows the test case's own demo flag."
        )
    )
    excluded_executions_in_other_scope: int = Field(
        ge=0,
        description=(
            "Executions of this test case that fall outside the reported "
            "scope and were therefore not counted. Normally 0."
        ),
    )


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------


class HistoricalStatistics(ApiModel):
    """Deterministic counts and rates over persisted executions.

    Computed by application logic from source rows - never by a model
    (docs/08_FLAKINESS_ENGINE.md section 47).

    Flakiness score, level, transition count and trend are absent on purpose:
    they belong to the flakiness engine and are not approximated here.
    """

    total_executions: int = Field(
        ge=0, description="Every persisted execution, all statuses."
    )
    total_valid_executions: int = Field(
        ge=0,
        description=(
            "PASS + FAIL only. The denominator for both rates, and the "
            "sequence the flakiness engine will consume."
        ),
    )
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    skipped: int = Field(ge=0)
    blocked: int = Field(ge=0)
    errored: int = Field(
        ge=0,
        description=(
            "Executions with status ERROR. Counted separately and excluded "
            "from the valid-execution total and both rates."
        ),
    )
    unknown: int = Field(ge=0)

    pass_rate: float | None = Field(
        default=None,
        description=(
            "passed / total_valid_executions x 100, to two decimals. Null "
            "when there are no valid executions - unknown, not zero."
        ),
    )
    failure_rate: float | None = Field(
        default=None,
        description="failed / total_valid_executions x 100, to two decimals.",
    )

    minimum_valid_executions: int = Field(
        ge=1,
        description=(
            "Configured minimum history for a stability assessment "
            "(docs/08_FLAKINESS_ENGINE.md section 5)."
        ),
    )
    meets_minimum_history: bool = Field(
        description=(
            "Whether total_valid_executions reaches the configured minimum. "
            "A statement about how much data exists, not a flakiness level."
        )
    )


# ---------------------------------------------------------------------------
# Timeline
# ---------------------------------------------------------------------------


class HistoricalExecution(ApiModel):
    """One execution as it appears on a historical timeline.

    Carries its own identifier and its run, so a user can open the underlying
    record from any point in the sequence
    (docs/11_FRONTEND_UI.md section 29).
    """

    id: uuid.UUID
    status: ExecutionStatus
    executed_at: datetime = Field(
        description="Normalized ordering timestamp; always present."
    )
    sequence_index: int = Field(
        description="Position within its run, as the source reported it."
    )
    started_at: datetime | None = Field(
        default=None, description="What the source reported; may be absent."
    )
    duration_ms: int | None = None
    has_failure: bool = Field(
        description="Whether a Failure record exists for this execution."
    )
    test_run: TestRunSummary | None = None
    environment_id: uuid.UUID | None = None
    is_demo_data: bool


class HistoricalTimeline(ApiModel):
    """The pass/fail sequence, oldest first.

    ``recent_valid`` is the bounded PASS/FAIL window the flakiness engine will
    use; ``recent_all`` is the same window without the status filter, so
    skipped and errored runs stay visible as context
    (docs/08_FLAKINESS_ENGINE.md sections 6, 35).
    """

    window_size: int = Field(
        ge=1, description="Configured maximum length of each window."
    )
    recent_valid: list[HistoricalExecution] = Field(
        description="Latest PASS/FAIL executions, chronological."
    )
    recent_valid_statuses: list[ExecutionStatus] = Field(
        description=(
            "The same window as a bare sequence, e.g. "
            "['PASS','FAIL','PASS'] - the compact form the UI renders."
        )
    )
    recent_all: list[HistoricalExecution] = Field(
        description="Latest executions of any status, chronological."
    )
    recent_statistics: HistoricalStatistics = Field(
        description="Statistics over recent_valid alone, not the full history."
    )


# ---------------------------------------------------------------------------
# Milestones
# ---------------------------------------------------------------------------


class ExecutionReference(ApiModel):
    """A pointer to one execution, enough to label and open it."""

    id: uuid.UUID
    status: ExecutionStatus
    executed_at: datetime
    test_run: TestRunSummary | None = None


class HistoricalMilestones(ApiModel):
    """The notable points in a test's history.

    Each is a reference to a real execution rather than a bare timestamp, so
    every milestone can be opened.
    """

    first_observed: ExecutionReference | None = Field(
        default=None, description="Oldest persisted execution."
    )
    most_recent: ExecutionReference | None = Field(
        default=None, description="Newest persisted execution."
    )
    most_recent_pass: ExecutionReference | None = None
    most_recent_failure: ExecutionReference | None = None
    consecutive_failures: int = Field(
        ge=0,
        description=(
            "Failures since the most recent pass. A sustained failure period "
            "reads differently from alternating instability "
            "(docs/08_FLAKINESS_ENGINE.md section 17)."
        ),
    )
    consecutive_passes: int = Field(
        ge=0, description="Passes since the most recent failure."
    )


# ---------------------------------------------------------------------------
# Environment history
# ---------------------------------------------------------------------------


class EnvironmentHistory(ApiModel):
    """How this test behaved in one environment.

    Correlation only. That a test failed in an environment is evidence worth
    surfacing; it is not proof the environment caused the failure
    (docs/08_FLAKINESS_ENGINE.md section 56).
    """

    environment: EnvironmentSummary | None = Field(
        default=None,
        description=(
            "Null when the executions carried no environment. That is a "
            "real state, not a missing lookup."
        ),
    )
    statistics: HistoricalStatistics
    first_executed_at: datetime
    last_executed_at: datetime
    has_passed: bool = Field(description="At least one PASS in this environment.")
    has_failed: bool = Field(description="At least one FAIL in this environment.")


# ---------------------------------------------------------------------------
# Failure history
# ---------------------------------------------------------------------------


class EvidenceReference(ApiModel):
    """A pointer to one stored evidence record.

    Identifier and availability only. The artifact itself is fetched from the
    failure it belongs to, so a history response never carries screenshots or
    whole logs (docs/06_DATA_MODEL.md section 11.3).
    """

    id: uuid.UUID
    evidence_type: EvidenceType
    is_available: bool = Field(
        description=(
            "False records that the source referenced an artifact which "
            "could not be captured. Absence is never filled in."
        )
    )
    has_file_reference: bool = Field(
        description="Whether the artifact is held in artifact storage."
    )


class HistoricalFailure(ApiModel):
    """A previous failure of the same test.

    Everything needed to recognise the failure, plus the identifiers needed to
    open it in full. The error text is an excerpt: the complete message,
    stack trace and evidence live on ``GET /api/v1/failures/{failure_id}``.
    """

    id: uuid.UUID
    test_execution_id: uuid.UUID
    failure_timestamp: datetime | None = None
    executed_at: datetime = Field(
        description="Ordering timestamp of the execution that failed."
    )

    failure_type: FailureType = Field(
        description=(
            "Persisted classification. UNCLASSIFIED until a failure has been "
            "analysed - an unanalysed failure is never shown as triaged."
        )
    )
    exception_type: str | None = None
    error_message_excerpt: str | None = Field(
        default=None, description="Beginning of the raw error message."
    )
    error_message_truncated: bool = Field(
        description="Whether the excerpt was cut short."
    )
    stack_trace_available: bool = Field(
        description="Whether a stack trace was captured, not its content."
    )

    test_run: TestRunSummary | None = None
    environment: EnvironmentSummary | None = None
    framework: str | None = None
    source_format: str | None = None

    failure_signature_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "Set only where a signature has already been persisted. "
            "Signature extraction is Phase 8."
        ),
    )
    evidence: list[EvidenceReference] = Field(
        description="References to the evidence stored for this failure."
    )
    is_demo_data: bool


class RelatedFailureCandidate(ApiModel):
    """A historical failure that matches the current one on stated criteria.

    ``match_reasons`` lists the deterministic facts that matched - the same
    test case, the same environment, an identical exception type, a shared
    persisted signature. There is no similarity score and no semantic
    comparison: judging failures similar is the clustering problem Phase 8
    owns, and a candidate here is a factual match, not a claimed common cause
    (docs/06_DATA_MODEL.md section 14.3).
    """

    failure: HistoricalFailure
    match_reasons: list[str] = Field(
        description=(
            "Criteria this candidate matched, e.g. SAME_TEST_CASE, "
            "SAME_ENVIRONMENT, SAME_EXCEPTION_TYPE, SAME_FAILURE_SIGNATURE."
        )
    )
    match_count: int = Field(ge=1, description="How many criteria matched.")


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


class ExecutionComparison(ApiModel):
    """The current execution set against what came before it.

    Plain facts about two persisted rows. Nothing here interprets the change.
    """

    current: ExecutionReference
    previous: ExecutionReference | None = Field(
        default=None, description="Null when this is the test's first execution."
    )
    is_first_execution: bool
    status_changed: bool | None = Field(
        default=None,
        description="Null when there is no previous execution to compare with.",
    )
    is_first_failure: bool = Field(
        description="Whether this is the earliest recorded failure of the test."
    )
    executions_since_last_pass: int = Field(
        ge=0, description="Same value as consecutive_failures."
    )
    previous_failure: HistoricalFailure | None = None
    matches_previous_exception_type: bool | None = Field(
        default=None,
        description=(
            "Whether the exception type equals the previous failure's. Null "
            "when either exception type is unavailable."
        ),
    )


# ---------------------------------------------------------------------------
# Top-level responses
# ---------------------------------------------------------------------------


class TestCaseHistory(ApiModel):
    """Everything historical intelligence knows about one test case.

    Backs the Test Case Detail page and the historical timeline
    (docs/11_FRONTEND_UI.md sections 29, 35).
    """

    test_case: TestCaseSummary
    scope: HistoryScope
    statistics: HistoricalStatistics
    milestones: HistoricalMilestones
    timeline: HistoricalTimeline
    environments: list[EnvironmentHistory] = Field(
        description="Per-environment breakdown. Correlation, not causation."
    )
    failure_count: int = Field(
        ge=0, description="Total persisted failures for this test case."
    )
    recent_failures: list[HistoricalFailure] = Field(
        description=(
            "Bounded, most recent first. The complete paginated list is "
            "GET /api/v1/failures?test_case_id=..."
        )
    )


class FailureHistory(ApiModel):
    """Historical context for one failure under investigation.

    Backs the Historical Test Behavior section of the Failure Detail page
    (docs/10_API_SPECIFICATION.md section 17; docs/11_FRONTEND_UI.md
    section 20).

    ``failure_id`` names the failure being investigated, and it never appears
    among ``previous_failures`` or ``related_candidates`` - the current
    failure stays distinguishable from its history.
    """

    failure_id: uuid.UUID
    test_case: TestCaseSummary
    scope: HistoryScope
    statistics: HistoricalStatistics
    milestones: HistoricalMilestones
    timeline: HistoricalTimeline
    comparison: ExecutionComparison
    environment_history: EnvironmentHistory | None = Field(
        default=None,
        description=(
            "How this test behaved in the failing execution's environment. "
            "Null when that execution recorded no environment."
        ),
    )
    previous_failure_count: int = Field(
        ge=0, description="Failures of this test other than the current one."
    )
    previous_failures: list[HistoricalFailure]
    related_candidates: list[RelatedFailureCandidate]
