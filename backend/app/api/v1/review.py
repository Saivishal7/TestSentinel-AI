"""Human review and feedback endpoints.

Two documented paths, each with the documented write plus the read the review
workflow needs:

    POST /failures/{failure_id}/review     docs/10 section 27.1
    GET  /failures/{failure_id}/review     the review state behind that write
    POST /analysis/{analysis_id}/feedback  docs/10 section 28
    GET  /analysis/{analysis_id}/feedback  the feedback recorded there

No new resource path is introduced. The reads exist because a decision that
cannot be read back is not auditable, and because docs/10 section 17 lists
Human Review as part of a failure's investigation context.

Routes validate, delegate, and shape the response. Every rule about which
decisions are legal, which analysis is being reviewed, and what a decision
does to the failure's workflow state lives in the service
(docs/16 sections 13, 14).

ERROR MAPPING
-------------
* failure or analysis unknown          -> 404
* decision inconsistent with itself    -> 422 VALIDATION_ERROR
* decision illegal in the current state -> 409 INVALID_STATE_TRANSITION
* database unavailable                 -> 503, via the shared handler

Reference: docs/10_API_SPECIFICATION.md sections 17, 27, 28, 53, 54, 59, 61
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.api.v1.deps import DbSession
from app.db.models import AIAnalysis, Evidence, HumanReview, HumanReviewDecision
from app.schemas.common import DEFAULT_PAGE_SIZE, DataResponse, PaginatedResponse
from app.schemas.review import (
    FailureReviewState,
    HumanFeedbackRequest,
    HumanFeedbackResponse,
    HumanReviewRequest,
    HumanReviewResponse,
)
from app.services.review import HumanReviewService, ReviewContext

router = APIRouter(tags=["human-review"])


# ---------------------------------------------------------------------------
# Human review
# ---------------------------------------------------------------------------


@router.post(
    "/failures/{failure_id}/review",
    response_model=DataResponse[HumanReviewResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Record a human review decision",
    responses={
        404: {"description": "The failure or the named analysis does not exist."},
        409: {"description": "The decision is not valid in the current state."},
        422: {"description": "The decision and its fields are inconsistent."},
    },
)
def submit_review(
    failure_id: uuid.UUID, payload: HumanReviewRequest, session: DbSession
):
    """Record what a human decided about this failure.

    Appends a new review. The AI analysis, the failure's source error text,
    its stack trace, its evidence and its execution are all left exactly as
    they were - a human decision is recorded alongside the AI's conclusion,
    never in place of it (docs/06 section 22).

    No test is disabled, no CI configuration is touched and no external system
    is contacted.
    """
    service = HumanReviewService(session)
    review = service.submit_review(
        failure_id,
        decision=payload.decision,
        final_classification=payload.final_classification,
        notes=payload.notes,
        reviewer_id=payload.reviewer_id,
        analysis_id=payload.analysis_id,
    )
    session.commit()
    return {"data": _serialize_review(review)}


@router.get(
    "/failures/{failure_id}/review",
    response_model=DataResponse[FailureReviewState],
    summary="Review state for one failure",
    responses={404: {"description": "The failure does not exist."}},
)
def get_review_state(failure_id: uuid.UUID, session: DbSession):
    """The complete review workspace: AI conclusion, human decision, context.

    The AI's conclusion and the human's decision arrive as separate objects,
    so neither can be mistaken for the other. Flakiness figures are read from
    the persisted flakiness result and are not recalculated here; signature
    and cluster grouping is offered as recurrence context and never as a
    cause (docs/08 section 47; docs/06 section 14.3).
    """
    context = HumanReviewService(session).get_context(failure_id)
    return {"data": _serialize_state(context)}


# ---------------------------------------------------------------------------
# Human feedback
# ---------------------------------------------------------------------------


@router.post(
    "/analysis/{analysis_id}/feedback",
    response_model=DataResponse[HumanFeedbackResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Record feedback about an AI analysis",
    responses={
        404: {"description": "The analysis does not exist."},
        409: {"description": "The analysis did not complete."},
        422: {"description": "The feedback fields are inconsistent."},
    },
)
def submit_feedback(
    analysis_id: uuid.UUID, payload: HumanFeedbackRequest, session: DbSession
):
    """Record whether this analysis was judged correct.

    Stored as evaluation data against the exact analysis version reviewed. It
    does not modify that analysis, does not change the failure, and does not
    feed back into any model (docs/07 section 38).
    """
    feedback = HumanReviewService(session).submit_feedback(
        analysis_id,
        feedback_type=payload.feedback_type,
        correct_classification=payload.correct_classification,
        comment=payload.comment,
        reviewer_id=payload.reviewer_id,
    )
    session.commit()
    return {"data": feedback}


@router.get(
    "/analysis/{analysis_id}/feedback",
    response_model=PaginatedResponse[HumanFeedbackResponse],
    summary="Feedback history for one AI analysis",
    responses={404: {"description": "The analysis does not exist."}},
)
def list_feedback(analysis_id: uuid.UUID, session: DbSession):
    """Every piece of feedback recorded against this analysis, newest first.

    Feedback is append-only, so a reviewer who reconsiders leaves both
    entries here rather than replacing the first.
    """
    items = HumanReviewService(session).list_feedback(analysis_id)
    # Feedback on one analysis version is inherently short and is returned
    # whole. page_size stays at the configured default rather than the row
    # count, so an empty result is a valid empty page rather than a
    # zero-sized one (docs/10 section 65).
    return {
        "data": items,
        "pagination": {
            "page": 1,
            "page_size": max(len(items), DEFAULT_PAGE_SIZE),
            "total": len(items),
        },
    }


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _serialize_review(review: HumanReview) -> dict:
    """Shape one decision, carrying the reviewed analysis version with it.

    The version travels alongside the id so a reader can tell at a glance
    which conclusion was reviewed without a second request.
    """
    return {
        "id": review.id,
        "failure_id": review.failure_id,
        "analysis_id": review.analysis_id,
        "analysis_version": (
            review.analysis.analysis_version if review.analysis else None
        ),
        "decision": review.decision,
        "final_classification": review.final_classification,
        "notes": review.notes,
        "reviewer_id": review.reviewer_id,
        "created_at": review.created_at,
        "updated_at": review.updated_at,
        "is_demo_data": review.is_demo_data,
    }


def _serialize_ai(analysis: AIAnalysis | None) -> dict | None:
    """Shape the AI's conclusion, or report honestly that there is none."""
    if analysis is None:
        return None
    snapshot = analysis.context_snapshot or {}
    return {
        "analysis_id": analysis.id,
        "analysis_version": analysis.analysis_version,
        "is_current": analysis.is_current,
        "status": analysis.status,
        "classification": analysis.classification,
        "confidence_score": analysis.confidence_score,
        "confidence_level": analysis.confidence_level,
        "confidence_rubric_version": analysis.confidence_rubric_version,
        "confidence_breakdown": snapshot.get("confidence_breakdown"),
        "summary": analysis.summary,
        "explanation": analysis.explanation,
        "recommended_action": analysis.recommended_action,
        "supporting_evidence": analysis.supporting_evidence or [],
        "missing_evidence": analysis.missing_evidence or [],
        "contradictions": analysis.contradictions or [],
        "error_reason": analysis.error_reason,
        "created_at": analysis.created_at,
    }


