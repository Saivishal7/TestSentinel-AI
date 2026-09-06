"""Human review and feedback.

The authority hierarchy this service exists to enforce::

    Original execution evidence   what actually happened
            |
    AI analysis                   an advisory interpretation
            |
    Human review                  the authoritative final decision

Each level is a separate record. Recording a human decision writes a new
``HumanReview`` row and, at most, advances the failure's workflow status. It
never touches the raw error, the stack trace, the evidence, the execution, or
any ``AIAnalysis`` - so "the human decided X" and "the AI concluded Y" remain
independently readable for as long as both rows exist
(docs/05_SYSTEM_ARCHITECTURE.md sections 4.4, 22; docs/06 sections 22, 56).

WHAT IS APPEND-ONLY, AND WHY
----------------------------
``HumanReview`` has no status column and no ``is_current`` flag - the
documented entity (docs/06 section 21.2) carries a decision, not a lifecycle.
So a review is never edited. A reviewer who changes their mind appends a
second row and the first remains readable; "current" is simply the most
recent. That is what preserves the evidence that the original decision
existed, which docs/06 section 55 requires of an audit-sensitive workflow.

WHICH ANALYSIS WAS REVIEWED
---------------------------
Every review that concerns an AI conclusion is pinned to a specific
``analysis_id``. Re-analysis appends a new version and leaves the review
pointing at the version the human actually read, so a completed review stays
historically correct rather than being silently re-aimed at a conclusion
nobody reviewed (docs/06 sections 17, 48).

WHAT THIS SERVICE DOES NOT DO
-----------------------------
It performs no external action. It does not disable, skip, mute or quarantine
a test; it does not touch CI configuration or test code; it creates no Jira
record and calls no external system. A human review records a decision - the
action, where one is ever taken, belongs to a later documented workflow
(docs/16 sections 7, 23, 25).

Reference: docs/04_USER_WORKFLOWS.md sections 9, 11, 17
           docs/06_DATA_MODEL.md sections 21, 22, 23, 39, 48, 55, 56
           docs/10_API_SPECIFICATION.md sections 27, 28, 53, 54, 59
           docs/16_CLAUDE_DEVELOPMENT_RULES.md sections 23, 24, 66
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.db.models import (
    AIAnalysis,
    AIAnalysisStatus,
    Evidence,
    Failure,
    FailureClassification,
    FailureStatus,
    FlakinessResult,
    HumanFeedback,
    HumanFeedbackType,
    HumanReview,
    HumanReviewDecision,
    QuarantineReview,
)
from app.repositories import review as review_repo
from app.services.derived_state import sync_failure_derived_state

logger = get_logger(__name__)

#: Failure workflow states from which a human review may be recorded.
#:
#: Taken verbatim from the documented state model
#: (docs/04_USER_WORKFLOWS.md section 17). RESOLVED and OVERRIDDEN are
#: included deliberately: a reviewer must be able to revisit a decision, and
#: doing so appends a new review rather than editing the old one.
REVIEWABLE_FAILURE_STATES = frozenset(
    {
        FailureStatus.INGESTED,
        FailureStatus.PARSED,
        FailureStatus.ANALYSIS_PENDING,
        FailureStatus.ANALYZED,
        FailureStatus.CLASSIFIED,
        FailureStatus.HUMAN_REVIEW,
        FailureStatus.RESOLVED,
        FailureStatus.OVERRIDDEN,
    }
)

#: States an external action owns. Re-deciding a failure whose action is
#: pending or already taken would require a documented reconciliation
#: workflow, and none exists, so the transition is refused rather than
#: guessed (docs/10_API_SPECIFICATION.md section 54).
ACTION_OWNED_FAILURE_STATES = frozenset(
    {FailureStatus.ACTION_PENDING, FailureStatus.ACTIONED}
)

#: Where a decision leaves the failure in the documented workflow.
#:
#: ACCEPT and OVERRIDE conclude the review, and the state model names exactly
#: those two outcomes. REJECT and NEEDS_MORE_INVESTIGATION produce no final
#: classification, so the failure stays in HUMAN_REVIEW - the documented
#: pre-outcome state - rather than being marked resolved
#: (docs/04_USER_WORKFLOWS.md section 17).
FAILURE_STATUS_AFTER_DECISION: dict[HumanReviewDecision, FailureStatus] = {
    HumanReviewDecision.ACCEPT: FailureStatus.RESOLVED,
    HumanReviewDecision.OVERRIDE: FailureStatus.OVERRIDDEN,
    HumanReviewDecision.REJECT: FailureStatus.HUMAN_REVIEW,
    HumanReviewDecision.NEEDS_MORE_INVESTIGATION: FailureStatus.HUMAN_REVIEW,
}

#: Decisions that assert what the failure actually is. Only these may carry a
#: ``final_classification``; the other two record that the reviewer did not
#: reach one, and inventing a value for them would fabricate a decision.
DECISIONS_WITH_FINAL_CLASSIFICATION = frozenset(
    {HumanReviewDecision.ACCEPT, HumanReviewDecision.OVERRIDE}
)

#: Longest reviewer-supplied free text accepted, in characters.
#:
#: DERIVED: docs/10 section 53 requires string-length validation but names no
#: limit, and the underlying columns are unbounded TEXT. This bound is
#: generous enough for a real review rationale and small enough that a single
#: request cannot be used to load arbitrary bulk into the database.
MAX_NOTES_LENGTH = 5000

#: Matches the ``reviewer_id`` column width.
MAX_REVIEWER_ID_LENGTH = 255


@dataclass(frozen=True, slots=True)
class ReviewContext:
    """Everything a reviewer needs to decide, assembled once.

    Deliberately a composition of records rather than a flattened blob: the
    AI conclusion, the human decision, the deterministic flakiness numbers and
    the pattern grouping stay in separate fields so a UI cannot accidentally
    present one as another (docs/10 sections 58, 59).
    """

    failure: Failure
    current_analysis: AIAnalysis | None
    latest_review: HumanReview | None
    reviews: list[HumanReview]
    feedback: list[HumanFeedback]
    evidence: list[Evidence]
    flakiness: FlakinessResult | None
    quarantine: QuarantineReview | None
    available_decisions: list[HumanReviewDecision]


class HumanReviewService:
    """Records human decisions about failures and AI analyses."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # -- reads -----------------------------------------------------------

    def get_context(self, failure_id: uuid.UUID) -> ReviewContext:
        """Assemble the review workspace for one failure.

        Reads only. Every value is either persisted source data, a persisted
        derived record, or a decision already taken - nothing is computed
        here, and in particular no flakiness value is recalculated
        (docs/08_FLAKINESS_ENGINE.md section 47).
        """
        failure = self._require_failure(failure_id)
        analysis = review_repo.get_current_analysis(self._session, failure_id)
        reviews = review_repo.list_reviews(self._session, failure_id)
        test_case = failure.test_execution.test_case

        return ReviewContext(
            failure=failure,
            current_analysis=analysis,
            latest_review=reviews[0] if reviews else None,
            reviews=reviews,
            feedback=review_repo.list_feedback_for_failure(
                self._session, failure_id
            ),
            evidence=review_repo.evidence_for_failure(self._session, failure_id),
            flakiness=review_repo.current_flakiness(self._session, test_case.id),
            quarantine=review_repo.latest_quarantine_review(
                self._session, test_case.id
            ),
            available_decisions=self._available_decisions(failure, analysis),
        )

    def list_feedback(self, analysis_id: uuid.UUID) -> list[HumanFeedback]:
        self._require_analysis(analysis_id)
        return review_repo.list_feedback(self._session, analysis_id)

    # -- writes ----------------------------------------------------------

    def submit_review(
        self,
        failure_id: uuid.UUID,
        *,
        decision: HumanReviewDecision,
        final_classification: FailureClassification | None = None,
        notes: str | None = None,
        reviewer_id: str | None = None,
        analysis_id: uuid.UUID | None = None,
    ) -> HumanReview:
        """Record one human decision about a failure.

        Appends. No previous review, no AI analysis and no source artifact is
        modified by this call.
        """
        failure = self._require_failure(failure_id)
        notes = validated_review_text(notes, field="notes")
        reviewer_id = validated_reviewer_id(reviewer_id)

        self._guard_failure_state(failure, decision)
        analysis = self._resolve_reviewed_analysis(failure, analysis_id, decision)
        final_classification = self._resolve_final_classification(
            decision, final_classification, analysis
        )

        review = review_repo.insert_review(
            self._session,
            HumanReview(
                failure_id=failure.id,
                analysis_id=analysis.id if analysis is not None else None,
                reviewer_id=reviewer_id,
                decision=decision,
                final_classification=final_classification,
                notes=notes,
                # Not left to the column default. That default is
                # PostgreSQL's now(), the TRANSACTION timestamp: two decisions
                # written in one transaction would share it exactly, leaving
                # "which decision stands" to be settled by a random primary
                # key. clock_timestamp() is evaluated per statement, so
                # successive decisions always order by when they were made.
                # A Python timestamp is not used because the platform clock
                # can be coarser than two consecutive requests.
                created_at=func.clock_timestamp(),
                is_demo_data=failure.is_demo_data,
            ),
        )

        # DERIVED state on the failure. Source columns -
        # raw_error_message, stack_trace, failure_timestamp - are
        # untouched, here and in the derived-state sync below.
        failure.failure_status = FAILURE_STATUS_AFTER_DECISION[decision]
        self._session.flush()

        # A human decision can change the classification the product
        # stands behind, so the denormalised columns that answer the
        # documented filters are recomputed from the authoritative
        # records here too. This reads the review just written; it does
        # not modify it, nor any AIAnalysis (docs/06 sections 9.2, 56).
        sync_failure_derived_state(self._session, failure)

        logger.info(
            "Human review recorded",
            extra={
                "failure_id": str(failure.id),
                "review_id": str(review.id),
                "review_decision": decision.value,
                "final_classification": (
                    final_classification.value if final_classification else None
                ),
                "reviewed_analysis_id": (
                    str(analysis.id) if analysis is not None else None
                ),
                "reviewed_analysis_version": (
                    analysis.analysis_version if analysis is not None else None
                ),
                "failure_status": failure.failure_status.value,
            },
        )
        return review

    def submit_feedback(
        self,
        analysis_id: uuid.UUID,
        *,
        feedback_type: HumanFeedbackType,
        correct_classification: FailureClassification | None = None,
        comment: str | None = None,
        reviewer_id: str | None = None,
    ) -> HumanFeedback:
        """Record whether an AI classification was judged correct.

        Stored as evaluation data and nothing else. It does not change the
        analysis it describes, does not change the failure, and does not feed
        back into any model - that boundary is explicit in
        docs/07_AI_ARCHITECTURE.md section 38.
        """
        analysis = self._require_analysis(analysis_id)
        comment = validated_review_text(comment, field="comment")
        reviewer_id = validated_reviewer_id(reviewer_id)

        if analysis.status is not AIAnalysisStatus.COMPLETED:
            raise ConflictError(
                "This analysis did not complete, so it carries no "
                "classification to judge.",
                code="INVALID_STATE_TRANSITION",
                details={"analysis_status": analysis.status.value},
            )

        # Agreement is never inferred: the reviewer states it. What is
        # rejected is an incoherent pair - saying the AI was CORRECT while
        # supplying a different classification (docs/06 section 23.2).
        if (
            feedback_type is HumanFeedbackType.CORRECT
            and correct_classification is not None
            and correct_classification is not analysis.classification
        ):
            raise ValidationFailedError(
                "Feedback of CORRECT cannot supply a different "
                "classification. Use INCORRECT to record a correction.",
                details={
                    "ai_classification": (
                        analysis.classification.value
                        if analysis.classification
                        else None
                    ),
                    "correct_classification": correct_classification.value,
                },
            )

        feedback = review_repo.insert_feedback(
            self._session,
            HumanFeedback(
                analysis_id=analysis.id,
                failure_id=analysis.failure_id,
                reviewer_id=reviewer_id,
                feedback_type=feedback_type,
                correct_classification=correct_classification,
                comment=comment,
                # Per-statement, for the same reason as a review: the
                # column default is transaction-scoped and would not order
                # two entries written together.
                created_at=func.clock_timestamp(),
                is_demo_data=analysis.is_demo_data,
            ),
        )

        logger.info(
            "Human feedback recorded",
            extra={
                "analysis_id": str(analysis.id),
                "feedback_id": str(feedback.id),
                "feedback_type": feedback_type.value,
                "corrected": correct_classification is not None,
            },
        )
        return feedback

    # -- business rules --------------------------------------------------

    def _guard_failure_state(
        self, failure: Failure, decision: HumanReviewDecision
    ) -> None:
        """Validate the current state before validating the requested one."""
        if failure.failure_status in ACTION_OWNED_FAILURE_STATES:
            raise ConflictError(
                "An external action is pending or has already been taken for "
                "this failure, so its review outcome cannot be changed here.",
                code="INVALID_STATE_TRANSITION",
                details={
                    "failure_status": failure.failure_status.value,
                    "requested_decision": decision.value,
                },
            )
        if failure.failure_status not in REVIEWABLE_FAILURE_STATES:
            # Unreachable while the two sets partition FailureStatus; kept so
            # a future state added to the enum fails loudly instead of
            # silently becoming reviewable.
            raise ConflictError(
                "This failure is not in a state that can be reviewed.",
                code="INVALID_STATE_TRANSITION",
                details={"failure_status": failure.failure_status.value},
            )

    def _resolve_reviewed_analysis(
        self,
        failure: Failure,
        analysis_id: uuid.UUID | None,
        decision: HumanReviewDecision,
    ) -> AIAnalysis | None:
        """Pin the review to the analysis version the human actually read.

        An explicit id is honoured, so a reviewer can rule on v1 after v2
        exists. Otherwise the failure's current analysis is used - recorded
        by id, never left implicit, because "which conclusion was reviewed"
        must stay answerable after the next re-analysis.
        """
        analysis: AIAnalysis | None
        if analysis_id is not None:
            analysis = review_repo.get_analysis(self._session, analysis_id)
            if analysis is None:
                raise NotFoundError(
                    "The requested analysis does not exist.",
                    code="ANALYSIS_NOT_FOUND",
                )
            if analysis.failure_id != failure.id:
                raise ValidationFailedError(
                    "That analysis belongs to a different failure.",
                    details={"analysis_id": str(analysis_id)},
                )
        else:
            analysis = review_repo.get_current_analysis(self._session, failure.id)

        if analysis is None:
            # Reviewing a failure with no AI conclusion is legitimate - the
            # provider may be unconfigured. Accepting or overriding one is
            # not: there is nothing to accept, and nothing to override.
            if decision in DECISIONS_WITH_FINAL_CLASSIFICATION:
                raise ConflictError(
                    f"{decision.value} needs an AI analysis to act on, and "
                    "this failure has none.",
                    code="INVALID_STATE_TRANSITION",
                    details={"decision": decision.value},
                )
            return None

        if (
            decision in DECISIONS_WITH_FINAL_CLASSIFICATION
            and analysis.status is not AIAnalysisStatus.COMPLETED
        ):
            raise ConflictError(
                "That analysis did not complete, so it carries no "
                "classification to accept or override.",
                code="INVALID_STATE_TRANSITION",
                details={
                    "analysis_id": str(analysis.id),
                    "analysis_status": analysis.status.value,
                },
            )
        return analysis

    def _resolve_final_classification(
        self,
        decision: HumanReviewDecision,
        supplied: FailureClassification | None,
        analysis: AIAnalysis | None,
    ) -> FailureClassification | None:
        """Decide what the human's final classification is, if any.

        ACCEPT means "the AI's classification is my decision too", so it is
        recorded explicitly rather than left null - the final decision must be
        readable without re-deriving it from the AI record. Supplying a
        different value with ACCEPT is a contradiction, not an override, and
        is rejected so the reviewer picks OVERRIDE deliberately.
        """
        if decision not in DECISIONS_WITH_FINAL_CLASSIFICATION:
            if supplied is not None:
                raise ValidationFailedError(
                    f"{decision.value} records that no final classification "
                    "was reached, so it cannot carry one. Use OVERRIDE to "
                    "supply a different classification.",
                    details={"decision": decision.value},
                )
            return None

        assert analysis is not None  # guaranteed by _resolve_reviewed_analysis

        if decision is HumanReviewDecision.ACCEPT:
            if supplied is not None and supplied is not analysis.classification:
                raise ValidationFailedError(
                    "ACCEPT agrees with the AI classification. Use OVERRIDE "
                    "to record a different one.",
                    details={
                        "ai_classification": analysis.classification.value,
                        "supplied_classification": supplied.value,
                    },
                )
            return analysis.classification

        if supplied is None:
            raise ValidationFailedError(
                "OVERRIDE requires the classification the reviewer decided on.",
                details={"decision": decision.value},
            )
        return supplied

    def _available_decisions(
        self, failure: Failure, analysis: AIAnalysis | None
    ) -> list[HumanReviewDecision]:
        """The decisions this failure can currently receive.

        Derived from the same rules ``submit_review`` enforces, so the actions
        a UI offers and the actions the backend accepts cannot drift apart.
        The backend remains the authority either way (docs/16 section 14).
        """
        if failure.failure_status in ACTION_OWNED_FAILURE_STATES:
            return []
        has_conclusion = (
            analysis is not None and analysis.status is AIAnalysisStatus.COMPLETED
        )
        return [
            decision
            for decision in HumanReviewDecision
            if has_conclusion or decision not in DECISIONS_WITH_FINAL_CLASSIFICATION
        ]

    # -- lookups ---------------------------------------------------------

    def _require_failure(self, failure_id: uuid.UUID) -> Failure:
        failure = review_repo.get_failure_for_review(self._session, failure_id)
        if failure is None:
            raise NotFoundError(
                "The requested failure does not exist.", code="FAILURE_NOT_FOUND"
            )
        return failure

    def _require_analysis(self, analysis_id: uuid.UUID) -> AIAnalysis:
        analysis = review_repo.get_analysis(self._session, analysis_id)
        if analysis is None:
            raise NotFoundError(
                "The requested analysis does not exist.",
                code="ANALYSIS_NOT_FOUND",
            )
        return analysis


