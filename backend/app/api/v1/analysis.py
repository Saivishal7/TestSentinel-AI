"""AI analysis endpoints.

Routes validate inputs, delegate, and shape the response. No provider call,
no prompt, no confidence arithmetic happens here
(docs/10 section 71; docs/16 section 13).

ERROR MAPPING
-------------
The distinction the API preserves is between "we could not run the analysis"
and "we ran it and the result was unusable":

* AI not configured                   -> 503 AI_NOT_CONFIGURED
* key rejected / unknown model /
  request refused (e.g. no credit)    -> 502, analysis stored as FAILED
* provider unreachable / rate limited
  / safety refusal                    -> 503, analysis stored as FAILED
* provider timeout                    -> 504, analysis stored as FAILED
* unusable or truncated response      -> 422, analysis stored as INVALID_OUTPUT

Every error response carries the specific, actionable message of the error
that occurred and ``details.retryable``.

In every case the failure and its evidence are untouched, the attempt is
recorded, and the caller can retry (docs/07 sections 44, 67;
docs/10 section 66).

Reference: docs/10_API_SPECIFICATION.md sections 20, 21, 23, 24, 25, 61
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.ai.errors import (
    AINotConfiguredError,
    InvalidModelOutputError,
    ModelOutputTruncatedError,
    ProviderAuthError,
    ProviderModelNotFoundError,
    ProviderRequestRejectedError,
    ProviderTimeoutError,
)
from app.api.v1.deps import DbSession
from app.core.errors import AppError
from app.db.models import AIAnalysis
from app.schemas.analysis import AIAnalysisDetail
from app.schemas.common import DataResponse
from app.services.analysis import AIAnalysisService

router = APIRouter(prefix="/analysis", tags=["ai-analysis"])


@router.get(
    "/{analysis_id}",
    response_model=DataResponse[AIAnalysisDetail],
    summary="Get one AI analysis",
    responses={404: {"description": "The analysis does not exist."}},
)
def get_analysis(analysis_id: uuid.UUID, session: DbSession):
    """Return a stored analysis, whatever state it ended in.

    A FAILED or INVALID_OUTPUT analysis is returned as such, never dressed up
    as a completed classification (docs/10 section 54).
    """
    analysis = AIAnalysisService(session).get_analysis(analysis_id)
    return {"data": serialize_analysis(analysis)}


def serialize_analysis(analysis: AIAnalysis) -> dict:
    """Shape a stored analysis for the API.

    The confidence breakdown and the flakiness context are lifted out of the
    stored snapshot so the response can explain its own numbers without the
    caller knowing how they are stored.
    """
    snapshot = analysis.context_snapshot or {}
    return {
        "id": analysis.id,
        "failure_id": analysis.failure_id,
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
        "historical_context_summary": analysis.historical_context_summary,
        "recommended_action": analysis.recommended_action,
        "supporting_evidence": analysis.supporting_evidence or [],
        "missing_evidence": analysis.missing_evidence or [],
        "contradictions": analysis.contradictions or [],
        "flakiness_context": snapshot.get("flakiness"),
        "model_provider": analysis.model_provider,
        "model_name": analysis.model_name,
        "prompt_version": analysis.prompt_version,
        "error_reason": analysis.error_reason,
        "recommendations": analysis.recommendations,
        "started_at": analysis.started_at,
        "completed_at": analysis.completed_at,
        "created_at": analysis.created_at,
        "is_demo_data": analysis.is_demo_data,
    }


def raise_for_analysis_error(error) -> None:
    """Translate an AI error into the documented HTTP response.

    Called after the attempt has already been persisted, so the stored record
    survives regardless of the status code returned here.

    The message is the error's own. Each provider error already says what
    went wrong and what to change - "Anthropic rejected ANTHROPIC_API_KEY",
    "the model 'x' is not recognised" - and replacing that with one generic
    sentence is what left users retrying a request that could only fail the
    same way. ``details.retryable`` states whether retrying can help.
    """
    message = getattr(error, "message", None) or str(error)
    code = getattr(error, "code", "AI_PROVIDER_ERROR")
    details = {"retryable": bool(getattr(error, "retryable", True))}

    if isinstance(error, AINotConfiguredError):
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif isinstance(error, ProviderTimeoutError):
        status_code = status.HTTP_504_GATEWAY_TIMEOUT
    elif isinstance(error, InvalidModelOutputError):
        message = (
            f"{message} No classification was recorded."
            if isinstance(error, ModelOutputTruncatedError)
            else "The AI provider returned a response that failed validation "
            f"({message}). No classification was recorded."
        )
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    elif isinstance(
        error,
        (ProviderAuthError, ProviderModelNotFoundError, ProviderRequestRejectedError),
    ):
        # 502, as for Jira: the credentials and settings TestSentinel AI
        # holds for the provider were refused upstream. That says nothing
        # about the caller's own authorisation, so it is not a 401/403.
        status_code = status.HTTP_502_BAD_GATEWAY
    else:
        # Unavailable, rate-limited, refused by safety systems: the service
        # could not produce an analysis right now.
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    raise AppError(message, code=code, status_code=status_code, details=details)
