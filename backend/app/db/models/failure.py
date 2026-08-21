"""Failure records and the evidence attached to them.

A Failure never exists on its own: it always points back at the TestExecution
that produced it, so no analysis can ever be performed on detached data
(docs/06_DATA_MODEL.md section 9.1; docs/05_SYSTEM_ARCHITECTURE.md section 10).

Evidence is a first-class entity rather than a set of columns, because the
product must be able to show a user exactly which artifacts existed, which did
not, and which the AI actually used.

Reference: docs/06_DATA_MODEL.md sections 9, 10, 11, 35, 37, 51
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
    AnalysisStatus,
    EvidenceType,
    FailureStatus,
    FailureType,
    PriorityLevel,
)
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.analysis import AIAnalysis, Recommendation
    from app.db.models.execution import TestExecution
    from app.db.models.jira import JiraDraft, JiraIssue
    from app.db.models.patterns import FailureCluster, FailureSignature
    from app.db.models.review import HumanFeedback, HumanReview


class Failure(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """Failure information for one failed TestExecution.

    Mixes source and derived columns deliberately, and labels which is which:

    * SOURCE  - raw_error_message, stack_trace, failure_timestamp. Copied from
                the execution and never rewritten by analysis.
    * DERIVED - normalized_error_message, exception_type, failure_type,
                severity, signature and cluster links.

    `failure_type` is the current effective classification, denormalized here
    so the failure list can be filtered and counted efficiently
    (docs/11_FRONTEND_UI.md section 18). The authoritative records remain
    AIAnalysis.classification and HumanReview.final_classification.
    """

    __tablename__ = "failures"

    # One failure per failed execution.
    test_execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("test_executions.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # -- SOURCE data, preserved verbatim ---------------------------------
    raw_error_message: Mapped[str | None] = mapped_column(Text)
    stack_trace: Mapped[str | None] = mapped_column(Text)
    failure_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # -- DERIVED data ----------------------------------------------------
    normalized_error_message: Mapped[str | None] = mapped_column(Text)
    exception_type: Mapped[str | None] = mapped_column(String(500))
    failure_type: Mapped[FailureType] = mapped_column(
        nullable=False, default=FailureType.UNCLASSIFIED
    )
    failure_status: Mapped[FailureStatus] = mapped_column(
        nullable=False, default=FailureStatus.INGESTED
    )
    analysis_status: Mapped[AnalysisStatus] = mapped_column(
        nullable=False, default=AnalysisStatus.NOT_ANALYZED
    )
    severity: Mapped[PriorityLevel | None] = mapped_column()

    # Derived groupings. SET NULL on delete: losing a grouping must never
    # destroy the failure itself (docs/06_DATA_MODEL.md section 39.17).
    failure_signature_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("failure_signatures.id", ondelete="SET NULL")
    )
    failure_cluster_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("failure_clusters.id", ondelete="SET NULL")
    )

    test_execution: Mapped[TestExecution] = relationship(back_populates="failure")
    evidence: Mapped[list[Evidence]] = relationship(back_populates="failure")
    signature: Mapped[FailureSignature | None] = relationship(
        back_populates="failures"
    )
    cluster: Mapped[FailureCluster | None] = relationship(back_populates="failures")
    analyses: Mapped[list[AIAnalysis]] = relationship(
        back_populates="failure", order_by="AIAnalysis.analysis_version"
    )
    recommendations: Mapped[list[Recommendation]] = relationship(
        back_populates="failure"
    )
    human_reviews: Mapped[list[HumanReview]] = relationship(back_populates="failure")
    human_feedback: Mapped[list[HumanFeedback]] = relationship(
        back_populates="failure"
    )
    jira_drafts: Mapped[list[JiraDraft]] = relationship(back_populates="failure")
    jira_issues: Mapped[list[JiraIssue]] = relationship(back_populates="failure")

    __table_args__ = (
        UniqueConstraint(
            "test_execution_id", name="uq_failures_test_execution_id"
        ),
        Index("ix_failures_failure_type", "failure_type"),
        Index("ix_failures_analysis_status", "analysis_status"),
        Index("ix_failures_created_at", "created_at"),
        Index("ix_failures_signature_id", "failure_signature_id"),
        Index("ix_failures_cluster_id", "failure_cluster_id"),
    )

    @property
    def test_case(self):
        """The TestCase this failure came from, via its execution.

        Read-only accessor, not a mapped relationship. The failure list and
        detail views both label a failure with its test, and the link is
        always one hop through TestExecution.
        """
        return self.test_execution.test_case if self.test_execution else None

    @property
    def test_run(self):
        """The TestRun this failure came from, via its execution."""
        return self.test_execution.test_run if self.test_execution else None

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Failure {self.failure_type} execution={self.test_execution_id}>"


class Evidence(UUIDPrimaryKeyMixin, CreatedAtMixin, DemoDataMixin, Base):
    """One artifact supporting a failure investigation.

    Anchored to the TestExecution, because evidence can exist for an execution
    that did not fail. `failure_id` is set as well whenever the evidence
    belongs to a failure.

    Absence is representable: `is_available = False` records that an artifact
    the source referenced could not be captured. What must never happen is a
    row with invented content standing in for a real artifact
    (docs/06_DATA_MODEL.md sections 11.4, 51).
    """

    __tablename__ = "evidence"

    test_execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("test_executions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    failure_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("failures.id", ondelete="RESTRICT")
    )

    evidence_type: Mapped[EvidenceType] = mapped_column(nullable=False)
    # Where this artifact came from, e.g. the report element or file it was
    # read from.
    source: Mapped[str | None] = mapped_column(String(500))

    # Small artifacts inline; large ones (screenshots, full logs) live in
    # artifact storage and are referenced
    # (docs/09_INGESTION_AND_PARSING.md section 50).
    content: Mapped[str | None] = mapped_column(Text)
    file_reference: Mapped[str | None] = mapped_column(String(1000))
    content_size_bytes: Mapped[int | None] = mapped_column(Integer)
    mime_type: Mapped[str | None] = mapped_column(String(255))

    is_available: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    evidence_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    test_execution: Mapped[TestExecution] = relationship(back_populates="evidence")
    failure: Mapped[Failure | None] = relationship(back_populates="evidence")

    __table_args__ = (
        # Available evidence must actually carry something. This is the
        # database-level guard against placeholder artifacts.
        CheckConstraint(
            "is_available = false OR content IS NOT NULL "
            "OR file_reference IS NOT NULL",
            name="ck_evidence_available_has_content",
        ),
        CheckConstraint(
            "content_size_bytes IS NULL OR content_size_bytes >= 0",
            name="ck_evidence_size_positive",
        ),
        Index("ix_evidence_failure_type", "failure_id", "evidence_type"),
        Index("ix_evidence_test_execution_id", "test_execution_id"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Evidence {self.evidence_type} available={self.is_available}>"
