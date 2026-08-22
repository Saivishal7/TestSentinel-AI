"""Persistence for human decisions.

Three tables, one shared property: **nothing here updates a decision that has
already been made.**

* ``HumanReview`` and ``HumanFeedback`` are append-only. A reviewer who
  changes their mind writes a new row; the earlier one stays readable, which
  is what makes the decision history an audit trail rather than a current
  value (docs/06_DATA_MODEL.md sections 22, 55).
* ``QuarantineReview`` is the one row that transitions, and it transitions
  exactly once - from RECOMMENDED to a decided state. The service refuses a
  second decision, so the first can never be overwritten either
  (docs/06_DATA_MODEL.md section 24.2; docs/10_API_SPECIFICATION.md
  section 35).

No function in this module writes to a Failure's source columns, to an
AIAnalysis, or to Evidence.

Reference: docs/06_DATA_MODEL.md sections 21, 22, 23, 24, 25, 39, 55
           docs/10_API_SPECIFICATION.md sections 27, 28, 34, 35
"""

from __future__ import annotations

import uuid

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import (
    AIAnalysis,
    Evidence,
    Failure,
    FlakinessResult,
    HumanFeedback,
    HumanReview,
    QuarantineReview,
    QuarantineReviewStatus,
    Recommendation,
    RecommendationType,
    TestCase,
    TestExecution,
)
from app.repositories.base import paginate
from app.schemas.common import Page

# ---------------------------------------------------------------------------
# Failures under review
# ---------------------------------------------------------------------------


def get_failure_for_review(session: Session, failure_id: uuid.UUID) -> Failure | None:
    """Load a failure with everything the review context needs.

    One statement with eager loads rather than a query per section: the
    review view reads the failure, its execution, test case, suite, run,
    evidence, signature and cluster, and a per-relationship lazy load would
    turn one page into a dozen round trips
    (docs/10_API_SPECIFICATION.md section 62).
    """
    statement = (
        select(Failure)
        .options(
            selectinload(Failure.evidence),
            joinedload(Failure.signature),
            joinedload(Failure.cluster),
            joinedload(Failure.test_execution).joinedload(TestExecution.test_run),
            joinedload(Failure.test_execution).joinedload(TestExecution.environment),
            joinedload(Failure.test_execution)
            .joinedload(TestExecution.test_case)
            .joinedload(TestCase.suite),
        )
        .where(Failure.id == failure_id)
    )
    return session.execute(statement).unique().scalar_one_or_none()


def evidence_for_failure(session: Session, failure_id: uuid.UUID) -> list[Evidence]:
    """Evidence rows attached to a failure, in a stable order.

    Identifiers and availability only - reading an artifact's content is the
    job of the evidence endpoints in docs/10 sections 18 and 19, which are
    not built. Nothing here substitutes for them.
    """
    return list(
        session.execute(
            select(Evidence)
            .where(Evidence.failure_id == failure_id)
            .order_by(Evidence.evidence_type, Evidence.created_at, Evidence.id)
        )
        .scalars()
        .all()
    )


# ---------------------------------------------------------------------------
# Human reviews
# ---------------------------------------------------------------------------


def _review_statement() -> Select:
    return select(HumanReview).options(joinedload(HumanReview.analysis))


def get_review(session: Session, review_id: uuid.UUID) -> HumanReview | None:
    return (
        session.execute(_review_statement().where(HumanReview.id == review_id))
        .unique()
        .scalar_one_or_none()
    )


def list_reviews(session: Session, failure_id: uuid.UUID) -> list[HumanReview]:
    """Every review recorded against a failure, newest first.

    Superseded decisions are returned too. A reviewer who moved from
    GENUINE_FUNCTIONAL_DEFECT to TEST_SCRIPT_ISSUE leaves both rows here, so
    the change itself is visible (docs/06_DATA_MODEL.md section 55).

    Ordered by ``created_at``, which the service assigns per decision rather
    than letting it default to PostgreSQL's transaction-scoped ``now()``. The
    primary key is a final tie-breaker so the order is always total, but it
    never decides which decision stands.
    """
    return list(
        session.execute(
            _review_statement()
            .where(HumanReview.failure_id == failure_id)
            .order_by(HumanReview.created_at.desc(), HumanReview.id.desc())
        )
        .unique()
        .scalars()
        .all()
    )


