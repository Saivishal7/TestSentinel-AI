"""The Jira REST adapter, against a stubbed transport.

No live Jira and no database. What is pinned here is the translation layer:
every status code and transport failure must land on the right application
error, with the right retry semantics, and no response may ever produce an
issue the adapter could not verify.

The timeout case gets its own attention because it is the only one whose
external outcome is unknown, and rounding it either way risks a duplicate
defect.

Reference: docs/12_JIRA INTEGRATION.md sections 9, 40, 41, 42, 51, 52, 61
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.core.config import Settings
from app.jira.contracts import IssueRequest
from app.jira.errors import (
    JiraAuthenticationError,
    JiraInvalidRequestError,
    JiraInvalidResponseError,
    JiraPermissionError,
    JiraRateLimitedError,
    JiraResourceNotFoundError,
    JiraTimeoutError,
    JiraUnavailableError,
)
from app.jira.rest_client import MAX_DETAIL_CHARS, JiraRestClient

BASE_URL = "https://example.atlassian.net"
TOKEN = "super-secret-jira-token-value"

REQUEST = IssueRequest(
    project_key="PROJ",
    issue_type="Bug",
    summary="checkout_with_coupon failed: HTTP 500",
    description="Observed Behavior:\nHTTP 500\n\nExpected Behavior:\nUnknown",
)


def _settings(**overrides) -> Settings:
    values = {
        "database_url": "postgresql+psycopg://u:p@localhost:5432/testsentinel_test",
        "jira_base_url": BASE_URL,
        "jira_project_key": "PROJ",
        "jira_user_email": "qa@example.com",
        "jira_api_token": TOKEN,
        **overrides,
    }
    return Settings(**values)


def client(**overrides) -> JiraRestClient:
    return JiraRestClient(_settings(**overrides))


def stub(monkeypatch, *, response=None, raises=None, capture=None):
    """Replace httpx.request with a stub the test controls."""

    def _request(method, url, **kwargs):
        if capture is not None:
            capture.append({"method": method, "url": url, **kwargs})
        if raises is not None:
            raise raises
        return response

    monkeypatch.setattr(httpx, "request", _request)


def stub_by_method(monkeypatch, *, project=None, post_response=None, post_raises=None, capture=None):
    """GET answers with the project; POST answers or raises as told."""
    project = project if project is not None else {
        "key": "PROJ",
        "name": "Payments",
        "issueTypes": [{"name": "Bug"}, {"name": "Task"}],
    }

    def _request(method, url, **kwargs):
        if capture is not None:
            capture.append({"method": method, "url": url, **kwargs})
        if method == "GET":
            return json_response(200, project)
        if post_raises is not None:
            raise post_raises
        return post_response

    monkeypatch.setattr(httpx, "request", _request)


def json_response(status_code: int, payload: dict | None = None, **kwargs):
    return httpx.Response(
        status_code=status_code,
        content=json.dumps(payload).encode() if payload is not None else b"",
        headers={"Content-Type": "application/json", **kwargs.pop("headers", {})},
        request=httpx.Request("POST", f"{BASE_URL}/rest/api/3/issue"),
        **kwargs,
    )


def text_response(status_code: int, body: str = "", headers: dict | None = None):
    return httpx.Response(
        status_code=status_code,
        content=body.encode(),
        headers=headers or {},
        request=httpx.Request("POST", f"{BASE_URL}/rest/api/3/issue"),
    )


# ---------------------------------------------------------------------------
# Successful creation
# ---------------------------------------------------------------------------


class TestCreateIssueSuccess:
    def test_returns_the_key_jira_supplied(self, monkeypatch) -> None:
        stub(
            monkeypatch,
            response=json_response(
                201, {"id": "10042", "key": "PROJ-1245", "self": f"{BASE_URL}/x"}
            ),
        )
        created = client().create_issue(REQUEST)

        assert created.key == "PROJ-1245"
        assert created.issue_id == "10042"

    def test_url_is_built_from_the_confirmed_key(self, monkeypatch) -> None:
        stub(monkeypatch, response=json_response(201, {"key": "PROJ-7"}))
        created = client().create_issue(REQUEST)
        assert created.url == f"{BASE_URL}/browse/PROJ-7"

    def test_request_targets_the_documented_endpoint(self, monkeypatch) -> None:
        calls: list = []
        stub(
            monkeypatch,
            response=json_response(201, {"key": "PROJ-1"}),
            capture=calls,
        )
        client().create_issue(REQUEST)

        assert calls[-1]["method"] == "POST"
        assert calls[-1]["url"] == f"{BASE_URL}/rest/api/3/issue"

    def test_payload_carries_project_type_and_summary(self, monkeypatch) -> None:
        calls: list = []
        stub(
            monkeypatch,
            response=json_response(201, {"key": "PROJ-1"}),
            capture=calls,
        )
        client().create_issue(REQUEST)

        fields = calls[-1]["json"]["fields"]
        assert fields["project"] == {"key": "PROJ"}
        assert fields["issuetype"] == {"name": "Bug"}
        assert fields["summary"] == REQUEST.summary

    def test_description_is_sent_as_a_document(self, monkeypatch) -> None:
        calls: list = []
        stub(
            monkeypatch,
            response=json_response(201, {"key": "PROJ-1"}),
            capture=calls,
        )
        client().create_issue(REQUEST)

        document = calls[-1]["json"]["fields"]["description"]
        assert document["type"] == "doc"
        rendered = json.dumps(document)
        assert "Observed Behavior" in rendered
        assert "Expected Behavior" in rendered

    def test_timeout_is_always_applied(self, monkeypatch) -> None:
        calls: list = []
        stub(
            monkeypatch,
            response=json_response(201, {"key": "PROJ-1"}),
            capture=calls,
        )
        client(jira_request_timeout_seconds=12.5).create_issue(REQUEST)
        assert calls[0]["timeout"] == 12.5


# ---------------------------------------------------------------------------
# Responses that cannot be trusted
# ---------------------------------------------------------------------------


class TestUnverifiableResponses:
    def test_missing_key_is_rejected(self, monkeypatch) -> None:
        """docs/12 section 61: never invent an issue key."""
        stub(monkeypatch, response=json_response(201, {"id": "10042"}))
        with pytest.raises(JiraInvalidResponseError):
            client().create_issue(REQUEST)

    def test_blank_key_is_rejected(self, monkeypatch) -> None:
        stub(monkeypatch, response=json_response(201, {"key": "   "}))
        with pytest.raises(JiraInvalidResponseError):
            client().create_issue(REQUEST)

    def test_non_json_success_is_rejected(self, monkeypatch) -> None:
        stub(monkeypatch, response=text_response(201, "<html>oops</html>"))
        with pytest.raises(JiraInvalidResponseError):
            client().create_issue(REQUEST)

    def test_non_object_payload_is_rejected(self, monkeypatch) -> None:
        stub(
            monkeypatch,
            response=httpx.Response(
                201,
                content=b"[1, 2, 3]",
                headers={"Content-Type": "application/json"},
                request=httpx.Request("POST", BASE_URL),
            ),
        )
        with pytest.raises(JiraInvalidResponseError):
            client().create_issue(REQUEST)

    def test_invalid_response_is_not_retryable(self) -> None:
        assert JiraInvalidResponseError.retryable is False


# ---------------------------------------------------------------------------
# Status-code mapping (docs/12 section 51)
# ---------------------------------------------------------------------------


class TestErrorMapping:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (400, JiraInvalidRequestError),
            (401, JiraAuthenticationError),
            (403, JiraPermissionError),
            (404, JiraResourceNotFoundError),
            (429, JiraRateLimitedError),
            (500, JiraUnavailableError),
            (502, JiraUnavailableError),
            (503, JiraUnavailableError),
        ],
    )
    def test_status_maps_to_the_documented_error(
        self, monkeypatch, status, expected
    ) -> None:
        stub(monkeypatch, response=text_response(status, "error body"))
        with pytest.raises(expected):
            client().create_issue(REQUEST)

    def test_unexpected_4xx_is_treated_as_an_invalid_request(
        self, monkeypatch
    ) -> None:
        stub(monkeypatch, response=text_response(418, "teapot"))
        with pytest.raises(JiraInvalidRequestError):
            client().create_issue(REQUEST)

    @pytest.mark.parametrize(
        ("error", "retryable"),
        [
            (JiraAuthenticationError, False),
            (JiraPermissionError, False),
            (JiraResourceNotFoundError, False),
            (JiraInvalidRequestError, False),
            (JiraRateLimitedError, True),
            (JiraUnavailableError, True),
            (JiraTimeoutError, True),
        ],
    )
    def test_retry_semantics_are_a_property_of_the_error(
        self, error, retryable
    ) -> None:
        """docs/12 section 52: credentials and permissions are not retried."""
        assert error.retryable is retryable

    def test_rate_limit_carries_retry_after(self, monkeypatch) -> None:
        stub(
            monkeypatch,
            response=text_response(429, "slow down", headers={"Retry-After": "30"}),
        )
        with pytest.raises(JiraRateLimitedError) as caught:
            client().create_issue(REQUEST)
        assert caught.value.retry_after_seconds == 30

    def test_unparseable_retry_after_is_ignored(self, monkeypatch) -> None:
        stub(
            monkeypatch,
            response=text_response(429, "x", headers={"Retry-After": "soon"}),
        )
        with pytest.raises(JiraRateLimitedError) as caught:
            client().create_issue(REQUEST)
        assert caught.value.retry_after_seconds is None


# ---------------------------------------------------------------------------
# Transport failures
# ---------------------------------------------------------------------------


class TestTransportFailures:
    def test_network_error_is_unavailable_and_retryable(self, monkeypatch) -> None:
        stub(monkeypatch, raises=httpx.ConnectError("refused"))
        with pytest.raises(JiraUnavailableError) as caught:
            client().create_issue(REQUEST)
        assert caught.value.retryable is True
        assert caught.value.indeterminate is False

    def test_timeout_outcome_is_indeterminate(self, monkeypatch) -> None:
        """The one case that must not be rounded either way."""
        stub_by_method(monkeypatch, post_raises=httpx.ReadTimeout("timed out"))
        with pytest.raises(JiraTimeoutError) as caught:
            client().create_issue(REQUEST)
        assert caught.value.indeterminate is True
        assert "unknown" in caught.value.message.lower()

    @pytest.mark.parametrize(
        "error",
        [
            httpx.ReadError("connection reset"),
            httpx.RemoteProtocolError("server disconnected"),
            httpx.WriteTimeout("write stalled"),
        ],
    )
    def test_a_failure_after_the_create_was_sent_is_indeterminate(
        self, monkeypatch, error
    ) -> None:
        """Was: retryable JIRA_UNAVAILABLE - a blind retry could duplicate.

        Only a failure to connect proves nothing reached Jira. Anything that
        breaks after the request left may have created the issue.
        """
        stub_by_method(monkeypatch, post_raises=error)
        with pytest.raises(JiraTimeoutError) as caught:
            client().create_issue(REQUEST)
        assert caught.value.indeterminate is True

    def test_a_connect_timeout_is_safe_to_retry(self, monkeypatch) -> None:
        """No connection, no request: definitely not created."""
        stub_by_method(monkeypatch, post_raises=httpx.ConnectTimeout("no route"))
        with pytest.raises(JiraUnavailableError) as caught:
            client().create_issue(REQUEST)
        assert caught.value.indeterminate is False

    def test_a_preflight_timeout_creates_nothing_and_is_not_indeterminate(
        self, monkeypatch
    ) -> None:
        """The validation read changes nothing in Jira."""
        calls: list = []
        stub(monkeypatch, raises=httpx.ReadTimeout("slow"), capture=calls)
        with pytest.raises(JiraUnavailableError):
            client().create_issue(REQUEST)
        assert [call["method"] for call in calls] == ["GET"]

    def test_only_the_timeout_is_indeterminate(self) -> None:
        for error in (
            JiraAuthenticationError,
            JiraPermissionError,
            JiraResourceNotFoundError,
            JiraInvalidRequestError,
            JiraRateLimitedError,
            JiraUnavailableError,
            JiraInvalidResponseError,
        ):
            assert error.indeterminate is False
        assert JiraTimeoutError.indeterminate is True

    def test_no_issue_is_returned_on_any_failure(self, monkeypatch) -> None:
        stub(monkeypatch, raises=httpx.ConnectError("refused"))
        with pytest.raises(JiraUnavailableError):
            result = client().create_issue(REQUEST)
            assert result is None  # unreachable


# ---------------------------------------------------------------------------
# Connection verification
# ---------------------------------------------------------------------------


class TestVerifyConnection:
    def test_success_reports_verified(self, monkeypatch) -> None:
        stub(
            monkeypatch,
            response=json_response(200, {"key": "PROJ", "name": "Payments"}),
        )
        result = client().verify_connection()

        assert result.verified is True
        assert result.details["project_name"] == "Payments"

    def test_verification_reads_the_configured_project(self, monkeypatch) -> None:
        calls: list = []
        stub(
            monkeypatch,
            response=json_response(200, {"key": "PROJ"}),
            capture=calls,
        )
        client().verify_connection()

        assert calls[0]["method"] == "GET"
        assert calls[0]["url"] == f"{BASE_URL}/rest/api/3/project/PROJ"

    @pytest.mark.parametrize(
        ("status", "code"),
        [
            (401, "JIRA_AUTHENTICATION_FAILED"),
            (403, "JIRA_PERMISSION_DENIED"),
            (404, "JIRA_RESOURCE_NOT_FOUND"),
            (503, "JIRA_UNAVAILABLE"),
        ],
    )
    def test_failure_is_returned_not_raised(
        self, monkeypatch, status, code
    ) -> None:
        """A failed check is the answer to the question, not an error."""
        stub(monkeypatch, response=text_response(status, "nope"))
        result = client().verify_connection()

        assert result.verified is False
        assert result.error_code == code

    def test_network_failure_reports_unverified(self, monkeypatch) -> None:
        stub(monkeypatch, raises=httpx.ConnectError("refused"))
        result = client().verify_connection()
        assert result.verified is False

    def test_verification_never_reports_verified_without_a_response(
        self, monkeypatch
    ) -> None:
        for failure in (
            httpx.ConnectError("x"),
            httpx.ReadTimeout("x"),
        ):
            stub(monkeypatch, raises=failure)
            assert client().verify_connection().verified is False


# ---------------------------------------------------------------------------
# Secrets
# ---------------------------------------------------------------------------


class TestSecretProtection:
    def test_token_is_sent_only_as_credentials(self, monkeypatch) -> None:
        calls: list = []
        stub(
            monkeypatch,
            response=json_response(201, {"key": "PROJ-1"}),
            capture=calls,
        )
        client().create_issue(REQUEST)

        call = calls[0]
        assert call["auth"] == ("qa@example.com", TOKEN)
        # Nowhere else: not in the URL, the body or the headers.
        assert TOKEN not in call["url"]
        assert TOKEN not in json.dumps(call["json"])
        assert TOKEN not in json.dumps(dict(call["headers"]))

    def test_token_is_absent_from_error_messages(self, monkeypatch) -> None:
        stub(
            monkeypatch,
            response=text_response(401, f"invalid credentials {TOKEN}"),
        )
        with pytest.raises(JiraAuthenticationError) as caught:
            client().create_issue(REQUEST)
        assert TOKEN not in caught.value.message

    def test_token_is_not_in_the_settings_repr(self) -> None:
        assert TOKEN not in repr(_settings())

    def test_token_is_registered_for_log_redaction(self) -> None:
        assert TOKEN in _settings().secret_values()

    def test_external_error_detail_is_bounded(self, monkeypatch) -> None:
        stub(monkeypatch, response=text_response(400, "x" * 50_000))
        with pytest.raises(JiraInvalidRequestError) as caught:
            client().create_issue(REQUEST)
        assert len(caught.value.detail) <= MAX_DETAIL_CHARS


# ---------------------------------------------------------------------------
# Issue type validation (docs/12 sections 10, 11, 28, 38)
# ---------------------------------------------------------------------------


class TestIssueTypeValidation:
    def test_connection_test_fails_when_the_issue_type_is_missing(
        self, monkeypatch
    ) -> None:
        """Was: CONNECTED even though every submission would be refused."""
        stub(
            monkeypatch,
            response=json_response(
                200,
                {"key": "PROJ", "name": "Payments", "issueTypes": [{"name": "Task"}]},
            ),
        )
        result = client().verify_connection()

        assert result.verified is False
        assert result.error_code == "JIRA_ISSUE_TYPE_UNAVAILABLE"
        assert "JIRA_ISSUE_TYPE" in result.error_message
        assert "Task" in result.error_message

    def test_connection_test_passes_with_a_matching_issue_type(
        self, monkeypatch
    ) -> None:
        stub(
            monkeypatch,
            response=json_response(
                200, {"key": "PROJ", "issueTypes": [{"name": "bug"}, {"name": "Task"}]}
            ),
        )
        result = client().verify_connection()

        assert result.verified is True
        assert result.details["issue_type"] == "Bug"

    def test_an_unavailable_issue_type_blocks_creation_before_anything_is_sent(
        self, monkeypatch
    ) -> None:
        from app.jira.errors import JiraIssueTypeUnavailableError

        calls: list = []
        stub_by_method(
            monkeypatch,
            project={"key": "PROJ", "issueTypes": [{"name": "Story"}]},
            capture=calls,
        )
        with pytest.raises(JiraIssueTypeUnavailableError) as caught:
            client().create_issue(REQUEST)

        assert caught.value.retryable is False
        assert [call["method"] for call in calls] == ["GET"]

    def test_creation_proceeds_with_a_valid_issue_type(self, monkeypatch) -> None:
        calls: list = []
        stub_by_method(
            monkeypatch,
            post_response=json_response(201, {"id": "1", "key": "PROJ-9"}),
            capture=calls,
        )
        created = client().create_issue(REQUEST)

        assert created.key == "PROJ-9"
        assert [call["method"] for call in calls] == ["GET", "POST"]

    def test_a_project_that_does_not_exist_is_reported_before_creation(
        self, monkeypatch
    ) -> None:
        calls: list = []
        stub(monkeypatch, response=json_response(404, {"errorMessages": ["No project"]}), capture=calls)
        with pytest.raises(JiraResourceNotFoundError):
            client().create_issue(REQUEST)
        assert [call["method"] for call in calls] == ["GET"]


class TestBaseUrlValidation:
    @pytest.mark.parametrize(
        "url",
        ["example.atlassian.net", "ftp://example.atlassian.net", "https://x.atlassian.net/rest/api/3"],
    )
    def test_an_invalid_base_url_is_not_configuration(self, url) -> None:
        settings = _settings(jira_base_url=url)
        assert settings.jira_configured is False
        assert "JIRA_BASE_URL" in settings.jira_configuration_gap()

    def test_missing_settings_are_named_without_values(self) -> None:
        settings = _settings(jira_api_token=None, jira_user_email=None)
        gap = settings.jira_configuration_gap()
        assert "JIRA_API_TOKEN" in gap and "JIRA_USER_EMAIL" in gap
        assert TOKEN not in gap
