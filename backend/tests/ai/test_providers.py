"""Provider selection and error translation.

The adapters are the only code that talks to a vendor. What matters here is
that selection is configuration-driven, that an unconfigured system says so
instead of inventing an answer, and that every vendor exception becomes the
shared error type the service knows how to handle.

The SDK clients are substituted, so no test makes a network call or needs a
real credential.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 44, 45
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 8, 9, 10, 11
"""

from __future__ import annotations

import pytest

from app.ai.contracts import ProviderRequest
from app.ai.errors import (
    AINotConfiguredError,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.ai.providers import SUPPORTED_PROVIDERS, get_provider, is_configured
from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.gemini_provider import GEMINI_BASE_URL, GeminiProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import Settings

REQUEST = ProviderRequest(
    system_prompt="system",
    user_content="user",
    max_output_tokens=1024,
    timeout_seconds=5.0,
)


def settings_with(**overrides) -> Settings:
    base = dict(
        database_url="postgresql+psycopg://u:p@localhost:5432/testsentinel_test"
    )
    base.update(overrides)
    return Settings(**base)


class TestProviderSelection:
    def test_no_provider_configured_is_reported_not_faked(self) -> None:
        """docs/16 sections 9, 51: never substitute a canned answer."""
        with pytest.raises(AINotConfiguredError, match="No AI provider"):
            get_provider(settings_with())

    def test_anthropic_is_selected_by_configuration(self) -> None:
        provider = get_provider(
            settings_with(ai_provider="anthropic", anthropic_api_key="sk-test")
        )
        assert isinstance(provider, AnthropicProvider)
        assert provider.name == "anthropic"

    def test_openai_is_selected_by_configuration(self) -> None:
        provider = get_provider(
            settings_with(ai_provider="openai", openai_api_key="sk-test")
        )
        assert isinstance(provider, OpenAIProvider)
        assert provider.name == "openai"

    def test_missing_credential_is_reported(self) -> None:
        with pytest.raises(AINotConfiguredError, match="ANTHROPIC_API_KEY"):
            get_provider(settings_with(ai_provider="anthropic"))
        with pytest.raises(AINotConfiguredError, match="OPENAI_API_KEY"):
            get_provider(settings_with(ai_provider="openai"))

    def test_unsupported_provider_is_rejected_at_configuration(self) -> None:
        """Settings validation refuses an unknown provider outright.

        The example used to be "gemini". It is a real provider now, so the
        placeholder had to become something that genuinely is not one -
        otherwise this test would have started asserting the opposite of what
        it was written to assert.
        """
        for unsupported in ("mistral", "llama", "bedrock", "gemini-pro"):
            with pytest.raises(Exception):
                settings_with(ai_provider=unsupported)

    def test_a_blank_provider_means_unset_not_invalid(self) -> None:
        """Blank is the shipped default, so it must not be an error.

        AI is optional: the application has to start with the setting empty
        and report analysis as unavailable, rather than refusing to boot.
        """
        assert settings_with(ai_provider="").ai_provider is None
        assert settings_with(ai_provider="   ").ai_provider is None

    def test_model_comes_from_configuration(self) -> None:
        provider = get_provider(
            settings_with(
                ai_provider="anthropic",
                anthropic_api_key="sk-test",
                ai_model="claude-sonnet-5",
            )
        )
        assert provider.model == "claude-sonnet-5"

    def test_model_has_a_documented_default(self) -> None:
        provider = get_provider(
            settings_with(ai_provider="anthropic", anthropic_api_key="sk-test")
        )
        assert provider.model == "claude-opus-5-5"

    def test_is_configured_reflects_reality(self) -> None:
        assert is_configured(settings_with()) is False
        assert is_configured(settings_with(ai_provider="anthropic")) is False
        assert (
            is_configured(
                settings_with(ai_provider="anthropic", anthropic_api_key="sk-x")
            )
            is True
        )

    def test_supported_providers_are_the_documented_set(self) -> None:
        assert set(SUPPORTED_PROVIDERS) == {"anthropic", "openai", "gemini"}

    def test_selection_and_settings_validation_accept_the_same_values(
        self,
    ) -> None:
        """The two lists are written separately and must not drift.

        app.core.config cannot import SUPPORTED_PROVIDERS - the AI package
        imports config, so that would be a cycle - which means the accepted
        set exists in two places. A value accepted by one and refused by the
        other would give either a provider nobody can select or a startup
        that succeeds and then fails at the first analysis.
        """
        for provider in SUPPORTED_PROVIDERS:
            assert settings_with(ai_provider=provider).ai_provider == provider


class _FakeMessages:
    def __init__(self, exception=None, blocks=None) -> None:
        self._exception = exception
        self._blocks = blocks or []

    def create(self, **kwargs):
        if self._exception is not None:
            raise self._exception
        return type("Message", (), {"content": self._blocks})()


class _FakeAnthropicClient:
    def __init__(self, exception=None, blocks=None) -> None:
        self.messages = _FakeMessages(exception, blocks)


def text_block(text: str):
    return type("Block", (), {"type": "text", "text": text})()


def anthropic_provider_with(client, monkeypatch) -> AnthropicProvider:
    provider = AnthropicProvider(api_key="sk-test")
    monkeypatch.setattr(provider, "_client", lambda timeout_seconds: client)
    return provider


class TestAnthropicAdapter:
    def test_returns_concatenated_text_blocks(self, monkeypatch) -> None:
        provider = anthropic_provider_with(
            _FakeAnthropicClient(blocks=[text_block('{"a":'), text_block(" 1}")]),
            monkeypatch,
        )
        response = provider.complete(REQUEST)

        assert response.text == '{"a": 1}'
        assert response.provider == "anthropic"
        assert response.model == "claude-opus-5-5"

    def test_ignores_non_text_blocks(self, monkeypatch) -> None:
        thinking = type("Block", (), {"type": "thinking", "thinking": "hmm"})()
        provider = anthropic_provider_with(
            _FakeAnthropicClient(blocks=[thinking, text_block("{}")]), monkeypatch
        )
        assert provider.complete(REQUEST).text == "{}"

    @pytest.mark.parametrize(
        ("sdk_error", "expected"),
        [
            ("APITimeoutError", ProviderTimeoutError),
            ("AuthenticationError", ProviderAuthError),
            ("PermissionDeniedError", ProviderAuthError),
            ("RateLimitError", ProviderRateLimitError),
            ("APIConnectionError", ProviderUnavailableError),
        ],
    )
    def test_sdk_errors_are_translated(
        self, monkeypatch, sdk_error, expected
    ) -> None:
        """Every vendor failure becomes one of the shared types."""
        import anthropic

        exception = _build_sdk_exception(anthropic, sdk_error)
        provider = anthropic_provider_with(
            _FakeAnthropicClient(exception=exception), monkeypatch
        )
        with pytest.raises(expected):
            provider.complete(REQUEST)

    def test_server_errors_are_unavailable(self, monkeypatch) -> None:
        import anthropic

        exception = _status_error(anthropic, 503)
        provider = anthropic_provider_with(
            _FakeAnthropicClient(exception=exception), monkeypatch
        )
        with pytest.raises(ProviderUnavailableError):
            provider.complete(REQUEST)

    def test_client_errors_are_not_reported_as_unavailable(
        self, monkeypatch
    ) -> None:
        """A 400 is our bug, not an outage - retrying will not help."""
        import anthropic

        exception = _status_error(anthropic, 400)
        provider = anthropic_provider_with(
            _FakeAnthropicClient(exception=exception), monkeypatch
        )
        with pytest.raises(ProviderError) as info:
            provider.complete(REQUEST)
        assert not isinstance(info.value, ProviderUnavailableError)

    def test_empty_key_is_rejected_at_construction(self) -> None:
        with pytest.raises(AINotConfiguredError):
            AnthropicProvider(api_key="")


class _FakeCompletions:
    def __init__(self, exception=None, content=None) -> None:
        self._exception = exception
        self._content = content

    def create(self, **kwargs):
        if self._exception is not None:
            raise self._exception
        message = type("Message", (), {"content": self._content})()
        choice = type("Choice", (), {"message": message})()
        return type("Completion", (), {"choices": [choice]})()


class _FakeOpenAIClient:
    def __init__(self, exception=None, content=None) -> None:
        self.chat = type(
            "Chat", (), {"completions": _FakeCompletions(exception, content)}
        )()


def openai_provider_with(client, monkeypatch) -> OpenAIProvider:
    provider = OpenAIProvider(api_key="sk-test")
    monkeypatch.setattr(provider, "_client", lambda timeout_seconds: client)
    return provider


class TestOpenAIAdapter:
    def test_returns_message_content(self, monkeypatch) -> None:
        provider = openai_provider_with(
            _FakeOpenAIClient(content='{"a": 1}'), monkeypatch
        )
        response = provider.complete(REQUEST)

        assert response.text == '{"a": 1}'
        assert response.provider == "openai"

    def test_empty_choices_yield_empty_text(self, monkeypatch) -> None:
        """Schema validation, not the adapter, decides this is unusable."""
        client = _FakeOpenAIClient()
        client.chat.completions.create = lambda **kwargs: type(
            "Completion", (), {"choices": []}
        )()
        provider = openai_provider_with(client, monkeypatch)
        assert provider.complete(REQUEST).text == ""

    @pytest.mark.parametrize(
        ("sdk_error", "expected"),
        [
            ("APITimeoutError", ProviderTimeoutError),
            ("AuthenticationError", ProviderAuthError),
            ("RateLimitError", ProviderRateLimitError),
            ("APIConnectionError", ProviderUnavailableError),
        ],
    )
    def test_sdk_errors_are_translated(
        self, monkeypatch, sdk_error, expected
    ) -> None:
        import openai

        exception = _build_sdk_exception(openai, sdk_error)
        provider = openai_provider_with(
            _FakeOpenAIClient(exception=exception), monkeypatch
        )
        with pytest.raises(expected):
            provider.complete(REQUEST)

    def test_empty_key_is_rejected_at_construction(self) -> None:
        with pytest.raises(AINotConfiguredError):
            OpenAIProvider(api_key="")


def _build_sdk_exception(module, name: str):
    """Construct an SDK exception without a real HTTP round trip.

    The SDK exception classes have varied constructor signatures; building an
    instance without calling __init__ sidesteps that while still producing a
    genuine instance the adapter's except clauses will match.
    """
    cls = getattr(module, name)
    return cls.__new__(cls)


def _status_error(module, status_code: int):
    exception = _build_sdk_exception(module, "APIStatusError")
    exception.status_code = status_code
    return exception


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------


def gemini_provider_with(client, monkeypatch) -> GeminiProvider:
    provider = GeminiProvider(api_key="k-test")
    monkeypatch.setattr(provider, "_client", lambda timeout_seconds: client)
    return provider


class TestGeminiSelection:
    def test_gemini_is_selected_by_configuration(self) -> None:
        provider = get_provider(
            settings_with(ai_provider="gemini", gemini_api_key="k-test")
        )
        assert isinstance(provider, GeminiProvider)
        assert provider.name == "gemini"

    def test_missing_credential_names_the_variable_to_set(self) -> None:
        """The message has to say GEMINI_API_KEY, not OPENAI_API_KEY.

        The adapter inherits its construction from the OpenAI one, so this is
        the assertion that stops the inherited message being reported and
        sending an operator to edit the wrong line of their .env.
        """
        with pytest.raises(AINotConfiguredError, match="GEMINI_API_KEY"):
            get_provider(settings_with(ai_provider="gemini"))

    def test_the_openai_key_does_not_configure_gemini(self) -> None:
        """Keys are per-provider; one must never satisfy another."""
        with pytest.raises(AINotConfiguredError, match="GEMINI_API_KEY"):
            get_provider(
                settings_with(ai_provider="gemini", openai_api_key="sk-test")
            )

    def test_model_comes_from_configuration(self) -> None:
        provider = get_provider(
            settings_with(
                ai_provider="gemini",
                gemini_api_key="k-test",
                ai_model="gemini-3.8-pro",
            )
        )
        assert provider.model == "gemini-3.8-pro"

    def test_model_has_a_documented_default(self) -> None:
        provider = get_provider(
            settings_with(ai_provider="gemini", gemini_api_key="k-test")
        )
        assert provider.model == "gemini-3.8-flash"

    def test_is_configured_reflects_reality(self) -> None:
        assert is_configured(settings_with(ai_provider="gemini")) is False
        assert (
            is_configured(
                settings_with(ai_provider="gemini", gemini_api_key="k-test")
            )
            is True
        )


class TestGeminiAdapter:
    def test_calls_googles_openai_compatible_endpoint(self, monkeypatch) -> None:
        """The one thing that makes this a different provider at all.

        Without the base URL the inherited client would talk to OpenAI using
        a Google key, which fails as an auth error and reads like a bad key
        rather than a misrouted request.
        """
        captured = {}

        class _FakeOpenAIModule:
            @staticmethod
            def OpenAI(**kwargs):  # noqa: N802 - mirrors the SDK's name
                captured.update(kwargs)
                return _FakeOpenAIClient(content="{}")

        monkeypatch.setitem(__import__("sys").modules, "openai", _FakeOpenAIModule)
        GeminiProvider(api_key="k-test")._client(5.0)

        assert captured["base_url"] == GEMINI_BASE_URL
        assert captured["api_key"] == "k-test"
        assert captured["max_retries"] == 0
        assert captured["timeout"] == 5.0

    def test_openai_still_uses_its_own_default_endpoint(self, monkeypatch) -> None:
        """The refactor must not have moved OpenAI onto a base URL."""
        captured = {}

        class _FakeOpenAIModule:
            @staticmethod
            def OpenAI(**kwargs):  # noqa: N802 - mirrors the SDK's name
                captured.update(kwargs)
                return _FakeOpenAIClient(content="{}")

        monkeypatch.setitem(__import__("sys").modules, "openai", _FakeOpenAIModule)
        OpenAIProvider(api_key="sk-test")._client(5.0)

        assert "base_url" not in captured

    def test_returns_message_content(self, monkeypatch) -> None:
        provider = gemini_provider_with(
            _FakeOpenAIClient(content='{"classification": "FLAKY_UNSTABLE_TEST"}'),
            monkeypatch,
        )
        response = provider.complete(REQUEST)

        assert response.text == '{"classification": "FLAKY_UNSTABLE_TEST"}'
        assert response.provider == "gemini"
        assert response.model == "gemini-3.8-flash"

    def test_empty_choices_yield_empty_text(self, monkeypatch) -> None:
        """Schema validation, not the adapter, decides this is unusable."""
        client = _FakeOpenAIClient()
        client.chat.completions.create = lambda **kwargs: type(
            "Completion", (), {"choices": []}
        )()
        provider = gemini_provider_with(client, monkeypatch)
        assert provider.complete(REQUEST).text == ""

    def test_the_request_asks_for_json(self, monkeypatch) -> None:
        """The structured contract depends on it, and it is inherited."""
        captured = {}

        client = _FakeOpenAIClient(content="{}")

        def _create(**kwargs):
            captured.update(kwargs)
            message = type("Message", (), {"content": "{}"})()
            choice = type("Choice", (), {"message": message})()
            return type("Completion", (), {"choices": [choice]})()

        client.chat.completions.create = _create
        gemini_provider_with(client, monkeypatch).complete(REQUEST)

        assert captured["response_format"] == {"type": "json_object"}
        assert captured["model"] == "gemini-3.8-flash"
        assert captured["max_tokens"] == REQUEST.max_output_tokens
        assert captured["messages"][0]["role"] == "system"
        assert captured["messages"][1]["role"] == "user"

    @pytest.mark.parametrize(
        ("sdk_error", "expected"),
        [
            ("APITimeoutError", ProviderTimeoutError),
            ("AuthenticationError", ProviderAuthError),
            ("RateLimitError", ProviderRateLimitError),
            ("APIConnectionError", ProviderUnavailableError),
        ],
    )
    def test_sdk_errors_are_translated(
        self, monkeypatch, sdk_error, expected
    ) -> None:
        """Inherited, but asserted: the service records these by type."""
        import openai

        exception = _build_sdk_exception(openai, sdk_error)
        provider = gemini_provider_with(
            _FakeOpenAIClient(exception=exception), monkeypatch
        )
        with pytest.raises(expected):
            provider.complete(REQUEST)

    def test_server_errors_are_unavailable(self, monkeypatch) -> None:
        import openai

        provider = gemini_provider_with(
            _FakeOpenAIClient(exception=_status_error(openai, 503)), monkeypatch
        )
        with pytest.raises(ProviderUnavailableError):
            provider.complete(REQUEST)

    def test_a_server_error_tells_the_reviewer_to_retry(
        self, monkeypatch
    ) -> None:
        """This message is persisted and shown on the failure detail page.

        Gemini answers 503 UNAVAILABLE under load - "This model is currently
        experiencing high demand... Please try again later" - which is
        temporary and retryable. docs/07 sections 44 and 67 require a
        provider failure to leave the user able to retry, so the message they
        actually see has to say so rather than only that something broke.
        """
        import openai

        provider = gemini_provider_with(
            _FakeOpenAIClient(exception=_status_error(openai, 503)), monkeypatch
        )
        with pytest.raises(ProviderUnavailableError) as caught:
            provider.complete(REQUEST)

        message = str(caught.value).lower()
        assert "temporarily unavailable" in message
        assert "retry" in message
        assert "preserved" in message
        # And the status is still carried for diagnosis.
        assert caught.value.detail == "status 503"

    def test_client_errors_are_not_reported_as_unavailable(
        self, monkeypatch
    ) -> None:
        """A rejected request is not an outage, and must not read as one."""
        import openai

        provider = gemini_provider_with(
            _FakeOpenAIClient(exception=_status_error(openai, 400)), monkeypatch
        )
        with pytest.raises(ProviderError) as caught:
            provider.complete(REQUEST)
        assert not isinstance(caught.value, ProviderUnavailableError)

    def test_empty_key_is_rejected_at_construction(self) -> None:
        with pytest.raises(AINotConfiguredError, match="GEMINI_API_KEY"):
            GeminiProvider(api_key="")
