"""Long-lived entities that outlive any single test run.

TestSuite, TestCase and Environment describe *what* is tested and *where*.
They are deliberately separate from TestRun and TestExecution, which describe a
single occurrence: the same TestCase must be reused across every run in which
it appears, never duplicated (docs/06_DATA_MODEL.md sections 6.2, 7.3).

Reference: docs/06_DATA_MODEL.md sections 6, 7, 12
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import DemoDataMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.execution import TestExecution, TestRun
    from app.db.models.flakiness import FlakinessResult
    from app.db.models.review import QuarantineReview


class Environment(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """Where a test executed: environment, browser, OS, application build.

    Only values actually reported by the test source may be stored here. An
    absent value stays NULL rather than being filled with a guess
    (docs/06_DATA_MODEL.md section 12.2).
    """

    __tablename__ = "environments"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    environment_type: Mapped[str | None] = mapped_column(String(100))
    browser: Mapped[str | None] = mapped_column(String(100))
    browser_version: Mapped[str | None] = mapped_column(String(100))
    os: Mapped[str | None] = mapped_column(String(100))
    os_version: Mapped[str | None] = mapped_column(String(100))
    application_version: Mapped[str | None] = mapped_column(String(100))
    build_version: Mapped[str | None] = mapped_column(String(100))
    configuration_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    # Deterministic identity, derived by ingestion from the documented
    # attributes above so re-ingesting the same environment reuses this row
    # instead of accumulating near-duplicates
    # (docs/06_DATA_MODEL.md section 38). Nullable: an environment created by
    # any other means has no derived key, and PostgreSQL treats NULLs as
    # distinct under a UNIQUE constraint. See app/ingestion/environment.py for
    # exactly which fields participate.
    environment_key: Mapped[str | None] = mapped_column(String(64))

    test_suites: Mapped[list[TestSuite]] = relationship(back_populates="environment")
    test_runs: Mapped[list[TestRun]] = relationship(back_populates="environment")
    test_executions: Mapped[list[TestExecution]] = relationship(
        back_populates="environment"
    )

    __table_args__ = (
        UniqueConstraint("environment_key", name="uq_environments_key"),
        # Environment breakdowns are a documented flakiness view
        # (docs/08_FLAKINESS_ENGINE.md section 56).
        Index("ix_environments_name", "name"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Environment {self.name!r}>"


class TestSuite(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """A logical collection of automated tests.

    Suite-level health is a documented product view
    (docs/11_FRONTEND_UI.md section 36), so suites are first-class rather than
    a string on the test case.
    """

    __tablename__ = "test_suites"

    name: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # Always known: ingestion must positively detect the source format before
    # persisting anything (docs/09_INGESTION_AND_PARSING.md section 8).
    framework: Mapped[str] = mapped_column(String(100), nullable=False)
    owner: Mapped[str | None] = mapped_column(String(255))
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("environments.id", ondelete="RESTRICT")
    )

    environment: Mapped[Environment | None] = relationship(
        back_populates="test_suites"
    )
    test_cases: Mapped[list[TestCase]] = relationship(back_populates="suite")
    test_runs: Mapped[list[TestRun]] = relationship(back_populates="suite")

    __table_args__ = (
        # One suite per name within a framework: re-ingesting the same suite
        # must reuse the existing row.
        UniqueConstraint("name", "framework", name="uq_test_suites_name_framework"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<TestSuite {self.name!r} ({self.framework})>"


class TestCase(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """The logical automated test itself, independent of any execution.

    `stable_test_identifier` is the identity anchor: ingestion derives it from
    the strongest source information available and looks it up before creating
    anything, so the same logical test accumulates history instead of spawning
    a new row per run (docs/06_DATA_MODEL.md sections 7.3, 38).
    """

    __tablename__ = "test_cases"

    stable_test_identifier: Mapped[str] = mapped_column(String(1000), nullable=False)
    name: Mapped[str] = mapped_column(String(1000), nullable=False)
    suite_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("test_suites.id", ondelete="RESTRICT")
    )
    framework: Mapped[str] = mapped_column(String(100), nullable=False)
    test_path: Mapped[str | None] = mapped_column(String(2000))
    test_class: Mapped[str | None] = mapped_column(String(1000))
    test_method: Mapped[str | None] = mapped_column(String(1000))
    # Free text rather than an enum: the documentation names the field but does
    # not enumerate it, and constraining it would limit future parsers.
    automation_type: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)

    suite: Mapped[TestSuite | None] = relationship(back_populates="test_cases")
    executions: Mapped[list[TestExecution]] = relationship(
        back_populates="test_case", order_by="TestExecution.executed_at"
    )
    flakiness_results: Mapped[list[FlakinessResult]] = relationship(
        back_populates="test_case"
    )
    quarantine_reviews: Mapped[list[QuarantineReview]] = relationship(
        back_populates="test_case"
    )

    __table_args__ = (
        # The duplicate-prevention guarantee for test identity.
        UniqueConstraint(
            "stable_test_identifier", name="uq_test_cases_stable_test_identifier"
        ),
        Index("ix_test_cases_suite_id", "suite_id"),
        # Supports test-name search (docs/11_FRONTEND_UI.md section 19).
        Index("ix_test_cases_name", "name"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<TestCase {self.name!r}>"