def validated_review_text(value: str | None, *, field: str) -> str | None:
    """Bound reviewer free text and normalise blank input to absent.

    The text itself is stored verbatim. Reviewer notes are user-supplied data
    and are never interpreted as instructions by any part of the system - no
    prompt reads them (docs/16 sections 48, 49).
    """
    if value is None:
        return None
    if len(value) > MAX_NOTES_LENGTH:
        raise ValidationFailedError(
            f"{field} may be at most {MAX_NOTES_LENGTH} characters.",
            details={"field": field, "max_length": MAX_NOTES_LENGTH},
        )
    stripped = value.strip()
    return stripped or None


def validated_reviewer_id(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > MAX_REVIEWER_ID_LENGTH:
        raise ValidationFailedError(
            f"reviewer_id may be at most {MAX_REVIEWER_ID_LENGTH} characters.",
            details={"field": "reviewer_id"},
        )
    return value.strip() or None


__all__ = [
    "ACTION_OWNED_FAILURE_STATES",
    "DECISIONS_WITH_FINAL_CLASSIFICATION",
    "FAILURE_STATUS_AFTER_DECISION",
    "HumanReviewService",
    "MAX_NOTES_LENGTH",
    "MAX_REVIEWER_ID_LENGTH",
    "REVIEWABLE_FAILURE_STATES",
    "ReviewContext",
    "validated_review_text",
    "validated_reviewer_id",
]
