"""API schemas for AI analysis.

Three separations are load-bearing in this response shape:

* **Evidence vs inference.** ``supporting_evidence`` cites stored artifacts by
  id; ``summary`` and ``explanation`` are the model's interpretation. They are
  separate fields so a UI can label them differently, as docs/11 section 24
  requires (docs/10 section 58).
* **Confidence vs certainty.** ``confidence_score`` is an application-derived
  evidence-strength measure, never a probability. The breakdown travels with
  it so the number can be explained rather than asserted
  (docs/07 sections 27.1, 28.5).
* **Classification vs human review.** ``NEEDS_HUMAN_REVIEW`` is a
  classification value, not a confidence level. A low score does not imply it
  and a high score does not preclude a required review (section 27.4).

A non-completed analysis carries no classification and no confidence - the
API never dresses a failed attempt as a verdict (section 43).

Reference: docs/07_AI_ARCHITECTURE.md sections 25, 27, 28, 43
           docs/10_API_SPECIFICATION.md sections 17, 21, 23, 24
           docs/11_FRONTEND_UI.md sections 20-25, 51
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import Field

from app.db.models.enums import (
    AIAnalysisStatus,
    ConfidenceLevel,
    FailureClassification,
    RecommendationStatus,
    RecommendationType,
)
from app.schemas.common import ApiModel


class SupportingEvidenceRef(ApiModel):
    """One stored artifact the model cited, by reference.

    The id is a real Evidence row that was supplied to the analysis;
    validation rejects any citation that is not
    (docs/07 section 30).
    """

    evidence_id: uuid.UUID
    evidence_type: str
    tier: str = Field(
        description=(
            "Evidence hierarchy tier assigned by the application: DIRECT, "
            "DERIVED or HISTORICAL. Drives the confidence weighting; the "
            "model does not choose it."
        )
    )
    reason: str = Field(description="Why the model says this supports its conclusion.")


class MissingEvidenceRef(ApiModel):
    """Something the model reported it did not have.

    Recorded rather than filled in, and it lowers confidence
    (docs/07 section 31).
    """

    kind: str
    reason: str


class ContradictionRef(ApiModel):
    """Evidence the model reported as pointing in different directions."""

    description: str


class ConfidenceBreakdownResponse(ApiModel):
    """How the confidence score was reached.

    Present so a UI can show the arithmetic instead of an unexplained
    percentage (docs/07 section 28.5).
    """

    base: int
    evidence_points: int
    evidence_points_capped: int
    missing_evidence_penalty: int
    contradiction_penalty: int
    historical_only_ceiling_applied: bool = Field(
        description=(
            "True when the score was capped at 69 because only historical "
            "evidence supported the classification."
        )
    )
    tier_counts: dict[str, int] = Field(default_factory=dict)
    missing_evidence_count: int = 0
    contradiction_count: int = 0
    rubric_version: str | None = None


class RecommendationResponse(ApiModel):
    """An advisory next step.

    A recommendation is never a completed action: the status says whether a
    human has acted, and nothing here performs anything
    (docs/06 section 20.2; docs/11 section 52).
    """

    id: uuid.UUID
    recommendation_type: RecommendationType
    title: str | None = None
    description: str | None = None
    status: RecommendationStatus
    created_at: datetime


class AIAnalysisDetail(ApiModel):
    """One AI analysis, complete or not."""

    id: uuid.UUID
    failure_id: uuid.UUID
    analysis_version: int
    is_current: bool
    status: AIAnalysisStatus = Field(
        description=(
            "COMPLETED carries a classification. FAILED means the provider "
            "could not be reached; INVALID_OUTPUT means it replied with "
            "something unusable. Neither carries a classification."
        )
    )

    classification: FailureClassification | None = Field(
        default=None,
        description=(
            "One of the four primary categories or NEEDS_HUMAN_REVIEW. Null "
            "unless the analysis completed."
        ),
    )
    confidence_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "0-100, derived by the application from the model's declared "
            "findings. It measures the strength and consistency of the "
            "supporting evidence - it is NOT a probability that the "
            "classification is correct."
        ),
    )
    confidence_level: ConfidenceLevel | None = Field(
        default=None,
        description="LOW 0-39, MEDIUM 40-69, HIGH 70-100. Always matches the score.",
    )
    confidence_rubric_version: str | None = None
    confidence_breakdown: ConfidenceBreakdownResponse | None = None

    summary: str | None = Field(
        default=None, description="AI inference: what likely happened."
    )
    explanation: str | None = Field(
        default=None, description="AI inference: why this classification."
    )
    historical_context_summary: str | None = None
    recommended_action: RecommendationType | None = None

    supporting_evidence: list[SupportingEvidenceRef] = Field(
        default_factory=list, description="Direct evidence, cited by reference."
    )
    missing_evidence: list[MissingEvidenceRef] = Field(default_factory=list)
    contradictions: list[ContradictionRef] = Field(default_factory=list)

    flakiness_context: dict[str, Any] | None = Field(
        default=None,
        description=(
            "The authoritative flakiness values supplied to the model, "
            "exactly as the flakiness engine computed them. Recorded so it "
            "is verifiable the model did not alter them."
        ),
    )

    model_provider: str | None = None
    model_name: str | None = None
    prompt_version: str | None = None
    error_reason: str | None = Field(
        default=None,
        description="Why a FAILED or INVALID_OUTPUT analysis did not complete.",
    )

    recommendations: list[RecommendationResponse] = Field(default_factory=list)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    is_demo_data: bool


class AIAnalysisListItem(ApiModel):
    """One entry in a failure's analysis history."""

    id: uuid.UUID
    failure_id: uuid.UUID
    analysis_version: int
    is_current: bool
    status: AIAnalysisStatus
    classification: FailureClassification | None = None
    confidence_score: int | None = None
    confidence_level: ConfidenceLevel | None = None
    model_provider: str | None = None
    model_name: str | None = None
    prompt_version: str | None = None
    error_reason: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    is_demo_data: bool
