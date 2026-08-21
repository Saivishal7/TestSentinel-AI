"""AI analysis records and the recommendations derived from them.

Analyses are append-only. Re-analysing a failure inserts a new row with the
next `analysis_version`; it never updates or deletes an earlier one
(docs/06_DATA_MODEL.md sections 17, 43).

"Which analysis is current?" is answered by the `is_current` flag, guarded by a
partial unique index so a failure can have at most one current analysis while
keeping every prior version intact.

Nothing in this module performs AI work. Phase 7 owns the provider, the
prompts, the confidence methodology and the output validation.

Reference: docs/06_DATA_MODEL.md sections 15, 16, 17, 18, 19, 20
           docs/07_AI_ARCHITECTURE.md sections 25, 26, 27, 43, 46, 69
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import (
    CreatedAtMixin,
    DemoDataMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.db.models.enums import (
    AIAnalysisStatus,
    ConfidenceLevel,
    FailureClassification,
    PriorityLevel,
    RecommendationStatus,
    RecommendationType,
)
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.failure import Failure
    from app.db.models.jira import JiraDraft
    from app.db.models.review import HumanFeedback, HumanReview, QuarantineReview


class AIAnalysis(UUIDPrimaryKeyMixin, CreatedAtMixin, DemoDataMixin, Base):
    """One AI analysis attempt against one Failure.

    Provider, model and prompt version are recorded so a past conclusion can
    always be attributed to the configuration that produced it
    (docs/07_AI_ARCHITECTURE.md section 69).

    A row whose status is FAILED or INVALID_OUTPUT carries no classification:
    the database enforces that a classification exists only on a COMPLETED
    analysis, so a failed attempt can never be mistaken for a verdict
    (docs/06_DATA_MODEL.md section 16).
    """

    __tablename__ = "ai_analyses"

    failure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("failures.id", ondelete="RESTRICT"),
        nullable=False,
    )
    analysis_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    # -- How this analysis was produced ----------------------------------
    model_provider: Mapped[str | None] = mapped_column(String(100))
    model_name: Mapped[str | None] = mapped_column(String(200))
    prompt_version: Mapped[str | None] = mapped_column(String(50))

    # -- Result ----------------------------------------------------------
    status: Mapped[AIAnalysisStatus] = mapped_column(
        nullable=False, default=AIAnalysisStatus.PENDING
    )
    classification: Mapped[FailureClassification | None] = mapped_column()
    # Score and level are both stored because the AI architecture describes
    # both. How a score maps onto a level is the confidence methodology, which
    # docs/07_AI_ARCHITECTURE.md section 27 defers - Phase 7 decides it and is
    # responsible for keeping the two consistent.
    confidence_score: Mapped[int | None] = mapped_column(Integer)
    confidence_level: Mapped[ConfidenceLevel | None] = mapped_column()

    summary: Mapped[str | None] = mapped_column(Text)
    explanation: Mapped[str | None] = mapped_column(Text)
    recommended_action: Mapped[RecommendationType | None] = mapped_column()

    # Evidence the model was given and what it reported as missing. References
    # to stored Evidence rows, not copies of the artifacts themselves.
    input_evidence_references: Mapped[list[Any] | None] = mapped_column(JSONB)
    supporting_evidence: Mapped[list[Any] | None] = mapped_column(JSONB)
    missing_evidence: Mapped[list[Any] | None] = mapped_column(JSONB)
    historical_context_summary: Mapped[str | None] = mapped_column(Text)

    # -- Diagnostics -----------------------------------------------------
    error_reason: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    failure: Mapped[Failure] = relationship(back_populates="analyses")
    recommendations: Mapped[list[Recommendation]] = relationship(
        back_populates="analysis"
    )
    human_reviews: Mapped[list[HumanReview]] = relationship(back_populates="analysis")
    human_feedback: Mapped[list[HumanFeedback]] = relationship(
        back_populates="analysis"
    )
    jira_drafts: Mapped[list[JiraDraft]] = relationship(back_populates="analysis")

    __table_args__ = (
        # Version history: one row per version, never overwritten.
        UniqueConstraint(
            "failure_id", "analysis_version", name="uq_ai_analyses_failure_version"
        ),
        # At most one current analysis per failure, without deleting the rest.
        Index(
            "uq_ai_analyses_one_current_per_failure",
            "failure_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        CheckConstraint(
            "confidence_score IS NULL "
            "OR (confidence_score >= 0 AND confidence_score <= 100)",
            name="ck_ai_analyses_confidence_range",
        ),
        CheckConstraint(
            "analysis_version >= 1", name="ck_ai_analyses_version_positive"
        ),
        # A completed analysis must have decided something; an incomplete one
        # must not carry a classification.
        CheckConstraint(
            "(status = 'COMPLETED' AND classification IS NOT NULL) "
            "OR (status <> 'COMPLETED' AND classification IS NULL)",
            name="ck_ai_analyses_completed_has_classification",
        ),
        Index("ix_ai_analyses_classification", "classification"),
        Index("ix_ai_analyses_status", "status"),
        Index("ix_ai_analyses_created_at", "created_at"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"<AIAnalysis v{self.analysis_version} {self.status} "
            f"{self.classification}>"
        )


class Recommendation(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """An action TestSentinel AI suggests for a failure.

    A recommendation is advisory. Its status records whether a human acted on
    it, and is never the same thing as the action having happened
    (docs/06_DATA_MODEL.md section 20.2).
    """

    __tablename__ = "recommendations"

    failure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("failures.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # SET NULL rather than RESTRICT: the recommendation still stands even if a
    # superseded analysis is ever pruned.
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_analyses.id", ondelete="SET NULL")
    )

    recommendation_type: Mapped[RecommendationType] = mapped_column(nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[PriorityLevel | None] = mapped_column()
    status: Mapped[RecommendationStatus] = mapped_column(
        nullable=False, default=RecommendationStatus.OPEN
    )

    failure: Mapped[Failure] = relationship(back_populates="recommendations")
    analysis: Mapped[AIAnalysis | None] = relationship(
        back_populates="recommendations"
    )
    quarantine_reviews: Mapped[list[QuarantineReview]] = relationship(
        back_populates="recommendation"
    )

    __table_args__ = (
        Index("ix_recommendations_failure_id", "failure_id"),
        Index("ix_recommendations_type_status", "recommendation_type", "status"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Recommendation {self.recommendation_type} {self.status}>"
