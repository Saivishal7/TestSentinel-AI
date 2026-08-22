"""Integration status endpoints.

    GET  /integrations                      docs/10 section 49
    POST /integrations/{integration_id}/test  docs/10 section 50

The listing reports what is configured and what has actually been verified,
as separate facts. The test endpoint performs a real request and records its
real outcome - it is the only thing in the application that can write
CONNECTED (docs/12 sections 6, 9).

No credential is ever returned. The configuration block carries the base URL,
project key and issue type only.

Reference: docs/10_API_SPECIFICATION.md sections 49, 50
           docs/12_JIRA INTEGRATION.md sections 6, 9, 10, 41
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.v1.deps import DbSession
from app.schemas.common import DEFAULT_PAGE_SIZE, DataResponse, PaginatedResponse
from app.schemas.jira import IntegrationResponse
from app.services.integrations import IntegrationService, IntegrationView

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get(
    "",
    response_model=PaginatedResponse[IntegrationResponse],
    summary="List external integrations",
)
def list_integrations(session: DbSession):
    """Configured integrations and their last verified state.

    A configured integration is never reported as connected on the strength
    of its configuration alone; ``is_configured`` and ``is_verified`` are
    separate fields for exactly that reason.
    """
    views = IntegrationService(session).list_integrations()
    session.commit()
    items = [_serialize(view) for view in views]
    # The integration registry is inherently short and is returned whole.
    return {
        "data": items,
        "pagination": {
            "page": 1,
            "page_size": max(len(items), DEFAULT_PAGE_SIZE),
            "total": len(items),
        },
    }


@router.post(
    "/{integration_id}/test",
    response_model=DataResponse[IntegrationResponse],
    summary="Test an integration connection",
    responses={404: {"description": "The integration does not exist."}},
)
def test_integration_connection(integration_id: uuid.UUID, session: DbSession):
    """Contact the external system and record what actually happened.

    Returns 200 with the recorded outcome whether or not the check succeeded:
    a failed verification is the answer to the question that was asked, not
    an error in the request. The stored status is written from the real
    result and never from configuration alone.
    """
    view = IntegrationService(session).test_connection(integration_id)
    session.commit()
    return {"data": _serialize(view)}


def _serialize(view: IntegrationView) -> dict:
    integration = view.integration
    return {
        "id": integration.id,
        "integration_type": integration.integration_type,
        "name": integration.name,
        "status": integration.status,
        "is_configured": view.is_configured,
        "is_verified": view.is_verified,
        "configuration": view.configuration_summary,
        "last_connection_test_at": integration.last_connection_test_at,
        "last_connection_error": integration.last_connection_error,
        "created_at": integration.created_at,
        "updated_at": integration.updated_at,
    }


__all__ = ["router"]
