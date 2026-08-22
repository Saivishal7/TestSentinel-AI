"""Normalized failure patterns and groupings.

Both entities here are DERIVED. Neither asserts a root cause:

* FailureSignature is a normalized similarity pattern
  (docs/06_DATA_MODEL.md section 13.3).
* FailureCluster is a group of similar failures - a "potential common failure
  pattern", never a confirmed common root cause (section 14.3).

The extraction and clustering algorithms belong to Phase 8; this module only
provides the persistence they will write into.

Reference: docs/06_DATA_MODEL.md sections 13, 14
           docs/05_SYSTEM_ARCHITECTURE.md sections 19, 20
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import DemoDataMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.enums import FailureClusterStatus
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.failure import Failure


class FailureSignature(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """A normalized, recurring failure pattern.

    `signature_key` is the deterministic identity: two failures that normalize
    to the same key share one signature row, which is how recurrence is
    recognised across runs and tests.
    """

    __tablename__ = "failure_signatures"

    signature_key: Mapped[str] = mapped_column(String(1000), nullable=False)

    # Attributes a signature may normalize over. All optional - a signature is
    # built from whatever the evidence actually contained.
    exception_type: Mapped[str | None] = mapped_column(String(500))
    normalized_error_pattern: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    endpoint: Mapped[str | None] = mapped_column(String(1000))
    application_component: Mapped[str | None] = mapped_column(String(500))
    locator: Mapped[str | None] = mapped_column(String(1000))
    assertion_pattern: Mapped[str | None] = mapped_column(Text)
    timeout_pattern: Mapped[str | None] = mapped_column(String(500))
    environment_indicators: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    failures: Mapped[list[Failure]] = relationship(back_populates="signature")
    representative_for: Mapped[list[FailureCluster]] = relationship(
        back_populates="representative_signature"
    )

    __table_args__ = (
        UniqueConstraint("signature_key", name="uq_failure_signatures_key"),
        Index("ix_failure_signatures_exception_type", "exception_type"),
        Index("ix_failure_signatures_http_status", "http_status"),
        Index("ix_failure_signatures_component", "application_component"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<FailureSignature {self.signature_key!r}>"


class FailureCluster(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """A group of failures that appear similar.

    The counters are denormalized because the documentation lists them as
    cluster attributes (docs/06_DATA_MODEL.md section 14.2) and the cluster
    views display them directly. They are derived values, recomputed by the
    clustering service, never a substitute for the underlying failures.
    """

    __tablename__ = "failure_clusters"

    name: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    representative_signature_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("failure_signatures.id", ondelete="SET NULL")
    )

    # Strength of similarity within the cluster, 0-1. Not a confidence in any
    # root cause.
    similarity_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    affected_test_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    affected_suite_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    status: Mapped[FailureClusterStatus] = mapped_column(
        nullable=False, default=FailureClusterStatus.ACTIVE
    )

    representative_signature: Mapped[FailureSignature | None] = relationship(
        back_populates="representative_for"
    )
    failures: Mapped[list[Failure]] = relationship(back_populates="cluster")

    __table_args__ = (
        CheckConstraint(
            "similarity_score IS NULL "
            "OR (similarity_score >= 0 AND similarity_score <= 1)",
            name="ck_failure_clusters_similarity_range",
        ),
        CheckConstraint(
            "occurrence_count >= 0 AND affected_test_count >= 0 "
            "AND affected_suite_count >= 0",
            name="ck_failure_clusters_counts_positive",
        ),
        Index("ix_failure_clusters_status", "status"),
        # Every failure assigned a pattern looks up the cluster representing
        # its signature, so this FK is on the hot path of ingestion rather
        # than only of reporting.
        Index(
            "ix_failure_clusters_representative_signature_id",
            "representative_signature_id",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<FailureCluster {self.name!r} occurrences={self.occurrence_count}>"
