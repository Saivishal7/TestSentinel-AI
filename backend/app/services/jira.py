"""The Jira defect workflow.

    Failure -> eligibility -> draft -> edit -> approve -> submit -> issue

Every step is a validated transition. The service owns all of it; the route
validates input and the client moves bytes.

THE THREE FACTS THIS SERVICE KEEPS APART
----------------------------------------
    AI:     "likely a genuine functional defect"   -> AIAnalysis
    Human:  "approved for Jira"                    -> JiraDraft.status/approved_at
    Jira:   "PROJ-1234 was created"                -> JiraIssue

They live in three records and are never collapsed into one status. A draft
that is APPROVED has not been submitted; a draft that is SUBMITTED has a
JiraIssue row, and that row exists only because Jira confirmed creation
(docs/12 sections 5, 26, 42, 61).

APPROVAL IS ENFORCED HERE, NOT IN THE UI
----------------------------------------
``submit`` re-reads the stored draft and refuses unless the persisted status
and ``approved_at`` both show a recorded human approval. No request field can
substitute for it, and no caller can reach the Jira client another way
(docs/12 section 26; docs/16 section 14).

DUPLICATE PROTECTION, AND ITS HONEST LIMIT
------------------------------------------
Before any external call the service checks whether this draft already
produced an issue and returns that issue instead of creating a second one; a
unique constraint on ``jira_issues.jira_draft_id`` backs the rule in the
database. A draft already in SUBMITTING is refused, so two concurrent submits
cannot both call Jira.

What this cannot do is make submission exactly-once across a **timeout**. If
Jira does not answer, the issue may or may not exist, and no application-side
mechanism can tell without asking Jira. That case is recorded as
indeterminate and surfaced as such so a human checks before retrying, rather
than being rounded to success or failure (docs/12 sections 34, 35, 52).

Reference: docs/12_JIRA INTEGRATION.md sections 4, 5, 12-30, 33-43, 51-54
           docs/10_API_SPECIFICATION.md sections 36-43
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.db.models import (
    AIAnalysisStatus,
    FailureClassification,
    JiraDraft,
    JiraDraftStatus,
    JiraIssue,
)
from app.jira.client import JiraClient, get_client, is_configured
from app.jira.contracts import IssueRequest
from app.jira.drafting import DraftSources, compose_draft
from app.jira.errors import JiraError, JiraNotConfiguredError
from app.repositories import jira as jira_repo
from app.schemas.common import Page

logger = get_logger(__name__)

#: The only classification the documented defect-drafting workflow serves.
#: Flaky, environment and test-script failures follow their own documented
#: paths and are never silently turned into defects
#: (docs/12 section 5; docs/16 section 25).
ELIGIBLE_CLASSIFICATION = FailureClassification.GENUINE_FUNCTIONAL_DEFECT

#: Fields a reviewer may change before approval (docs/10 section 38).
EDITABLE_FIELDS = frozenset(
    {
        "title",
        "summary",
        "description",
        "environment",
        "expected_result",
        "actual_result",
        "steps_to_reproduce",
    }
)

#: Provenance a reviewer may never change. Editing the draft must not rewrite
#: which failure, execution, analysis or review it came from
#: (docs/12 section 54).
IMMUTABLE_FIELDS = frozenset(
    {
        "id",
        "failure_id",
        "analysis_id",
        "test_run_id",
        "recommendation_id",
        "human_review_id",
        "classification",
        "confidence_score",
        "status",
        "approved_by",
        "approved_at",
        "evidence_references",
        "screenshot_references",
        "error_message",
        "stack_trace",
        "ai_generated_snapshot",
    }
)

#: States a reviewer may still edit from.
#:
#: APPROVED is included, and editing from it clears the approval: a reviewer
#: who spots a mistake after approving should fix it rather than start over,
#: and the safety property - that the text submitted is text a human approved
#: - is preserved by requiring a fresh approval afterwards.
#:
#: REJECTED and SUBMITTED are excluded. A rejected draft is closed, and a
#: submitted one describes an issue that already exists in Jira.
EDITABLE_STATES = frozenset(
    {
        JiraDraftStatus.DRAFT,
        JiraDraftStatus.UNDER_REVIEW,
        JiraDraftStatus.EDITED,
        JiraDraftStatus.APPROVED,
        JiraDraftStatus.FAILED_SUBMISSION,
    }
)

#: States a reviewer may approve from.
APPROVABLE_STATES = frozenset(
    {
        JiraDraftStatus.DRAFT,
        JiraDraftStatus.UNDER_REVIEW,
        JiraDraftStatus.EDITED,
        JiraDraftStatus.FAILED_SUBMISSION,
    }
)

#: States a reviewer may reject from. An approved-but-unsubmitted draft can
#: still be rejected; a submitted one cannot, because the issue exists.
REJECTABLE_STATES = frozenset(
    {
        JiraDraftStatus.DRAFT,
        JiraDraftStatus.UNDER_REVIEW,
        JiraDraftStatus.EDITED,
        JiraDraftStatus.APPROVED,
        JiraDraftStatus.FAILED_SUBMISSION,
    }
)

#: States submission may start from. FAILED_SUBMISSION is included so a
#: transient failure can be retried without re-approval - the approval was
#: recorded and is preserved (docs/12 section 33).
SUBMITTABLE_STATES = frozenset(
    {JiraDraftStatus.APPROVED, JiraDraftStatus.FAILED_SUBMISSION}
)

#: Longest free text accepted in an edited field, in characters.
#:
#: DERIVED: docs/10 section 53 requires length validation but names no limit.
#: The summary bound is Jira's own practical single-line limit; the body bound
#: is generous for a defect description while keeping one request from loading
#: arbitrary bulk.
MAX_SUMMARY_LENGTH = 255
MAX_BODY_LENGTH = 32000
MAX_REVIEWER_LENGTH = 255


@dataclass(frozen=True, slots=True)
class SubmissionOutcome:
    """The result of one submission attempt."""

    draft: JiraDraft
    issue: JiraIssue | None
    error: JiraError | None = None
    #: True when the issue already existed and no external call was made.
    was_already_submitted: bool = False

    @property
    def succeeded(self) -> bool:
        return self.issue is not None


class JiraDraftService:
    """Generates, edits, approves and submits Jira defect drafts."""

    def __init__(
        self, session: Session, *, client: JiraClient | None = None
    ) -> None:
        self._session = session
        self._settings = get_settings()
        # Injectable so tests drive the whole workflow without a live Jira.
        # Resolution is deferred: constructing the service must not fail when
        # Jira is unconfigured, because drafting and review still work.
        self._client_override = client

    # -- reads -----------------------------------------------------------

    def get_draft(self, draft_id: uuid.UUID) -> JiraDraft:
        draft = jira_repo.get_draft(self._session, draft_id)
        if draft is None:
            raise NotFoundError(
                "The requested Jira draft does not exist.",
                code="JIRA_DRAFT_NOT_FOUND",
            )
        return draft

    def list_drafts(self, **filters) -> Page:
        return jira_repo.list_drafts(self._session, **filters)

    def get_issue(self, issue_id: uuid.UUID) -> JiraIssue:
        issue = jira_repo.get_issue(self._session, issue_id)
        if issue is None:
            raise NotFoundError(
                "The requested Jira issue does not exist.",
                code="JIRA_ISSUE_NOT_FOUND",
            )
        return issue

    # -- generation ------------------------------------------------------

    def create_draft(self, failure_id: uuid.UUID) -> JiraDraft:
        """Prepare a defect draft for an eligible failure.

        Writes a TestSentinel AI record only. Nothing external is contacted,
        and the failure, its evidence and its analysis are untouched.
        """
        failure = jira_repo.get_failure_for_drafting(self._session, failure_id)
        if failure is None:
            raise NotFoundError(
                "The requested failure does not exist.", code="FAILURE_NOT_FOUND"
            )

        existing = jira_repo.open_draft_for_failure(self._session, failure_id)
        if existing is not None:
            # Returning the draft already under review beats creating a rival
            # one that a reviewer might approve by accident.
            raise ConflictError(
                "This failure already has a Jira draft awaiting review.",
                code="JIRA_DRAFT_ALREADY_EXISTS",
                details={
                    "jira_draft_id": str(existing.id),
                    "status": existing.status.value,
                },
            )

        analysis = jira_repo.current_analysis(self._session, failure_id)
        review = jira_repo.latest_review(self._session, failure_id)
        self._require_eligible(failure_id, analysis, review)

        execution = failure.test_execution
        test_case = execution.test_case
        sources = DraftSources(
            failure=failure,
            execution=execution,
            test_case=test_case,
            test_run=execution.test_run,
            environment=execution.environment,
            analysis=analysis,
            recommendation=jira_repo.jira_recommendation(self._session, failure_id),
            human_review=review,
            signature=failure.signature,
            cluster=failure.cluster,
            flakiness=jira_repo.current_flakiness(self._session, test_case.id),
            evidence=jira_repo.evidence_for_failure(self._session, failure_id),
            previous_failure_count=jira_repo.previous_failure_count(
                self._session,
                test_case_id=test_case.id,
                exclude_failure_id=failure_id,
            ),
        )
        composed = compose_draft(sources)

        draft = jira_repo.insert_draft(
            self._session,
            JiraDraft(
                failure_id=failure.id,
                analysis_id=analysis.id if analysis is not None else None,
                test_run_id=execution.test_run_id,
                recommendation_id=(
                    sources.recommendation.id
                    if sources.recommendation is not None
                    else None
                ),
                human_review_id=review.id if review is not None else None,
                title=composed.title,
                summary=composed.summary,
                description=composed.description,
                environment=composed.environment,
                test_name=composed.test_name,
                expected_result=composed.expected_result,
                actual_result=composed.actual_result,
                steps_to_reproduce=composed.steps_to_reproduce,
                error_message=composed.error_message,
                stack_trace=composed.stack_trace,
                logs_reference=composed.logs_reference,
                screenshot_references=composed.screenshot_references,
                evidence_references=composed.evidence_references,
                # Copied from the authoritative analysis, never recomputed
                # (docs/07 section 27.3).
                classification=self._effective_classification(analysis, review),
                confidence_score=(
                    analysis.confidence_score if analysis is not None else None
                ),
                historical_context=composed.historical_context,
                status=JiraDraftStatus.DRAFT,
                ai_generated_snapshot=composed.as_snapshot(),
                is_demo_data=failure.is_demo_data,
            ),
        )

        logger.info(
            "Jira draft generated",
            extra={
                "jira_draft_id": str(draft.id),
                "failure_id": str(failure.id),
                "analysis_id": str(analysis.id) if analysis else None,
                "draft_classification": (
                    draft.classification.value if draft.classification else None
                ),
            },
        )
        return draft

    # -- editing ---------------------------------------------------------

    def edit_draft(self, draft_id: uuid.UUID, changes: dict) -> JiraDraft:
        """Apply reviewer edits to the documented editable fields.

        Editing moves the draft to EDITED and clears any prior approval: a
        reviewer must approve the version that will actually be submitted, so
        a change cannot ride in behind an approval given for different text.
        """
        draft = self.get_draft(draft_id)

        if draft.status not in EDITABLE_STATES:
            raise ConflictError(
                f"A draft in {draft.status.value} cannot be edited.",
                code="INVALID_STATE_TRANSITION",
                details={"status": draft.status.value},
            )

        applied = {
            name: _validated_field(name, value)
            for name, value in changes.items()
            if value is not None and name in EDITABLE_FIELDS
        }
        if not applied:
            raise ValidationFailedError(
                "No editable field was supplied.",
                details={"editable_fields": sorted(EDITABLE_FIELDS)},
            )

        for name, value in applied.items():
            setattr(draft, name, value)

        draft.status = JiraDraftStatus.EDITED
        draft.approved_by = None
        draft.approved_at = None
        self._session.flush()

        logger.info(
            "Jira draft edited",
            extra={
                "jira_draft_id": str(draft.id),
                "edited_fields": sorted(applied),
            },
        )
        return draft

    # -- approval --------------------------------------------------------

    def approve_draft(
        self, draft_id: uuid.UUID, *, approved_by: str | None = None
    ) -> JiraDraft:
        """Record explicit human approval.

        Approval authorises submission; it does not perform it. Nothing
        external is contacted here (docs/10 section 39).
        """
        draft = self.get_draft(draft_id)
        approved_by = _validated_reviewer(approved_by)

        if draft.status not in APPROVABLE_STATES:
            raise ConflictError(
                f"A draft in {draft.status.value} cannot be approved.",
                code="INVALID_STATE_TRANSITION",
                details={"status": draft.status.value},
            )

        draft.status = JiraDraftStatus.APPROVED
        draft.approved_by = approved_by
        draft.approved_at = datetime.now(UTC)
        draft.rejected_reason = None
        self._session.flush()

        logger.info(
            "Jira draft approved",
            extra={
                "jira_draft_id": str(draft.id),
                "approved_by": approved_by,
                # Stated explicitly: approval is not submission.
                "submitted": False,
            },
        )
        return draft

    def reject_draft(
        self,
        draft_id: uuid.UUID,
        *,
        reason: str | None = None,
        rejected_by: str | None = None,
    ) -> JiraDraft:
        """Record that a reviewer declined to raise this defect.

        The draft, the failure and the analysis all remain
        (docs/10 section 40).
        """
        draft = self.get_draft(draft_id)
        reason = _validated_field("rejected_reason", reason) if reason else None
        rejected_by = _validated_reviewer(rejected_by)

        if draft.status not in REJECTABLE_STATES:
            raise ConflictError(
                f"A draft in {draft.status.value} cannot be rejected.",
                code="INVALID_STATE_TRANSITION",
                details={"status": draft.status.value},
            )

        draft.status = JiraDraftStatus.REJECTED
        draft.rejected_reason = reason
        # Approval is cleared: a rejected draft carries no authorisation.
        draft.approved_by = None
        draft.approved_at = None
        self._session.flush()

        logger.info(
            "Jira draft rejected",
            extra={
                "jira_draft_id": str(draft.id),
                "rejected_by": rejected_by,
                "jira_issue_created": False,
            },
        )
        return draft

    # -- submission ------------------------------------------------------

    def submit_draft(
        self,
        draft_id: uuid.UUID,
        *,
        confirm_no_existing_issue: bool = False,
        confirmed_by: str | None = None,
    ) -> SubmissionOutcome:
        """Create the Jira issue for an approved draft.

        The order of checks is the safety property: existing issue, then
        state, then recorded approval, then an unresolved unknown outcome,
        then demo isolation, then configuration. Only when all pass is
        anything sent.
        """
        draft = self.get_draft(draft_id)

        # 1. Already done? Return what exists; contact nobody.
        existing = jira_repo.get_issue_for_draft(self._session, draft.id)
        if existing is not None:
            logger.info(
                "Jira submission skipped; issue already exists",
                extra={
                    "jira_draft_id": str(draft.id),
                    "jira_issue_key": existing.external_issue_key,
                },
            )
            return SubmissionOutcome(
                draft=draft, issue=existing, was_already_submitted=True
            )

        # 2. State.
        if draft.status is JiraDraftStatus.SUBMITTING:
            raise ConflictError(
                "A submission for this draft is already in progress.",
                code="JIRA_SUBMISSION_IN_PROGRESS",
                details={"status": draft.status.value},
            )
        if draft.status not in SUBMITTABLE_STATES:
            raise ConflictError(
                f"A draft in {draft.status.value} cannot be submitted. "
                "Explicit human approval is required first.",
                code="JIRA_APPROVAL_REQUIRED",
                details={"status": draft.status.value},
            )

        # 3. Recorded approval - the business rule, verified server-side
        #    against stored state rather than anything in the request.
        if draft.approved_at is None:
            raise ConflictError(
                "This draft carries no recorded human approval.",
                code="JIRA_APPROVAL_REQUIRED",
                details={"status": draft.status.value},
            )

        # 4. An earlier attempt whose outcome is unknown. Jira may already
        #    hold the issue; a retry is a deliberate human decision made
        #    after checking, never an automatic one (docs/12 sections 34,
        #    35, 52). The draft stays FAILED_SUBMISSION either way.
        if submission_outcome_unconfirmed(draft):
            if not confirm_no_existing_issue:
                raise ConflictError(
                    "The previous submission of this draft was not confirmed "
                    "by Jira, so the issue may already exist. Check the Jira "
                    "project first. If no issue was created, retry with "
                    "confirmation; if one was, do not resubmit.",
                    code="JIRA_SUBMISSION_OUTCOME_UNCONFIRMED",
                    details={"status": draft.status.value},
                )
            logger.info(
                "Jira resubmission after an unconfirmed outcome",
                extra={
                    "jira_draft_id": str(draft.id),
                    "confirmed_no_existing_issue": True,
                    "confirmed_by": _validated_reviewer(confirmed_by),
                },
            )

        # 5. Demo isolation. Demo records and demo deployments never reach a
        #    real Jira: demo data must not leak into a real external system
        #    (docs/14 section 59; docs/16 section 10; docs/12 section 44).
        if self._settings.demo_mode or draft.is_demo_data:
            raise ConflictError(
                "Demo drafts are never submitted to a real Jira project, and "
                "no Jira submission is made while DEMO_MODE is on.",
                code="JIRA_DEMO_SUBMISSION_BLOCKED",
                details={
                    "demo_mode": self._settings.demo_mode,
                    "is_demo_data": draft.is_demo_data,
                },
            )

        # 6. Content and configuration.
        self._require_submittable_content(draft)
        client = self._resolve_client()

        # Marked in-flight and committed before the call, so a second request
        # arriving during the call is refused rather than sending twice.
        draft.status = JiraDraftStatus.SUBMITTING
        draft.submission_error = None
        self._session.flush()
        self._session.commit()

        request = IssueRequest(
            project_key=client.project_key,
            issue_type=self._settings.jira_issue_type,
            # ``summary`` is the field docs/10 section 38 makes editable for
            # this purpose, so it decides the Jira summary line. ``title``
            # is only a fallback for a draft that somehow has none.
            summary=(draft.summary or draft.title or "")[:MAX_SUMMARY_LENGTH],
            description=draft.description or "",
        )

        try:
            created = client.create_issue(request)
        except JiraError as exc:
            return self._record_failure(draft, exc)

        issue = jira_repo.insert_issue(
            self._session,
            JiraIssue(
                jira_draft_id=draft.id,
                failure_id=draft.failure_id,
                # Every value below came from Jira's response.
                external_issue_key=created.key,
                external_issue_id=created.issue_id,
                jira_project=created.project_key,
                jira_url_reference=created.url,
                status=created.status,
                external_created_at=created.created_at,
                is_demo_data=draft.is_demo_data,
            ),
        )
        draft.status = JiraDraftStatus.SUBMITTED
        draft.submission_error = None
        self._session.flush()

        logger.info(
            "Jira issue created",
            extra={
                "jira_draft_id": str(draft.id),
                "jira_issue_key": issue.external_issue_key,
                "failure_id": str(draft.failure_id),
            },
        )
        return SubmissionOutcome(draft=draft, issue=issue)

    # -- business rules --------------------------------------------------

    def _require_eligible(self, failure_id, analysis, review) -> None:
        """Only a genuine functional defect enters the drafting workflow.

        The effective classification is the standing human decision when one
        exists, otherwise the current AI classification. That ordering is the
        documented authority hierarchy: human review is authoritative for the
        final decision, and the AI's conclusion is advisory
        (docs/06 section 56; docs/12 section 5).
        """
        if analysis is None:
            raise ConflictError(
                "This failure has no AI analysis, so it is not eligible for "
                "defect drafting.",
                code="JIRA_DRAFT_NOT_ELIGIBLE",
                details={"failure_id": str(failure_id)},
            )
        if analysis.status is not AIAnalysisStatus.COMPLETED:
            raise ConflictError(
                "The current analysis did not complete, so it carries no "
                "classification to act on.",
                code="JIRA_DRAFT_NOT_ELIGIBLE",
                details={"analysis_status": analysis.status.value},
            )

        effective = self._effective_classification(analysis, review)
        if effective is not ELIGIBLE_CLASSIFICATION:
            raise ConflictError(
                "Defect drafting applies to failures classified as "
                f"{ELIGIBLE_CLASSIFICATION.value}. This failure is "
                f"{effective.value if effective else 'unclassified'}.",
                code="JIRA_DRAFT_NOT_ELIGIBLE",
                details={
                    "ai_classification": (
                        analysis.classification.value
                        if analysis.classification
                        else None
                    ),
                    "effective_classification": (
                        effective.value if effective else None
                    ),
                },
            )

    @staticmethod
    def _effective_classification(analysis, review):
        """The classification the product currently stands behind."""
        if review is not None and review.final_classification is not None:
            return review.final_classification
        return analysis.classification if analysis is not None else None

    def _require_submittable_content(self, draft: JiraDraft) -> None:
        """Jira needs a summary and a description; refuse before calling."""
        missing = [
            name
            for name in ("summary", "description")
            if not (getattr(draft, name) or "").strip()
        ]
        if not (draft.title or draft.summary or "").strip():
            missing.append("title")
        if missing:
            raise ValidationFailedError(
                "The draft is missing fields Jira requires.",
                details={"missing_fields": sorted(set(missing))},
            )

    def _resolve_client(self) -> JiraClient:
        if self._client_override is not None:
            return self._client_override
        if not is_configured(self._settings):
            raise JiraNotConfiguredError(
                "Jira is not configured, so the draft cannot be submitted. "
                "The draft and its approval have been preserved."
            )
        return get_client(self._settings)

    def _record_failure(
        self, draft: JiraDraft, error: JiraError
    ) -> SubmissionOutcome:
        """Record a real failure state and keep everything else intact.

        The draft, its edits and its approval all survive. No issue record is
        written, because none was confirmed (docs/12 sections 33, 54).
        """
        draft.status = JiraDraftStatus.FAILED_SUBMISSION
        draft.submission_error = _error_reason(error)
        self._session.flush()

        logger.warning(
            "Jira submission failed",
            extra={
                "jira_draft_id": str(draft.id),
                "jira_error_code": error.code,
                "retryable": error.retryable,
                "outcome_indeterminate": error.indeterminate,
            },
        )
        return SubmissionOutcome(draft=draft, issue=None, error=error)


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _validated_field(name: str, value: str) -> str:
    """Bound an edited field and normalise blank input.

    The text is stored verbatim. Reviewer-authored draft content is data: no
    prompt in the application reads it, and nothing in it can change how the
    workflow behaves (docs/16 sections 48, 49).
    """
    limit = MAX_SUMMARY_LENGTH if name in {"title", "summary"} else MAX_BODY_LENGTH
    if len(value) > limit:
        raise ValidationFailedError(
            f"{name} may be at most {limit} characters.",
            details={"field": name, "max_length": limit},
        )
    stripped = value.strip()
    if not stripped:
        raise ValidationFailedError(
            f"{name} cannot be blank.", details={"field": name}
        )
    return stripped


def _validated_reviewer(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > MAX_REVIEWER_LENGTH:
        raise ValidationFailedError(
            f"reviewer identity may be at most {MAX_REVIEWER_LENGTH} characters.",
            details={"field": "approved_by"},
        )
    return value.strip() or None


def _error_reason(error: JiraError) -> str:
    """A short, non-secret description of why a submission failed.

    Error codes and bounded external detail only - never a credential, a
    token, or a full stack trace (docs/12 sections 40, 41).
    """
    if error.indeterminate:
        return (
            f"{error.code}: {error.message} The outcome is unknown; verify in "
            "Jira before retrying."
        )
    if error.detail:
        return f"{error.code}: {error.message} ({error.detail})"
    return f"{error.code}: {error.message}"


def submission_outcome_unconfirmed(draft: JiraDraft) -> bool:
    """Whether the last attempt ended with Jira neither confirming nor refusing.

    Read from the error code recorded by :func:`_error_reason`, the same
    record the API reports from, so the two cannot disagree.
    """
    from app.jira.errors import JiraTimeoutError

    return (
        draft.status is JiraDraftStatus.FAILED_SUBMISSION
        and (draft.submission_error or "").startswith(f"{JiraTimeoutError.code}:")
    )


def jira_is_configured() -> bool:
    """Whether a submission could be attempted with the current settings."""
    return is_configured(get_settings())


__all__ = [
    "APPROVABLE_STATES",
    "EDITABLE_FIELDS",
    "EDITABLE_STATES",
    "ELIGIBLE_CLASSIFICATION",
    "IMMUTABLE_FIELDS",
    "JiraDraftService",
    "MAX_BODY_LENGTH",
    "MAX_SUMMARY_LENGTH",
    "REJECTABLE_STATES",
    "SUBMITTABLE_STATES",
    "SubmissionOutcome",
    "jira_is_configured",
    "submission_outcome_unconfirmed",
]
