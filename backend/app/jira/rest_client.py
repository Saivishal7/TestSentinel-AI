"""The Jira Cloud REST adapter.

The only module in TestSentinel AI that speaks HTTP to Jira.

AUTHENTICATION
--------------
docs/12 section 8 deliberately leaves the mechanism to the deployment, and
docs/14 section 7 names a single ``JIRA_AUTHENTICATION_CONFIGURATION`` without
fixing its shape. This adapter implements the mechanism Jira Cloud documents
for REST access: HTTP Basic with an account email and an API token. Both come
from configuration; neither is ever logged, echoed in an error, or returned by
the API.

ERROR MAPPING
-------------
The status-code mapping is the one docs/12 section 51 specifies, extended with
400 and with the timeout case that section does not name::

    401  -> JIRA_AUTHENTICATION_FAILED         not retryable
    403  -> JIRA_PERMISSION_DENIED             not retryable
    404  -> JIRA_RESOURCE_NOT_FOUND            not retryable
    400  -> JIRA_INVALID_REQUEST               not retryable
    429  -> JIRA_RATE_LIMITED                  retryable
    5xx  -> JIRA_UNAVAILABLE                   retryable
    network error -> JIRA_UNAVAILABLE          retryable
    timeout       -> JIRA_SUBMISSION_INDETERMINATE  outcome unknown

A response that parses but carries no issue key is rejected as
JIRA_INVALID_RESPONSE. No issue is ever recorded from a response the adapter
could not verify.

WHAT THIS MODULE NEVER DOES
---------------------------
It performs no retries of its own - retry is a service-level decision that
must account for duplicate risk. It reads no database, enforces no approval,
and constructs no issue key or URL that Jira did not supply.

Reference: docs/12_JIRA INTEGRATION.md sections 8, 9, 10, 11, 27, 40, 41,
                                        42, 43, 51, 52
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger
from app.jira.client import JiraClient
from app.jira.contracts import ConnectionResult, CreatedIssue, IssueRequest
from app.jira.errors import (
    JiraAuthenticationError,
    JiraClientUnavailableError,
    JiraError,
    JiraInvalidRequestError,
    JiraInvalidResponseError,
    JiraIssueTypeUnavailableError,
    JiraPermissionError,
    JiraRateLimitedError,
    JiraResourceNotFoundError,
    JiraTimeoutError,
    JiraUnavailableError,
)

logger = get_logger(__name__)

#: Longest external error text carried back to the caller. Jira error bodies
#: can be large and can echo the request; a bounded excerpt keeps the message
#: useful without turning it into an exfiltration channel.
MAX_DETAIL_CHARS = 500


class JiraRestClient(JiraClient):
    """Jira Cloud REST API v3."""

    name = "jira"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base_url = settings.jira_base_url.rstrip("/")
        self._project_key = settings.jira_project_key
        self._issue_type = settings.jira_issue_type
        self._timeout = settings.jira_request_timeout_seconds

    @property
    def project_key(self) -> str:
        return self._project_key

    # -- operations ------------------------------------------------------

    def verify_connection(self) -> ConnectionResult:
        """Read the configured project. Success proves four things at once.

        A 200 from the project endpoint establishes that the base URL is
        reachable, the credentials authenticate, the project exists, and the
        account may see it - the checks docs/12 section 10 asks for, in one
        request. Failure is returned as a result, not raised: the caller asked
        a question and is entitled to the real answer.
        """
        try:
            payload = self._request(
                "GET", f"/rest/api/3/project/{self._project_key}"
            )
        except JiraError as exc:
            logger.warning(
                "Jira connection verification failed",
                extra={"jira_error_code": exc.code},
            )
            return ConnectionResult(
                verified=False, error_code=exc.code, error_message=exc.message
            )

        try:
            _require_issue_type(payload, self._issue_type, self._project_key)
        except JiraIssueTypeUnavailableError as exc:
            logger.warning(
                "Jira connection verification failed",
                extra={"jira_error_code": exc.code},
            )
            return ConnectionResult(
                verified=False, error_code=exc.code, error_message=exc.message
            )

        details = {"project_key": self._project_key, "issue_type": self._issue_type}
        if isinstance(payload, dict):
            name = payload.get("name")
            if isinstance(name, str) and name:
                details["project_name"] = name
        logger.info(
            "Jira connection verified", extra={"jira_project": self._project_key}
        )
        return ConnectionResult(verified=True, details=details)

    def create_issue(self, request: IssueRequest) -> CreatedIssue:
        """Validate the target, create one issue, return what Jira confirmed.

        The project and issue type are read first (docs/12 sections 10, 11,
        28): a project that does not exist, credentials that do not
        authenticate, or an issue type the project lacks are all reported
        before anything is created, as definite failures rather than as an
        unknown outcome. Only then is the issue sent.
        """
        project = self._request(
            "GET", f"/rest/api/3/project/{request.project_key}"
        )
        _require_issue_type(project, request.issue_type, request.project_key)

        body: dict[str, Any] = {
            "fields": {
                "project": {"key": request.project_key},
                "issuetype": {"name": request.issue_type},
                "summary": request.summary,
                "description": _as_document(request.description),
            }
        }
        if request.labels:
            body["fields"]["labels"] = list(request.labels)

        payload = self._request("POST", "/rest/api/3/issue", json_body=body)

        if not isinstance(payload, dict):
            raise JiraInvalidResponseError(
                "Jira returned an unexpected response to issue creation."
            )
        key = payload.get("key")
        if not isinstance(key, str) or not key.strip():
            # No key means no confirmed issue. Recording one anyway would be
            # inventing an identifier (docs/12 section 61.4).
            raise JiraInvalidResponseError(
                "Jira accepted the request but returned no issue key, so "
                "creation could not be confirmed."
            )

        issue_id = payload.get("id")
        return CreatedIssue(
            key=key.strip(),
            issue_id=str(issue_id) if issue_id is not None else None,
            # Browse URL built from the configured instance and the key Jira
            # returned - never a guessed key. ``self`` is preferred when Jira
            # supplies it.
            url=self._issue_url(key.strip()),
            project_key=request.project_key,
            created_at=datetime.now(tz=None).astimezone(),
        )

    # -- transport -------------------------------------------------------

    def _request(
        self, method: str, path: str, *, json_body: dict | None = None
    ) -> Any:
        """Perform one request and translate every failure mode."""
        httpx = _import_httpx()
        url = f"{self._base_url}{path}"

        try:
            response = httpx.request(
                method,
                url,
                json=json_body,
                auth=(
                    self._settings.jira_user_email,
                    self._settings.jira_api_token.get_secret_value(),
                ),
                headers={"Accept": "application/json"},
                timeout=self._timeout,
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # The connection was never established, so nothing reached Jira.
            # Safe to report as unavailable and to retry.
            raise JiraUnavailableError(
                "Jira could not be reached. Check JIRA_BASE_URL and network "
                "access from the backend.",
                detail=type(exc).__name__,
            ) from exc
        except httpx.HTTPError as exc:
            if method != "GET":
                # The request may have been sent and processed before the
                # failure - a read timeout, a dropped connection, a broken
                # response. The outcome is genuinely unknown, and is never
                # rounded to success or to a retryable failure: a blind retry
                # here is how duplicate defects get created
                # (docs/12 sections 34, 35, 52).
                raise JiraTimeoutError(
                    "Jira did not confirm the request. The outcome is unknown "
                    "- the issue may or may not have been created. Check Jira "
                    "before retrying.",
                    detail=type(exc).__name__,
                ) from exc
            # A read changes nothing in Jira, so its failure is just an
            # unavailable service.
            raise JiraUnavailableError(
                "Jira did not respond. Retry when it is available.",
                detail=type(exc).__name__,
            ) from exc

        return self._handle(response)

    def _handle(self, response: Any) -> Any:
        """Map a status code onto the shared error taxonomy."""
        status = response.status_code

        if 200 <= status < 300:
            if not response.content:
                return None
            try:
                return response.json()
            except ValueError as exc:
                raise JiraInvalidResponseError(
                    "Jira returned a response that was not valid JSON."
                ) from exc

        detail = _safe_detail(response)

        if status == 400:
            raise JiraInvalidRequestError(
                "Jira rejected the issue fields. Check the issue type and "
                "the required fields for this project.",
                detail=detail,
            )
        if status == 401:
            raise JiraAuthenticationError(
                "Jira authentication failed. Check the integration "
                "credentials.",
                detail=detail,
            )
        if status == 403:
            raise JiraPermissionError(
                "The configured Jira account is not permitted to perform this "
                "operation on the project.",
                detail=detail,
            )
        if status == 404:
            raise JiraResourceNotFoundError(
                "The configured Jira project or resource was not found.",
                detail=detail,
            )
        if status == 429:
            raise JiraRateLimitedError(
                "Jira rate-limited the request.",
                detail=detail,
                retry_after_seconds=_retry_after(response),
            )
        if status >= 500:
            raise JiraUnavailableError(
                "Jira is currently unavailable.", detail=detail
            )
        raise JiraInvalidRequestError(
            f"Jira rejected the request (HTTP {status}).", detail=detail
        )

    def _issue_url(self, key: str) -> str:
        """The link to the created issue.

        Built from the configured instance and the key Jira returned, so it
        can only ever address an issue Jira confirmed. It is never
        constructed for an unconfirmed or guessed key (docs/12 section 42).
        """
        return f"{self._base_url}/browse/{key}"


def _require_issue_type(project: Any, issue_type: str, project_key: str) -> None:
    """Refuse an issue type the project does not offer.

    Read from the ``issueTypes`` list the project endpoint returns. If Jira
    did not include that list the check cannot be made here, and creation
    proceeds; Jira itself then rejects an invalid type with a 400, which is
    reported as a definite, non-retryable failure. Nothing falls back to a
    different type (docs/12 section 38).
    """
    if not isinstance(project, dict):
        return
    types = project.get("issueTypes")
    if not isinstance(types, list):
        return
    names = [
        item.get("name")
        for item in types
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    ]
    if not names:
        return
    if issue_type.casefold() in {name.casefold() for name in names}:
        return
    raise JiraIssueTypeUnavailableError(
        f"The configured Jira issue type {issue_type!r} is not available in "
        f"project {project_key}. Set JIRA_ISSUE_TYPE to one of: "
        f"{', '.join(sorted(names))}.",
    )


def _import_httpx():
    """Import the HTTP client lazily, reporting its absence honestly."""
    try:
        import httpx
    except ImportError as exc:  # pragma: no cover - dependency is installed
        raise JiraClientUnavailableError(
            "The HTTP client required to reach Jira is not installed."
        ) from exc
    return httpx


def _safe_detail(response: Any) -> str | None:
    """A bounded, non-secret excerpt of a Jira error body.

    Jira error bodies describe the request, not the credentials, but the
    excerpt is capped so an oversized or unexpected body cannot be relayed
    wholesale into a stored error or a log line (docs/12 sections 40, 41).
    """
    try:
        text = response.text
    except Exception:  # pragma: no cover - defensive
        return None
    if not text:
        return None
    return text[:MAX_DETAIL_CHARS]


def _retry_after(response: Any) -> int | None:
    """Seconds Jira asked the caller to wait, when it said so."""
    raw = response.headers.get("Retry-After") if response.headers else None
    if raw is None:
        return None
    try:
        seconds = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def _as_document(text: str) -> dict:
    """Wrap plain text in the Atlassian Document Format.

    Jira Cloud's v3 issue API takes rich text rather than a string. The draft
    is composed as plain text, so each blank-line-separated block becomes one
    paragraph; the content itself is unchanged.
    """
    blocks = [block for block in text.split("\n\n") if block.strip()]
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [{"type": "text", "text": block}],
            }
            for block in blocks
        ]
        or [{"type": "paragraph", "content": []}],
    }


__all__ = ["JiraRestClient", "MAX_DETAIL_CHARS"]
