"""Jira integration.

Layered so the rest of the application never speaks Jira::

    services/jira.py        lifecycle, approval, duplicate protection
        -> jira.drafting    compose a draft from persisted records (pure)
        -> jira.client      the provider boundary
            -> jira.rest_client   the only code that makes HTTP calls

``app.jira.errors`` carries the shared failure taxonomy, including which
failures are safe to retry and the single case whose outcome is unknown.

Reference: docs/12_JIRA INTEGRATION.md sections 43, 51, 52
"""

from app.jira.client import JiraClient, get_client, is_configured
from app.jira.contracts import ConnectionResult, CreatedIssue, IssueRequest

__all__ = [
    "ConnectionResult",
    "CreatedIssue",
    "IssueRequest",
    "JiraClient",
    "get_client",
    "is_configured",
]
