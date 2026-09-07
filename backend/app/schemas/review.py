"""API schemas for human review, feedback and quarantine review.

The shape of these responses is the product rule made structural. Three
separations are load-bearing and are expressed as separate objects, never as
one merged field:

* **AI decision vs human decision.** ``ai`` and ``human`` are distinct
  objects. A human override changes nothing inside ``ai``; both remain
  readable, which is what lets a UI show "AI said Flaky / Human decided
  Test-Script Issue" (docs/10 section 59; docs/11 sections 41, 53).
* **Current decision vs decision history.** ``human`` is the decision that
  currently stands; ``history`` holds every decision ever recorded, including
  the ones it superseded (docs/06 section 55).
* **Evidence vs inference vs decision.** Evidence references, the AI's
  interpretation, the deterministic flakiness numbers and the human's
  conclusion each keep their own field, so provenance survives serialization
  (docs/16 section 65).

A reviewer's own words are returned exactly as stored. They are data, never
instruction: no prompt in this application reads them.

Reference: docs/06_DATA_MODEL.md sections 21, 22, 23, 24, 25, 48
           docs/10_API_SPECIFICATION.md sections 27, 28, 34, 35, 58, 59
           docs/11_FRONTEND_UI.md sections 32, 41, 53
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import Field

from app.db.models.enums import (
    AIAnalysisStatus,
    ConfidenceLevel,
    EvidenceType,
    FailureClassification,
    FailureStatus,
    FlakinessLevel,
    FlakinessTrend,
    HumanFeedbackType,
    HumanReviewDecision,
    QuarantineReviewStatus,
    RecommendationType,
)
from app.schemas.common import ApiModel, RequestModel
from app.schemas.patterns import SIMILARITY_DISCLAIMER
from app.schemas.resources import TestCaseSummary
from app.services.review import MAX_NOTES_LENGTH, MAX_REVIEWER_ID_LENGTH

#: Stated on every response that carries a human decision, so no client can
#: present a recorded decision as a performed action
#: (docs/06_DATA_MODEL.md section 25; docs/16 section 52).
NO_EXTERNAL_ACTION_NOTE = (
    "Recording this decision changes no test, no CI configuration and no "
    "external system. TestSentinel AI stores the decision only."
)


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class HumanReviewRequest(RequestModel):
    """A reviewer's decision about a failure (docs/10 section 27.1)."""

    decision: HumanReviewDecision = Field(
        description=(
            "ACCEPT agrees with the AI classification. OVERRIDE replaces it "
            "and requires final_classification. REJECT and "
            "NEEDS_MORE_INVESTIGATION record that no final classification was "
            "reached and must not carry one."
        )
    )
    final_classification: FailureClassification | None = Field(
        default=None,
        description=(
            "Required for OVERRIDE. Optional for ACCEPT, where it must match "
            "the AI classification. Rejected for the other decisions."
        ),
    )
    notes: str | None = Field(
        default=None,
        max_length=MAX_NOTES_LENGTH,
        description=(
            "Optional reviewer rationale. Stored verbatim as user-provided "
            "data; never interpreted as an instruction."
        ),
    )
    reviewer_id: str | None = Field(
        default=None,
        max_length=MAX_REVIEWER_ID_LENGTH,
        description=(
            "Identity of the reviewer, where the caller can supply one. "
            "TestSentinel AI has no authentication layer yet, so this is "
            "recorded as given and is not verified."
        ),
    )
    analysis_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "The analysis version being reviewed. Defaults to the failure's "
            "current analysis. Recording it pins the review to the "
            "conclusion the human actually read, so re-analysis cannot "
            "silently re-aim it."
        ),
    )


class HumanFeedbackRequest(RequestModel):
    """Whether one AI analysis was judged correct (docs/10 section 28)."""

    feedback_type: HumanFeedbackType = Field(
        description=(
            "CORRECT, INCORRECT or NEEDS_REVIEW. Stated by the reviewer, "
            "never inferred from a matching classification."
        )
    )
    correct_classification: FailureClassification | None = Field(
        default=None,
        description=(
            "Optional. The classification the reviewer believes is right. "
            "CORRECT may not supply a different one."
        ),
    )
    comment: str | None = Field(default=None, max_length=MAX_NOTES_LENGTH)
    reviewer_id: str | None = Field(
        default=None, max_length=MAX_REVIEWER_ID_LENGTH
    )


class QuarantineDecision(str, enum.Enum):
    """What a reviewer can do with a quarantine recommendation.

    Enumerated in docs/10_API_SPECIFICATION.md section 35 and mirrored by the
    three buttons in docs/11_FRONTEND_UI.md section 32. Request vocabulary,
    not persisted state - the stored outcome is a ``QuarantineReviewStatus``.

    There is deliberately no defer action: no project document defines one,
    and adding it would invent a lifecycle state.
    """

    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    MARK_REVIEWED = "MARK_REVIEWED"