def latest_review(session: Session, failure_id: uuid.UUID) -> HumanReview | None:
    """The review that currently stands for a failure.

    "Current" is the most recent row, never a flag: making it a flag would
    require updating an older decision, and human decisions are not edited.
    """
    return (
        session.execute(
            _review_statement()
            .where(HumanReview.failure_id == failure_id)
            .order_by(HumanReview.created_at.desc(), HumanReview.id.desc())
            .limit(1)
        )
        .unique()
        .scalar_one_or_none()
    )


def insert_review(session: Session, review: HumanReview) -> HumanReview:
    """Insert a decision and read back its server-evaluated timestamp.

    ``created_at`` is sent as ``clock_timestamp()``, so until it is refreshed
    the attribute holds a SQL expression rather than a datetime. Refreshing
    also means the value returned to the caller is the one actually stored.
    """
    session.add(review)
    session.flush()
    session.refresh(review, ["created_at", "updated_at"])
    return review


def get_analysis(session: Session, analysis_id: uuid.UUID) -> AIAnalysis | None:
    return session.get(AIAnalysis, analysis_id)


def get_current_analysis(session: Session, failure_id: uuid.UUID) -> AIAnalysis | None:
    return (
        session.execute(
            select(AIAnalysis).where(
                AIAnalysis.failure_id == failure_id,
                AIAnalysis.is_current.is_(True),
            )
        )
        .unique()
        .scalar_one_or_none()
    )


# ---------------------------------------------------------------------------
# Human feedback
# ---------------------------------------------------------------------------


def list_feedback(session: Session, analysis_id: uuid.UUID) -> list[HumanFeedback]:
    """Feedback recorded against one analysis version, newest first."""
    return list(
        session.execute(
            select(HumanFeedback)
            .where(HumanFeedback.analysis_id == analysis_id)
            .order_by(HumanFeedback.created_at.desc(), HumanFeedback.id.desc())
        )
        .scalars()
        .all()
    )


def list_feedback_for_failure(
    session: Session, failure_id: uuid.UUID
) -> list[HumanFeedback]:
    """Feedback across every analysis version of one failure, newest first."""
    return list(
        session.execute(
            select(HumanFeedback)
            .where(HumanFeedback.failure_id == failure_id)
            .order_by(HumanFeedback.created_at.desc(), HumanFeedback.id.desc())
        )
        .scalars()
        .all()
    )


def insert_feedback(session: Session, feedback: HumanFeedback) -> HumanFeedback:
    """Insert feedback and read back its server-evaluated timestamp."""
    session.add(feedback)
    session.flush()
    session.refresh(feedback, ["created_at"])
    return feedback


# ---------------------------------------------------------------------------
# Flakiness context
# ---------------------------------------------------------------------------


def current_flakiness(
    session: Session, test_case_id: uuid.UUID
) -> FlakinessResult | None:
    """The stored current flakiness result, or nothing.

    Read-only on purpose. The review layer never recalculates: the flakiness
    engine is the numerical source of truth, and a reviewer must see the same
    numbers the flakiness views show (docs/08_FLAKINESS_ENGINE.md
    sections 47, 49). No stored result means the reviewer is told there is
    none, never a computed stand-in.
    """
    return (
        session.execute(
            select(FlakinessResult).where(
                FlakinessResult.test_case_id == test_case_id,
                FlakinessResult.is_current.is_(True),
            )
        )
        .unique()
        .scalar_one_or_none()
    )


# ---------------------------------------------------------------------------
# Quarantine reviews
# ---------------------------------------------------------------------------


def _quarantine_statement() -> Select:
    return select(QuarantineReview).options(
        joinedload(QuarantineReview.test_case).joinedload(TestCase.suite),
        joinedload(QuarantineReview.recommendation),
    )


