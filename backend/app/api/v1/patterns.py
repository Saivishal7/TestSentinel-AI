"""Failure signature and cluster endpoints.

The four documented reads (docs/10_API_SPECIFICATION.md sections 32, 33) plus
the two member listings the documented UI needs to navigate from a pattern to
the individual failures behind it (docs/11_FRONTEND_UI.md sections 33, 34).

Read-only. Signatures and clusters are produced during ingestion and by the
pattern service; no endpoint here creates or edits a grouping.

No extraction or clustering logic lives in this module - routes validate,
delegate and shape the response.

Reference: docs/10_API_SPECIFICATION.md sections 32, 33
           docs/11_FRONTEND_UI.md sections 33, 34
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.v1.deps import DbSession, Pagination
from app.db.models import FailureClusterStatus
from app.repositories import patterns as patterns_repo
from app.schemas.common import DataResponse, PaginatedResponse, paginated
from app.schemas.patterns import (
    FailureClusterDetail,
    FailureClusterListItem,
    FailureSignatureDetail,
    FailureSignatureListItem,
    PatternFailureListItem,
)
from app.services.patterns import FailurePatternService

router = APIRouter(tags=["failure-patterns"])

#: How many affected tests and environments a detail response lists. The full
#: membership is available through the paginated failure endpoints.
_BREAKDOWN_LIMIT = 25

#: Longest error excerpt carried in a pattern's failure list. The complete
#: message stays on the failure itself.
_EXCERPT_CHARS = 300


# ---------------------------------------------------------------------------
# Signatures
# ---------------------------------------------------------------------------


@router.get(
    "/failure-signatures",
    response_model=PaginatedResponse[FailureSignatureListItem],
    summary="List failure signatures",
)
def list_failure_signatures(
    session: DbSession,
    page: Pagination,
    exception_type: str | None = None,
    http_status: Annotated[int | None, Query(ge=100, le=599)] = None,
    endpoint: str | None = None,
    application_component: str | None = None,
    search: Annotated[
        str | None,
        Query(max_length=200, description="Error pattern, exception or endpoint."),
    ] = None,
):
    """Most recently seen patterns first.

    A pattern recurring now ranks above one recorded earlier and not seen
    since.
    """
    service = FailurePatternService(session)
    result = service.list_signatures(
        page=page.page,
        page_size=page.page_size,
        exception_type=exception_type,
        http_status=http_status,
        endpoint=endpoint,
        application_component=application_component,
        search=search,
    )
    counts = patterns_repo.counts_for_signatures(
        session, [item.id for item in result.items]
    )
    return paginated(
        result.model_copy(
            update={
                "items": [
                    _signature_list_item(item, counts[item.id])
                    for item in result.items
                ]
            }
        )
    )


@router.get(
    "/failure-signatures/{signature_id}",
    response_model=DataResponse[FailureSignatureDetail],
    summary="Get one failure signature",
    responses={404: {"description": "The signature does not exist."}},
)
def get_failure_signature(signature_id: uuid.UUID, session: DbSession):
    """A normalized failure pattern and where it has occurred.

    The response states explicitly that a shared pattern is not a confirmed
    root cause (docs/10_API_SPECIFICATION.md section 32.2).
    """
    service = FailurePatternService(session)
    signature = service.get_signature(signature_id)
    counts = service.signature_counts(signature_id)
    cluster = patterns_repo.get_cluster_for_signature(session, signature_id)

    return {
        "data": {
            **_signature_list_item(signature, counts),
            "locator": signature.locator,
            "assertion_pattern": signature.assertion_pattern,
            "timeout_pattern": signature.timeout_pattern,
            "environment_indicators": signature.environment_indicators,
            "affected_tests": _affected_tests(session, signature_id),
            "affected_environments": _affected_environments(
                session, signature_id
            ),
            "cluster_id": cluster.id if cluster else None,
            "updated_at": signature.updated_at,
        }
    }


@router.get(
    "/failure-signatures/{signature_id}/failures",
    response_model=PaginatedResponse[PatternFailureListItem],
    summary="Failures sharing one signature",
    responses={404: {"description": "The signature does not exist."}},
)
def list_signature_failures(
    signature_id: uuid.UUID, session: DbSession, page: Pagination
):
    """The individual failures behind a pattern, most recent first."""
    result = FailurePatternService(session).list_signature_failures(
        signature_id, page=page.page, page_size=page.page_size
    )
    return paginated(
        result.model_copy(
            update={"items": [_pattern_failure(item) for item in result.items]}
        )
    )


# ---------------------------------------------------------------------------
# Clusters
# ---------------------------------------------------------------------------


@router.get(
    "/failure-clusters",
    response_model=PaginatedResponse[FailureClusterListItem],
    summary="List failure clusters",
)
def list_failure_clusters(
    session: DbSession,
    page: Pagination,
    status: FailureClusterStatus | None = None,
    suite_id: uuid.UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
):
    """Largest clusters first - the patterns costing the most repeated work."""
    service = FailurePatternService(session)
    result = service.list_clusters(
        page=page.page,
        page_size=page.page_size,
        status=status,
        suite_id=suite_id,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    return paginated(
        result.model_copy(
            update={
                "items": [
                    _cluster_list_item(item, service.cluster_counts(item.id))
                    for item in result.items
                ]
            }
        )
    )


@router.get(
    "/failure-clusters/{cluster_id}",
    response_model=DataResponse[FailureClusterDetail],
    summary="Get one failure cluster",
    responses={404: {"description": "The cluster does not exist."}},
)
def get_failure_cluster(cluster_id: uuid.UUID, session: DbSession):
    """A group of failures sharing a normalized pattern.

    Similarity, not causation: the response says so in ``similarity_note``
    (docs/11_FRONTEND_UI.md section 34).
    """
    service = FailurePatternService(session)
    cluster = service.get_cluster(cluster_id)
    counts = service.cluster_counts(cluster_id)

    representative = cluster.representative_signature
    representative_item = None
    if representative is not None:
        representative_item = _signature_list_item(
            representative, service.signature_counts(representative.id)
        )

    return {
        "data": {
            **_cluster_list_item(cluster, counts),
            "representative_signature": representative_item,
            "affected_tests": (
                _affected_tests(session, representative.id)
                if representative
                else []
            ),
            "affected_environments": (
                _affected_environments(session, representative.id)
                if representative
                else []
            ),
            "updated_at": cluster.updated_at,
        }
    }


@router.get(
    "/failure-clusters/{cluster_id}/failures",
    response_model=PaginatedResponse[PatternFailureListItem],
    summary="Failures belonging to one cluster",
    responses={404: {"description": "The cluster does not exist."}},
)
def list_cluster_failures(
    cluster_id: uuid.UUID, session: DbSession, page: Pagination
):
    """Cluster members, most recent first."""
    result = FailurePatternService(session).list_cluster_failures(
        cluster_id, page=page.page, page_size=page.page_size
    )
    return paginated(
        result.model_copy(
            update={"items": [_pattern_failure(item) for item in result.items]}
        )
    )


# ---------------------------------------------------------------------------
# Shaping
# ---------------------------------------------------------------------------


def _counts(counts) -> dict:
    return {
        "occurrence_count": counts.occurrence_count,
        "affected_test_count": counts.affected_test_count,
        "affected_suite_count": counts.affected_suite_count,
        "affected_environment_count": counts.affected_environment_count,
        "first_seen_at": counts.first_seen_at,
        "last_seen_at": counts.last_seen_at,
    }


def _signature_list_item(signature, counts) -> dict:
    return {
        "id": signature.id,
        "signature_key": signature.signature_key,
        "exception_type": signature.exception_type,
        "normalized_error_pattern": signature.normalized_error_pattern,
        "http_status": signature.http_status,
        "endpoint": signature.endpoint,
        "application_component": signature.application_component,
        "counts": _counts(counts),
        "is_demo_data": signature.is_demo_data,
        "created_at": signature.created_at,
    }


def _cluster_list_item(cluster, counts) -> dict:
    return {
        "id": cluster.id,
        "name": cluster.name,
        "description": cluster.description,
        "status": cluster.status,
        "representative_signature_id": cluster.representative_signature_id,
        "similarity_score": cluster.similarity_score,
        "counts": _counts(counts),
        "is_demo_data": cluster.is_demo_data,
        "created_at": cluster.created_at,
    }


def _affected_tests(session, signature_id: uuid.UUID) -> list[dict]:
    return [
        {"test_case": test_case, "occurrence_count": occurrences}
        for test_case, occurrences in patterns_repo.affected_tests_for_signature(
            session, signature_id, limit=_BREAKDOWN_LIMIT
        )
    ]


def _affected_environments(session, signature_id: uuid.UUID) -> list[dict]:
    rows = patterns_repo.affected_environments_for_signature(
        session, signature_id
    )
    environment_ids = [key for key, _ in rows if key is not None]
    from app.repositories import history as history_repo

    environments = history_repo.load_environments(session, environment_ids)
    return [
        {
            "environment": environments.get(key) if key else None,
            "occurrence_count": occurrences,
        }
        for key, occurrences in rows[:_BREAKDOWN_LIMIT]
    ]


def _pattern_failure(failure) -> dict:
    execution = failure.test_execution
    message = failure.raw_error_message or failure.normalized_error_message
    return {
        "id": failure.id,
        "test_execution_id": failure.test_execution_id,
        "failure_type": failure.failure_type,
        "exception_type": failure.exception_type,
        "error_message_excerpt": message[:_EXCERPT_CHARS] if message else None,
        "failure_timestamp": failure.failure_timestamp,
        "executed_at": execution.executed_at,
        "test_case": execution.test_case,
        "test_run": execution.test_run,
        "environment": execution.environment,
        "is_demo_data": failure.is_demo_data,
    }