class QuarantineDecisionRequest(RequestModel):
    """A decision about a quarantine recommendation (docs/10 section 35)."""

    decision: QuarantineDecision = Field(
        description=(
            "ACCEPT, REJECT or MARK_REVIEWED. Accepting records agreement "
            "that the test should be reviewed for quarantine; it does not "
            "disable, skip or modify the test."
        )
    )
    notes: str | None = Field(default=None, max_length=MAX_NOTES_LENGTH)
    reviewer_id: str | None = Field(
        default=None, max_length=MAX_REVIEWER_ID_LENGTH
    )


# ---------------------------------------------------------------------------
# Decision records
# ---------------------------------------------------------------------------


class HumanReviewResponse(ApiModel):
    """One recorded human decision.

    Immutable once written. A later decision is a separate row, so this record
    always describes what the reviewer concluded at the time.
    """

    id: uuid.UUID
    failure_id: uuid.UUID
    analysis_id: uuid.UUID | None = Field(
        default=None,
        description="The AI analysis version this decision was made about.",
    )
    analysis_version: int | None = Field(
        default=None, description="Version number of that analysis."
    )
    decision: HumanReviewDecision
    final_classification: FailureClassification | None = Field(
        default=None,
        description=(
            "The human's authoritative classification. Null when the "
            "decision reached none."
        ),
    )
    notes: str | None = None
    reviewer_id: str | None = None
    created_at: datetime
    updated_at: datetime
    is_demo_data: bool


class HumanFeedbackResponse(ApiModel):
    """One piece of feedback about an AI analysis.

    Evaluation data. It does not alter the analysis it describes and does not
    change how the system behaves (docs/07 section 38).
    """

    id: uuid.UUID
    analysis_id: uuid.UUID
    failure_id: uuid.UUID
    feedback_type: HumanFeedbackType
    correct_classification: FailureClassification | None = None
    comment: str | None = None
    reviewer_id: str | None = None
    created_at: datetime
    is_demo_data: bool


# ---------------------------------------------------------------------------
# Review context
# ---------------------------------------------------------------------------


class AIDecisionSummary(ApiModel):
    """What the AI concluded. Advisory, and never rewritten by a review."""

    analysis_id: uuid.UUID
    analysis_version: int
    is_current: bool
    status: AIAnalysisStatus
    classification: FailureClassification | None = Field(
        default=None, description="Null unless the analysis completed."
    )
    confidence_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Application-derived measure of evidence strength and "
            "consistency, 0-100. NOT a probability that the classification "
            "is correct, and a low score does not by itself decide the human "
            "outcome."
        ),
    )
    confidence_level: ConfidenceLevel | None = Field(
        default=None, description="LOW 0-39, MEDIUM 40-69, HIGH 70-100."
    )
    confidence_rubric_version: str | None = None
    confidence_breakdown: dict | None = Field(
        default=None, description="How the score was reached."
    )
    summary: str | None = Field(default=None, description="AI inference.")
    explanation: str | None = Field(default=None, description="AI inference.")
    recommended_action: RecommendationType | None = None
    supporting_evidence: list[dict] = Field(default_factory=list)
    missing_evidence: list[dict] = Field(
        default_factory=list,
        description="What the model reported it did not have.",
    )
    contradictions: list[dict] = Field(
        default_factory=list,
        description="Evidence the model reported as pointing different ways.",
    )
    error_reason: str | None = None
    created_at: datetime


class EvidenceReference(ApiModel):
    """A pointer to one stored artifact, without its content.

    Identifiers and availability only. Fetching artifact content is the job of
    the evidence endpoints in docs/10 sections 18 and 19, which are not
    implemented; nothing here stands in for them, and no absent artifact is
    replaced with generated text (docs/06 sections 11.4, 51).
    """

    evidence_id: uuid.UUID
    evidence_type: EvidenceType
    source: str | None = None
    is_available: bool = Field(
        description="False records that a referenced artifact was not captured."
    )
    has_inline_content: bool
    has_file_reference: bool
    content_size_bytes: int | None = None
    mime_type: str | None = None
    timestamp: datetime | None = None


class ReviewFlakinessContext(ApiModel):
    """The stored flakiness result, exactly as the engine computed it.

    Read from the persisted current ``FlakinessResult``. The review layer
    never recalculates, so these numbers always match the flakiness views
    (docs/08 sections 47, 49). Null throughout when no result is stored -
    never a fabricated zero.
    """

    total_valid_executions: int
    passed_executions: int
    failed_executions: int
    transition_count: int
    possible_transitions: int
    failure_rate: Decimal | None = Field(
        default=None,
        description="Not a flakiness measure. A consistently failing test is 100% here.",
    )
    flakiness_score: Decimal | None = None
    flakiness_level: FlakinessLevel
    recent_flakiness_score: Decimal | None = None
    trend: FlakinessTrend
    calculation_version: str
    calculated_at: datetime


