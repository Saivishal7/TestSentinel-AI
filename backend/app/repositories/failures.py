"""Queries over failures.

THE DOCUMENTED FILTER SET
-------------------------
docs/10_API_SPECIFICATION.md section 16.1 and docs/11_FRONTEND_UI.md section
18 both enumerate the filters this list must support. Phase 3 implemented the
plain predicates on the failure and its execution chain and deferred the rest
to the phases that create the data they read. Those phases have since landed -
flakiness in Phase 6, signatures and clusters in Phase 8, analyses in Phase 7,
reviews in Phase 9, Jira drafts in Phase 10 - so Phase 13 completes the set.
Every documented filter is now answered by a real predicate; none is accepted
and silently ignored.

The four that reach outside the failure row do so through a correlated
EXISTS or a one-row-per-failure subquery rather than a join, so a failure is
never duplicated in the page by a record it happens to have several of.

Reference: docs/10_API_SPECIFICATION.md sections 16, 17
           docs/11_FRONTEND_UI.md section 18
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Select, exists, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    AIAnalysis,
    AnalysisStatus,
    Failure,
    FailureType,
    FlakinessLevel,
    FlakinessResult,
    HumanReview,
    JiraDraft,
    JiraStatusFilter,
    ReviewStatusFilter,
    TestCase,
    TestExecution,
    TestRun,
)
from app.repositories.base import apply_search, paginate
from app.schemas.common import Page


def _base_statement() -> Select:
    # The failure list shows the test and run a failure came from, so the
    # chain is loaded eagerly rather than lazily per row.
    return select(Failure).options(
        joinedload(Failure.test_execution).joinedload(TestExecution.test_case),
        joinedload(Failure.test_execution).joinedload(TestExecution.test_run),
    )


def _standing_review_decision():
    """The decision on the review that currently stands for a failure.

    A correlated one-row subquery, not a join: a failure with three reviews
    must appear once in the page, under its latest decision. The ordering is
    the same rule as ``review_repo.latest_review`` and the analytics
    ``latest_review_subquery`` - one definition of "current", three
    expressions of it. NULL means no review was ever recorded.
    """
    return (
        select(HumanReview.decision)
        .where(HumanReview.failure_id == Failure.id)
        .order_by(HumanReview.created_at.desc(), HumanReview.id.desc())
        .limit(1)
        .correlate(Failure)
        .scalar_subquery()
    )


def _current_confidence_score():
    """The confidence carried by the current AI analysis, or NULL.

    NULL for a failure never analysed and for one whose current analysis did
    not complete - neither produced a confidence, so neither can satisfy a
    confidence range. Excluding them is the honest answer, not a gap.
    """
    return (
        select(AIAnalysis.confidence_score)
        .where(
            AIAnalysis.failure_id == Failure.id,
            AIAnalysis.is_current.is_(True),
        )
        .limit(1)
        .correlate(Failure)
        .scalar_subquery()
    )


def _current_flakiness_level():
    """The persisted flakiness level of the failure's test case, or NULL.

    Read from the current FlakinessResult. Nothing is recomputed here: the
    flakiness engine owns that number (docs/08 section 47).
    """
    return (
        select(FlakinessResult.flakiness_level)
        .where(
            FlakinessResult.test_case_id == TestExecution.test_case_id,
            FlakinessResult.is_current.is_(True),
        )
        .limit(1)
        .correlate(TestExecution)
        .scalar_subquery()
    )


def list_failures(
    session: Session,
    *,
    page: int,
    page_size: int,
    classification: FailureType | None = None,
    analysis_status: AnalysisStatus | None = None,
    review_status: ReviewStatusFilter | None = None,
    jira_status: JiraStatusFilter | None = None,
    confidence_min: int | None = None,
    confidence_max: int | None = None,
    flakiness_level: FlakinessLevel | None = None,
    failure_signature_id: uuid.UUID | None = None,
    cluster_id: uuid.UUID | None = None,
    test_case_id: uuid.UUID | None = None,
    test_run_id: uuid.UUID | None = None,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
) -> Page:
    """Most recent failures first, filtered by the supplied criteria."""
    statement = _base_statement()
    needs_execution_join = any(
        value is not None
        for value in (
            test_case_id,
            test_run_id,
            suite_id,
            framework,
            # The flakiness of a failure is a property of its test case, so
            # reaching it means going through the execution.
            flakiness_level,
        )
    )
    if needs_execution_join:
        statement = statement.join(
            TestExecution, Failure.test_execution_id == TestExecution.id
        )

    if classification is not None:
        statement = statement.where(Failure.failure_type == classification)
    if analysis_status is not None:
        statement = statement.where(Failure.analysis_status == analysis_status)
    if review_status is not None:
        standing = _standing_review_decision()
        statement = statement.where(
            standing.is_(None)
            if review_status is ReviewStatusFilter.NOT_REVIEWED
            else standing == review_status.value
        )
    if jira_status is not None:
        # EXISTS, not "the latest draft". A failure whose first draft was
        # rejected and whose second was submitted genuinely has both facts in
        # its Jira history, and a reviewer filtering for either should find
        # it. A review, by contrast, supersedes - hence the different shape
        # above.
        has_draft_in_state = exists(
            select(JiraDraft.id).where(
                JiraDraft.failure_id == Failure.id,
                JiraDraft.status == jira_status.value,
            )
        )
        any_draft = exists(
            select(JiraDraft.id).where(JiraDraft.failure_id == Failure.id)
        )
        statement = statement.where(
            ~any_draft
            if jira_status is JiraStatusFilter.NOT_DRAFTED
            else has_draft_in_state
        )
    if confidence_min is not None:
        statement = statement.where(_current_confidence_score() >= confidence_min)
    if confidence_max is not None:
        statement = statement.where(_current_confidence_score() <= confidence_max)
    if flakiness_level is not None:
        statement = statement.where(_current_flakiness_level() == flakiness_level.value)
    if failure_signature_id is not None:
        statement = statement.where(
            Failure.failure_signature_id == failure_signature_id
        )
    if cluster_id is not None:
        # The documented filter is named `cluster_id`; the column it reads is
        # `failure_cluster_id` (docs/06 section 9.2).
        statement = statement.where(Failure.failure_cluster_id == cluster_id)
    if test_case_id is not None:
        statement = statement.where(TestExecution.test_case_id == test_case_id)
    if test_run_id is not None:
        statement = statement.where(TestExecution.test_run_id == test_run_id)
    if suite_id is not None:
        statement = statement.join(
            TestCase, TestExecution.test_case_id == TestCase.id
        ).where(TestCase.suite_id == suite_id)
    if framework is not None:
        statement = statement.join(
            TestRun, TestExecution.test_run_id == TestRun.id
        ).where(TestRun.framework == framework)
    if date_from is not None:
        statement = statement.where(Failure.created_at >= date_from)
    if date_to is not None:
        statement = statement.where(Failure.created_at <= date_to)

    statement = apply_search(
        statement,
        search,
        [
            Failure.raw_error_message,
            Failure.normalized_error_message,
            Failure.exception_type,
        ],
    )
    statement = statement.order_by(Failure.created_at.desc(), Failure.id.desc())

    return paginate(session, statement, page=page, page_size=page_size)


def get_failure(session: Session, failure_id: uuid.UUID) -> Failure | None:
    statement = _base_statement().where(Failure.id == failure_id)
    return session.execute(statement).unique().scalar_one_or_none()
