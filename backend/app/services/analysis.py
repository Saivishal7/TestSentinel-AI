"""AI failure-analysis orchestration.

Runs the documented pipeline, one stage per collaborator::

    Failure
      -> AnalysisContextBuilder   evidence + history + flakiness
      -> prompts                  system instructions + rendered context
      -> AIProvider               the only code that talks to a vendor
      -> schema.parse_model_output    strict validation, or INVALID_OUTPUT
      -> confidence.derive_confidence deterministic score, application-owned
      -> business validation
      -> AIAnalysis persisted
      -> Recommendation persisted

The split is the point. The model interprets; the application decides
anything with consequences (docs/07 sections 42, 60; docs/16 sections 14-16).

WHAT THIS SERVICE GUARANTEES
----------------------------
* A classification is persisted only when a response passed every check. A
  provider failure stores FAILED, an unusable response stores INVALID_OUTPUT,
  and neither carries a classification or a confidence value
  (docs/07 sections 43, 44, 67).
* Confidence is derived here from the model's declared findings and is never
  read from the response (section 27.3).
* Flakiness values pass through untouched and are snapshotted, so it is
  provable the model did not alter them (docs/08 section 48).
* Re-analysis appends a version; nothing is overwritten (section 46).
* The Failure and its Evidence are never modified, whatever happens.

Reference: docs/07_AI_ARCHITECTURE.md sections 3, 7, 8, 27, 33, 43, 44, 46, 67
           docs/10_API_SPECIFICATION.md sections 20-25
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.ai.confidence import RUBRIC_VERSION, derive_confidence, validate_confidence
from app.ai.context import AnalysisContextBuilder
from app.ai.contracts import AnalysisContext, ModelFindings, ProviderRequest
from app.ai.errors import (
    AIError,
    AINotConfiguredError,
    InvalidModelOutputError,
    ProviderError,
)
from app.ai.prompts import PROMPT_VERSION, SYSTEM_PROMPT, build_user_content
from app.ai.providers import AIProvider, get_provider
from app.ai.schema import OUTPUT_JSON_SCHEMA, parse_model_output
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import (
    AIAnalysis,
    AIAnalysisStatus,
    Failure,
    FailureClassification,
    Recommendation,
    RecommendationType,
)
from app.repositories import analysis as analysis_repo
from app.services.derived_state import sync_failure_derived_state

logger = get_logger(__name__)

#: Recommendation the application falls back to when the model's choice does
#: not fit its own classification. The documented mapping in
#: docs/07 section 33 is the application's rule, not the model's.
_RECOMMENDATION_BY_CLASSIFICATION: dict[
    FailureClassification, RecommendationType
] = {
    FailureClassification.GENUINE_FUNCTIONAL_DEFECT: (
        RecommendationType.REVIEW_JIRA_DRAFT
    ),
    FailureClassification.FLAKY_UNSTABLE_TEST: RecommendationType.QUARANTINE_REVIEW,
    FailureClassification.ENVIRONMENT_DATA_ISSUE: (
        RecommendationType.INVESTIGATE_ENVIRONMENT
    ),
    FailureClassification.TEST_SCRIPT_ISSUE: RecommendationType.REVIEW_TEST_SCRIPT,
    FailureClassification.NEEDS_HUMAN_REVIEW: (
        RecommendationType.HUMAN_INVESTIGATION
    ),
}

#: Recommendations the application accepts for each classification. A model
#: may legitimately prefer one of these over the default - for instance
#: asking for more evidence on a defect it is unsure about - but it may not
#: recommend drafting a Jira defect for a flaky test.
_ALLOWED_RECOMMENDATIONS: dict[
    FailureClassification, frozenset[RecommendationType]
] = {
    FailureClassification.GENUINE_FUNCTIONAL_DEFECT: frozenset(
        {
            RecommendationType.REVIEW_JIRA_DRAFT,
            RecommendationType.COLLECT_ADDITIONAL_EVIDENCE,
            RecommendationType.HUMAN_INVESTIGATION,
        }
    ),
    FailureClassification.FLAKY_UNSTABLE_TEST: frozenset(
        {
            RecommendationType.QUARANTINE_REVIEW,
            RecommendationType.COLLECT_ADDITIONAL_EVIDENCE,
            RecommendationType.HUMAN_INVESTIGATION,
        }
    ),
    FailureClassification.ENVIRONMENT_DATA_ISSUE: frozenset(
        {
            RecommendationType.INVESTIGATE_ENVIRONMENT,
            RecommendationType.INVESTIGATE_TEST_DATA,
            RecommendationType.COLLECT_ADDITIONAL_EVIDENCE,
            RecommendationType.HUMAN_INVESTIGATION,
        }
    ),
    FailureClassification.TEST_SCRIPT_ISSUE: frozenset(
        {
            RecommendationType.REVIEW_TEST_SCRIPT,
            RecommendationType.COLLECT_ADDITIONAL_EVIDENCE,
            RecommendationType.HUMAN_INVESTIGATION,
        }
    ),
    FailureClassification.NEEDS_HUMAN_REVIEW: frozenset(
        {
            RecommendationType.HUMAN_INVESTIGATION,
            RecommendationType.COLLECT_ADDITIONAL_EVIDENCE,
        }
    ),
}

#: Human-readable titles for persisted recommendations. Advisory wording
#: only - never phrased as a completed action (docs/11 section 52).
_RECOMMENDATION_TITLES: dict[RecommendationType, str] = {
    RecommendationType.REVIEW_JIRA_DRAFT: "Review a Jira defect draft",
    RecommendationType.QUARANTINE_REVIEW: "Review this test for quarantine",
    RecommendationType.INVESTIGATE_ENVIRONMENT: "Investigate the environment",
    RecommendationType.INVESTIGATE_TEST_DATA: "Investigate the test data",
    RecommendationType.REVIEW_TEST_SCRIPT: "Review the automation script",
    RecommendationType.COLLECT_ADDITIONAL_EVIDENCE: "Collect additional evidence",
    RecommendationType.HUMAN_INVESTIGATION: "Investigate manually",
}


@dataclass(frozen=True, slots=True)
class AnalysisOutcome:
    """The result of one analysis attempt.

    ``error`` is populated for FAILED and INVALID_OUTCOME analyses so the API
    can report why without the caller inspecting the stored row.
    """

    analysis: AIAnalysis
    recommendation: Recommendation | None
    error: AIError | None = None

    @property
    def succeeded(self) -> bool:
        return self.analysis.status is AIAnalysisStatus.COMPLETED


class AIAnalysisService:
    """Analyses one failure at a time."""

    def __init__(
        self, session: Session, *, provider: AIProvider | None = None
    ) -> None:
        self._session = session
        self._settings = get_settings()
        # Injectable so tests can drive the pipeline without a vendor call.
        # Resolution is deferred: constructing the service must not fail when
        # AI is unconfigured, because reads still work in that state.
        self._provider_override = provider

    # -- entry points ----------------------------------------------------

    def analyze(self, failure_id: uuid.UUID) -> AnalysisOutcome:
        """Analyse a failure, storing a new current analysis version.

        Used for both first analysis and re-analysis: both append a version,
        so there is no path that overwrites an earlier conclusion
        (docs/07 section 46).
        """
        failure = self._require_failure(failure_id)
        provider = self._resolve_provider()

        context = AnalysisContextBuilder(self._session).build(failure)
        started_at = datetime.now(UTC)

        try:
            findings, provider_name, model_name = self._run_model(provider, context)
        except InvalidModelOutputError as exc:
            return self._store_unsuccessful(
                failure,
                context,
                AIAnalysisStatus.INVALID_OUTPUT,
                exc,
                started_at,
                provider.name,
                provider.model,
            )
        except ProviderError as exc:
            return self._store_unsuccessful(
                failure,
                context,
                AIAnalysisStatus.FAILED,
                exc,
                started_at,
                provider.name,
                provider.model,
            )

        return self._store_completed(
            failure,
            context,
            findings,
            started_at,
            provider_name,
            model_name,
        )

    def get_analysis(self, analysis_id: uuid.UUID) -> AIAnalysis:
        analysis = analysis_repo.get_analysis(self._session, analysis_id)
        if analysis is None:
            raise NotFoundError(
                "The requested analysis does not exist.",
                code="ANALYSIS_NOT_FOUND",
            )
        return analysis

    def list_analyses(self, failure_id: uuid.UUID) -> list[AIAnalysis]:
        self._require_failure(failure_id)
        return analysis_repo.list_analyses(self._session, failure_id)

    # -- pipeline stages -------------------------------------------------

    def _resolve_provider(self) -> AIProvider:
        if self._provider_override is not None:
            return self._provider_override
        return get_provider(self._settings)

    def _run_model(
        self, provider: AIProvider, context: AnalysisContext
    ) -> tuple[ModelFindings, str, str]:
        """Call the provider and validate what comes back."""
        request = ProviderRequest(
            system_prompt=SYSTEM_PROMPT,
            user_content=build_user_content(context),
            max_output_tokens=self._settings.ai_max_output_tokens,
            timeout_seconds=self._settings.ai_request_timeout_seconds,
            response_schema=OUTPUT_JSON_SCHEMA,
        )
        response = provider.complete(request)
        findings = parse_model_output(response.text, context)
        return findings, response.provider, response.model

    def _store_completed(
        self,
        failure: Failure,
        context: AnalysisContext,
        findings: ModelFindings,
        started_at: datetime,
        provider_name: str,
        model_name: str,
    ) -> AnalysisOutcome:
        """Derive confidence, validate, and persist a completed analysis."""
        confidence = derive_confidence(
            supporting_tiers=[item.tier for item in findings.supporting_evidence],
            missing_evidence_count=len(findings.missing_evidence),
            contradiction_count=len(findings.contradictions),
        )
        # Belt and braces: the rubric cannot produce an invalid pair, but a
        # value that failed here must stop the analysis completing rather
        # than be corrected into something plausible (docs/07 section 27.5).
        validate_confidence(confidence.score, confidence.level)

        recommendation_type = self._resolve_recommendation(findings)

        analysis_repo.demote_current(self._session, failure.id)
        analysis = analysis_repo.insert_analysis(
            self._session,
            AIAnalysis(
                failure_id=failure.id,
                analysis_version=analysis_repo.next_version(
                    self._session, failure.id
                ),
                is_current=True,
                model_provider=provider_name,
                model_name=model_name,
                prompt_version=PROMPT_VERSION,
                status=AIAnalysisStatus.COMPLETED,
                classification=findings.classification,
                confidence_score=confidence.score,
                confidence_level=confidence.level,
                confidence_rubric_version=RUBRIC_VERSION,
                summary=findings.summary,
                explanation=findings.explanation,
                recommended_action=recommendation_type,
                input_evidence_references=[
                    str(item.evidence_id) for item in context.evidence
                ],
                supporting_evidence=[
                    item.as_dict() for item in findings.supporting_evidence
                ],
                missing_evidence=[
                    item.as_dict() for item in findings.missing_evidence
                ],
                contradictions=[
                    item.as_dict() for item in findings.contradictions
                ],
                historical_context_summary=findings.historical_context_summary,
                context_snapshot={
                    **context.snapshot(),
                    "confidence_breakdown": confidence.breakdown.as_dict(),
                },
                started_at=started_at,
                completed_at=datetime.now(UTC),
                is_demo_data=failure.is_demo_data,
            ),
        )

        recommendation = analysis_repo.insert_recommendation(
            self._session,
            Recommendation(
                failure_id=failure.id,
                analysis_id=analysis.id,
                recommendation_type=recommendation_type,
                title=_RECOMMENDATION_TITLES[recommendation_type],
                description=findings.summary,
                is_demo_data=failure.is_demo_data,
            ),
        )

        # The denormalised columns on the failure are a cache of what this
        # analysis says. Refreshing them here is what makes the documented
        # classification and analysis_status filters answer correctly
        # (docs/06 section 9.2; docs/10 section 16.1).
        #
        # Deliberately AFTER the recommendation is inserted. The sync
        # re-reads the current analysis, and that read eagerly loads the
        # recommendations collection; running it first would cache an
        # empty collection on the analysis for the rest of the session,
        # so a caller that analysed and then read back in one request
        # would see an analysis with no recommendation.
        sync_failure_derived_state(self._session, failure)

        # A QUARANTINE_REVIEW recommendation links to the quarantine workflow
        # so a reviewer sees why review was raised. The flakiness gate still
        # decides whether a review exists at all - the model's recommendation
        # never creates one on its own (docs/08 section 28; docs/16 section
        # 16). Nothing is disabled, skipped or modified either way.
        if recommendation_type is RecommendationType.QUARANTINE_REVIEW:
            from app.services.quarantine import QuarantineReviewService

            QuarantineReviewService(self._session).evaluate_for_failure(
                failure, recommendation
            )

        logger.info(
            "AI analysis completed",
            extra={
                "failure_id": str(failure.id),
                "analysis_id": str(analysis.id),
                "analysis_version": analysis.analysis_version,
                "classification": findings.classification.value,
                "confidence_score": confidence.score,
                "confidence_level": confidence.level.value,
                "provider": provider_name,
            },
        )
        return AnalysisOutcome(analysis=analysis, recommendation=recommendation)

    def _store_unsuccessful(
        self,
        failure: Failure,
        context: AnalysisContext,
        status: AIAnalysisStatus,
        error: AIError,
        started_at: datetime,
        provider_name: str,
        model_name: str,
    ) -> AnalysisOutcome:
        """Record a real failure state.

        No classification, no confidence, no recommendation - the schema
        forbids the first and the product forbids inventing the rest. The
        attempt is still versioned and stored, because "we tried and it did
        not work" is information the user is entitled to
        (docs/07 sections 44, 67).
        """
        analysis_repo.demote_current(self._session, failure.id)
        analysis = analysis_repo.insert_analysis(
            self._session,
            AIAnalysis(
                failure_id=failure.id,
                analysis_version=analysis_repo.next_version(
                    self._session, failure.id
                ),
                is_current=True,
                model_provider=provider_name,
                model_name=model_name,
                prompt_version=PROMPT_VERSION,
                status=status,
                classification=None,
                confidence_score=None,
                confidence_level=None,
                confidence_rubric_version=None,
                input_evidence_references=[
                    str(item.evidence_id) for item in context.evidence
                ],
                context_snapshot=context.snapshot(),
                error_reason=_error_reason(error),
                started_at=started_at,
                completed_at=datetime.now(UTC),
                is_demo_data=failure.is_demo_data,
            ),
        )

        # A failed attempt is still a state change: the failure moves from
        # never-analysed to analysis-failed, which is what the user retries
        # from and what the dashboard counts.
        sync_failure_derived_state(self._session, failure)

        logger.warning(
            "AI analysis did not complete",
            extra={
                "failure_id": str(failure.id),
                "analysis_id": str(analysis.id),
                "status": status.value,
                "error_code": error.code,
                "provider": provider_name,
            },
        )
        return AnalysisOutcome(
            analysis=analysis, recommendation=None, error=error
        )

    # -- business rules --------------------------------------------------

    def _resolve_recommendation(
        self, findings: ModelFindings
    ) -> RecommendationType:
        """Decide the recommendation the application will stand behind.

        The model's suggestion is honoured when it is coherent with its own
        classification; otherwise the documented mapping wins
        (docs/07 section 33). The application, not the model, decides what
        the product recommends.
        """
        classification = findings.classification
        allowed = _ALLOWED_RECOMMENDATIONS[classification]
        if findings.recommended_action in allowed:
            return findings.recommended_action
        return _RECOMMENDATION_BY_CLASSIFICATION[classification]

    def _require_failure(self, failure_id: uuid.UUID) -> Failure:
        failure = analysis_repo.get_failure_for_analysis(self._session, failure_id)
        if failure is None:
            raise NotFoundError(
                "The requested failure does not exist.", code="FAILURE_NOT_FOUND"
            )
        return failure


def _error_reason(error: AIError) -> str:
    """A short, non-sensitive description of why an attempt failed.

    Provider exception types and status codes only - never a key, a URL, or a
    stack trace (docs/10 sections 6, 63).
    """
    if error.detail:
        return f"{error.code}: {error.message} ({error.detail})"
    return f"{error.code}: {error.message}"


def is_ai_configured() -> bool:
    """Whether an analysis could run with the current configuration."""
    from app.ai.providers import is_configured

    return is_configured(get_settings())


__all__ = ["AIAnalysisService", "AnalysisOutcome", "is_ai_configured"]
