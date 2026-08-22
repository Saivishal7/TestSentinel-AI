"""The Jira provider boundary.

Everything above this interface is Jira-agnostic. An adapter does exactly
three things: build the vendor request, return a validated result, and map the
vendor's failures onto the shared taxonomy in ``app.jira.errors`` - so a
permission error looks the same to the service whatever produced it
(docs/12 section 43; docs/05 section 4.7).

An adapter never decides whether a draft may be submitted, never reads the
database, and never writes application state.

Reference: docs/12_JIRA INTEGRATION.md sections 8, 9, 43, 51
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.core.config import Settings
from app.jira.contracts import ConnectionResult, CreatedIssue, IssueRequest
from app.jira.errors import JiraNotConfiguredError


class JiraClient(ABC):
    """One configured Jira backend."""

    #: Stable identifier for logs and integration records.
    name: str

    @property
    @abstractmethod
    def project_key(self) -> str:
        """The Jira project this client will create issues in."""

    @abstractmethod
    def verify_connection(self) -> ConnectionResult:
        """Contact Jira and report what actually happened.

        Must never report ``verified=True`` without a successful response.
        Returns a result rather than raising, because a failed verification is
        an answer the user asked for, not an error in the request
        (docs/12 section 9).
        """

    @abstractmethod
    def create_issue(self, request: IssueRequest) -> CreatedIssue:
        """Create one issue and return what Jira confirmed.

        Must raise a subclass of ``app.jira.errors.JiraError`` for every
        failure, and must never return a fabricated key, id or URL to make a
        failure look like a success (docs/12 sections 42, 61).
        """


def is_configured(settings: Settings) -> bool:
    """Whether the settings are complete enough to attempt a Jira call.

    Configuration presence only. This is never a connectivity claim - a
    configured integration is not a connected one (docs/12 section 6).
    """
    return settings.jira_configured


def get_client(settings: Settings) -> JiraClient:
    """Build the configured Jira client.

    Raises :class:`JiraNotConfiguredError` when settings are incomplete, so
    the absence of an integration surfaces as an explicit state rather than a
    simulated one.
    """
    if not is_configured(settings):
        raise JiraNotConfiguredError(
            "Jira is not configured. Set JIRA_BASE_URL, JIRA_PROJECT_KEY, "
            "JIRA_USER_EMAIL and JIRA_API_TOKEN."
        )
    # Imported here so the application starts and serves every non-Jira
    # endpoint even when the HTTP client library is absent.
    from app.jira.rest_client import JiraRestClient

    return JiraRestClient(settings)


__all__ = ["JiraClient", "get_client", "is_configured"]
