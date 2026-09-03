"""Dashboard, trends, suite health, run comparison, search and evidence.

Paths are the ones docs/10_API_SPECIFICATION.md names, not invented ones:

    GET /dashboard                       section 44
    GET /suites, /suites/{id}/health     section 45
    GET /test-runs/compare               section 46
    GET /search                          section 47
    GET /failures/{id}/evidence          section 18
    GET /evidence/{id}                   section 19

The one addition is ``GET /dashboard/trends``. docs/02 FR-039 requires
historical trends but docs/10 names no path for them, so they sit under the
dashboard resource that owns them rather than under a new invented namespace.

Routes stay thin: they validate inputs and delegate. No SQL, no arithmetic.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.v1.deps import DbSession
from app.schemas.analytics import (
    DashboardResponse,
    FailureEvidenceResponse,
    RunComparisonResponse,
    SearchResponse,
    SuiteHealthResponse,
    SuiteListItem,
    TrendResponse,
)
from app.schemas.analytics import EvidenceItem
from app.schemas.common import DataResponse, PaginatedResponse
from app.services.analytics import (
    DEFAULT_SEARCH_LIMIT,
    MAX_SEARCH_LIMIT,
    MAX_SEARCH_TERM,
    SEARCHABLE_TYPES,
    VALID_GRANULARITIES,
    AnalyticsService,
)
from app.services.evidence import EvidenceService

router = APIRouter(tags=["analytics"])


# --------------------------------------------------------------------- #
# Dashboard                                                             #
# --------------------------------------------------------------------- #


@router.get(
    "/dashboard",
    response_model=DataResponse[DashboardResponse],
    summary="Dashboard metrics",
)
def get_dashboard(
    session: DbSession,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
):
    """Current state of execution and triage, from persisted records only.

    Every figure is an aggregate over stored rows. A rate with no valid
    executions behind it is returned as null rather than as zero, so the
    caller can tell "nothing passed" from "nothing ran"
    (docs/10 sections 44, 65).
    """
    return {
        "data": AnalyticsService(session).dashboard(
            date_from=date_from, date_to=date_to
        )
    }


@router.get(
    "/dashboard/trends",
    response_model=DataResponse[TrendResponse],
    summary="Historical trends",
    responses={422: {"description": "Unsupported granularity or window."}},
)
def get_trends(
    session: DbSession,
    granularity: Annotated[
        str,
        Query(description=f"One of: {', '.join(VALID_GRANULARITIES)}."),
    ] = "day",
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    suite_id: uuid.UUID | None = None,
):
    """Executions, failures and classifications per period, oldest first.

    Only periods containing recorded executions are returned. A period nobody
    ran tests in is absent rather than zero-filled (docs/02 FR-039).
    """
    return {
        "data": AnalyticsService(session).trends(
            granularity=granularity,
            date_from=date_from,
            date_to=date_to,
            suite_id=suite_id,
        )
    }


# --------------------------------------------------------------------- #
# Suites                                                                #
# --------------------------------------------------------------------- #


@router.get(
    "/suites",
    response_model=PaginatedResponse[SuiteListItem],
    summary="List test suites",
)
def list_suites(
    session: DbSession,
    search: Annotated[str | None, Query(max_length=200)] = None,
):
    """Suites with their test counts.

    The registry is inherently short — one row per suite — and is returned
    whole, in the paginated envelope every collection endpoint uses.
    """
    items = AnalyticsService(session).list_suites(search=search)
    return {
        "data": items,
        "pagination": {"page": 1, "page_size": max(len(items), 20), "total": len(items)},
    }


@router.get(
    "/suites/{suite_id}/health",
    response_model=DataResponse[SuiteHealthResponse],
    summary="Suite health",
    responses={404: {"description": "The test suite does not exist."}},
)
def get_suite_health(suite_id: uuid.UUID, session: DbSession):
    """Suite health components (docs/10 section 45).

    No composite health score is returned. The specification permits one only
    where its formula is documented (docs/03 section 17.3), and no document
    defines a formula, so the components are published and `health_score`
    stays null rather than carrying an invented weighting.
    """
    return {"data": AnalyticsService(session).suite_health(suite_id)}


# --------------------------------------------------------------------- #
# Run comparison                                                        #
# --------------------------------------------------------------------- #


@router.get(
    "/test-runs/compare",
    response_model=DataResponse[RunComparisonResponse],
    summary="Compare two test runs",
    responses={
        404: {"description": "One of the runs does not exist."},
        422: {"description": "The two runs are the same."},
    },
)
def compare_runs(
    session: DbSession,
    run_a: Annotated[uuid.UUID, Query(description="Baseline run.")],
    run_b: Annotated[uuid.UUID, Query(description="Run to compare against it.")],
):
    """What changed between two runs, compared per test case."""
    return {"data": AnalyticsService(session).compare_runs(run_a, run_b)}


# --------------------------------------------------------------------- #
# Search                                                                #
# --------------------------------------------------------------------- #


@router.get(
    "/search",
    response_model=DataResponse[SearchResponse],
    summary="Search across resources",
    responses={422: {"description": "The term is too short, too long, or the type is unsupported."}},
)
def search(
    session: DbSession,
    q: Annotated[str, Query(max_length=MAX_SEARCH_TERM, description="Search term.")],
    type: Annotated[  # noqa: A002 - the documented parameter name
        list[str] | None,
        Query(description=f"Restrict to one or more of: {', '.join(SEARCHABLE_TYPES)}."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_SEARCH_LIMIT)] = DEFAULT_SEARCH_LIMIT,
):
    """Find records by name, error text, signature or Jira key.

    The term is bounded and passed to parameterised queries with LIKE
    wildcards escaped; it never reaches the database as SQL
    (docs/10 sections 47, 63).
    """
    return {
        "data": AnalyticsService(session).search(
            term=q,
            types=tuple(type) if type else None,
            limit_per_type=limit,
        )
    }


# --------------------------------------------------------------------- #
# Evidence                                                              #
# --------------------------------------------------------------------- #


@router.get(
    "/failures/{failure_id}/evidence",
    response_model=DataResponse[FailureEvidenceResponse],
    summary="Evidence for one failure",
    responses={404: {"description": "The failure does not exist."}},
)
def get_failure_evidence(failure_id: uuid.UUID, session: DbSession):
    """Recorded output from the test run, grouped by type.

    Source evidence only. AI interpretation is never mixed in here — it lives
    on the analysis (docs/10 section 18).
    """
    return {"data": EvidenceService(session).for_failure(failure_id)}


@router.get(
    "/evidence/{evidence_id}",
    response_model=DataResponse[EvidenceItem],
    summary="One evidence record",
    responses={404: {"description": "The evidence record does not exist."}},
)
def get_evidence(evidence_id: uuid.UUID, session: DbSession):
    """Metadata plus the stored content, where content was stored.

    A record with no content reports that plainly rather than returning an
    empty string that would read as empty output.
    """
    return {"data": EvidenceService(session).get(evidence_id)}


__all__ = ["router"]
