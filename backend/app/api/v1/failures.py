"""Failure endpoints.

Reads, plus the AI analysis writes. Recording a human review and drafting a
Jira defect are also reached through a failure, but they live in their own
route modules with the services that own them - see ``review.py`` and
``jira.py``.

Analysis is a write because it produces a new persisted AIAnalysis version -
it never mutates the failure or its evidence
(docs/10_API_SPECIFICATION.md sections 20, 24, 25).

THE FILTER SET
--------------
Every filter docs/10 section 16.1 lists is applied by a real predicate.
Phase 13 completed the set; Phase 14 added the guard that stops an
unrepresentable value reaching the database as an apparent outage
(``app.core.request_guard``).

Reference: docs/10_API_SPECIFICATION.md sections 16, 17, 20, 24, 25
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.ai.errors import AINotConfiguredError
from app.api.v1.analysis import raise_for_analysis_error, serialize_analysis
from app.api.v1.deps import DbSession, Pagination
from app.db.models import (
    AnalysisStatus,
    FailureType,
    FlakinessLevel,
    JiraStatusFilter,
    ReviewStatusFilter,
)
from app.schemas.analysis import AIAnalysisDetail, AIAnalysisListItem
from app.schemas.common import (
    DEFAULT_PAGE_SIZE,
    DataResponse,
    PaginatedResponse,
    paginated,
)
from app.schemas.history import FailureHistory
from app.schemas.resources import FailureDetail, FailureListItem
from app.services.analysis import AIAnalysisService
from app.services.history import HistoricalIntelligenceService
from app.services.resources import FailureService

router = APIRouter(prefix="/failures", tags=["failures"])


@router.get(
    "",
    response_model=PaginatedResponse[FailureListItem],
    summary="List failures",
)
def list_failures(
    session: DbSession,
    page: Pagination,
    classification: Annotated[
        FailureType | None,
        Query(
            description=(
                "Current effective classification. UNCLASSIFIED means the "
                "failure has not been analysed yet."
            )
        ),
    ] = None,
    analysis_status: AnalysisStatus | None = None,
    review_status: Annotated[
        ReviewStatusFilter | None,
        Query(
            description=(
                "The decision on the review that currently stands. "
                "NOT_REVIEWED means no human decision has been recorded."
            )
        ),
    ] = None,
    jira_status: Annotated[
        JiraStatusFilter | None,
        Query(
            description=(
                "Matches failures having a Jira draft in this state. "
                "NOT_DRAFTED means no draft was ever created."
            )
        ),
    ] = None,
    confidence_min: Annotated[
        int | None,
        Query(
            ge=0,
            le=100,
            description=(
                "Lowest confidence to include. Failures whose current "
                "analysis produced no confidence are excluded."
            ),
        ),
    ] = None,
    confidence_max: Annotated[int | None, Query(ge=0, le=100)] = None,
    flakiness_level: Annotated[
        FlakinessLevel | None,
        Query(
            description=(
                "Persisted flakiness level of the failure's test case. "
                "Never recomputed here."
            )
        ),
    ] = None,
    failure_signature_id: uuid.UUID | None = None,
    cluster_id: uuid.UUID | None = None,
    test_case_id: uuid.UUID | None = None,
    test_run_id: uuid.UUID | None = None,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: Annotated[
        str | None,
        Query(max_length=200, description="Error message or exception type."),
    ] = None,
):
    """Most recent failures first."""
    result = FailureService(session).list_failures(
        page=page.page,
        page_size=page.page_size,
        classification=classification,
        analysis_status=analysis_status,
        review_status=review_status,
        jira_status=jira_status,
        confidence_min=confidence_min,
        confidence_max=confidence_max,
        flakiness_level=flakiness_level,
        failure_signature_id=failure_signature_id,
        cluster_id=cluster_id,
        test_case_id=test_case_id,
        test_run_id=test_run_id,
        suite_id=suite_id,
        framework=framework,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    return paginated(result)


@router.get(
    "/{failure_id}",
    response_model=DataResponse[FailureDetail],
    summary="Get one failure",
    responses={404: {"description": "The failure does not exist."}},
)
def get_failure(failure_id: uuid.UUID, session: DbSession):
    """Source error text and normalized text are returned as separate fields."""
    return {"data": FailureService(session).get_failure(failure_id)}


@router.get(
    "/{failure_id}/history",
    response_model=DataResponse[FailureHistory],
    summary="Historical context for one failure",
    responses={404: {"description": "The failure does not exist."}},
)
def get_failure_history(
    failure_id: uuid.UUID,
    session: DbSession,
    failure_limit: Annotated[
        int | None,
        Query(
            ge=1,
            le=100,
            description="Maximum previous failures and candidates to include.",
        ),
    ] = None,
):
    """Has this happened before, and what changed since last time?

    Backs the Historical Test Behavior section of the Failure Detail page
    (docs/10_API_SPECIFICATION.md section 17). Deterministic retrieval over
    persisted executions: the failure under investigation never appears in its
    own history, and related candidates report the criteria they matched
    rather than an asserted common cause.
    """
    service = FailureService(session)
    failure = service.get_failure(failure_id)
    return {
        "data": HistoricalIntelligenceService(session).get_failure_history(
            failure, failure_limit=failure_limit
        )
    }


# ---------------------------------------------------------------------------
# AI analysis
# ---------------------------------------------------------------------------


@router.post(
    "/{failure_id}/analyze",
    response_model=DataResponse[AIAnalysisDetail],
    status_code=status.HTTP_201_CREATED,
    summary="Run AI failure analysis",
    responses={
        404: {"description": "The failure does not exist."},
        422: {"description": "The AI returned a response that failed validation."},
        503: {"description": "AI analysis is not configured or unavailable."},
        504: {"description": "The AI provider did not respond in time."},
    },
)
def analyze_failure(failure_id: uuid.UUID, session: DbSession):
    """Analyse a failure and persist a new current analysis version.

    Synchronous: the response describes what was actually stored, so the API
    never reports a classification before one exists
    (docs/10_API_SPECIFICATION.md section 12).

    The confidence score in the response is derived by the application from
    the model's declared findings; the model does not supply it.
    """
    return _run_analysis(failure_id, session)


@router.post(
    "/{failure_id}/reanalyze",
    response_model=DataResponse[AIAnalysisDetail],
    status_code=status.HTTP_201_CREATED,
    summary="Re-run AI failure analysis",
    responses={
        404: {"description": "The failure does not exist."},
        422: {"description": "The AI returned a response that failed validation."},
        503: {"description": "AI analysis is not configured or unavailable."},
        504: {"description": "The AI provider did not respond in time."},
    },
)
def reanalyze_failure(failure_id: uuid.UUID, session: DbSession):
    """Create a new analysis version without disturbing earlier ones.

    Identical mechanics to ``/analyze`` - every analysis appends a version,
    so there is no path that overwrites a previous conclusion
    (docs/07_AI_ARCHITECTURE.md section 46). Exposed separately because the
    API specification names it and because the caller's intent differs
    (docs/10_API_SPECIFICATION.md section 25).
    """
    return _run_analysis(failure_id, session)


@router.get(
    "/{failure_id}/analyses",
    response_model=PaginatedResponse[AIAnalysisListItem],
    summary="Analysis history for one failure",
    responses={404: {"description": "The failure does not exist."}},
)
def list_failure_analyses(failure_id: uuid.UUID, session: DbSession):
    """Every analysis version, newest first.

    Superseded versions remain listed: preserving them is what makes an AI
    conclusion auditable (docs/06_DATA_MODEL.md section 17).
    """
    analyses = AIAnalysisService(session).list_analyses(failure_id)
    # A failure's analysis history is inherently short and is returned whole,
    # so there is one page. page_size stays at the configured default rather
    # than the row count: a failure with no analyses is a valid empty result,
    # not a zero-sized page (docs/10_API_SPECIFICATION.md section 65).
    return {
        "data": analyses,
        "pagination": {
            "page": 1,
            "page_size": max(len(analyses), DEFAULT_PAGE_SIZE),
            "total": len(analyses),
        },
    }


def _run_analysis(failure_id: uuid.UUID, session) -> dict:
    """Shared body for analyse and re-analyse.

    A provider or validation failure is persisted first and reported second,
    so the record of the attempt survives the error response.
    """
    service = AIAnalysisService(session)

    try:
        outcome = service.analyze(failure_id)
    except AINotConfiguredError as exc:
        # Nothing ran, so there is nothing to persist. Reported honestly
        # rather than answered with a canned classification
        # (docs/16_CLAUDE_DEVELOPMENT_RULES.md sections 9, 51).
        raise_for_analysis_error(exc)
        raise  # pragma: no cover - raise_for_analysis_error always raises

    session.commit()

    if not outcome.succeeded:
        raise_for_analysis_error(outcome.error)

    return {"data": serialize_analysis(outcome.analysis)}
