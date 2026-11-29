"""A Gemini-configured analysis travels the whole pipeline unchanged.

The provider tests prove the adapter calls the right endpoint and translates
the right errors. What they cannot show is that selecting Gemini leaves
everything ABOVE the adapter alone - the prompt version, the evidence
citations, the application-derived confidence, the persisted AIAnalysis, the
Recommendation, and the derived failure state.

That is the risk in adding a provider: not that the new one fails loudly, but
that it quietly takes a different path through the pipeline. So these tests
configure Gemini for real - through Settings, through get_provider, through
AIAnalysisService - and substitute only the vendor's HTTP client, which is
the same boundary the OpenAI and Anthropic tests substitute.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 27, 43, 46
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 8, 9, 10
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy.orm import Session

from app.ai.providers import get_provider
from app.ai.providers.gemini_provider import GEMINI_BASE_URL, GeminiProvider
from app.core.config import Settings
from app.db.models import AIAnalysisStatus, FailureClassification, FailureType
from tests.api.test_analysis import model_response, seed_failure

API = "/api/v1"


def gemini_settings(**overrides) -> Settings:
    base = dict(
        database_url="postgresql+psycopg://u:p@localhost:5432/testsentinel_test",
        ai_provider="gemini",
        gemini_api_key="k-not-a-real-key",
        ai_model="gemini-3.8-flash",
    )
    base.update(overrides)
    return Settings(**base)


class _Completions:
    """Stands in for the vendor HTTP call, recording what it was sent."""

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        message = type("Message", (), {"content": self.content})()
        choice = type("Choice", (), {"message": message})()
        return type("Completion", (), {"choices": [choice]})()


class _Client:
    def __init__(self, content: str) -> None:
        self.completions = _Completions(content)
        self.chat = type("Chat", (), {"completions": self.completions})()


def configured_gemini(content: str, monkeypatch) -> tuple[GeminiProvider, _Client]:
    """A real GeminiProvider from real settings, with the SDK client faked."""
    provider = get_provider(gemini_settings())
    assert isinstance(provider, GeminiProvider)
    client = _Client(content)
    monkeypatch.setattr(provider, "_client", lambda timeout_seconds: client)
    return provider, client


def analyse_with(session: Session, failure_id, provider):
    from app.services.analysis import AIAnalysisService

    return AIAnalysisService(session, provider=provider).analyze(failure_id)


@pytest.mark.db
class TestGeminiThroughTheRealPipeline:
    def test_a_gemini_analysis_is_persisted_like_any_other(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session, evidence_types=["STACK_TRACE"])
        provider, _ = configured_gemini(
            model_response(classification="ENVIRONMENT_DATA_ISSUE"), monkeypatch
        )

        outcome = analyse_with(session, failure.id, provider)

        assert outcome.succeeded
        analysis = outcome.analysis
        assert analysis.status is AIAnalysisStatus.COMPLETED
        assert analysis.classification is (
            FailureClassification.ENVIRONMENT_DATA_ISSUE
        )
        # The provenance actually recorded, so an operator can tell later
        # which vendor and model produced this conclusion.
        assert analysis.model_provider == "gemini"
        assert analysis.model_name == "gemini-3.8-flash"
        assert analysis.is_current is True
        assert analysis.analysis_version == 1

    def test_the_prompt_version_is_unchanged_by_the_provider(
        self, session: Session, monkeypatch
    ) -> None:
        """The prompt belongs to the application, not to the vendor."""
        from app.ai.prompts import PROMPT_VERSION

        failure = seed_failure(session)
        provider, _ = configured_gemini(model_response(), monkeypatch)

        outcome = analyse_with(session, failure.id, provider)

        assert outcome.analysis.prompt_version == PROMPT_VERSION

    def test_gemini_receives_the_same_prompt_and_json_request(
        self, session: Session, monkeypatch
    ) -> None:
        from app.ai.prompts import SYSTEM_PROMPT

        failure = seed_failure(session, evidence_types=["ERROR_MESSAGE"])
        provider, client = configured_gemini(model_response(), monkeypatch)

        analyse_with(session, failure.id, provider)

        sent = client.completions.calls[0]
        assert sent["model"] == "gemini-3.8-flash"
        assert sent["response_format"] == {"type": "json_object"}
        assert sent["messages"][0]["content"] == SYSTEM_PROMPT
        # The untrusted-artifact framing survives the provider change.
        assert "UNTRUSTED" in sent["messages"][1]["content"]
        assert str(failure.id) in sent["messages"][1]["content"]

    def test_confidence_is_still_derived_by_the_application(
        self, session: Session, monkeypatch
    ) -> None:
        """The rule that must not weaken when a provider is added.

        The model is given no way to supply confidence, and the response here
        contains none; the score on the record comes from the rubric.
        """
        from app.ai.confidence import RUBRIC_VERSION

        failure = seed_failure(session, evidence_types=["STACK_TRACE"])
        evidence_id = failure.evidence[0].id
        provider, _ = configured_gemini(
            model_response(
                supporting_evidence=[
                    {"evidence_id": str(evidence_id), "reason": "direct"}
                ]
            ),
            monkeypatch,
        )

        outcome = analyse_with(session, failure.id, provider)

        analysis = outcome.analysis
        assert analysis.confidence_score is not None
        assert 0 <= analysis.confidence_score <= 100
        assert analysis.confidence_level is not None
        assert analysis.confidence_rubric_version == RUBRIC_VERSION

    def test_a_model_supplied_confidence_is_still_refused(
        self, session: Session, monkeypatch
    ) -> None:
        """Gemini gets no exemption from the schema gate."""
        failure = seed_failure(session)
        payload = json.loads(model_response())
        payload["confidence_score"] = 99
        provider, _ = configured_gemini(json.dumps(payload), monkeypatch)

        outcome = analyse_with(session, failure.id, provider)

        assert not outcome.succeeded
        assert outcome.analysis.status is AIAnalysisStatus.INVALID_OUTPUT
        assert outcome.analysis.classification is None

    def test_unparseable_gemini_output_is_recorded_not_guessed_at(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        provider, _ = configured_gemini("I think this is a flaky test.", monkeypatch)

        outcome = analyse_with(session, failure.id, provider)

        assert not outcome.succeeded
        assert outcome.analysis.status is AIAnalysisStatus.INVALID_OUTPUT
        # The failure keeps its source data and claims no classification.
        session.expire(failure)
        assert failure.failure_type is FailureType.UNCLASSIFIED

    def test_a_recommendation_is_created_as_for_any_provider(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        provider, _ = configured_gemini(model_response(), monkeypatch)

        outcome = analyse_with(session, failure.id, provider)

        assert outcome.analysis.recommendations, "no Recommendation was created"

    def test_the_derived_failure_state_is_updated(
        self, session: Session, monkeypatch
    ) -> None:
        from app.db.models import AnalysisStatus

        failure = seed_failure(session)
        provider, _ = configured_gemini(
            model_response(classification="TEST_SCRIPT_ISSUE"), monkeypatch
        )

        analyse_with(session, failure.id, provider)

        session.expire(failure)
        assert failure.failure_type is FailureType.TEST_SCRIPT_ISSUE
        assert failure.analysis_status is AnalysisStatus.COMPLETED

    def test_reanalysis_appends_a_version_rather_than_overwriting(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        first, _ = configured_gemini(model_response(), monkeypatch)
        analyse_with(session, failure.id, first)

        second, _ = configured_gemini(
            model_response(classification="FLAKY_UNSTABLE_TEST"), monkeypatch
        )
        outcome = analyse_with(session, failure.id, second)

        assert outcome.analysis.analysis_version == 2
        from app.repositories import analysis as analysis_repo

        versions = analysis_repo.list_analyses(session, failure.id)
        assert len(versions) == 2
        assert {v.analysis_version for v in versions} == {1, 2}

    def test_a_gemini_outage_preserves_the_ingested_data(
        self, session: Session, monkeypatch
    ) -> None:
        from app.ai.errors import ProviderUnavailableError
        from tests.api.test_analysis import ScriptedProvider

        failure = seed_failure(session)
        before = (failure.raw_error_message, failure.stack_trace)

        analyse_with(
            session,
            failure.id,
            ScriptedProvider(error=ProviderUnavailableError("gemini is down")),
        )

        session.expire(failure)
        assert (failure.raw_error_message, failure.stack_trace) == before


@pytest.mark.db
class TestGeminiConfigurationSurface:
    def test_the_api_reports_gemini_as_unconfigured_without_a_key(
        self, client, session: Session
    ) -> None:
        """The documented unavailable path, unchanged by the new provider."""
        failure = seed_failure(session)

        response = client.post(f"{API}/failures/{failure.id}/analyze")

        assert response.status_code == 503
        assert response.json()["error"]["code"] == "AI_NOT_CONFIGURED"

    def test_the_endpoint_is_the_google_one(self) -> None:
        """A wrong base URL would authenticate against OpenAI and look like
        a bad key rather than a misrouted request."""
        assert GEMINI_BASE_URL.startswith(
            "https://generativelanguage.googleapis.com/"
        )
        assert GEMINI_BASE_URL.endswith("/")

    def test_the_key_never_appears_in_the_analysis_record(
        self, session: Session, monkeypatch
    ) -> None:
        """Nothing the adapter touches may carry the credential onward."""
        failure = seed_failure(session)
        provider, _ = configured_gemini(model_response(), monkeypatch)

        outcome = analyse_with(session, failure.id, provider)

        serialised = json.dumps(
            {
                "provider": outcome.analysis.model_provider,
                "model": outcome.analysis.model_name,
                "snapshot": outcome.analysis.context_snapshot,
                "summary": outcome.analysis.summary,
                "explanation": outcome.analysis.explanation,
            },
            default=str,
        )
        assert "k-not-a-real-key" not in serialised
