"""Health and readiness endpoint behaviour."""

from __future__ import annotations

import pytest


class TestLiveness:
    def test_health_reports_healthy(self, client) -> None:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "healthy"}

    def test_health_exposes_no_configuration_detail(self, client) -> None:
        # The public probe must not leak environment or dependency internals.
        body = response_text = client.get("/health").text
        for leaked in ("database", "postgresql", "api_key", "jira", "app_env"):
            assert leaked not in body.lower(), response_text


class TestReadinessWithUnreachableDatabase:
    """The default fixture points DATABASE_URL at a closed port."""

    def test_returns_503_and_not_ready(self, client) -> None:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"

    def test_database_reported_unavailable_and_verified(self, client) -> None:
        database = client.get("/health/ready").json()["dependencies"]["database"]
        assert database["status"] == "UNAVAILABLE"
        assert database["required"] is True
        assert database["verified"] is True
        assert "not reachable" in database["detail"]

    def test_failure_detail_does_not_leak_credentials(self, client) -> None:
        # The URL embeds a password; the readiness payload must not repeat it.
        assert "testsentinel:testsentinel" not in client.get("/health/ready").text


class TestUnverifiedIntegrationsAreNeverReportedConnected:
    def test_ai_not_configured_by_default(self, client) -> None:
        ai = client.get("/health/ready").json()["dependencies"]["ai_provider"]
        assert ai["status"] == "NOT_CONFIGURED"
        assert ai["required"] is False
        assert ai["verified"] is False

    def test_jira_not_configured_by_default(self, client) -> None:
        jira = client.get("/health/ready").json()["dependencies"]["jira"]
        assert jira["status"] == "NOT_CONFIGURED"
        assert jira["required"] is False
        assert jira["verified"] is False

    def test_configured_ai_is_reported_configured_not_connected(
        self, monkeypatch: pytest.MonkeyPatch, client
    ) -> None:
        from app.core.config import reset_settings_cache

        monkeypatch.setenv("AI_PROVIDER", "anthropic")
        monkeypatch.setenv("AI_MODEL", "claude-opus-5")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-key")
        reset_settings_cache()

        ai = client.get("/health/ready").json()["dependencies"]["ai_provider"]
        # Configuration is present, but nothing has been verified, so the
        # status must never be CONNECTED.
        assert ai["status"] == "CONFIGURED"
        assert ai["status"] != "CONNECTED"
        assert ai["verified"] is False

    def test_configured_jira_is_reported_configured_not_connected(
        self, monkeypatch: pytest.MonkeyPatch, client
    ) -> None:
        from app.core.config import reset_settings_cache

        monkeypatch.setenv("JIRA_BASE_URL", "https://example.atlassian.net")
        monkeypatch.setenv("JIRA_PROJECT_KEY", "PROJ")
        monkeypatch.setenv("JIRA_USER_EMAIL", "qa@example.com")
        monkeypatch.setenv("JIRA_API_TOKEN", "placeholder-token")
        reset_settings_cache()

        jira = client.get("/health/ready").json()["dependencies"]["jira"]
        # Configuration is present, but nothing has been verified, so the
        # status must never be CONNECTED.
        assert jira["status"] == "CONFIGURED"
        assert jira["status"] != "CONNECTED"
        assert jira["verified"] is False

    def test_optional_integrations_do_not_affect_readiness(
        self, monkeypatch: pytest.MonkeyPatch, client
    ) -> None:
        from app.core.config import reset_settings_cache

        monkeypatch.setenv("JIRA_BASE_URL", "https://example.atlassian.net")
        monkeypatch.setenv("JIRA_PROJECT_KEY", "PROJ")
        reset_settings_cache()

        # Still not ready: readiness depends only on the required database.
        assert client.get("/health/ready").json()["status"] == "not_ready"


class TestReadinessMetadata:
    def test_reports_environment_and_demo_mode(self, client) -> None:
        body = client.get("/health/ready").json()
        assert body["app_env"] == "testing"
        assert body["demo_mode"] is False
