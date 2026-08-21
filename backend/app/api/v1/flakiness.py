"""Flaky-test listing endpoint.

Surfaces the tests whose historical PASS/FAIL behaviour is least stable, so a
QA lead does not have to open tests one at a time
(docs/10_API_SPECIFICATION.md section 30).

Read-only. Recalculation happens when new executions are ingested, and through
``FlakinessService.recalculate``; no endpoint here writes anything.

The per-test assessment lives on the test-case router, next to that resource's
other reads (docs/10_API_SPECIFICATION.md section 29).

Reference: docs/10_API_SPECIFICATION.md section 30
           docs/11_FRONTEND_UI.md section 30
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.v1.deps import DbSession, Pagination
from app.db.models import FlakinessLevel, FlakinessTrend
from app.schemas.common import PaginatedResponse, paginated
from app.schemas.flakiness import FlakyTestListItem
from app.services.flakiness import FlakinessService

router = APIRouter(prefix="/flakiness", tags=["flakiness"])


@router.get(
    "/tests",
    response_model=PaginatedResponse[FlakyTestListItem],
    summary="List tests by current flakiness",
)
def list_flaky_tests(
    session: DbSession,
    page: Pagination,
    level: Annotated[
        FlakinessLevel | None,
        Query(
            description=(
                "Filter by flakiness band. INSUFFICIENT_HISTORY selects tests "
                "without enough valid executions to assess."
            )
        ),
    ] = None,
    trend: Annotated[
        FlakinessTrend | None,
        Query(description="Filter by direction of change in stability."),
    ] = None,
    min_score: Annotated[
        Decimal | None, Query(ge=0, le=100, description="Inclusive lower bound.")
    ] = None,
    max_score: Annotated[
        Decimal | None, Query(ge=0, le=100, description="Inclusive upper bound.")
    ] = None,
    suite_id: uuid.UUID | None = None,
    framework: str | None = None,
    search: Annotated[
        str | None,
        Query(max_length=200, description="Test name or stable identifier."),
    ] = None,
):
    """Least stable first.

    Tests without enough history sort last with a null score rather than being
    hidden or given a fabricated one.
    """
    result = FlakinessService(session).list_flaky_tests(
        page=page.page,
        page_size=page.page_size,
        level=level,
        trend=trend,
        min_score=min_score,
        max_score=max_score,
        suite_id=suite_id,
        framework=framework,
        search=search,
    )
    return paginated(
        result.model_copy(
            update={"items": [_to_list_item(row) for row in result.items]}
        )
    )


def _to_list_item(result) -> dict:
    """Flatten a stored result and its test case into one row."""
    return {
        "test_case": result.test_case,
        "total_valid_executions": result.total_valid_executions,
        "passed_executions": result.passed_executions,
        "failed_executions": result.failed_executions,
        "transition_count": result.transition_count,
        "possible_transitions": result.possible_transitions,
        "failure_rate": result.failure_rate,
        "flakiness_score": result.flakiness_score,
        "flakiness_level": result.flakiness_level,
        "recent_flakiness_score": result.recent_flakiness_score,
        "trend": result.trend,
        "calculation_version": result.calculation_version,
        "calculated_at": result.calculated_at,
        "is_demo_data": result.is_demo_data,
    }
