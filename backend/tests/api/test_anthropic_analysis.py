"""An Anthropic-configured analysis, end to end, with only the SDK faked.

The provider unit tests prove individual exception mappings. These tests take
the real :class:`AnthropicProvider`, built by ``get_provider`` from real
settings, through the real service and the real HTTP route, and substitute
only the SDK client - the one boundary no test may cross, because crossing it
would spend money and need a real credential.

They cover what was actually broken in a live deployment:

* a rejected key surfaced as "AI analysis could not be completed ... you can
  retry", which sent the user retrying something that could only fail again;
* thinking tokens counting against a 4096-token ceiling, so a real reply could
  stop mid-document and reach the parser as "not valid JSON";
* free-text output that needed to be JSON, with nothing constraining it.

And they pin what must never change: confidence is derived by the
application, a cited evidence id must have been supplied, a model-supplied
confidence is refused, and no failure produces a classification.

Reference: docs/07_AI_ARCHITECTURE.md sections 27, 43, 44, 45, 67
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 10, 70
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.providers import get_provider
from app.ai.providers.anthropic_provider import DEFAULT_MODEL, AnthropicProvider
from app.ai.schema import OUTPUT_JSON_SCHEMA
from app.core.config import Settings
from app.db.models import AIAnalysis, AIAnalysisStatus, FailureClassification
from tests.api.test_analysis import cite, model_response, seed_failure

API = "/api/v1"
FAKE_KEY = "sk-ant-test-not-a-real-key"


def anthropic_settings(**overrides) -> Settings:
    base = dict(
        database_url="postgresql+psycopg://u:p@localhost:5432/testsentinel_test",
        ai_provider="anthropic",
        anthropic_api_key=FAKE_KEY,
        ai_model=DEFAULT_MODEL,
        _env_file=None,
    )
    base.update(overrides)
    return Settings(**base)


# ---------------------------------------------------------------------------
# A stand-in for the SDK client: records the request, returns or raises.
# ---------------------------------------------------------------------------


class _Messages:
    def __init__(self, *, text=None, stop_reason="end_turn", error=None, stop_details=None):
        self._text = text
        self._stop_reason = stop_reason
        self._error = error
        self._stop_details = stop_details
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        blocks = [
            # A thinking block first, as current models return: it must be
            # ignored, never parsed as the answer.
            type("Block", (), {"type": "thinking", "thinking": ""})(),
        ]
        if self._text is not None:
            blocks.append(type("Block", (), {"type": "text", "text": self._text})())
        return type(
            "Message",
            (),
            {
                "content": blocks,
                "stop_reason": self._stop_reason,
                "stop_details": self._stop_details,
            },
        )()


class _Client:
    def __init__(self, **kwargs) -> None:
        self.messages = _Messages(**kwargs)


def configured_anthropic(monkeypatch, **client_kwargs):
    """A real AnthropicProvider from real settings, SDK client faked."""
    provider = get_provider(anthropic_settings())
    assert isinstance(provider, AnthropicProvider)
    client = _Client(**client_kwargs)
    monkeypatch.setattr(provider, "_client", lambda timeout_seconds: client)
    return provider, client


def sdk_error(name: str, *, status: int | None = None, message: str | None = None):
    """A genuine SDK exception instance, built without an HTTP round trip."""
    import anthropic

    cls = getattr(anthropic, name)
    exc = cls.__new__(cls)
    if status is not None:
        exc.status_code = status
    exc.body = (
        {"type": "error", "error": {"type": "x", "message": message}}
        if message
        else None
    )
    return exc


def analyse_with(session: Session, failure_id, provider):
    from app.services.analysis import AIAnalysisService

    return AIAnalysisService(session, provider=provider).analyze(failure_id)


def route_provider(monkeypatch, provider) -> None:
    """Make the HTTP route resolve this provider, as configuration would."""
    monkeypatch.setattr(
        "app.services.analysis.get_provider", lambda settings: provider
    )


def analyses_for(session: Session, failure_id) -> list[AIAnalysis]:
    return list(
        session.scalars(
            select(AIAnalysis)
            .where(AIAnalysis.failure_id == failure_id)
            .order_by(AIAnalysis.analysis_version)
        )
    )


# ---------------------------------------------------------------------------
# Success path
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestAnthropicSuccess:
    def test_a_completed_analysis_is_persisted_with_derived_confidence(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session, evidence_types=["STACK_TRACE", "LOG"])
        stack, log = failure.evidence
        provider, _ = configured_anthropic(
            monkeypatch,
            text=model_response(supporting_evidence=[cite(stack.id), cite(log.id)]),
        )

        outcome = analyse_with(session, failure.id, provider)

        analysis = outcome.analysis
        assert analysis.status is AIAnalysisStatus.COMPLETED
        assert analysis.classification is FailureClassification.GENUINE_FUNCTIONAL_DEFECT
        assert analysis.model_provider == "anthropic"
        assert analysis.model_name == DEFAULT_MODEL
        # Two DIRECT citations: 30 + 18 + 18. Derived by the rubric, not read
        # from the response, which carries no number at all.
        assert analysis.confidence_score == 66
        assert analysis.confidence_level.value == "MEDIUM"
        assert outcome.recommendation is not None
        assert outcome.recommendation.recommendation_type.value == "REVIEW_JIRA_DRAFT"

    def test_the_request_constrains_output_to_the_application_schema(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        provider, client = configured_anthropic(monkeypatch, text=model_response())

        analyse_with(session, failure.id, provider)

        (call,) = client.messages.calls
        assert call["model"] == DEFAULT_MODEL
        assert call["output_config"] == {
            "format": {"type": "json_schema", "schema": OUTPUT_JSON_SCHEMA}
        }
        # Sized for thinking plus the answer (the old 4096 truncated replies).
        assert call["max_tokens"] == 16000
        # Parameters the current API rejects must not be sent.
        for rejected in ("temperature", "top_p", "top_k", "thinking"):
            assert rejected not in call
        assert call["messages"][0]["role"] == "user"
        assert "UNTRUSTED_TEST_ARTIFACT" in call["messages"][0]["content"] or call["system"]

    def test_the_schema_forbids_a_confidence_field_and_unknown_categories(self) -> None:
        assert OUTPUT_JSON_SCHEMA["additionalProperties"] is False
        assert "confidence" not in OUTPUT_JSON_SCHEMA["properties"]
        assert set(OUTPUT_JSON_SCHEMA["properties"]["classification"]["enum"]) == {
            item.value for item in FailureClassification
        }
        assert set(OUTPUT_JSON_SCHEMA["required"]) == set(
            OUTPUT_JSON_SCHEMA["properties"]
        )

    def test_a_defect_classification_makes_the_failure_eligible_for_a_jira_draft(
        self, client: TestClient, session: Session, monkeypatch
    ) -> None:
        """The cross-phase chain the live deployment could never reach."""
        failure = seed_failure(session, evidence_types=["STACK_TRACE"])
        provider, _ = configured_anthropic(
            monkeypatch,
            text=model_response(supporting_evidence=[cite(failure.evidence[0].id)]),
        )
        route_provider(monkeypatch, provider)

        analysed = client.post(f"{API}/failures/{failure.id}/analyze")
        assert analysed.status_code == 201, analysed.text
        drafted = client.post(f"{API}/failures/{failure.id}/jira-draft")

        assert drafted.status_code == 201, drafted.text
        draft = drafted.json()["data"]
        assert draft["status"] == "DRAFT"
        assert draft["classification"] == "GENUINE_FUNCTIONAL_DEFECT"
        assert draft["confidence_score"] == analysed.json()["data"]["confidence_score"]


# ---------------------------------------------------------------------------
# Validation is still the application's
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestValidationStillApplies:
    def test_a_fabricated_evidence_citation_is_invalid_output(
        self, session: Session, monkeypatch
    ) -> None:
        """Schema-valid is not application-valid."""
        import uuid

        failure = seed_failure(session)
        provider, _ = configured_anthropic(
            monkeypatch, text=model_response(supporting_evidence=[cite(uuid.uuid4())])
        )

        outcome = analyse_with(session, failure.id, provider)

        assert outcome.analysis.status is AIAnalysisStatus.INVALID_OUTPUT
        assert outcome.analysis.classification is None
        assert outcome.analysis.confidence_score is None

    def test_a_model_supplied_confidence_is_refused(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        provider, _ = configured_anthropic(
            monkeypatch, text=model_response(confidence_score=99)
        )

        outcome = analyse_with(session, failure.id, provider)

        assert outcome.analysis.status is AIAnalysisStatus.INVALID_OUTPUT
        assert outcome.analysis.confidence_score is None

    def test_a_truncated_reply_is_reported_as_truncated_not_as_bad_json(
        self, client: TestClient, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        provider, _ = configured_anthropic(
            monkeypatch, text='{"classification": "GENUINE_FUN', stop_reason="max_tokens"
        )
        route_provider(monkeypatch, provider)

        response = client.post(f"{API}/failures/{failure.id}/analyze")

        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "AI_OUTPUT_TRUNCATED"
        assert "AI_MAX_OUTPUT_TOKENS" in error["message"]
        assert error["details"]["retryable"] is False
        (stored,) = analyses_for(session, failure.id)
        assert stored.status is AIAnalysisStatus.INVALID_OUTPUT
        assert stored.classification is None

    def test_a_safety_refusal_is_a_failed_attempt_with_no_classification(
        self, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        provider, _ = configured_anthropic(
            monkeypatch,
            text=None,
            stop_reason="refusal",
            stop_details=type("D", (), {"category": "cyber"})(),
        )

        outcome = analyse_with(session, failure.id, provider)

        assert outcome.analysis.status is AIAnalysisStatus.FAILED
        assert outcome.analysis.classification is None
        assert outcome.analysis.error_reason.startswith("AI_PROVIDER_REFUSED:")


# ---------------------------------------------------------------------------
# Failure modes, through the HTTP route
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestAnthropicFailuresThroughTheApi:
    @pytest.mark.parametrize(
        ("error", "status", "code", "retryable", "must_mention"),
        [
            (
                lambda: sdk_error("AuthenticationError", status=401, message="invalid x-api-key"),
                502, "AI_PROVIDER_AUTH_FAILED", False, "ANTHROPIC_API_KEY",
            ),
            (
                lambda: sdk_error("PermissionDeniedError", status=403),
                502, "AI_PROVIDER_AUTH_FAILED", False, "AI_MODEL",
            ),
            (
                lambda: sdk_error("NotFoundError", status=404, message="model: claude-nope"),
                502, "AI_PROVIDER_MODEL_NOT_FOUND", False, "AI_MODEL",
            ),
            (
                lambda: sdk_error(
                    "BadRequestError", status=400,
                    message="Your credit balance is too low to access the Anthropic API.",
                ),
                502, "AI_PROVIDER_REQUEST_REJECTED", False, "credit balance",
            ),
            (
                lambda: sdk_error("APITimeoutError"),
                504, "AI_PROVIDER_TIMEOUT", True, "AI_REQUEST_TIMEOUT_SECONDS",
            ),
            (
                lambda: sdk_error("RateLimitError", status=429),
                503, "AI_PROVIDER_RATE_LIMITED", True, "retry",
            ),
            (
                lambda: sdk_error("APIConnectionError"),
                503, "AI_PROVIDER_UNAVAILABLE", True, "network",
            ),
            (
                lambda: sdk_error("OverloadedError", status=529),
                503, "AI_PROVIDER_UNAVAILABLE", True, "temporarily unavailable",
            ),
        ],
    )
    def test_each_failure_is_recorded_and_reported_actionably(
        self, client: TestClient, session: Session, monkeypatch,
        error, status, code, retryable, must_mention,
    ) -> None:
        failure = seed_failure(session)
        before = (failure.raw_error_message, failure.stack_trace)
        provider, _ = configured_anthropic(monkeypatch, error=error())
        route_provider(monkeypatch, provider)

        response = client.post(f"{API}/failures/{failure.id}/analyze")

        assert response.status_code == status, response.text
        body = response.json()["error"]
        assert body["code"] == code
        assert body["details"]["retryable"] is retryable
        assert must_mention.lower() in body["message"].lower()
        # The generic sentence that hid the real cause is gone.
        assert body["message"] != (
            "AI analysis could not be completed. The failure and its "
            "evidence are preserved; you can retry."
        )
        # Attempt recorded, nothing invented, source data untouched.
        (stored,) = analyses_for(session, failure.id)
        assert stored.status is AIAnalysisStatus.FAILED
        assert stored.classification is None
        assert stored.confidence_score is None
        assert stored.error_reason.startswith(f"{code}:")
        session.expire(failure)
        assert (failure.raw_error_message, failure.stack_trace) == before
        # The credential appears nowhere a user could see it.
        assert FAKE_KEY not in response.text
        assert FAKE_KEY not in (stored.error_reason or "")

    def test_a_failed_attempt_leaves_the_failure_ineligible_for_jira(
        self, client: TestClient, session: Session, monkeypatch
    ) -> None:
        """The JIRA_DRAFT_NOT_ELIGIBLE the user saw was correct behaviour:
        a failed analysis carries no classification to act on."""
        failure = seed_failure(session)
        provider, _ = configured_anthropic(
            monkeypatch, error=sdk_error("AuthenticationError", status=401)
        )
        route_provider(monkeypatch, provider)
        client.post(f"{API}/failures/{failure.id}/analyze")

        response = client.post(f"{API}/failures/{failure.id}/jira-draft")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "JIRA_DRAFT_NOT_ELIGIBLE"

    def test_retry_after_fixing_the_key_appends_a_completed_version(
        self, client: TestClient, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        bad, _ = configured_anthropic(
            monkeypatch, error=sdk_error("AuthenticationError", status=401)
        )
        route_provider(monkeypatch, bad)
        client.post(f"{API}/failures/{failure.id}/analyze")

        good, _ = configured_anthropic(monkeypatch, text=model_response())
        route_provider(monkeypatch, good)
        response = client.post(f"{API}/failures/{failure.id}/reanalyze")

        assert response.status_code == 201, response.text
        first, second = analyses_for(session, failure.id)
        assert (first.status, first.is_current) == (AIAnalysisStatus.FAILED, False)
        assert (second.status, second.is_current) == (AIAnalysisStatus.COMPLETED, True)

    def test_a_missing_key_names_the_variable_to_set(
        self, client: TestClient, session: Session, monkeypatch
    ) -> None:
        failure = seed_failure(session)
        monkeypatch.setattr(
            "app.services.analysis.get_provider",
            lambda settings: get_provider(anthropic_settings(anthropic_api_key="")),
        )

        response = client.post(f"{API}/failures/{failure.id}/analyze")

        assert response.status_code == 503
        body = response.json()["error"]
        assert body["code"] == "AI_NOT_CONFIGURED"
        assert "ANTHROPIC_API_KEY" in body["message"]
        assert body["details"]["retryable"] is False
        count = session.scalar(
            select(func.count()).select_from(AIAnalysis).where(
                AIAnalysis.failure_id == failure.id
            )
        )
        assert count == 0


# ---------------------------------------------------------------------------
# Configuration status
# ---------------------------------------------------------------------------


class TestConfigurationStatus:
    def test_a_blank_key_is_not_configured(self) -> None:
        """``ANTHROPIC_API_KEY=`` copied from .env.example is a missing key."""
        settings = anthropic_settings(anthropic_api_key="")
        assert settings.ai_configured is False
        assert "ANTHROPIC_API_KEY" in settings.ai_configuration_gap()

    def test_a_complete_configuration_has_no_gap(self) -> None:
        assert anthropic_settings().ai_configuration_gap() is None
        assert anthropic_settings().ai_configured is True

    def test_readiness_names_the_gap_without_any_value(self) -> None:
        from app.api.v1.health import _ai_detail

        detail = _ai_detail(anthropic_settings(anthropic_api_key=""), db_reachable=False)
        assert "ANTHROPIC_API_KEY is not set" in detail

    def test_readiness_reports_the_last_real_outcome(self, monkeypatch) -> None:
        """CONFIGURED must not hide a key the provider keeps rejecting."""
        from datetime import UTC, datetime

        from app.api.v1 import health

        attempt = type(
            "A",
            (),
            {
                "status": AIAnalysisStatus.FAILED,
                "created_at": datetime(2026, 11, 29, 10, 0, tzinfo=UTC),
                "error_reason": "AI_PROVIDER_AUTH_FAILED: Anthropic rejected ...",
            },
        )()

        class _Session:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        monkeypatch.setattr(
            "app.db.session.get_session_factory", lambda: (lambda: _Session())
        )
        monkeypatch.setattr(
            "app.repositories.analysis.latest_attempt",
            lambda session, provider: attempt,
        )

        detail = health._ai_detail(anthropic_settings(), db_reachable=True)

        assert "Provider anthropic" in detail
        assert "FAILED, AI_PROVIDER_AUTH_FAILED" in detail
        assert FAKE_KEY not in detail

    def test_the_key_never_reaches_a_response_schema_or_log_payload(self) -> None:
        settings = anthropic_settings()
        assert FAKE_KEY in settings.secret_values()
        assert FAKE_KEY not in json.dumps(settings.model_dump(), default=str)
