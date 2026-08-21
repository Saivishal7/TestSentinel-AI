"""Test case endpoints.

The execution-history endpoint is the one that matters most downstream: it is
the source of truth for a test's pass/fail sequence, which historical
intelligence (Phase 5) and flakiness (Phase 6) both build on. It returns
persisted executions, never a summary
(docs/10_API_SPECIFICATION.md section 60).

Reference: docs/10_API_SPECIFICATION.md sections 14, 15
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.v1.deps import DbSession, Pagination
from app.schemas.common import DataResponse, PaginatedResponse, paginated
from app.schemas.history import TestCaseHistory
from app.schemas.resources import (
    TestCaseDetail,
    TestCaseListItem,
    TestExecutionListItem,
)
from app.services.history import HistoricalIntelligenceService
from app.services.resources import TestCaseService

router = APIRouter(prefix="/test-cases", tags=["test-cases"])


@router.get(
    "",
    response_model=PaginatedResponse[TestCaseListItem],
    summary="List logical test cases",
)
def list_test_cases(
    session: DbSession,
    page: Pagination,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    search: Annotated[
        str | None,
        Query(max_length=200, description="Test name or stable identifier."),
    ] = None,
):
    result = TestCaseService(session).list_cases(
        page=page.page,
        page_size=page.page_size,
        suite_id=suite_id,
        framework=framework,
        search=search,
    )
    return paginated(result)


@router.get(
    "/{test_case_id}",
    response_model=DataResponse[TestCaseDetail],
    summary="Get one test case",
    responses={404: {"description": "The test case does not exist."}},
)
def get_test_case(test_case_id: uuid.UUID, session: DbSession):
    """Includes execution tallies, but no flakiness - that is Phase 6."""
    return {"data": TestCaseService(session).get_case_detail(test_case_id)}


@router.get(
    "/{test_case_id}/executions",
    response_model=PaginatedResponse[TestExecutionListItem],
    summary="Execution history for one test case",
    responses={404: {"description": "The test case does not exist."}},
)
def list_test_case_executions(
    test_case_id: uuid.UUID,
    session: DbSession,
    page: Pagination,
    newest_first: Annotated[
        bool,
        Query(
            description=(
                "Order by execution time descending. Set false for "
                "chronological order, which is how a pass/fail sequence reads."
            )
        ),
    ] = True,
):
    result = TestCaseService(session).list_executions(
        test_case_id,
        page=page.page,
        page_size=page.page_size,
        newest_first=newest_first,
    )
    return paginated(result)


@router.get(
    "/{test_case_id}/history",
    response_model=DataResponse[TestCaseHistory],
    summary="Historical intelligence for one test case",
    responses={404: {"description": "The test case does not exist."}},
)
def get_test_case_history(
    test_case_id: uuid.UUID,
    session: DbSession,
    failure_limit: Annotated[
        int | None,
        Query(
            ge=1,
            le=100,
            description=(
                "Maximum historical failures to include. The complete list "
                "is available from GET /failures?test_case_id=..."
            ),
        ),
    ] = None,
):
    """What happened to this test before, derived from persisted executions.

    Returns statistics, the milestones of the timeline, the recent pass/fail
    window, a per-environment breakdown and recent failures. No flakiness
    score and no AI: every number here is computed by deterministic
    application logic from source rows
    (docs/08_FLAKINESS_ENGINE.md section 47).
    """
    return {
        "data": HistoricalIntelligenceService(session).get_test_case_history(
            test_case_id, failure_limit=failure_limit
        )
    }
