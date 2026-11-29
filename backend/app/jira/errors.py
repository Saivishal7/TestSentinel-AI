"""Failure modes of the Jira integration, as distinct types.

Three distinctions carry real product weight, so each gets its own type
rather than a status code the caller has to interpret:

* **Never called** - configuration is absent or invalid, so no request was
  made. Nothing external happened (docs/12 section 28).
* **Called and definitively refused** - authentication, permission, project
  or field errors. Retrying without changing something will fail identically,
  so these are NOT retryable (docs/12 section 52).
* **Called with an unknown outcome** - a timeout. Jira may or may not have
  created the issue. This is the one case the product must never round to
  either "succeeded" or "failed", because doing so risks a duplicate defect
  (docs/12 sections 34, 35).

``retryable`` is a property of the error type, not a decision the caller
makes, so the retry policy lives in one place and cannot drift.

Reference: docs/12_JIRA INTEGRATION.md sections 33, 36, 37, 38, 39, 40, 51, 52
"""

from __future__ import annotations


class JiraError(Exception):
    """Base class for anything that stops a Jira operation completing."""

    #: Short, stable code recorded on the draft and surfaced by the API.
    code = "JIRA_ERROR"

    #: Whether repeating the identical request could plausibly succeed.
    retryable = False

    #: Whether the external outcome is genuinely unknown after this error.
    #: Only a timeout sets this: the request may have been processed.
    indeterminate = False

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


# ---------------------------------------------------------------------------
# Nothing was sent
# ---------------------------------------------------------------------------


class JiraNotConfiguredError(JiraError):
    """Jira settings are absent or incomplete, so no request was attempted.

    Reported honestly rather than answered with a simulated success: the
    product must never pretend an integration is available
    (docs/16 sections 9, 51).
    """

    code = "JIRA_NOT_CONFIGURED"


class JiraClientUnavailableError(JiraError):
    """The HTTP client library required to reach Jira is not installed."""

    code = "JIRA_CLIENT_UNAVAILABLE"


# ---------------------------------------------------------------------------
# Called, definitively refused - not retryable
# ---------------------------------------------------------------------------


class JiraAuthenticationError(JiraError):
    """Jira rejected the configured credentials (HTTP 401)."""

    code = "JIRA_AUTHENTICATION_FAILED"


class JiraPermissionError(JiraError):
    """The configured account may not perform this operation (HTTP 403)."""

    code = "JIRA_PERMISSION_DENIED"


class JiraResourceNotFoundError(JiraError):
    """The project, issue type or resource does not exist (HTTP 404)."""

    code = "JIRA_RESOURCE_NOT_FOUND"


class JiraInvalidRequestError(JiraError):
    """Jira rejected the request body (HTTP 400).

    Covers an invalid issue type and a missing or unknown required field.
    Retrying the same payload cannot help; the draft or the configuration
    must change first (docs/12 sections 38, 52).
    """

    code = "JIRA_INVALID_REQUEST"


class JiraIssueTypeUnavailableError(JiraError):
    """The configured issue type does not exist in the configured project.

    Detected before any issue is created. The product never falls back to an
    arbitrary issue type (docs/12 section 38): the configuration must change.
    """

    code = "JIRA_ISSUE_TYPE_UNAVAILABLE"


class JiraInvalidResponseError(JiraError):
    """Jira replied with something that could not be trusted.

    A response missing the issue key, or one that is not JSON at all. No
    issue record is written from an unverifiable response - inventing a key
    is exactly what docs/12 section 61 forbids.
    """

    code = "JIRA_INVALID_RESPONSE"


# ---------------------------------------------------------------------------
# Called, transiently failed - retryable
# ---------------------------------------------------------------------------


class JiraUnavailableError(JiraError):
    """Jira is unreachable or returned a server error (HTTP 5xx, network)."""

    code = "JIRA_UNAVAILABLE"
    retryable = True


class JiraRateLimitedError(JiraError):
    """Jira rate-limited the request (HTTP 429)."""

    code = "JIRA_RATE_LIMITED"
    retryable = True

    def __init__(
        self,
        message: str,
        *,
        detail: str | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message, detail=detail)
        #: Seconds Jira asked the caller to wait, when it said.
        self.retry_after_seconds = retry_after_seconds


# ---------------------------------------------------------------------------
# Called, outcome unknown
# ---------------------------------------------------------------------------


class JiraTimeoutError(JiraError):
    """Jira did not respond within the configured timeout.

    The request may have been processed. This is the only outcome the system
    cannot resolve on its own, so it is marked indeterminate: a reviewer must
    check Jira before retrying, or risk a duplicate defect. The product does
    not claim exactly-once delivery it cannot provide
    (docs/12 sections 34, 35, 52).
    """

    code = "JIRA_SUBMISSION_INDETERMINATE"
    retryable = True
    indeterminate = True


__all__ = [
    "JiraAuthenticationError",
    "JiraClientUnavailableError",
    "JiraError",
    "JiraInvalidRequestError",
    "JiraInvalidResponseError",
    "JiraIssueTypeUnavailableError",
    "JiraNotConfiguredError",
    "JiraPermissionError",
    "JiraRateLimitedError",
    "JiraResourceNotFoundError",
    "JiraTimeoutError",
    "JiraUnavailableError",
]