class ReviewPatternContext(ApiModel):
    """The signature and cluster this failure belongs to.

    Grouping information, offered so a reviewer can see recurrence. It is
    never a cause, and must never determine the human decision on its own.
    """

    signature_id: uuid.UUID | None = None
    signature_key: str | None = None
    exception_type: str | None = None
    http_status: int | None = None
    endpoint: str | None = None
    application_component: str | None = None

    cluster_id: uuid.UUID | None = None
    cluster_name: str | None = None
    similarity_score: Decimal | None = None
    cluster_status: str | None = None

    occurrence_count: int | None = None
    affected_test_count: int | None = None
    affected_suite_count: int | None = None
    affected_environment_count: int | None = None

    similarity_note: str = Field(default=SIMILARITY_DISCLAIMER)


class QuarantineReviewResponse(ApiModel):
    """A quarantine recommendation and, once decided, its outcome.

    RECOMMENDED, ACCEPTED, REJECTED and REVIEWED all describe the review. None
    of them means the test was disabled - TestSentinel AI never disables a
    test (docs/06 section 25; docs/08 section 29).
    """

    id: uuid.UUID
    test_case_id: uuid.UUID
    test_case: TestCaseSummary | None = None
    triggering_failure_id: uuid.UUID | None = None
    recommendation_id: uuid.UUID | None = Field(
        default=None,
        description="The Recommendation this review was raised against.",
    )
    recommendation_type: RecommendationType | None = None
    status: QuarantineReviewStatus
    reason: str | None = Field(
        default=None,
        description=(
            "Why review was recommended, quoting the stored flakiness "
            "figures. Instability only - it does not identify a cause."
        ),
    )
    flakiness_value: Decimal | None = Field(
        default=None,
        description="Flakiness score at the moment the recommendation was made.",
    )
    reviewer_id: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    is_demo_data: bool
    action_note: str = Field(default=NO_EXTERNAL_ACTION_NOTE)


class FailureReviewState(ApiModel):
    """The complete review workspace for one failure.

    Backs the Human Review section of the Failure Detail page
    (docs/11 sections 20, 41, 53). Everything a reviewer needs arrives in one
    response, already separated by provenance, so a client never has to
    reconstruct which conclusion came from where.
    """

    failure_id: uuid.UUID
    test_case: TestCaseSummary | None = None
    failure_status: FailureStatus = Field(
        description=(
            "The failure's position in the documented workflow. RESOLVED "
            "follows an ACCEPT, OVERRIDDEN follows an OVERRIDE, and "
            "HUMAN_REVIEW means a reviewer has not reached a final "
            "classification."
        )
    )
    has_been_reviewed: bool

    ai: AIDecisionSummary | None = Field(
        default=None,
        description=(
            "The AI's current conclusion. Advisory. Null when no analysis "
            "exists - which is a valid state, not an error."
        ),
    )
    human: HumanReviewResponse | None = Field(
        default=None,
        description="The human decision that currently stands. Authoritative.",
    )
    final_classification: FailureClassification | None = Field(
        default=None,
        description=(
            "The human's authoritative classification, when one has been "
            "reached. Distinct from ai.classification, which is never "
            "overwritten."
        ),
    )
    human_agrees_with_ai: bool | None = Field(
        default=None,
        description=(
            "True for ACCEPT, false for OVERRIDE, null when the standing "
            "decision reached no classification or none exists. Read from "
            "the reviewer's stated decision, not inferred by comparing "
            "classifications."
        ),
    )
    reviewed_analysis_is_current: bool | None = Field(
        default=None,
        description=(
            "False when the standing decision was made about an analysis "
            "version that has since been superseded, so a UI can offer a "
            "fresh review rather than implying the newest conclusion was "
            "reviewed."
        ),
    )
    available_decisions: list[HumanReviewDecision] = Field(
        default_factory=list,
        description=(
            "Decisions this failure can currently receive. Derived from the "
            "same rules the submit endpoint enforces; the backend remains "
            "the authority regardless."
        ),
    )

    history: list[HumanReviewResponse] = Field(
        default_factory=list,
        description="Every review ever recorded, newest first. Append-only.",
    )
    feedback: list[HumanFeedbackResponse] = Field(
        default_factory=list,
        description="Feedback across every analysis version of this failure.",
    )
    evidence: list[EvidenceReference] = Field(
        default_factory=list,
        description="References to the stored artifacts behind the conclusion.",
    )
    flakiness: ReviewFlakinessContext | None = Field(
        default=None,
        description=(
            "The persisted flakiness result for this test. Null when none is "
            "stored; never recalculated here."
        ),
    )
    pattern: ReviewPatternContext | None = Field(
        default=None, description="Signature and cluster grouping, if assigned."
    )
    quarantine: QuarantineReviewResponse | None = Field(
        default=None,
        description="The most recent quarantine review for this test, if any.",
    )
    action_note: str = Field(default=NO_EXTERNAL_ACTION_NOTE)


__all__ = [
    "AIDecisionSummary",
    "EvidenceReference",
    "FailureReviewState",
    "HumanFeedbackRequest",
    "HumanFeedbackResponse",
    "HumanReviewRequest",
    "HumanReviewResponse",
    "NO_EXTERNAL_ACTION_NOTE",
    "QuarantineDecisionRequest",
    "QuarantineReviewResponse",
    "ReviewFlakinessContext",
    "ReviewPatternContext",
]