def _serialize_evidence(item: Evidence) -> dict:
    """Shape one evidence pointer.

    Availability and size, never content. An unavailable artifact is reported
    as unavailable rather than replaced (docs/06 section 11.4).
    """
    return {
        "evidence_id": item.id,
        "evidence_type": item.evidence_type,
        "source": item.source,
        "is_available": item.is_available,
        "has_inline_content": item.content is not None,
        "has_file_reference": item.file_reference is not None,
        "content_size_bytes": item.content_size_bytes,
        "mime_type": item.mime_type,
        "timestamp": item.timestamp,
    }


def _serialize_flakiness(result) -> dict | None:
    if result is None:
        return None
    return {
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
    }


def _serialize_pattern(failure) -> dict | None:
    """Shape the grouping context, if the failure has one.

    Counts come from the cluster's stored figures, which the pattern service
    refreshes on every assignment. The disclaimer travels with them, because
    a shared pattern is not a shared cause.
    """
    signature = failure.signature
    cluster = failure.cluster
    if signature is None and cluster is None:
        return None
    return {
        "signature_id": signature.id if signature else None,
        "signature_key": signature.signature_key if signature else None,
        "exception_type": signature.exception_type if signature else None,
        "http_status": signature.http_status if signature else None,
        "endpoint": signature.endpoint if signature else None,
        "application_component": (
            signature.application_component if signature else None
        ),
        "cluster_id": cluster.id if cluster else None,
        "cluster_name": cluster.name if cluster else None,
        "similarity_score": cluster.similarity_score if cluster else None,
        "cluster_status": cluster.status.value if cluster else None,
        "occurrence_count": cluster.occurrence_count if cluster else None,
        "affected_test_count": cluster.affected_test_count if cluster else None,
        "affected_suite_count": cluster.affected_suite_count if cluster else None,
        "affected_environment_count": None,
    }


def serialize_quarantine(review) -> dict | None:
    """Shape a quarantine review. Shared with the quarantine endpoints."""
    if review is None:
        return None
    return {
        "id": review.id,
        "test_case_id": review.test_case_id,
        "test_case": review.test_case,
        "triggering_failure_id": review.triggering_failure_id,
        "recommendation_id": review.recommendation_id,
        "recommendation_type": (
            review.recommendation.recommendation_type
            if review.recommendation
            else None
        ),
        "status": review.status,
        "reason": review.reason,
        "flakiness_value": review.flakiness_value,
        "reviewer_id": review.reviewer_id,
        "review_notes": review.review_notes,
        "reviewed_at": review.reviewed_at,
        "created_at": review.created_at,
        "updated_at": review.updated_at,
        "is_demo_data": review.is_demo_data,
    }


def _serialize_state(context: ReviewContext) -> dict:
    """Assemble the review workspace response."""
    failure = context.failure
    standing = context.latest_review
    analysis = context.current_analysis

    agrees: bool | None = None
    if standing is not None:
        if standing.decision is HumanReviewDecision.ACCEPT:
            agrees = True
        elif standing.decision is HumanReviewDecision.OVERRIDE:
            agrees = False

    reviewed_is_current: bool | None = None
    if standing is not None and standing.analysis_id is not None:
        reviewed_is_current = (
            analysis is not None and analysis.id == standing.analysis_id
        )

    return {
        "failure_id": failure.id,
        "test_case": failure.test_execution.test_case,
        "failure_status": failure.failure_status,
        "has_been_reviewed": bool(context.reviews),
        "ai": _serialize_ai(analysis),
        "human": _serialize_review(standing) if standing else None,
        "final_classification": (
            standing.final_classification if standing else None
        ),
        "human_agrees_with_ai": agrees,
        "reviewed_analysis_is_current": reviewed_is_current,
        "available_decisions": context.available_decisions,
        "history": [_serialize_review(item) for item in context.reviews],
        "feedback": context.feedback,
        "evidence": [_serialize_evidence(item) for item in context.evidence],
        "flakiness": _serialize_flakiness(context.flakiness),
        "pattern": _serialize_pattern(failure),
        "quarantine": serialize_quarantine(context.quarantine),
    }
