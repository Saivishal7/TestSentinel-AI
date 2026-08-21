"""AI analysis endpoints.

Routes validate inputs, delegate, and shape the response. No provider call,
no prompt, no confidence arithmetic happens here
(docs/10 section 71; docs/16 section 13).

ERROR MAPPING
-------------
The distinction the API preserves is between "we could not run the analysis"
and "we ran it and the result was unusable":

* AI not configured                   -> 503 AI_NOT_CONFIGURED
* provider unreachable / rate limited -> 503, analysis stored as FAILED
* provider timeout                    -> 504, analysis stored as FAILED
* unusable response                   -> 422, analysis stored as INVALID_OUTPUT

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
    ProviderRateLimitError,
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
    """
    if isinstance(error, AINotConfiguredError):
        raise AppError(
            "AI analysis is not configured. Set AI_PROVIDER and the "
            "corresponding API key.",
            code=error.code,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if isinstance(error, ProviderTimeoutError):
        raise AppError(
            "The AI provider did not respond in time. The failure and its "
            "evidence are preserved; you can retry the analysis.",
            code=error.code,
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        )
    if isinstance(error, InvalidModelOutputError):
        raise AppError(
            "The AI provider returned a response that failed validation. No "
            "classification was recorded.",
            code=error.code,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if isinstance(error, ProviderRateLimitError):
        raise AppError(
            "The AI provider rate-limited the request. You can retry the "
            "analysis shortly.",
            code=error.code,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    raise AppError(
        "AI analysis could not be completed. The failure and its evidence "
        "are preserved; you can retry.",
        code=getattr(error, "code", "AI_PROVIDER_ERROR"),
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    )
