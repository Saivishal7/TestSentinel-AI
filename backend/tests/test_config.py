"""Configuration loading and startup validation."""

from __future__ import annotations

import pytest

from app.core.config import (
    ConfigurationError,
    Settings,
    reset_settings_cache,
    validate_settings,
)


def _settings(**overrides) -> Settings:
    defaults = {
        "database_url": "postgresql+psycopg://u:p@localhost:5432/testsentinel",
        "app_env": "development",
    }
    return Settings(**{**defaults, **overrides})


class TestRequiredConfiguration:
    def test_missing_database_url_is_rejected(self) -> None:
        with pytest.raises(ConfigurationError) as exc:
            validate_settings(_settings(database_url=""))
        assert "DATABASE_URL is not set" in str(exc.value)

    def test_non_postgresql_database_url_is_rejected(self) -> None:
        # SQLite must never be silently accepted as a substitute.
        with pytest.raises(ConfigurationError) as exc:
            validate_settings(_settings(database_url="sqlite:///./testsentinel.db"))
        assert "must be a PostgreSQL URL" in str(exc.value)

    @pytest.mark.parametrize(
        "url",
        [
            "postgresql://u:p@localhost:5432/testsentinel",
            "postgresql+psycopg://u:p@localhost:5432/testsentinel",
        ],
    )
    def test_valid_postgresql_urls_are_accepted(self, url: str) -> None:
        validate_settings(_settings(database_url=url))

    def test_error_message_lists_every_problem(self) -> None:
        with pytest.raises(ConfigurationError) as exc:
            validate_settings(
                _settings(database_url="", app_env="production", debug=True)
            )
        message = str(exc.value)
        assert "DATABASE_URL is not set" in message
        assert "DEBUG must be false" in message


class TestProductionGuards:
    def test_debug_rejected_in_production(self) -> None:
        with pytest.raises(ConfigurationError, match="DEBUG must be false"):
            validate_settings(_settings(app_env="production", debug=True))

    def test_wildcard_cors_rejected_in_production(self) -> None:
        with pytest.raises(ConfigurationError, match="explicit origins"):
            validate_settings(_settings(app_env="production", cors_allowed_origins="*"))

    def test_demo_mode_rejected_in_production(self) -> None:
        with pytest.raises(ConfigurationError, match="DEMO_MODE must be false"):
            validate_settings(_settings(app_env="production", demo_mode=True))

    def test_valid_production_configuration_passes(self) -> None:
        validate_settings(
            _settings(
                app_env="production",
                debug=False,
                demo_mode=False,
                cors_allowed_origins="https://testsentinel.example.com",
            )
        )


class TestFieldValidation:
    def test_invalid_log_level_rejected(self) -> None:
        with pytest.raises(ValueError, match="LOG_LEVEL"):
            _settings(log_level="chatty")

    def test_log_level_is_normalised(self) -> None:
        assert _settings(log_level="debug").log_level == "DEBUG"

    def test_invalid_ai_provider_rejected(self) -> None:
        # The example was "gemini" until it became a supported provider.
        # Left as a real non-provider so the test keeps asserting refusal.
        for unsupported in ("mistral", "llama", "gemini-pro", "Gemini API"):
            with pytest.raises(ValueError, match="AI_PROVIDER"):
                _settings(ai_provider=unsupported)

    def test_every_supported_ai_provider_is_accepted(self) -> None:
        for provider in ("anthropic", "openai", "gemini"):
            assert _settings(ai_provider=provider).ai_provider == provider

    def test_ai_provider_is_normalised(self) -> None:
        assert _settings(ai_provider="  GEMINI ").ai_provider == "gemini"

    def test_blank_optional_values_become_none(self) -> None:
        settings = _settings(ai_provider="", ai_model="  ", jira_base_url="")
        assert settings.ai_provider is None
        assert settings.ai_model is None
        assert settings.jira_base_url is None

    def test_cors_origins_parsed_into_list(self) -> None:
        settings = _settings(
            cors_allowed_origins="http://localhost:5173, http://127.0.0.1:5173"
        )
        assert settings.cors_origins == [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]


