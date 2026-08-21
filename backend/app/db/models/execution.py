"""One ingested test run and the executions it contains.

TestExecution is the primary historical unit: every pass/fail sequence the
product reasons about is reconstructed from these rows, never from a stored
summary (docs/06_DATA_MODEL.md sections 8.1, 33).

Everything on these two tables is SOURCE data - what the test system actually
reported. The single exception is `executed_at`, which is a normalized
ordering timestamp and is documented as such below.

Reference: docs/06_DATA_MODEL.md sections 5, 8, 33, 38
           docs/08_FLAKINESS_ENGINE.md sections 53, 54, 55
           docs/09_INGESTION_AND_PARSING.md sections 12, 14, 36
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
    AnalysisStatus,
    ExecutionStatus,
    IngestionStatus,
    TestRunStatus,
)
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.failure import Evidence, Failure
    from app.db.models.organization import Environment, TestCase, TestSuite


class TestRun(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """One imported automated test execution run.

    Source metadata (which file, which parser, which detected format) is kept
    so the system can always answer how a record entered TestSentinel AI
    (docs/09_INGESTION_AND_PARSING.md sections 36, 51).
    """

    __tablename__ = "test_runs"

    # -- Identity from the source system --------------------------------
    external_run_id: Mapped[str | None] = mapped_column(String(500))
    name: Mapped[str | None] = mapped_column(String(500))
    suite_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("test_suites.id", ondelete="RESTRICT")
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("environments.id", ondelete="RESTRICT")
    )
    framework: Mapped[str] = mapped_column(String(100), nullable=False)
    source_format: Mapped[str] = mapped_column(String(100), nullable=False)

    # -- Lifecycle -------------------------------------------------------
    status: Mapped[TestRunStatus] = mapped_column(
        nullable=False, default=TestRunStatus.INGESTED
    )
    ingestion_status: Mapped[IngestionStatus] = mapped_column(
        nullable=False, default=IngestionStatus.UPLOADED
    )
    analysis_status: Mapped[AnalysisStatus] = mapped_column(
        nullable=False, default=AnalysisStatus.NOT_ANALYZED
    )

    # -- Timing reported by the source ----------------------------------
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    # -- Counts reported by the source ----------------------------------
    total_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # -- Provenance ------------------------------------------------------
    source_file_name: Mapped[str | None] = mapped_column(String(500))
    # Reference into artifact storage, never the file contents themselves
    # (docs/09_INGESTION_AND_PARSING.md section 50).
    source_file_reference: Mapped[str | None] = mapped_column(String(1000))
    parser_version: Mapped[str | None] = mapped_column(String(50))
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ingestion_error: Mapped[str | None] = mapped_column(Text)

    suite: Mapped[TestSuite | None] = relationship(back_populates="test_runs")
    environment: Mapped[Environment | None] = relationship(back_populates="test_runs")
    executions: Mapped[list[TestExecution]] = relationship(
        back_populates="test_run", order_by="TestExecution.sequence_index"
    )

    __table_args__ = (
        # Duplicate-run detection where the source provides a stable id
        # (docs/09_INGESTION_AND_PARSING.md section 32). Partial, because runs
        # without an external id must remain freely insertable.
        Index(
            "uq_test_runs_framework_external_run_id",
            "framework",
            "external_run_id",
            unique=True,
            postgresql_where=text("external_run_id IS NOT NULL"),
        ),
        Index("ix_test_runs_started_at", "started_at"),
        Index("ix_test_runs_suite_id", "suite_id"),
        Index("ix_test_runs_status", "status"),
        Index("ix_test_runs_analysis_status", "analysis_status"),
        CheckConstraint("total_tests >= 0", name="ck_test_runs_total_tests_positive"),
        CheckConstraint("passed_tests >= 0", name="ck_test_runs_passed_positive"),
        CheckConstraint("failed_tests >= 0", name="ck_test_runs_failed_positive"),
        CheckConstraint("skipped_tests >= 0", name="ck_test_runs_skipped_positive"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<TestRun {self.name or self.external_run_id or self.id}>"


class TestExecution(UUIDPrimaryKeyMixin, CreatedAtMixin, DemoDataMixin, Base):
    """One execution of one TestCase inside one TestRun.

    Passed executions are persisted exactly like failed ones: history,
    flakiness and pass-rate all depend on them
    (docs/09_INGESTION_AND_PARSING.md section 16).
    """

    __tablename__ = "test_executions"

    test_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("test_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    test_case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("test_cases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("environments.id", ondelete="RESTRICT")
    )

    status: Mapped[ExecutionStatus] = mapped_column(nullable=False)

    # DERIVED: normalized ordering timestamp, always present. Ingestion sets it
    # from the best available source value. Historical sequences and flakiness
    # transitions order by this column, never by insertion order
    # (docs/08_FLAKINESS_ENGINE.md section 54).
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Position within the run as the source reported it. Acts as the
    # deterministic tie-breaker for identical timestamps
    # (docs/08_FLAKINESS_ENGINE.md section 55).
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # -- Source timing ---------------------------------------------------
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    # -- Source diagnostics ---------------------------------------------
    # Preserved verbatim. Normalized forms live on Failure; these are never
    # overwritten by analysis (docs/06_DATA_MODEL.md section 35).
    error_message: Mapped[str | None] = mapped_column(Text)
    stack_trace: Mapped[str | None] = mapped_column(Text)
    stdout: Mapped[str | None] = mapped_column(Text)
    stderr: Mapped[str | None] = mapped_column(Text)
    execution_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    external_execution_id: Mapped[str | None] = mapped_column(String(500))

    test_run: Mapped[TestRun] = relationship(back_populates="executions")
    test_case: Mapped[TestCase] = relationship(back_populates="executions")
    environment: Mapped[Environment | None] = relationship(
        back_populates="test_executions"
    )
    failure: Mapped[Failure | None] = relationship(
        back_populates="test_execution", uselist=False
    )
    evidence: Mapped[list[Evidence]] = relationship(back_populates="test_execution")

    __table_args__ = (
        # The same test may legitimately execute more than once in a run
        # (retries, parameterised repeats) - those get distinct sequence
        # indices. What this forbids is ingesting the same slot twice
        # (docs/09_INGESTION_AND_PARSING.md section 33).
        UniqueConstraint(
            "test_run_id",
            "test_case_id",
            "sequence_index",
            name="uq_test_executions_run_case_sequence",
        ),
        Index(
            "uq_test_executions_external_execution_id",
            "external_execution_id",
            unique=True,
            postgresql_where=text("external_execution_id IS NOT NULL"),
        ),
        # The primary historical / flakiness access path.
        Index(
            "ix_test_executions_case_executed_at",
            "test_case_id",
            "executed_at",
            "sequence_index",
        ),
        # Run detail and failure-only filtering.
        Index("ix_test_executions_run_status", "test_run_id", "status"),
        CheckConstraint(
            "sequence_index >= 0", name="ck_test_executions_sequence_positive"
        ),
    )

    @property
    def has_failure(self) -> bool:
        """Whether a Failure record exists for this execution.

        Read-only convenience over the existing relationship, used by the API
        schema. Callers that use it should eager-load ``failure`` to avoid a
        query per row.
        """
        return self.failure is not None

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<TestExecution {self.status} case={self.test_case_id}>"