def get_quarantine_review(
    session: Session, review_id: uuid.UUID
) -> QuarantineReview | None:
    return (
        session.execute(
            _quarantine_statement().where(QuarantineReview.id == review_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def open_quarantine_review(
    session: Session, test_case_id: uuid.UUID
) -> QuarantineReview | None:
    """The undecided quarantine review for a test case, if one exists.

    At most one can exist: a partial unique index enforces it, so a repeated
    ingestion cannot pile up recommendations for the same unstable test.
    """
    return (
        session.execute(
            _quarantine_statement().where(
                QuarantineReview.test_case_id == test_case_id,
                QuarantineReview.status == QuarantineReviewStatus.RECOMMENDED,
            )
        )
        .unique()
        .scalar_one_or_none()
    )


def latest_quarantine_review(
    session: Session, test_case_id: uuid.UUID
) -> QuarantineReview | None:
    """The most recent quarantine review for a test case, decided or not."""
    return (
        session.execute(
            _quarantine_statement()
            .where(QuarantineReview.test_case_id == test_case_id)
            .order_by(
                QuarantineReview.created_at.desc(), QuarantineReview.id.desc()
            )
            .limit(1)
        )
        .unique()
        .scalar_one_or_none()
    )


def insert_quarantine_review(
    session: Session, review: QuarantineReview
) -> QuarantineReview:
    session.add(review)
    session.flush()
    return review


def list_quarantine_reviews(
    session: Session,
    *,
    page: int,
    page_size: int,
    status: QuarantineReviewStatus | None = None,
    test_case_id: uuid.UUID | None = None,
    suite_id: uuid.UUID | None = None,
    flakiness_level=None,
    is_demo_data: bool | None = None,
) -> Page:
    """Quarantine recommendations, newest first.

    ``flakiness_level`` filters on the test case's stored current flakiness
    result rather than on anything held here, so the filter and the flakiness
    views can never disagree.
    """
    statement = _quarantine_statement().join(
        TestCase, QuarantineReview.test_case_id == TestCase.id
    )

    if status is not None:
        statement = statement.where(QuarantineReview.status == status)
    if test_case_id is not None:
        statement = statement.where(QuarantineReview.test_case_id == test_case_id)
    if suite_id is not None:
        statement = statement.where(TestCase.suite_id == suite_id)
    if is_demo_data is not None:
        statement = statement.where(
            QuarantineReview.is_demo_data.is_(is_demo_data)
        )
    if flakiness_level is not None:
        statement = statement.where(
            QuarantineReview.test_case_id.in_(
                select(FlakinessResult.test_case_id).where(
                    FlakinessResult.is_current.is_(True),
                    FlakinessResult.flakiness_level == flakiness_level,
                )
            )
        )

    statement = statement.order_by(
        QuarantineReview.created_at.desc(), QuarantineReview.id.desc()
    )
    return paginate(session, statement, page=page, page_size=page_size)


def latest_quarantine_recommendation(
    session: Session, test_case_id: uuid.UUID
) -> Recommendation | None:
    """The newest QUARANTINE_REVIEW recommendation for a test case's failures.

    Used to attach an AI-produced recommendation to a quarantine review that
    the flakiness workflow created first. Reading it here keeps the linkage
    accurate whichever of the two arrived first.
    """
    return (
        session.execute(
            select(Recommendation)
            .join(Failure, Recommendation.failure_id == Failure.id)
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .where(
                TestExecution.test_case_id == test_case_id,
                Recommendation.recommendation_type
                == RecommendationType.QUARANTINE_REVIEW,
            )
            .order_by(Recommendation.created_at.desc(), Recommendation.id.desc())
            .limit(1)
        )
        .unique()
        .scalar_one_or_none()
    )


def latest_failure_for_test_case(
    session: Session, test_case_id: uuid.UUID
) -> Failure | None:
    """The most recent failure of a test case, used as the trigger reference."""
    return (
        session.execute(
            select(Failure)
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .where(TestExecution.test_case_id == test_case_id)
            .order_by(
                TestExecution.executed_at.desc(),
                TestExecution.sequence_index.desc(),
                Failure.id.desc(),
            )
            .limit(1)
        )
        .unique()
        .scalar_one_or_none()
    )


def get_test_case(session: Session, test_case_id: uuid.UUID) -> TestCase | None:
    return session.get(TestCase, test_case_id)
