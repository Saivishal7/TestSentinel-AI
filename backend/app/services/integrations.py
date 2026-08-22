"""External integration status and connectivity checks.

The distinction this service exists to protect: **configured is not
connected**. Settings being present proves only that someone filled in a form.
CONNECTED is written in exactly one place - after Jira actually answered a
request - and nowhere else (docs/12 sections 6, 9; docs/16 section 51).

The four documented statuses map onto real, checkable facts::

    NOT_CONFIGURED   settings are absent or incomplete
    DISCONNECTED     configured, but no successful check has been recorded
    CONNECTED        a verification succeeded, at last_connection_test_at
    ERROR            a verification ran and failed

``is_configured`` and ``is_verified`` travel alongside the status so a UI can
say "configured, not yet verified" without inferring it from a status name
(docs/10 section 49).

Reference: docs/06_DATA_MODEL.md sections 30, 31
           docs/10_API_SPECIFICATION.md sections 49, 50
           docs/12_JIRA INTEGRATION.md sections 6, 7, 9, 10, 41
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import Integration, IntegrationStatus, IntegrationType
from app.jira.client import JiraClient, get_client, is_configured
from app.jira.errors import JiraError
from app.repositories import jira as jira_repo

logger = get_logger(__name__)

#: Registry name of the single Jira integration this deployment supports.
JIRA_INTEGRATION_NAME = "Jira"


@dataclass(frozen=True, slots=True)
class IntegrationView:
    """One integration, with configuration and verification kept apart."""

    integration: Integration
    is_configured: bool
    #: Non-secret settings only. A token or password never appears here.
    configuration_summary: dict[str, str]

    @property
    def is_verified(self) -> bool:
        """True only when the last recorded check actually succeeded."""
        return self.integration.status is IntegrationStatus.CONNECTED


class IntegrationService:
    """Reports integration state and performs real connectivity checks."""

    def __init__(
        self, session: Session, *, jira_client: JiraClient | None = None
    ) -> None:
        self._session = session
        self._settings = get_settings()
        self._client_override = jira_client

    # -- reads -----------------------------------------------------------

    def list_integrations(self) -> list[IntegrationView]:
        """Every integration TestSentinel AI knows about.

        Ensures a registry row exists for Jira so it is addressable by the
        connection-test endpoint. That write records only that the
        integration exists; it never raises a status, and a new row starts at
        NOT_CONFIGURED.
        """
        self._ensure_jira_row()
        return [
            self._view(integration)
            for integration in jira_repo.list_integrations(self._session)
        ]

    def get_integration(self, integration_id: uuid.UUID) -> IntegrationView:
        integration = jira_repo.get_integration(self._session, integration_id)
        if integration is None:
            raise NotFoundError(
                "The requested integration does not exist.",
                code="INTEGRATION_NOT_FOUND",
            )
        return self._view(integration)

    # -- verification ----------------------------------------------------

    def test_connection(self, integration_id: uuid.UUID) -> IntegrationView:
        """Contact the external system and record what actually happened.

        The stored status is written from the result of a real request. An
        unconfigured integration is reported as NOT_CONFIGURED without any
        call being attempted.
        """
        view = self.get_integration(integration_id)
        integration = view.integration

        if integration.integration_type is not IntegrationType.JIRA:
            # Jenkins and Azure DevOps are documented as future integrations.
            # They are reported honestly rather than given a fake check.
            jira_repo.record_verification(
                self._session,
                integration,
                status=IntegrationStatus.NOT_CONFIGURED,
                tested_at=datetime.now(UTC),
                error="No connectivity check is implemented for this "
                "integration type.",
            )
            return self._view(integration)

        if not is_configured(self._settings):
            jira_repo.record_verification(
                self._session,
                integration,
                status=IntegrationStatus.NOT_CONFIGURED,
                tested_at=datetime.now(UTC),
                error="Jira is not configured.",
            )
            logger.info("Jira connection test skipped; not configured")
            return self._view(integration)

        client = self._client_override or get_client(self._settings)
        try:
            result = client.verify_connection()
        except JiraError as exc:
            # A client that raises rather than returning a result is still a
            # failed verification, never a connected one.
            jira_repo.record_verification(
                self._session,
                integration,
                status=IntegrationStatus.ERROR,
                tested_at=datetime.now(UTC),
                error=f"{exc.code}: {exc.message}",
            )
            return self._view(integration)

        if result.verified:
            metadata = {
                **(integration.configuration_metadata or {}),
                **result.details,
            }
            integration.configuration_metadata = metadata
            jira_repo.record_verification(
                self._session,
                integration,
                status=IntegrationStatus.CONNECTED,
                tested_at=datetime.now(UTC),
                error=None,
            )
        else:
            jira_repo.record_verification(
                self._session,
                integration,
                status=IntegrationStatus.ERROR,
                tested_at=datetime.now(UTC),
                error=(
                    f"{result.error_code}: {result.error_message}"
                    if result.error_code
                    else result.error_message
                ),
            )

        logger.info(
            "Integration connection tested",
            extra={
                "integration_id": str(integration.id),
                "integration_type": integration.integration_type.value,
                "verified": result.verified,
            },
        )
        return self._view(integration)

    # -- helpers ---------------------------------------------------------

    def _ensure_jira_row(self) -> Integration:
        integration = jira_repo.ensure_integration(
            self._session,
            integration_type=IntegrationType.JIRA,
            name=JIRA_INTEGRATION_NAME,
            configuration_metadata=self._jira_summary() or None,
        )
        # Configuration going missing must not leave a stale CONNECTED
        # claim standing.
        if (
            not is_configured(self._settings)
            and integration.status is IntegrationStatus.CONNECTED
        ):
            integration.status = IntegrationStatus.NOT_CONFIGURED
            integration.last_connection_error = "Jira configuration was removed."
            self._session.flush()
        return integration

    def _view(self, integration: Integration) -> IntegrationView:
        configured = (
            is_configured(self._settings)
            if integration.integration_type is IntegrationType.JIRA
            else False
        )
        summary = (
            self._jira_summary()
            if integration.integration_type is IntegrationType.JIRA
            else {}
        )
        return IntegrationView(
            integration=integration,
            is_configured=configured,
            configuration_summary=summary,
        )

    def _jira_summary(self) -> dict[str, str]:
        """Non-secret Jira settings, safe to return to a client.

        The base URL, project key and issue type are configuration a user
        needs to see to diagnose a problem. The account email and the API
        token are deliberately absent: no endpoint returns them, and no log
        line contains them (docs/12 sections 40, 41).
        """
        summary: dict[str, str] = {}
        if self._settings.jira_base_url:
            summary["base_url"] = self._settings.jira_base_url
        if self._settings.jira_project_key:
            summary["project_key"] = self._settings.jira_project_key
        summary["issue_type"] = self._settings.jira_issue_type
        return summary


__all__ = ["JIRA_INTEGRATION_NAME", "IntegrationService", "IntegrationView"]