class TestIntegrationConfigurationFlags:
    def test_ai_not_configured_by_default(self) -> None:
        assert _settings().ai_configured is False

    def test_ai_requires_provider_model_and_matching_key(self) -> None:
        assert _settings(ai_provider="anthropic", ai_model="m").ai_configured is False
        assert (
            _settings(
                ai_provider="anthropic", ai_model="m", anthropic_api_key="k"
            ).ai_configured
            is True
        )
        # A key for the other provider does not count.
        assert (
            _settings(
                ai_provider="openai", ai_model="m", anthropic_api_key="k"
            ).ai_configured
            is False
        )

    def test_gemini_requires_provider_model_and_its_own_key(self) -> None:
        assert _settings(ai_provider="gemini", ai_model="m").ai_configured is False
        assert (
            _settings(
                ai_provider="gemini", ai_model="m", gemini_api_key="k"
            ).ai_configured
            is True
        )
        # Another provider's key must not satisfy Gemini, and Gemini's must
        # not satisfy another provider.
        assert (
            _settings(
                ai_provider="gemini", ai_model="m", openai_api_key="k"
            ).ai_configured
            is False
        )
        assert (
            _settings(
                ai_provider="openai", ai_model="m", gemini_api_key="k"
            ).ai_configured
            is False
        )

    def test_gemini_without_a_model_is_not_reported_as_configured(self) -> None:
        """Consistent with the other providers: AI_MODEL is part of it."""
        assert (
            _settings(ai_provider="gemini", gemini_api_key="k").ai_configured
            is False
        )

    def test_jira_requires_every_setting_a_call_needs(self) -> None:
        """Location alone is not configuration.

        A base URL and project key cannot authenticate, so reporting them as
        "configured" would promise a submission the integration could not
        make. Every setting the Jira client actually uses is required
        (docs/12_JIRA INTEGRATION.md sections 7, 8).
        """
        assert _settings().jira_configured is False
        assert (
            _settings(jira_base_url="https://x.atlassian.net").jira_configured
            is False
        )
        assert (
            _settings(
                jira_base_url="https://x.atlassian.net", jira_project_key="PROJ"
            ).jira_configured
            is False
        )
        assert (
            _settings(
                jira_base_url="https://x.atlassian.net",
                jira_project_key="PROJ",
                jira_user_email="qa@example.com",
            ).jira_configured
            is False
        )
        assert (
            _settings(
                jira_base_url="https://x.atlassian.net",
                jira_project_key="PROJ",
                jira_user_email="qa@example.com",
                jira_api_token="token-value",
            ).jira_configured
            is True
        )

    def test_jira_issue_type_defaults_to_bug(self) -> None:
        """docs/12 section 11 names Bug as the default issue type."""
        assert _settings().jira_issue_type == "Bug"
        assert _settings(jira_issue_type="   ").jira_issue_type == "Bug"
        assert _settings(jira_issue_type="Defect").jira_issue_type == "Defect"


class TestSecretHandling:
    def test_api_keys_are_not_exposed_by_repr(self) -> None:
        settings = _settings(anthropic_api_key="super-secret-key-value")
        assert "super-secret-key-value" not in repr(settings)

    def test_secret_values_collects_keys_and_database_url(self) -> None:
        settings = _settings(
            anthropic_api_key="super-secret-key-value",
            database_url="postgresql+psycopg://u:pw@localhost:5432/db",
        )
        secrets = settings.secret_values()
        assert "super-secret-key-value" in secrets
        assert "postgresql+psycopg://u:pw@localhost:5432/db" in secrets

    def test_every_provider_key_is_redacted_from_logs(self) -> None:
        """A key omitted here would be redacted nowhere.

        secret_values feeds the logging redactor, so adding a provider
        without adding its key would leave that one credential printable in
        any log line that happened to contain it.
        """
        settings = _settings(
            anthropic_api_key="anthropic-secret-aaa",
            openai_api_key="openai-secret-bbb",
            gemini_api_key="gemini-secret-ccc",
            jira_api_token="jira-secret-ddd",
        )
        secrets = settings.secret_values()
        for value in (
            "anthropic-secret-aaa",
            "openai-secret-bbb",
            "gemini-secret-ccc",
            "jira-secret-ddd",
        ):
            assert value in secrets

    def test_the_gemini_key_is_not_exposed_by_repr(self) -> None:
        settings = _settings(gemini_api_key="gemini-secret-value")
        assert "gemini-secret-value" not in repr(settings)
        assert "gemini-secret-value" not in str(settings.gemini_api_key)


class TestSettingsCache:
    def test_environment_is_read_and_cache_can_be_reset(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.core.config import get_settings

        monkeypatch.setenv("DEMO_MODE", "true")
        reset_settings_cache()
        assert get_settings().demo_mode is True

        monkeypatch.setenv("DEMO_MODE", "false")
        assert get_settings().demo_mode is True  # still cached
        reset_settings_cache()
        assert get_settings().demo_mode is False
