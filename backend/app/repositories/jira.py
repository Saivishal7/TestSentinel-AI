"""Persistence for Jira drafts, issues and integration records.

Two rules are enforced by the queries here rather than left to callers:

* ``get_issue_for_draft`` is the duplicate-submission check. It is consulted
  before every external call, so a retry finds the issue that already exists
  instead of creating a second one (docs/12 sections 34, 35).
* ``ensure_integration`` never writes CONNECTED. It records that TestSentinel
  AI knows about an integration; only a real verification may promote it
  (docs/12 section 6).

No function in this module contacts Jira.

Reference: docs/06_DATA_MODEL.md sections 26, 27, 28, 29, 30, 31
           docs/12_JIRA INTEGRATION.md sections 12, 30, 34, 35
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import (
    AIAnalysis,
    Evidence,
    Failure,
    FlakinessResult,
    HumanReview,
    Integration,
    IntegrationStatus,
    IntegrationType,
    JiraDraft,
    JiraDraftStatus,
    JiraIssue,
    Recommendation,
    RecommendationType,
    TestCase,
    TestExecution,
)
from app.repositories.base import paginate
from app.schemas.common import Page

# ---------------------------------------------------------------------------
# Drafts
# ---------------------------------------------------------------------------


def _draft_statement() -> Select:
    """A draft with the chain a response needs, eagerly loaded."""
    return select(JiraDraft).options(
        joinedload(JiraDraft.jira_issue),
        joinedload(JiraDraft.analysis),
        joinedload(JiraDraft.human_review),
        joinedload(JiraDraft.recommendation),
        joinedload(JiraDraft.failure)
        .joinedload(Failure.test_execution)
        .joinedload(TestExecution.test_case),
    )


def get_draft(session: Session, draft_id: uuid.UUID) -> JiraDraft | None:
    return (
        session.execute(_draft_statement().where(JiraDraft.id == draft_id))
        .unique()
        .scalar_one_or_none()
    )


def list_drafts(
    session: Session,
    *,
    page: int,
    page_size: int,
    status: JiraDraftStatus | None = None,
    failure_id: uuid.UUID | None = None,
    test_case_id: uuid.UUID | None = None,
    is_demo_data: bool | None = None,
) -> Page:
    """Drafts, newest first."""
    statement = _draft_statement()

    if status is not None:
        statement = statement.where(JiraDraft.status == status)
    if failure_id is not None:
        statement = statement.where(JiraDraft.failure_id == failure_id)
    if is_demo_data is not None:
        statement = statement.where(JiraDraft.is_demo_data.is_(is_demo_data))
    if test_case_id is not None:
        statement = statement.where(
            JiraDraft.failure_id.in_(
                select(Failure.id)
                .join(TestExecution, Failure.test_execution_id == TestExecution.id)
                .where(TestExecution.test_case_id == test_case_id)
            )
        )

    statement = statement.order_by(
        JiraDraft.created_at.desc(), JiraDraft.id.desc()
    )
    return paginate(session, statement, page=page, page_size=page_size)


def list_drafts_for_failure(
    session: Session, failure_id: uuid.UUID
) -> list[JiraDraft]:
    return list(
        session.execute(
            _draft_statement()
            .where(JiraDraft.failure_id == failure_id)
            .order_by(JiraDraft.created_at.desc(), JiraDraft.id.desc())
        )
        .unique()
        .scalars()
        .all()
    )


def open_draft_for_failure(
    session: Session, failure_id: uuid.UUID
) -> JiraDraft | None:
    """A draft for this failure that has not been rejected or submitted.

    Used so a second generation request returns the draft already under
    review instead of quietly producing a competing one.
    """
    return (
        session.execute(
            _draft_statement()
            .where(
                JiraDraft.failure_id == failure_id,
                JiraDraft.status.notin_(
                    [JiraDraftStatus.REJECTED, JiraDraftStatus.SUBMITTED]
                ),
            )
            .order_by(JiraDraft.created_at.desc(), JiraDraft.id.desc())
            .limit(1)
        )
        .unique()
        .scalar_one_or_none()
    )


def insert_draft(session: Session, draft: JiraDraft) -> JiraDraft:
    session.add(draft)
    session.flush()
    session.refresh(draft, ["created_at", "updated_at"])
    return draft


# ---------------------------------------------------------------------------
# Issues
# ---------------------------------------------------------------------------


def _issue_statement() -> Select:
    return select(JiraIssue).options(
        joinedload(JiraIssue.jira_draft),
        joinedload(JiraIssue.failure)
        .joinedload(Failure.test_execution)
        .joinedload(TestExecution.test_case),
    )


def get_issue(session: Session, issue_id: uuid.UUID) -> JiraIssue | None:
    return (
        session.execute(_issue_statement().where(JiraIssue.id == issue_id))
        .unique()
        .scalar_one_or_none()
    )


def get_issue_for_draft(
    session: Session, draft_id: uuid.UUID
) -> JiraIssue | None:
    """The issue this draft already produced, if any.

    The duplicate-submission guard. Consulted before every external call.
    """
    return (
        session.execute(
            _issue_statement().where(JiraIssue.jira_draft_id == draft_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def insert_issue(session: Session, issue: JiraIssue) -> JiraIssue:
    session.add(issue)
    session.flush()
    session.refresh(issue, ["created_at", "updated_at"])
    return issue


# ---------------------------------------------------------------------------
# Source records the draft is composed from
# ---------------------------------------------------------------------------


def get_failure_for_drafting(
    session: Session, failure_id: uuid.UUID
) -> Failure | None:
    """Load a failure with everything the composer reads."""
    return (
        session.execute(
            select(Failure)
            .options(
                selectinload(Failure.evidence),
                joinedload(Failure.signature),
                joinedload(Failure.cluster),
                joinedload(Failure.test_execution).joinedload(
                    TestExecution.test_run
                ),
                joinedload(Failure.test_execution).joinedload(
                    TestExecution.environment
                ),
                joinedload(Failure.test_execution)
                .joinedload(TestExecution.test_case)
                .joinedload(TestCase.suite),
            )
            .where(Failure.id == failure_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def current_analysis(session: Session, failure_id: uuid.UUID) -> AIAnalysis | None:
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


def latest_review(session: Session, failure_id: uuid.UUID) -> HumanReview | None:
    """The human decision that currently stands for this failure."""
    return (
        session.execute(
            select(HumanReview)
            .where(HumanReview.failure_id == failure_id)
            .order_by(HumanReview.created_at.desc(), HumanReview.id.desc())
            .limit(1)
        )
        .unique()
        .scalar_one_or_none()
    )


def jira_recommendation(
    session: Session, failure_id: uuid.UUID
) -> Recommendation | None:
    """The REVIEW_JIRA_DRAFT recommendation for this failure, if one exists."""
    return (
        session.execute(
            select(Recommendation)
            .where(
                Recommendation.failure_id == failure_id,
                Recommendation.recommendation_type
                == RecommendationType.REVIEW_JIRA_DRAFT,
            )
            .order_by(Recommendation.created_at.desc(), Recommendation.id.desc())
            .limit(1)
        )
        .unique()
        .scalar_one_or_none()
    )


def current_flakiness(
    session: Session, test_case_id: uuid.UUID
) -> FlakinessResult | None:
    """The stored flakiness result. Never recalculated by the Jira layer."""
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


def previous_failure_count(
    session: Session, *, test_case_id: uuid.UUID, exclude_failure_id: uuid.UUID
) -> int:
    """How many earlier failures of the same test are recorded.

    A count over persisted rows. Nothing here estimates history.
    """
    from sqlalchemy import func

    return session.execute(
        select(func.count())
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(
            TestExecution.test_case_id == test_case_id,
            Failure.id != exclude_failure_id,
        )
    ).scalar_one()


def evidence_for_failure(session: Session, failure_id: uuid.UUID) -> list[Evidence]:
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
# Integrations
# ---------------------------------------------------------------------------


def get_integration(
    session: Session, integration_id: uuid.UUID
) -> Integration | None:
    return session.get(Integration, integration_id)


def list_integrations(session: Session) -> list[Integration]:
    return list(
        session.execute(
            select(Integration).order_by(
                Integration.integration_type, Integration.name
            )
        )
        .scalars()
        .all()
    )


def ensure_integration(
    session: Session,
    *,
    integration_type: IntegrationType,
    name: str,
    configuration_metadata: dict | None = None,
) -> Integration:
    """Make sure a registry row exists for an integration we know about.

    Idempotent, and deliberately conservative: a new row starts at
    NOT_CONFIGURED and this function never raises an existing row's status.
    Only ``record_verification`` may write CONNECTED, and only after Jira
    actually answered (docs/12 section 6).
    """
    existing = (
        session.execute(
            select(Integration).where(
                Integration.integration_type == integration_type,
                Integration.name == name,
            )
        )
        .unique()
        .scalar_one_or_none()
    )
    if existing is not None:
        if configuration_metadata is not None:
            existing.configuration_metadata = configuration_metadata
            session.flush()
        return existing

    integration = Integration(
        integration_type=integration_type,
        name=name,
        status=IntegrationStatus.NOT_CONFIGURED,
        configuration_metadata=configuration_metadata,
    )
    session.add(integration)
    session.flush()
    return integration


def record_verification(
    session: Session,
    integration: Integration,
    *,
    status: IntegrationStatus,
    tested_at: datetime,
    error: str | None = None,
) -> Integration:
    """Persist the outcome of an actual connectivity check."""
    integration.status = status
    integration.last_connection_test_at = tested_at
    integration.last_connection_error = error
    session.flush()
    return integration
