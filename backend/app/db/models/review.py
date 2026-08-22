"""Human decisions, kept in their own tables.

The separation here is the point. A reviewer who disagrees with the AI writes a
new HumanReview row carrying `final_classification`; the AIAnalysis that was
reviewed is never edited. Both remain readable side by side, which is what lets
the UI show "AI said X / human decided Y"
(docs/06_DATA_MODEL.md section 22; docs/11_FRONTEND_UI.md section 53).

`reviewer_id` is a plain string, not a foreign key. TestSentinel AI has no
documented user entity and the authentication mechanism is deliberately not
decided yet, so this column records whatever identity the eventual auth layer
supplies without pre-empting that decision.

Reference: docs/06_DATA_MODEL.md sections 21, 22, 23, 24, 25
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import (
    CreatedAtMixin,
    DemoDataMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.db.models.enums import (
    FailureClassification,
    HumanFeedbackType,
    HumanReviewDecision,
    QuarantineReviewStatus,
)
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.analysis import AIAnalysis, Recommendation
    from app.db.models.failure import Failure
    from app.db.models.organization import TestCase


class HumanReview(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """A reviewer's decision about a failure and the analysis of it.

    An OVERRIDE must say what the correct classification is - the database
    enforces that, so an override can never leave the final decision undefined.
    """

    __tablename__ = "human_reviews"

    failure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("failures.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # RESTRICT: an analysis that a human has ruled on cannot be removed while
    # that decision exists.
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_analyses.id", ondelete="RESTRICT")
    )

    reviewer_id: Mapped[str | None] = mapped_column(String(255))
    decision: Mapped[HumanReviewDecision] = mapped_column(nullable=False)
    final_classification: Mapped[FailureClassification | None] = mapped_column()
    notes: Mapped[str | None] = mapped_column(Text)

    failure: Mapped[Failure] = relationship(back_populates="human_reviews")
    analysis: Mapped[AIAnalysis | None] = relationship(back_populates="human_reviews")

    __table_args__ = (
        CheckConstraint(
            "decision <> 'OVERRIDE' OR final_classification IS NOT NULL",
            name="ck_human_reviews_override_has_classification",
        ),
        Index("ix_human_reviews_failure_id", "failure_id"),
        Index("ix_human_reviews_analysis_id", "analysis_id"),
        Index("ix_human_reviews_decision", "decision"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<HumanReview {self.decision} final={self.final_classification}>"


class HumanFeedback(UUIDPrimaryKeyMixin, CreatedAtMixin, DemoDataMixin, Base):
    """Whether an AI classification was judged correct.

    Stored as evaluation data. It is never applied back to the analysis it
    describes, and never modifies system behaviour on its own
    (docs/07_AI_ARCHITECTURE.md section 38).
    """

    __tablename__ = "human_feedback"

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_analyses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    failure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("failures.id", ondelete="RESTRICT"),
        nullable=False,
    )

    reviewer_id: Mapped[str | None] = mapped_column(String(255))
    feedback_type: Mapped[HumanFeedbackType] = mapped_column(nullable=False)
    correct_classification: Mapped[FailureClassification | None] = mapped_column()
    comment: Mapped[str | None] = mapped_column(Text)

    analysis: Mapped[AIAnalysis] = relationship(back_populates="human_feedback")
    failure: Mapped[Failure] = relationship(back_populates="human_feedback")

    __table_args__ = (
        Index("ix_human_feedback_analysis_id", "analysis_id"),
        Index("ix_human_feedback_failure_id", "failure_id"),
        Index("ix_human_feedback_type", "feedback_type"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<HumanFeedback {self.feedback_type}>"


class QuarantineReview(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """Human review of a quarantine recommendation for an unstable test.

    The status vocabulary keeps three things apart that must never be
    conflated: a quarantine was RECOMMENDED, a human ACCEPTED that
    recommendation, and the test was actually disabled. TestSentinel AI only
    ever does the first two - it never disables a test
    (docs/06_DATA_MODEL.md section 25; docs/08_FLAKINESS_ENGINE.md section 29).
    """

    __tablename__ = "quarantine_reviews"

    test_case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("test_cases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    triggering_failure_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("failures.id", ondelete="RESTRICT")
    )
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recommendations.id", ondelete="SET NULL")
    )

    status: Mapped[QuarantineReviewStatus] = mapped_column(
        nullable=False, default=QuarantineReviewStatus.RECOMMENDED
    )
    reason: Mapped[str | None] = mapped_column(Text)
    # Snapshot of the flakiness score that triggered the recommendation, so the
    # review stays interpretable after the score moves on.
    flakiness_value: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    reviewer_id: Mapped[str | None] = mapped_column(String(255))
    review_notes: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    test_case: Mapped[TestCase] = relationship(back_populates="quarantine_reviews")
    recommendation: Mapped[Recommendation | None] = relationship(
        back_populates="quarantine_reviews"
    )

    __table_args__ = (
        CheckConstraint(
            "flakiness_value IS NULL "
            "OR (flakiness_value >= 0 AND flakiness_value <= 100)",
            name="ck_quarantine_reviews_flakiness_range",
        ),
        Index("ix_quarantine_reviews_test_case_id", "test_case_id"),
        Index("ix_quarantine_reviews_status", "status"),
        # At most one undecided recommendation per test case. Flakiness is
        # recalculated on every ingested run, so without this a persistently
        # unstable test would accumulate one recommendation per run. Partial
        # rather than total: every decided review is kept, so the history of
        # what was recommended and how it was answered stays complete.
        Index(
            "uq_quarantine_reviews_one_open_per_test_case",
            "test_case_id",
            unique=True,
            postgresql_where=text("status = 'RECOMMENDED'"),
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<QuarantineReview {self.status} case={self.test_case_id}>"
