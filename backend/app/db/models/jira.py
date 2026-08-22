"""Jira defect drafts and the issues created from them.

Persistence only. No Jira API call, no authentication, no submission logic -
those belong to Phase 10.

Two structural rules are enforced here rather than left to application code:

* A JiraIssue must reference the JiraDraft that created it, and a draft can
  produce at most one issue. The unique constraint on `jira_draft_id` is what
  stops a retry from creating a duplicate defect
  (docs/12_JIRA INTEGRATION.md sections 34, 35).
* Approval is recorded as data (`status`, `approved_by`, `approved_at`) so the
  backend can verify it server-side before submitting, rather than trusting the
  frontend (section 26).

Reference: docs/06_DATA_MODEL.md sections 26, 27, 28, 29
           docs/12_JIRA INTEGRATION.md sections 12, 13, 26, 29, 30, 34, 35, 48
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import DemoDataMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.enums import FailureClassification, JiraDraftStatus
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.analysis import AIAnalysis, Recommendation
    from app.db.models.execution import TestRun
    from app.db.models.failure import Failure
    from app.db.models.review import HumanReview


class JiraDraft(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """An AI-generated defect draft awaiting human review.

    The draft belongs to TestSentinel AI, not to Jira. It is stored before any
    external call so a reviewer can read and edit it without touching Jira
    (docs/12_JIRA INTEGRATION.md section 12).

    Every content field is nullable on purpose. When the evidence does not
    support a field - reproduction steps, expected result - it stays empty and
    the UI says so. It is never filled with an invented value
    (docs/12_JIRA INTEGRATION.md sections 15, 18, 19).

    `ai_generated_snapshot` keeps the original AI-authored field values, so
    after a human edits the draft both versions remain distinguishable
    (section 48).
    """

    __tablename__ = "jira_drafts"

    failure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("failures.id", ondelete="RESTRICT"),
        nullable=False,
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_analyses.id", ondelete="SET NULL")
    )
    test_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("test_runs.id", ondelete="RESTRICT")
    )
    # The advisory recommendation and the human decision this draft was
    # raised from. Both are needed for the documented traceability chain
    # TestRun -> ... -> Recommendation -> HumanReview -> JiraDraft, and both
    # are pinned at creation so a later analysis or review cannot silently
    # re-aim an existing draft (docs/12 section 30; docs/06 section 29).
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recommendations.id", ondelete="SET NULL")
    )
    human_review_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("human_reviews.id", ondelete="SET NULL")
    )

    # -- Draft content ---------------------------------------------------
    title: Mapped[str | None] = mapped_column(String(500))
    summary: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    environment: Mapped[str | None] = mapped_column(Text)
    test_name: Mapped[str | None] = mapped_column(String(1000))
    expected_result: Mapped[str | None] = mapped_column(Text)
    actual_result: Mapped[str | None] = mapped_column(Text)
    steps_to_reproduce: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    stack_trace: Mapped[str | None] = mapped_column(Text)
    logs_reference: Mapped[str | None] = mapped_column(String(1000))
    screenshot_references: Mapped[list[Any] | None] = mapped_column(JSONB)
    evidence_references: Mapped[list[Any] | None] = mapped_column(JSONB)

    # -- Analysis context carried onto the draft --------------------------
    classification: Mapped[FailureClassification | None] = mapped_column()
    confidence_score: Mapped[int | None] = mapped_column(Integer)
    historical_context: Mapped[str | None] = mapped_column(Text)

    # -- Review and approval ---------------------------------------------
    status: Mapped[JiraDraftStatus] = mapped_column(
        nullable=False, default=JiraDraftStatus.DRAFT
    )
    approved_by: Mapped[str | None] = mapped_column(String(255))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_reason: Mapped[str | None] = mapped_column(Text)
    submission_error: Mapped[str | None] = mapped_column(Text)

    ai_generated_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    failure: Mapped[Failure] = relationship(back_populates="jira_drafts")
    analysis: Mapped[AIAnalysis | None] = relationship(back_populates="jira_drafts")
    recommendation: Mapped[Recommendation | None] = relationship()
    human_review: Mapped[HumanReview | None] = relationship()
    test_run: Mapped[TestRun | None] = relationship()
    jira_issue: Mapped[JiraIssue | None] = relationship(
        back_populates="jira_draft", uselist=False
    )

    __table_args__ = (
        CheckConstraint(
            "confidence_score IS NULL "
            "OR (confidence_score >= 0 AND confidence_score <= 100)",
            name="ck_jira_drafts_confidence_range",
        ),
        # An approved draft must record who approved it and when: this is the
        # evidence the backend checks before submitting.
        CheckConstraint(
            "status NOT IN ('APPROVED', 'SUBMITTING', 'SUBMITTED') "
            "OR approved_at IS NOT NULL",
            name="ck_jira_drafts_approved_has_timestamp",
        ),
        Index("ix_jira_drafts_failure_id", "failure_id"),
        Index("ix_jira_drafts_analysis_id", "analysis_id"),
        Index("ix_jira_drafts_status", "status"),
        Index("ix_jira_drafts_created_at", "created_at"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<JiraDraft {self.status} failure={self.failure_id}>"


class JiraIssue(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """A Jira issue that was actually created from an approved draft.

    A row here means Jira confirmed creation. It is never written
    speculatively, and never with an invented key or URL
    (docs/12_JIRA INTEGRATION.md sections 42, 61).

    `status` is free text because it mirrors the external Jira workflow state,
    which TestSentinel AI does not control and must not constrain.
    """

    __tablename__ = "jira_issues"

    jira_draft_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("jira_drafts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Denormalized link straight back to the failure, so navigating from a Jira
    # record to the originating failure never depends on the draft surviving
    # (docs/06_DATA_MODEL.md section 29).
    failure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("failures.id", ondelete="RESTRICT"),
        nullable=False,
    )

    external_issue_key: Mapped[str] = mapped_column(String(100), nullable=False)
    external_issue_id: Mapped[str | None] = mapped_column(String(100))
    jira_project: Mapped[str | None] = mapped_column(String(100))
    jira_url_reference: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str | None] = mapped_column(String(100))
    external_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    jira_draft: Mapped[JiraDraft] = relationship(back_populates="jira_issue")
    failure: Mapped[Failure] = relationship(back_populates="jira_issues")

    __table_args__ = (
        # One approved draft yields at most one issue - the duplicate-submission
        # guarantee (docs/12_JIRA INTEGRATION.md section 35).
        UniqueConstraint("jira_draft_id", name="uq_jira_issues_draft_id"),
        # Searchable by issue key (docs/11_FRONTEND_UI.md section 19).
        Index("ix_jira_issues_external_issue_key", "external_issue_key"),
        Index("ix_jira_issues_failure_id", "failure_id"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<JiraIssue {self.external_issue_key}>"
