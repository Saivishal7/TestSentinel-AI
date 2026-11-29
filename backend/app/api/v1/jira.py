"""Jira defect draft endpoints.

The seven documented operations (docs/10 sections 36-43, docs/12 section 58)::

    POST  /failures/{failure_id}/jira-draft   generate
    GET   /jira-drafts                        list
    GET   /jira-drafts/{draft_id}             read
    PATCH /jira-drafts/{draft_id}             edit
    POST  /jira-drafts/{draft_id}/approve     record approval
    POST  /jira-drafts/{draft_id}/reject      record rejection
    POST  /jira-drafts/{draft_id}/submit      create the issue in Jira
    GET   /jira-issues/{issue_id}             read a created issue

Only ``/submit`` contacts Jira. Generating, editing, approving and rejecting
are all local records, so the whole review workflow works with Jira offline
or unconfigured (docs/14 section 25).

ERROR MAPPING
-------------
    failure or draft unknown          -> 404
    not a genuine functional defect   -> 409 JIRA_DRAFT_NOT_ELIGIBLE
    not approved / wrong state        -> 409 JIRA_APPROVAL_REQUIRED
                                             INVALID_STATE_TRANSITION
    Jira unconfigured                 -> 503 JIRA_NOT_CONFIGURED
    Jira refused (401/403/404/400)    -> 502, draft FAILED_SUBMISSION
    Jira unavailable / rate limited   -> 503, draft FAILED_SUBMISSION
    Jira timed out (outcome unknown)  -> 504, draft FAILED_SUBMISSION

In every failing case the draft, its edits, its approval and all source data
are preserved, and no issue record is written.

Reference: docs/10_API_SPECIFICATION.md sections 36-43
           docs/12_JIRA INTEGRATION.md sections 26, 27, 33, 51, 58
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status as http_status

from app.api.v1.deps import DbSession, Pagination
from app.core.errors import AppError
from app.db.models import JiraDraft, JiraDraftStatus, JiraIssue
from app.jira.errors import (
    JiraAuthenticationError,
    JiraError,
    JiraNotConfiguredError,
    JiraPermissionError,
    JiraRateLimitedError,
    JiraTimeoutError,
    JiraUnavailableError,
)
from app.schemas.common import DataResponse, PaginatedResponse
from app.schemas.jira import (
    JiraApprovalRequest,
    JiraDraftDetail,
    JiraDraftEditRequest,
    JiraDraftListItem,
    JiraIssueResponse,
    JiraRejectionRequest,
    JiraSubmitRequest,
    JiraSubmissionResponse,
)
from app.services.jira import (
    EDITABLE_FIELDS,
    EDITABLE_STATES,
    SUBMITTABLE_STATES,
    JiraDraftService,
    submission_outcome_unconfirmed,
)

router = APIRouter(tags=["jira"])


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


@router.post(
    "/failures/{failure_id}/jira-draft",
    response_model=DataResponse[JiraDraftDetail],
    status_code=http_status.HTTP_201_CREATED,
    summary="Generate a Jira defect draft",
    responses={
        404: {"description": "The failure does not exist."},
        409: {
            "description": (
                "The failure is not eligible, or a draft already awaits review."
            )
        },
    },
)
def create_jira_draft(failure_id: uuid.UUID, session: DbSession):
    """Prepare a defect draft from what the system recorded.

    Nothing external is contacted and no Jira issue is created. The draft is
    composed from persisted records only: absent evidence is reported as
    absent rather than filled in, and reproduction steps are never
    synthesised (docs/12 sections 15, 18).
    """
    draft = JiraDraftService(session).create_draft(failure_id)
    session.commit()
    return {"data": _serialize_draft(draft)}


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


@router.get(
    "/jira-drafts",
    response_model=PaginatedResponse[JiraDraftListItem],
    summary="List Jira defect drafts",
)
def list_jira_drafts(
    session: DbSession,
    page: Pagination,
    status: JiraDraftStatus | None = None,
    failure_id: uuid.UUID | None = None,
    test_case_id: uuid.UUID | None = None,
    is_demo_data: bool | None = None,
):
    """Newest first. Backs the Jira Drafts page (docs/11 section 37)."""
    result = JiraDraftService(session).list_drafts(
        page=page.page,
        page_size=page.page_size,
        status=status,
        failure_id=failure_id,
        test_case_id=test_case_id,
        is_demo_data=is_demo_data,
    )
    return {
        "data": [_serialize_list_item(item) for item in result.items],
        "pagination": {
            "page": result.page,
            "page_size": result.page_size,
            "total": result.total,
        },
    }


@router.get(
    "/jira-drafts/{draft_id}",
    response_model=DataResponse[JiraDraftDetail],
    summary="Get one Jira defect draft",
    responses={404: {"description": "The draft does not exist."}},
)
def get_jira_draft(draft_id: uuid.UUID, session: DbSession):
    """The draft, its provenance, its approval state and any created issue."""
    return {"data": _serialize_draft(JiraDraftService(session).get_draft(draft_id))}


@router.get(
    "/jira-issues/{issue_id}",
    response_model=DataResponse[JiraIssueResponse],
    summary="Get one created Jira issue",
    responses={404: {"description": "The Jira issue does not exist."}},
)
def get_jira_issue(issue_id: uuid.UUID, session: DbSession):
    """A record of an issue Jira confirmed it created (docs/12 section 31).

    Every value is the one Jira returned. TestSentinel AI does not poll Jira
    for later changes, so the external status is what was recorded at
    creation.
    """
    return {"data": JiraDraftService(session).get_issue(issue_id)}


# ---------------------------------------------------------------------------
# Review workflow
# ---------------------------------------------------------------------------


@router.patch(
    "/jira-drafts/{draft_id}",
    response_model=DataResponse[JiraDraftDetail],
    summary="Edit a Jira defect draft",
    responses={
        404: {"description": "The draft does not exist."},
        409: {"description": "The draft cannot be edited in its current state."},
        422: {"description": "No editable field was supplied, or one was invalid."},
    },
)
def edit_jira_draft(
    draft_id: uuid.UUID, payload: JiraDraftEditRequest, session: DbSession
):
    """Change the documented editable fields.

    Provenance is not editable and is absent from the request model. Editing
    clears any prior approval, so the version submitted is always the version
    a human approved.
    """
    draft = JiraDraftService(session).edit_draft(
        draft_id, payload.model_dump(exclude_unset=True)
    )
    session.commit()
    return {"data": _serialize_draft(draft)}


@router.post(
    "/jira-drafts/{draft_id}/approve",
    response_model=DataResponse[JiraDraftDetail],
    summary="Approve a Jira defect draft",
    responses={
        404: {"description": "The draft does not exist."},
        409: {"description": "The draft cannot be approved in its current state."},
    },
)
def approve_jira_draft(
    draft_id: uuid.UUID, payload: JiraApprovalRequest, session: DbSession
):
    """Record explicit human approval.

    Approval authorises submission; it does not perform it. No Jira request
    is made by this endpoint (docs/10 section 39).
    """
    draft = JiraDraftService(session).approve_draft(
        draft_id, approved_by=payload.approved_by
    )
    session.commit()
    return {"data": _serialize_draft(draft)}


@router.post(
    "/jira-drafts/{draft_id}/reject",
    response_model=DataResponse[JiraDraftDetail],
    summary="Reject a Jira defect draft",
    responses={
        404: {"description": "The draft does not exist."},
        409: {"description": "The draft cannot be rejected in its current state."},
    },
)
def reject_jira_draft(
    draft_id: uuid.UUID, payload: JiraRejectionRequest, session: DbSession
):
    """Record that a reviewer declined to raise this defect.

    The draft, the failure and the analysis are all preserved, and no Jira
    issue is created (docs/10 section 40).
    """
    draft = JiraDraftService(session).reject_draft(
        draft_id, reason=payload.reason, rejected_by=payload.rejected_by
    )
    session.commit()
    return {"data": _serialize_draft(draft)}


@router.post(
    "/jira-drafts/{draft_id}/submit",
    response_model=DataResponse[JiraSubmissionResponse],
    summary="Submit an approved draft to Jira",
    responses={
        404: {"description": "The draft does not exist."},
        409: {
            "description": (
                "The draft is not approved, a submit is running, it is demo "
                "data, or an earlier attempt's outcome is unconfirmed."
            )
        },
        422: {"description": "The draft is missing fields Jira requires."},
        502: {"description": "Jira refused the request."},
        503: {"description": "Jira is not configured or is unavailable."},
        504: {"description": "Jira did not respond; the outcome is unknown."},
    },
)
def submit_jira_draft(
    draft_id: uuid.UUID,
    session: DbSession,
    payload: JiraSubmitRequest | None = None,
):
    """Create the Jira issue, after verifying approval server-side.

    The backend re-reads the stored draft and refuses unless its persisted
    status and approval timestamp show a recorded human approval. Frontend
    state is never trusted for this (docs/12 section 26).

    If the draft already produced an issue, that issue is returned and no
    external call is made.
    """
    service = JiraDraftService(session)

    try:
        outcome = service.submit_draft(
            draft_id,
            confirm_no_existing_issue=bool(
                payload and payload.confirm_no_existing_issue
            ),
            confirmed_by=payload.confirmed_by if payload else None,
        )
    except JiraNotConfiguredError as exc:
        # Nothing was sent, so there is no failure state to record.
        raise _as_app_error(exc, http_status.HTTP_503_SERVICE_UNAVAILABLE) from exc

    session.commit()

    if not outcome.succeeded:
        raise _submission_error(outcome.error)

    issue = outcome.issue
    return {
        "data": {
            "jira_issue_key": issue.external_issue_key,
            "jira_issue_id": issue.external_issue_id,
            "jira_url_reference": issue.jira_url_reference,
            "status": outcome.draft.status,
            "jira_draft_id": outcome.draft.id,
            "failure_id": outcome.draft.failure_id,
            "already_submitted": outcome.was_already_submitted,
        }
    }


# ---------------------------------------------------------------------------
# Error translation
# ---------------------------------------------------------------------------


def _submission_error(error: JiraError) -> AppError:
    """Map a Jira failure onto the documented HTTP response.

    Called after the attempt has been persisted, so the record of what
    happened survives the error response.
    """
    if isinstance(error, JiraTimeoutError):
        # 504: the request reached Jira but the answer did not come back. The
        # outcome is genuinely unknown and is reported as such.
        return _as_app_error(error, http_status.HTTP_504_GATEWAY_TIMEOUT)
    if isinstance(error, (JiraUnavailableError, JiraRateLimitedError)):
        return _as_app_error(error, http_status.HTTP_503_SERVICE_UNAVAILABLE)
    if isinstance(error, (JiraAuthenticationError, JiraPermissionError)):
        # 502, not 401/403: the credentials TestSentinel AI holds for Jira
        # failed, which says nothing about the caller's own authorisation.
        return _as_app_error(error, http_status.HTTP_502_BAD_GATEWAY)
    return _as_app_error(error, http_status.HTTP_502_BAD_GATEWAY)


def _as_app_error(error: JiraError, status_code: int) -> AppError:
    """Wrap a Jira error in the standard envelope, without secrets."""
    return AppError(
        error.message, code=error.code, status_code=status_code,
        details={
            "retryable": error.retryable,
            "outcome_indeterminate": error.indeterminate,
        },
    )


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _serialize_list_item(draft: JiraDraft) -> dict:
    return {
        "id": draft.id,
        "failure_id": draft.failure_id,
        "test_case": _test_case_of(draft),
        "title": draft.title,
        "classification": draft.classification,
        "confidence_score": draft.confidence_score,
        "status": draft.status,
        "approved_by": draft.approved_by,
        "approved_at": draft.approved_at,
        "jira_issue_key": (
            draft.jira_issue.external_issue_key if draft.jira_issue else None
        ),
        "created_at": draft.created_at,
        "updated_at": draft.updated_at,
        "is_demo_data": draft.is_demo_data,
    }


def _serialize_draft(draft: JiraDraft) -> dict:
    """Shape a draft, keeping AI, human and Jira facts in separate fields."""
    return {
        "id": draft.id,
        "status": draft.status,
        "title": draft.title,
        "summary": draft.summary,
        "description": draft.description,
        "environment": draft.environment,
        "expected_result": draft.expected_result,
        "actual_result": draft.actual_result,
        "steps_to_reproduce": draft.steps_to_reproduce,
        "failure_id": draft.failure_id,
        "analysis_id": draft.analysis_id,
        "test_run_id": draft.test_run_id,
        "recommendation_id": draft.recommendation_id,
        "human_review_id": draft.human_review_id,
        "test_case": _test_case_of(draft),
        "test_name": draft.test_name,
        "error_message": draft.error_message,
        "stack_trace": draft.stack_trace,
        "logs_reference": draft.logs_reference,
        "screenshot_references": draft.screenshot_references or [],
        "evidence_references": draft.evidence_references or [],
        "historical_context": draft.historical_context,
        "classification": draft.classification,
        "confidence_score": draft.confidence_score,
        "approved_by": draft.approved_by,
        "approved_at": draft.approved_at,
        "rejected_reason": draft.rejected_reason,
        "jira_issue": draft.jira_issue,
        "submission_error": draft.submission_error,
        "can_submit": (
            draft.status in SUBMITTABLE_STATES and draft.approved_at is not None
        ),
        "outcome_unconfirmed": submission_outcome_unconfirmed(draft),
        "is_retryable": _is_retryable(draft),
        "editable_fields": (
            sorted(EDITABLE_FIELDS) if draft.status in EDITABLE_STATES else []
        ),
        "ai_generated_snapshot": draft.ai_generated_snapshot,
        "created_at": draft.created_at,
        "updated_at": draft.updated_at,
        "is_demo_data": draft.is_demo_data,
    }


def _is_retryable(draft: JiraDraft) -> bool | None:
    """Whether a failed submission is worth repeating.

    Read from the error code the service recorded, so the answer the API
    gives matches the taxonomy the client layer assigned.
    """
    if draft.status is not JiraDraftStatus.FAILED_SUBMISSION:
        return None
    reason = draft.submission_error or ""
    from app.jira import errors as jira_errors

    for name in dir(jira_errors):
        candidate = getattr(jira_errors, name)
        if (
            isinstance(candidate, type)
            and issubclass(candidate, JiraError)
            and candidate is not JiraError
            and reason.startswith(f"{candidate.code}:")
        ):
            return candidate.retryable
    return None


def _test_case_of(draft: JiraDraft):
    failure = draft.failure
    if failure is None or failure.test_execution is None:
        return None
    return failure.test_execution.test_case


__all__ = ["router"]
