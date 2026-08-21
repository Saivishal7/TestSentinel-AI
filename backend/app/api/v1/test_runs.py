"""Test run endpoints.

Read-only in this phase. Runs are created by ingestion
(``POST /api/v1/test-runs/ingest``), which is Phase 4 - so that route is
absent rather than stubbed.

Reference: docs/10_API_SPECIFICATION.md sections 8, 9, 10
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.v1.deps import DbSession, Pagination
from app.db.models import AnalysisStatus, ExecutionStatus, TestRunStatus
from app.schemas.common import DataResponse, PaginatedResponse, paginated
from app.schemas.resources import (
    TestExecutionListItem,
    TestRunDetail,
    TestRunListItem,
)
from app.services.resources import TestRunService

router = APIRouter(prefix="/test-runs", tags=["test-runs"])


@router.get(
    "",
    response_model=PaginatedResponse[TestRunListItem],
    summary="List ingested test runs",
)
def list_test_runs(
    session: DbSession,
    page: Pagination,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    status: TestRunStatus | None = None,
    analysis_status: AnalysisStatus | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: Annotated[
        str | None, Query(max_length=200, description="Run name or external run id.")
    ] = None,
):
    """Most recent runs first. An empty result is a valid answer, not an error."""
    result = TestRunService(session).list_runs(
        page=page.page,
        page_size=page.page_size,
        suite_id=suite_id,
        framework=framework,
        status=status,
        analysis_status=analysis_status,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    return paginated(result)


@router.get(
    "/{run_id}",
    response_model=DataResponse[TestRunDetail],
    summary="Get one test run",
    responses={404: {"description": "The run does not exist."}},
)
def get_test_run(run_id: uuid.UUID, session: DbSession):
    return {"data": TestRunService(session).get_run(run_id)}


@router.get(
    "/{run_id}/executions",
    response_model=PaginatedResponse[TestExecutionListItem],
    summary="List executions belonging to a run",
    responses={404: {"description": "The run does not exist."}},
)
def list_run_executions(
    run_id: uuid.UUID,
    session: DbSession,
    page: Pagination,
    status: ExecutionStatus | None = None,
    test_case_id: uuid.UUID | None = None,
    failure_only: Annotated[
        bool,
        Query(description="Only executions that produced a Failure record."),
    ] = False,
):
    result = TestRunService(session).list_executions(
        run_id,
        page=page.page,
        page_size=page.page_size,
        status=status,
        test_case_id=test_case_id,
        failure_only=failure_only,
    )
    return paginated(result)
