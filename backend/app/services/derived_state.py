"""Derived state on Failure and TestRun.

Two columns on ``failures`` are denormalised caches of facts that live
elsewhere:

    failure_type      the classification the system currently stands behind
    analysis_status   how far AI analysis has got with this failure

docs/06_DATA_MODEL.md section 9.2 makes the first normative — "``failure_type``
should represent the system's classification only after analysis" — and
docs/10_API_SPECIFICATION.md section 16.1 makes both of them documented
filters on ``GET /failures``. Up to Phase 12 neither was ever written: every
row kept its default, so both filters were silently dead and the analytics
layer had to reconstruct the same facts from the underlying records.

WHY RECOMPUTE RATHER THAN PATCH
-------------------------------
Every function here recomputes derived state from the authoritative records
instead of incrementally adjusting it. That makes the write path idempotent
and self-healing: running it twice changes nothing, and running it after a
correction produces the corrected value. Incremental updates would drift the
moment one call site was missed, which is precisely how these columns came to
be wrong in the first place.

THE AUTHORITATIVE RECORDS ARE UNCHANGED
---------------------------------------
Nothing here alters an AIAnalysis, a HumanReview, or any evidence. Those
remain the source of truth (docs/06 section 56); these columns are a cache of
what they say, maintained so the documented filters work.

Reference: docs/06_DATA_MODEL.md sections 9.2, 16, 56
           docs/10_API_SPECIFICATION.md sections 8.1, 16.1
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AIAnalysis, Failure, TestExecution, TestRun
from app.db.models.enums import (
    AIAnalysisStatus,
    AnalysisStatus,
    FailureClassification,
    FailureType,
)

#: How one failure's analysis state maps onto the rollup enum the documented
#: filters use. Only the current analysis attempt counts: a superseded one
#: describes a question that has already been asked again.
_ANALYSIS_STATUS_FROM_ATTEMPT: dict[AIAnalysisStatus, AnalysisStatus] = {
    AIAnalysisStatus.PENDING: AnalysisStatus.PENDING,
    AIAnalysisStatus.RUNNING: AnalysisStatus.IN_PROGRESS,
    AIAnalysisStatus.COMPLETED: AnalysisStatus.COMPLETED,
    AIAnalysisStatus.FAILED: AnalysisStatus.FAILED,
    AIAnalysisStatus.INVALID_OUTPUT: AnalysisStatus.FAILED,
    # A cancelled attempt leaves no analysis standing, so the failure is back
    # to never having been analysed rather than having failed.
    AIAnalysisStatus.CANCELLED: AnalysisStatus.NOT_ANALYZED,
}


def effective_classification(
    analysis: AIAnalysis | None, review) -> FailureClassification | None:
    """The classification the product currently stands behind.

    The authority hierarchy of docs/06 section 56, in one place: a human
    decision is authoritative for the final call, and the current AI analysis
    is authoritative as a record of what the AI concluded.

    ``review`` is the review that currently stands — the most recent one, not
    the most recent one that happened to carry a classification. A REJECT
    deliberately records no classification, so the AI's conclusion stands
    again beneath it.
    """
    if review is not None and review.final_classification is not None:
        return review.final_classification
    return analysis.classification if analysis is not None else None


def sync_failure_derived_state(session: Session, failure: Failure) -> None:
    """Recompute ``failure_type`` and ``analysis_status`` for one failure.

    Reads the current analysis and the standing review, then writes what they
    imply. Safe to call after any event that could change either.
    """
    # Imported here: the review repository imports model modules that would
    # otherwise close an import cycle through this one.
    from app.repositories.analysis import get_current_analysis
    from app.repositories.review import latest_review

    analysis = get_current_analysis(session, failure.id)
    review = latest_review(session, failure.id)

    classification = effective_classification(analysis, review)
    failure.failure_type = (
        FailureType(classification.value)
        if classification is not None
        else FailureType.UNCLASSIFIED
    )

    failure.analysis_status = (
        _ANALYSIS_STATUS_FROM_ATTEMPT.get(analysis.status, AnalysisStatus.NOT_ANALYZED)
        if analysis is not None
        else AnalysisStatus.NOT_ANALYZED
    )

    session.flush()
    sync_run_analysis_status(session, failure)


def sync_run_analysis_status(session: Session, failure: Failure) -> None:
    """Roll one run's analysis state up from its failures.

    ``TestRun.analysis_status`` is a documented filter (docs/10 section 8.1)
    and is where PARTIALLY_COMPLETED earns its place in the enum: a run whose
    failures are only partly analysed is neither analysed nor unanalysed, and
    that is the state a QA lead needs to see.
    """
    run_id = session.execute(
        select(TestExecution.test_run_id).where(
            TestExecution.id == failure.test_execution_id
        )
    ).scalar_one_or_none()
    if run_id is None:  # pragma: no cover - a failure always has an execution
        return

    run = session.get(TestRun, run_id)
    if run is None:  # pragma: no cover - enforced by the foreign key
        return

    run.analysis_status = _rollup_for_run(session, run_id)
    session.flush()


def _rollup_for_run(session: Session, run_id: uuid.UUID) -> AnalysisStatus:
    """The run-level state implied by its failures' states."""
    statuses = list(
        session.execute(
            select(Failure.analysis_status)
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .where(TestExecution.test_run_id == run_id)
        )
        .scalars()
        .all()
    )

    if not statuses:
        # A run with no failures has nothing to analyse. Reporting COMPLETED
        # would claim an analysis that never happened.
        return AnalysisStatus.NOT_ANALYZED

    completed = sum(1 for status in statuses if status is AnalysisStatus.COMPLETED)
    if completed == len(statuses):
        return AnalysisStatus.COMPLETED
    if completed:
        return AnalysisStatus.PARTIALLY_COMPLETED
    if any(status is AnalysisStatus.FAILED for status in statuses):
        return AnalysisStatus.FAILED
    if any(status is AnalysisStatus.IN_PROGRESS for status in statuses):
        return AnalysisStatus.IN_PROGRESS
    if any(status is AnalysisStatus.PENDING for status in statuses):
        return AnalysisStatus.PENDING
    return AnalysisStatus.NOT_ANALYZED


__all__ = [
    "effective_classification",
    "sync_failure_derived_state",
    "sync_run_analysis_status",
]
