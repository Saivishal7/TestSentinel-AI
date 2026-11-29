"""Persistence for AI analyses and their recommendations.

Analyses are append-only. Re-analysing inserts the next version and demotes
the previous current row; it never updates or deletes an earlier one
(docs/06 sections 17, 43; docs/07 section 46).

Reference: docs/06_DATA_MODEL.md sections 15, 16, 17, 20, 43
           docs/10_API_SPECIFICATION.md sections 23, 24
"""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import (
    AIAnalysis,
    Failure,
    Recommendation,
    TestCase,
    TestExecution,
)


def _base_statement() -> Select:
    """An analysis with the chain a response needs, eagerly loaded."""
    return select(AIAnalysis).options(
        joinedload(AIAnalysis.failure)
        .joinedload(Failure.test_execution)
        .joinedload(TestExecution.test_case),
        joinedload(AIAnalysis.failure)
        .joinedload(Failure.test_execution)
        .joinedload(TestExecution.test_run),
        selectinload(AIAnalysis.recommendations),
    )


def get_analysis(session: Session, analysis_id: uuid.UUID) -> AIAnalysis | None:
    return (
        session.execute(_base_statement().where(AIAnalysis.id == analysis_id))
        .unique()
        .scalar_one_or_none()
    )


def get_current_analysis(
    session: Session, failure_id: uuid.UUID
) -> AIAnalysis | None:
    """The analysis currently treated as authoritative for a failure."""
    return (
        session.execute(
            _base_statement().where(
                AIAnalysis.failure_id == failure_id,
                AIAnalysis.is_current.is_(True),
            )
        )
        .unique()
        .scalar_one_or_none()
    )


def list_analyses(session: Session, failure_id: uuid.UUID) -> list[AIAnalysis]:
    """Every analysis for a failure, newest version first.

    Superseded versions are returned too: analysis history is part of the
    audit trail, not clutter (docs/10 section 24).
    """
    return list(
        session.execute(
            _base_statement()
            .where(AIAnalysis.failure_id == failure_id)
            .order_by(AIAnalysis.analysis_version.desc())
        )
        .unique()
        .scalars()
    )


def next_version(session: Session, failure_id: uuid.UUID) -> int:
    """The version number the next analysis of this failure should take."""
    highest = session.execute(
        select(func.max(AIAnalysis.analysis_version)).where(
            AIAnalysis.failure_id == failure_id
        )
    ).scalar_one_or_none()
    return (highest or 0) + 1


def demote_current(session: Session, failure_id: uuid.UUID) -> None:
    """Clear the current flag, then flush.

    The flush is required rather than tidy: the partial unique index
    ``uq_ai_analyses_one_current_per_failure`` is evaluated per statement, so
    the previous row must stop being current before the new one is inserted.
    """
    current = get_current_analysis(session, failure_id)
    if current is None:
        return
    current.is_current = False
    session.flush()


def insert_analysis(session: Session, analysis: AIAnalysis) -> AIAnalysis:
    session.add(analysis)
    session.flush()
    return analysis


def insert_recommendation(
    session: Session, recommendation: Recommendation
) -> Recommendation:
    session.add(recommendation)
    session.flush()
    return recommendation


def get_failure_for_analysis(
    session: Session, failure_id: uuid.UUID
) -> Failure | None:
    """Load a failure with everything the context builder needs.

    Evidence, the execution, its run, its test case and the test case's suite
    are all loaded up front so building the context does not fan out into a
    query per artifact.
    """
    statement = (
        select(Failure)
        .options(
            selectinload(Failure.evidence),
            joinedload(Failure.signature),
            joinedload(Failure.test_execution).joinedload(TestExecution.test_run),
            joinedload(Failure.test_execution)
            .joinedload(TestExecution.test_case)
            .joinedload(TestCase.suite),
            joinedload(Failure.test_execution).joinedload(
                TestExecution.environment
            ),
        )
        .where(Failure.id == failure_id)
    )
    return session.execute(statement).unique().scalar_one_or_none()


def latest_attempt(session: Session, *, provider: str) -> AIAnalysis | None:
    """The most recent analysis attempt made with this provider, any status.

    Readiness uses it to report what actually happened the last time the
    configured provider was called - the only evidence the application has,
    short of making a call, about whether a credential works
    (docs/14 sections 28, 70).
    """
    statement = (
        select(AIAnalysis)
        .where(AIAnalysis.model_provider == provider)
        .order_by(AIAnalysis.created_at.desc())
        .limit(1)
    )
    return session.scalars(statement).first()
