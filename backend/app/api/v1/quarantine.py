"""Quarantine review endpoints.

    GET  /quarantine/recommendations  docs/10 section 34.1
    GET  /quarantine/{review_id}      the recommendation behind the decision
    POST /quarantine/{review_id}      docs/10 section 35

There is no create endpoint. Quarantine recommendations are produced by
application logic from the deterministic flakiness result, never posted by a
client - docs/10 section 34.2 is explicit that the frontend must not be able
to fabricate one.

Deciding a recommendation records a human decision. It does not disable,
skip, mute or modify a test, and it does not touch CI configuration
(docs/06 section 25; docs/08 section 29).

Reference: docs/10_API_SPECIFICATION.md sections 34, 35, 54
           docs/11_FRONTEND_UI.md section 32
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.v1.deps import DbSession, Pagination
from app.api.v1.review import serialize_quarantine
from app.db.models import FlakinessLevel, QuarantineReviewStatus
from app.schemas.common import DataResponse, PaginatedResponse
from app.schemas.review import QuarantineDecisionRequest, QuarantineReviewResponse
from app.services.quarantine import QuarantineReviewService

router = APIRouter(prefix="/quarantine", tags=["quarantine-review"])


@router.get(
    "/recommendations",
    response_model=PaginatedResponse[QuarantineReviewResponse],
    summary="List quarantine recommendations",
)
def list_recommendations(
    session: DbSession,
    page: Pagination,
    status: QuarantineReviewStatus | None = None,
    test_case_id: uuid.UUID | None = None,
    suite_id: uuid.UUID | None = None,
    flakiness_level: FlakinessLevel | None = None,
    is_demo_data: bool | None = None,
):
    """Newest first.

    ``flakiness_level`` filters on the test case's stored current flakiness
    result, so this list and the flakiness views agree by construction.
    ``is_demo_data`` keeps demo records separable from real ones rather than
    silently mixed (docs/10 section 64).
    """
    result = QuarantineReviewService(session).list_recommendations(
        page=page.page,
        page_size=page.page_size,
        status=status,
        test_case_id=test_case_id,
        suite_id=suite_id,
        flakiness_level=flakiness_level,
        is_demo_data=is_demo_data,
    )
    return {
        "data": [serialize_quarantine(item) for item in result.items],
        "pagination": {
            "page": result.page,
            "page_size": result.page_size,
            "total": result.total,
        },
    }


@router.get(
    "/{review_id}",
    response_model=DataResponse[QuarantineReviewResponse],
    summary="Get one quarantine review",
    responses={404: {"description": "The quarantine review does not exist."}},
)
def get_quarantine_review(review_id: uuid.UUID, session: DbSession):
    """The recommendation, its justification, and any decision taken.

    A status of ACCEPTED means a human agreed the test should be reviewed for
    quarantine. It does not mean the test was disabled.
    """
    review = QuarantineReviewService(session).get(review_id)
    return {"data": serialize_quarantine(review)}


@router.post(
    "/{review_id}",
    response_model=DataResponse[QuarantineReviewResponse],
    summary="Decide a quarantine recommendation",
    responses={
        404: {"description": "The quarantine review does not exist."},
        409: {"description": "This recommendation has already been decided."},
    },
)
def decide_quarantine_review(
    review_id: uuid.UUID, payload: QuarantineDecisionRequest, session: DbSession
):
    """Record the human decision.

    Valid only from RECOMMENDED. A recommendation that has already been
    decided is terminal and the request is refused, so the first decision can
    never be overwritten by a second (docs/10 section 54).

    Nothing external happens as a result of this call.
    """
    review = QuarantineReviewService(session).decide(
        review_id,
        decision=payload.decision,
        notes=payload.notes,
        reviewer_id=payload.reviewer_id,
    )
    session.commit()
    return {"data": serialize_quarantine(review)}
