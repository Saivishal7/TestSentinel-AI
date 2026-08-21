"""Persisted flakiness results.

Storage only. The transition-based formula, the level thresholds, the recent
window and the trend rules all belong to the flakiness engine in Phase 6
(docs/08_FLAKINESS_ENGINE.md sections 7, 10, 14, 15, 35). Nothing in this
module computes or implies any of them.

Results are kept as history rather than a single mutable row per test: trend
analysis compares a test's stability across periods, which requires prior
values to still exist (section 61). The current result is flagged, guarded by a
partial unique index.

Every column here is DERIVED. The authoritative source stays the TestExecution
rows the numbers were computed from, so any result can be recomputed and
audited (section 69).

Reference: docs/08_FLAKINESS_ENGINE.md sections 37, 38, 61, 65, 69, 70
           docs/06_DATA_MODEL.md section 34
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import CreatedAtMixin, DemoDataMixin, UUIDPrimaryKeyMixin
from app.db.models.enums import FlakinessLevel, FlakinessTrend
from app.db.session import Base

if TYPE_CHECKING:
    from app.db.models.organization import TestCase


class FlakinessResult(UUIDPrimaryKeyMixin, CreatedAtMixin, DemoDataMixin, Base):
    """One computed flakiness assessment for one TestCase at one point in time.

    Failure rate and flakiness score are stored as separate columns because
    they measure different things and must never be conflated: a test that
    fails every time has a 100% failure rate and 0% flakiness
    (docs/08_FLAKINESS_ENGINE.md sections 9, 19, 33).

    The counts that produced the score are stored alongside it so the result
    stays explainable rather than being an unexplained number.
    """

    __tablename__ = "flakiness_results"

    test_case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("test_cases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    # -- Long-term window ------------------------------------------------
    total_valid_executions: Mapped[int] = mapped_column(Integer, nullable=False)
    passed_executions: Mapped[int] = mapped_column(Integer, nullable=False)
    failed_executions: Mapped[int] = mapped_column(Integer, nullable=False)
    transition_count: Mapped[int] = mapped_column(Integer, nullable=False)
    possible_transitions: Mapped[int] = mapped_column(Integer, nullable=False)
    failure_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    flakiness_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    flakiness_level: Mapped[FlakinessLevel] = mapped_column(nullable=False)

    # -- Recent window ---------------------------------------------------
    recent_execution_count: Mapped[int | None] = mapped_column(Integer)
    recent_transition_count: Mapped[int | None] = mapped_column(Integer)
    recent_flakiness_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))

    trend: Mapped[FlakinessTrend] = mapped_column(
        nullable=False, default=FlakinessTrend.INSUFFICIENT_DATA
    )

    # Which version of the calculation produced this row, so historical
    # results stay interpretable when the methodology changes
    # (docs/08_FLAKINESS_ENGINE.md sections 37, 70).
    calculation_version: Mapped[str] = mapped_column(String(20), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    test_case: Mapped[TestCase] = relationship(back_populates="flakiness_results")

    __table_args__ = (
        Index(
            "uq_flakiness_results_one_current_per_case",
            "test_case_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        # Trend history for a test, most recent first.
        Index(
            "ix_flakiness_results_case_calculated_at",
            "test_case_id",
            "calculated_at",
        ),
        Index("ix_flakiness_results_level", "flakiness_level"),
        # Universal invariants only. The relationship between transitions and
        # execution count is part of the formula and is Phase 6's to enforce.
        CheckConstraint(
            "total_valid_executions >= 0 AND passed_executions >= 0 "
            "AND failed_executions >= 0 AND transition_count >= 0 "
            "AND possible_transitions >= 0",
            name="ck_flakiness_results_counts_positive",
        ),
        CheckConstraint(
            "flakiness_score IS NULL "
            "OR (flakiness_score >= 0 AND flakiness_score <= 100)",
            name="ck_flakiness_results_score_range",
        ),
        CheckConstraint(
            "failure_rate IS NULL OR (failure_rate >= 0 AND failure_rate <= 100)",
            name="ck_flakiness_results_failure_rate_range",
        ),
        CheckConstraint(
            "recent_flakiness_score IS NULL "
            "OR (recent_flakiness_score >= 0 AND recent_flakiness_score <= 100)",
            name="ck_flakiness_results_recent_score_range",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"<FlakinessResult {self.flakiness_level} "
            f"score={self.flakiness_score} case={self.test_case_id}>"
        )
