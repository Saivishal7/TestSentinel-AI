"""Persistence and aggregation for signatures and clusters.

Counts are computed by database aggregation over the failures that actually
carry a signature - never by walking objects in Python, and never invented.
Occurrence, affected-test, affected-suite and affected-environment figures all
come from the same join, so they cannot disagree with each other or with the
failure list a user opens (docs/06_DATA_MODEL.md section 45).

Reference: docs/06_DATA_MODEL.md sections 13, 14, 54
           docs/10_API_SPECIFICATION.md sections 32, 33
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    Failure,
    FailureCluster,
    FailureClusterStatus,
    FailureSignature,
    TestCase,
    TestExecution,
)
from app.repositories.base import apply_search, paginate
from app.schemas.common import Page


@dataclass(frozen=True, slots=True)
class PatternCounts:
    """Derived occurrence figures for one signature.

    Every value is an aggregate over persisted Failure rows. Nothing here is
    a stored counter.
    """

    occurrence_count: int
    affected_test_count: int
    affected_suite_count: int
    affected_environment_count: int
    first_seen_at: datetime | None
    last_seen_at: datetime | None


# ---------------------------------------------------------------------------
# Signatures
# ---------------------------------------------------------------------------


def get_signature_by_key(
    session: Session, signature_key: str
) -> FailureSignature | None:
    """Find an existing signature by its deterministic key.

    The lookup that makes recurrence work: a failure whose pattern has been
    seen before joins the existing signature rather than creating a second
    row for the same pattern.
    """
    return session.execute(
        select(FailureSignature).where(
            FailureSignature.signature_key == signature_key
        )
    ).scalar_one_or_none()


def get_signature(
    session: Session, signature_id: uuid.UUID
) -> FailureSignature | None:
    return session.execute(
        select(FailureSignature).where(FailureSignature.id == signature_id)
    ).scalar_one_or_none()


def insert_signature(
    session: Session, signature: FailureSignature
) -> FailureSignature:
    session.add(signature)
    session.flush()
    return signature


def list_signatures(
    session: Session,
    *,
    page: int,
    page_size: int,
    exception_type: str | None = None,
    http_status: int | None = None,
    endpoint: str | None = None,
    application_component: str | None = None,
    search: str | None = None,
) -> Page:
    """Signatures, most recently seen first.

    Ordering is by last occurrence rather than creation, so a pattern that is
    recurring right now surfaces above one that was recorded earlier and has
    not been seen since.
    """
    last_seen = (
        select(
            Failure.failure_signature_id.label("signature_id"),
            func.max(TestExecution.executed_at).label("last_seen_at"),
        )
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(Failure.failure_signature_id.is_not(None))
        .group_by(Failure.failure_signature_id)
        .subquery()
    )

    statement = select(FailureSignature).join(
        last_seen,
        last_seen.c.signature_id == FailureSignature.id,
        isouter=True,
    )

    filters = {
        FailureSignature.exception_type: exception_type,
        FailureSignature.http_status: http_status,
        FailureSignature.endpoint: endpoint,
        FailureSignature.application_component: application_component,
    }
    for column, value in filters.items():
        if value is not None:
            statement = statement.where(column == value)

    statement = apply_search(
        statement,
        search,
        [
            FailureSignature.normalized_error_pattern,
            FailureSignature.exception_type,
            FailureSignature.endpoint,
            FailureSignature.application_component,
        ],
    )
    statement = statement.order_by(
        last_seen.c.last_seen_at.desc().nullslast(), FailureSignature.id
    )
    return paginate(session, statement, page=page, page_size=page_size)


def signature_counts(
    session: Session, signature_id: uuid.UUID
) -> PatternCounts:
    """Aggregate occurrence figures for one signature.

    One query. The counts a user sees are the counts the database holds, so
    the number on a card and the length of the list behind it always match.
    """
    row = session.execute(
        select(
            func.count().label("occurrences"),
            func.count(func.distinct(TestExecution.test_case_id)).label("tests"),
            func.count(func.distinct(TestCase.suite_id)).label("suites"),
            func.count(func.distinct(TestExecution.environment_id)).label(
                "environments"
            ),
            func.min(TestExecution.executed_at).label("first_seen"),
            func.max(TestExecution.executed_at).label("last_seen"),
        )
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .join(TestCase, TestExecution.test_case_id == TestCase.id)
        .where(Failure.failure_signature_id == signature_id)
    ).one()

    return PatternCounts(
        occurrence_count=row.occurrences,
        affected_test_count=row.tests,
        affected_suite_count=row.suites,
        affected_environment_count=row.environments,
        first_seen_at=row.first_seen,
        last_seen_at=row.last_seen,
    )


def counts_for_signatures(
    session: Session, signature_ids: list[uuid.UUID]
) -> dict[uuid.UUID, PatternCounts]:
    """Aggregate figures for several signatures at once.

    The N+1 guard for list endpoints: one grouped query for a whole page
    rather than one query per row.
    """
    if not signature_ids:
        return {}

    rows = session.execute(
        select(
            Failure.failure_signature_id,
            func.count(),
            func.count(func.distinct(TestExecution.test_case_id)),
            func.count(func.distinct(TestCase.suite_id)),
            func.count(func.distinct(TestExecution.environment_id)),
            func.min(TestExecution.executed_at),
            func.max(TestExecution.executed_at),
        )
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .join(TestCase, TestExecution.test_case_id == TestCase.id)
        .where(Failure.failure_signature_id.in_(signature_ids))
        .group_by(Failure.failure_signature_id)
    ).all()

    counts = {
        row[0]: PatternCounts(
            occurrence_count=row[1],
            affected_test_count=row[2],
            affected_suite_count=row[3],
            affected_environment_count=row[4],
            first_seen_at=row[5],
            last_seen_at=row[6],
        )
        for row in rows
    }
    # A signature with no failures yet is a real state, reported as zeros
    # rather than omitted from the response.
    for signature_id in signature_ids:
        counts.setdefault(
            signature_id,
            PatternCounts(0, 0, 0, 0, None, None),
        )
    return counts


def affected_tests_for_signature(
    session: Session, signature_id: uuid.UUID, *, limit: int
) -> list[tuple[TestCase, int]]:
    """Test cases carrying this signature, with their occurrence counts."""
    rows = session.execute(
        select(TestCase, func.count().label("occurrences"))
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .join(TestCase, TestExecution.test_case_id == TestCase.id)
        .where(Failure.failure_signature_id == signature_id)
        .group_by(TestCase.id)
        .order_by(func.count().desc(), TestCase.name)
        .limit(limit)
    ).all()
    return [(row[0], row[1]) for row in rows]


def affected_environments_for_signature(
    session: Session, signature_id: uuid.UUID
) -> list[tuple[uuid.UUID | None, int]]:
    """Environments this pattern has occurred in, with counts.

    Correlation only. That a pattern appears in one environment is evidence
    worth surfacing, never proof the environment caused it
    (docs/08_FLAKINESS_ENGINE.md section 56).
    """
    rows = session.execute(
        select(TestExecution.environment_id, func.count())
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(Failure.failure_signature_id == signature_id)
        .group_by(TestExecution.environment_id)
        .order_by(func.count().desc())
    ).all()
    return [(row[0], row[1]) for row in rows]


# ---------------------------------------------------------------------------
# Failures carrying a pattern
# ---------------------------------------------------------------------------


def _failure_statement() -> Select:
    return select(Failure).options(
        joinedload(Failure.test_execution).joinedload(TestExecution.test_case),
        joinedload(Failure.test_execution).joinedload(TestExecution.test_run),
        joinedload(Failure.test_execution).joinedload(TestExecution.environment),
    )


def list_failures_for_signature(
    session: Session, signature_id: uuid.UUID, *, page: int, page_size: int
) -> Page:
    """Failures sharing one signature, most recent first."""
    statement = (
        _failure_statement()
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(Failure.failure_signature_id == signature_id)
        .order_by(TestExecution.executed_at.desc(), Failure.id.desc())
    )
    return paginate(session, statement, page=page, page_size=page_size)


def list_failures_for_cluster(
    session: Session, cluster_id: uuid.UUID, *, page: int, page_size: int
) -> Page:
    """Failures belonging to one cluster, most recent first."""
    statement = (
        _failure_statement()
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(Failure.failure_cluster_id == cluster_id)
        .order_by(TestExecution.executed_at.desc(), Failure.id.desc())
    )
    return paginate(session, statement, page=page, page_size=page_size)


def unsignatured_failures(
    session: Session, *, limit: int, is_demo_data: bool | None = None
) -> list[Failure]:
    """Failures that have not been given a signature yet.

    Used to backfill patterns for failures ingested before this capability
    existed, without touching any of their source data.
    """
    statement = (
        select(Failure)
        .options(joinedload(Failure.test_execution))
        .where(Failure.failure_signature_id.is_(None))
        .order_by(Failure.created_at)
        .limit(limit)
    )
    if is_demo_data is not None:
        statement = statement.where(Failure.is_demo_data.is_(is_demo_data))
    return list(session.execute(statement).unique().scalars())


def failures_in_run(session: Session, run_id: uuid.UUID) -> list[Failure]:
    """Failures produced by one run, for post-ingestion pattern extraction."""
    return list(
        session.execute(
            select(Failure)
            .options(joinedload(Failure.test_execution))
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .where(TestExecution.test_run_id == run_id)
        )
        .unique()
        .scalars()
    )


# ---------------------------------------------------------------------------
# Clusters
# ---------------------------------------------------------------------------


def get_cluster(
    session: Session, cluster_id: uuid.UUID
) -> FailureCluster | None:
    return (
        session.execute(
            select(FailureCluster)
            .options(joinedload(FailureCluster.representative_signature))
            .where(FailureCluster.id == cluster_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def get_cluster_for_signature(
    session: Session, signature_id: uuid.UUID
) -> FailureCluster | None:
    """The cluster whose representative pattern is this signature."""
    return (
        session.execute(
            select(FailureCluster)
            .options(joinedload(FailureCluster.representative_signature))
            .where(FailureCluster.representative_signature_id == signature_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def insert_cluster(session: Session, cluster: FailureCluster) -> FailureCluster:
    session.add(cluster)
    session.flush()
    return cluster


def list_clusters(
    session: Session,
    *,
    page: int,
    page_size: int,
    status: FailureClusterStatus | None = None,
    suite_id: uuid.UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
) -> Page:
    """Clusters, largest first.

    Ordered by occurrence count because this endpoint exists to surface the
    patterns costing QA the most repeated investigation.
    """
    statement = select(FailureCluster).options(
        joinedload(FailureCluster.representative_signature)
    )

    if status is not None:
        statement = statement.where(FailureCluster.status == status)

    # The suite and date filters are documented as cluster filters
    # (docs/10 section 33.1). Both are properties of the member failures, so
    # they are applied as an existence test over membership rather than by
    # denormalising anything onto the cluster.
    if suite_id is not None or date_from is not None or date_to is not None:
        membership = (
            select(Failure.failure_cluster_id)
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .join(TestCase, TestExecution.test_case_id == TestCase.id)
            .where(Failure.failure_cluster_id.is_not(None))
        )
        if suite_id is not None:
            membership = membership.where(TestCase.suite_id == suite_id)
        if date_from is not None:
            membership = membership.where(TestExecution.executed_at >= date_from)
        if date_to is not None:
            membership = membership.where(TestExecution.executed_at <= date_to)
        statement = statement.where(FailureCluster.id.in_(membership))

    statement = apply_search(
        statement, search, [FailureCluster.name, FailureCluster.description]
    )
    statement = statement.order_by(
        FailureCluster.occurrence_count.desc(), FailureCluster.name
    )
    return paginate(session, statement, page=page, page_size=page_size)


def cluster_counts(session: Session, cluster_id: uuid.UUID) -> PatternCounts:
    """Aggregate figures over a cluster's member failures."""
    row = session.execute(
        select(
            func.count(),
            func.count(func.distinct(TestExecution.test_case_id)),
            func.count(func.distinct(TestCase.suite_id)),
            func.count(func.distinct(TestExecution.environment_id)),
            func.min(TestExecution.executed_at),
            func.max(TestExecution.executed_at),
        )
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .join(TestCase, TestExecution.test_case_id == TestCase.id)
        .where(Failure.failure_cluster_id == cluster_id)
    ).one()

    return PatternCounts(
        occurrence_count=row[0],
        affected_test_count=row[1],
        affected_suite_count=row[2],
        affected_environment_count=row[3],
        first_seen_at=row[4],
        last_seen_at=row[5],
    )
