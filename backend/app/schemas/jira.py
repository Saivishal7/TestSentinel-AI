"""API schemas for Jira drafting, submission and integration status.

The response shape keeps three facts visibly separate, because collapsing
them is how a product ends up claiming a defect was filed when it was not
(docs/12 sections 5, 26, 42):

* ``classification`` / ``confidence_score`` - what the AI concluded.
* ``status`` / ``approved_at`` / ``approved_by`` - what a human authorised.
* ``jira_issue`` - what Jira confirmed it created.

``jira_issue`` is present only when an external issue exists. There is no
placeholder key, no provisional URL, and no field a client could mistake for
one.

Secrets never appear here. The Jira integration schema carries the base URL,
project key and issue type; the account email and API token are absent by
construction (docs/12 sections 40, 41).

Reference: docs/06_DATA_MODEL.md sections 26, 27, 28, 29, 30, 31
           docs/10_API_SPECIFICATION.md sections 36-43, 49, 50
           docs/11_FRONTEND_UI.md sections 37, 38, 39, 40
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from app.db.models.enums import (
    FailureClassification,
    IntegrationStatus,
    IntegrationType,
    JiraDraftStatus,
)
from app.schemas.common import ApiModel, RequestModel
from app.schemas.resources import TestCaseSummary
from app.services.jira import (
    MAX_BODY_LENGTH,
    MAX_REVIEWER_LENGTH,
    MAX_SUMMARY_LENGTH,
)

#: Shown alongside every draft, so no client can present a prepared draft as
#: a filed defect (docs/12 section 5).
DRAFT_NOTE = (
    "This is a TestSentinel AI defect draft. No Jira issue exists until the "
    "draft is explicitly approved by a human and Jira confirms creation."
)


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class JiraDraftEditRequest(RequestModel):
    """Reviewer edits to the documented editable fields (docs/10 section 38).

    Only these fields may be changed. Provenance - the failure, execution,
    run, analysis, review, evidence references and the AI's confidence - is
    absent from this model and cannot be edited through the API.
    """

    title: str | None = Field(default=None, max_length=MAX_SUMMARY_LENGTH)
    summary: str | None = Field(default=None, max_length=MAX_SUMMARY_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_BODY_LENGTH)
    environment: str | None = Field(default=None, max_length=MAX_BODY_LENGTH)
    expected_result: str | None = Field(default=None, max_length=MAX_BODY_LENGTH)
    actual_result: str | None = Field(default=None, max_length=MAX_BODY_LENGTH)
    steps_to_reproduce: str | None = Field(
        default=None, max_length=MAX_BODY_LENGTH
    )


class JiraApprovalRequest(RequestModel):
    """Explicit human approval to submit (docs/10 section 39)."""

    approved_by: str | None = Field(
        default=None,
        max_length=MAX_REVIEWER_LENGTH,
        description=(
            "Identity of the approver, where the caller can supply one. "
            "TestSentinel AI has no authentication layer yet, so this is "
            "recorded as given and is not verified."
        ),
    )


class JiraSubmitRequest(RequestModel):
    """Optional confirmation for retrying an unconfirmed submission.

    Only consulted when the previous attempt's outcome is unknown. In every
    other state the body may be omitted entirely.
    """

    confirm_no_existing_issue: bool = Field(
        default=False,
        description=(
            "The reviewer checked Jira and found no issue created by the "
            "earlier, unconfirmed attempt. Required to retry after such an "
            "attempt, so a duplicate defect is never created blindly "
            "(docs/12 sections 34, 35)."
        ),
    )
    confirmed_by: str | None = Field(default=None, max_length=MAX_REVIEWER_LENGTH)


class JiraRejectionRequest(RequestModel):
    """A reviewer declining to raise this defect (docs/10 section 40)."""

    reason: str | None = Field(default=None, max_length=MAX_BODY_LENGTH)
    rejected_by: str | None = Field(default=None, max_length=MAX_REVIEWER_LENGTH)


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class JiraIssueResponse(ApiModel):
    """An issue Jira confirmed it created.

    A row of this shape exists only because an external response supplied the
    key. Nothing here is derived locally (docs/12 sections 29, 42).
    """

    id: uuid.UUID
    jira_draft_id: uuid.UUID
    failure_id: uuid.UUID
    external_issue_key: str = Field(
        description="The exact key Jira returned. Never constructed locally."
    )
    external_issue_id: str | None = None
    jira_project: str | None = None
    jira_url_reference: str | None = Field(
        default=None, description="Link to the issue on the configured instance."
    )
    status: str | None = Field(
        default=None, description="External Jira workflow status, if known."
    )
    external_created_at: datetime | None = None
    created_at: datetime
    is_demo_data: bool


class EvidenceReferenceEntry(ApiModel):
    """One artifact the draft was built from."""

    evidence_id: uuid.UUID
    evidence_type: str | None = None
    source: str | None = None
    is_available: bool = Field(
        description=(
            "False records that a referenced artifact was not captured. A "
            "missing artifact is reported, never replaced with generated "
            "content."
        )
    )
    file_reference: str | None = None


class JiraDraftListItem(ApiModel):
    """One row of the Jira Drafts page (docs/11 section 37)."""

    id: uuid.UUID
    failure_id: uuid.UUID
    test_case: TestCaseSummary | None = None
    title: str | None = None
    classification: FailureClassification | None = None
    confidence_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Copied from the authoritative AI analysis. The Jira layer never "
            "recalculates or alters it."
        ),
    )
    status: JiraDraftStatus
    approved_by: str | None = None
    approved_at: datetime | None = None
    jira_issue_key: str | None = Field(
        default=None,
        description="Present only once Jira has confirmed creation.",
    )
    created_at: datetime
    updated_at: datetime
    is_demo_data: bool


class JiraDraftDetail(ApiModel):
    """The full draft, its provenance and its current state.

    Everything a review screen needs arrives in one response, already
    separated by origin: draft content, read-only provenance, the AI's
    conclusion, the human's approval, and the external result.
    """

    id: uuid.UUID
    status: JiraDraftStatus = Field(
        description=(
            "DRAFT and EDITED precede approval. APPROVED authorises "
            "submission but is not submission. SUBMITTED means Jira "
            "confirmed creation. FAILED_SUBMISSION means an attempt failed "
            "and the draft and approval were preserved."
        )
    )

    # -- Content, editable before approval -------------------------------
    title: str | None = None
    summary: str | None = None
    description: str | None = None
    environment: str | None = None
    expected_result: str | None = Field(
        default=None,
        description=(
            "Null when no assertion recorded one. It is never inferred from "
            "the test's name or purpose."
        ),
    )
    actual_result: str | None = None
    steps_to_reproduce: str | None = Field(
        default=None,
        description=(
            "Null when the source evidence captured no steps. A plausible "
            "sequence is never synthesised."
        ),
    )

    # -- Read-only provenance --------------------------------------------
    failure_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    test_run_id: uuid.UUID | None = None
    recommendation_id: uuid.UUID | None = None
    human_review_id: uuid.UUID | None = Field(
        default=None,
        description="The human review this draft was raised under, if any.",
    )
    test_case: TestCaseSummary | None = None
    test_name: str | None = None
    error_message: str | None = None
    stack_trace: str | None = None
    logs_reference: str | None = None
    screenshot_references: list[EvidenceReferenceEntry] = Field(
        default_factory=list
    )
    evidence_references: list[EvidenceReferenceEntry] = Field(
        default_factory=list
    )
    historical_context: str | None = None

    # -- AI conclusion, carried unchanged --------------------------------
    classification: FailureClassification | None = None
    confidence_score: int | None = Field(default=None, ge=0, le=100)

    # -- Human decision ---------------------------------------------------
    approved_by: str | None = None
    approved_at: datetime | None = None
    rejected_reason: str | None = None

    # -- External result --------------------------------------------------
    jira_issue: JiraIssueResponse | None = Field(
        default=None,
        description="Present only when Jira confirmed an issue was created.",
    )
    submission_error: str | None = Field(
        default=None,
        description="Why the last submission attempt failed. Never a secret.",
    )
    can_submit: bool = Field(
        description=(
            "Whether the backend would currently accept a submission. The "
            "backend re-checks on every request regardless."
        )
    )
    outcome_unconfirmed: bool = Field(
        default=False,
        description=(
            "True when the last submission ended without Jira confirming or "
            "refusing it (a timeout or a dropped connection after sending). "
            "The issue may exist. A retry is refused unless the reviewer "
            "states they checked Jira (confirm_no_existing_issue)."
        ),
    )
    is_retryable: bool | None = Field(
        default=None,
        description=(
            "After a failed submission: whether repeating the request could "
            "plausibly succeed. Null when no attempt has failed."
        ),
    )

    editable_fields: list[str] = Field(
        default_factory=list,
        description="Fields this draft currently accepts edits to.",
    )
    ai_generated_snapshot: dict | None = Field(
        default=None,
        description=(
            "The originally generated field values, kept so human edits stay "
            "distinguishable from the AI's wording."
        ),
    )

    created_at: datetime
    updated_at: datetime
    is_demo_data: bool
    draft_note: str = Field(default=DRAFT_NOTE)


class JiraSubmissionResponse(ApiModel):
    """The result of a submission attempt (docs/10 section 42)."""

    jira_issue_key: str
    jira_issue_id: str | None = None
    jira_url_reference: str | None = None
    status: JiraDraftStatus
    jira_draft_id: uuid.UUID
    failure_id: uuid.UUID
    already_submitted: bool = Field(
        description=(
            "True when this draft had already produced an issue, so no "
            "external call was made and no duplicate was created."
        )
    )


class IntegrationResponse(ApiModel):
    """One external integration's configuration and verified state.

    ``status`` uses the documented vocabulary. ``is_configured`` and
    ``is_verified`` are separate so a client never has to infer "configured
    but not yet checked" from a status name (docs/12 section 6).
    """

    id: uuid.UUID
    integration_type: IntegrationType
    name: str
    status: IntegrationStatus = Field(
        description=(
            "NOT_CONFIGURED: settings absent. DISCONNECTED: configured, no "
            "successful check recorded. CONNECTED: a check succeeded. ERROR: "
            "a check ran and failed."
        )
    )
    is_configured: bool = Field(
        description="Settings are present. This is NOT a connectivity claim."
    )
    is_verified: bool = Field(
        description="A real connectivity check succeeded."
    )
    configuration: dict[str, str] = Field(
        default_factory=dict,
        description="Non-secret settings only. Credentials are never returned.",
    )
    last_connection_test_at: datetime | None = None
    last_connection_error: str | None = None
    created_at: datetime
    updated_at: datetime


__all__ = [
    "DRAFT_NOTE",
    "EvidenceReferenceEntry",
    "IntegrationResponse",
    "JiraApprovalRequest",
    "JiraDraftDetail",
    "JiraDraftEditRequest",
    "JiraDraftListItem",
    "JiraIssueResponse",
    "JiraRejectionRequest",
    "JiraSubmissionResponse",
]
