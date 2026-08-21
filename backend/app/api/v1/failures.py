"""Failure endpoints.

Read-only in this phase. The documented write operations on a failure -
analyse, re-analyse, review, generate a Jira draft - all belong to later
phases and are absent rather than stubbed, because an endpoint that accepted
the request and did nothing would be exactly the false completeness
docs/16_CLAUDE_DEVELOPMENT_RULES.md section 9 forbids.

Reference: docs/10_API_SPECIFICATION.md sections 16, 17
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.v1.deps import DbSession, Pagination
from app.db.models import AnalysisStatus, FailureType
from app.schemas.common import DataResponse, PaginatedResponse, paginated
from app.schemas.resources import FailureDetail, FailureListItem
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
