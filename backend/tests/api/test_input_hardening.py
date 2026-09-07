"""Input the API cannot accept is refused as input, not as an outage.

docs/13_TESTING_AND_ACCEPTANCE.md section 53 requires every endpoint to
validate its input, and section 69 requires malformed input to be handled
safely. Section 64 draws the line these tests police: a client sending
something invalid must get a validation error, and only a genuinely
unavailable database may be reported as one.

THE DEFECT THESE EXIST FOR
--------------------------
PostgreSQL text columns cannot hold U+0000. Before Phase 14 a NUL byte in any
search term reached psycopg, raised a DataError, and was reported to the user
as:

    503  "The database is currently unavailable. Please retry."

Nine of ten search endpoints did it, every one logged a full stack trace for
what was a client error, and a failed write left the session in a state that
made the NEXT unrelated request fail too. Nothing was down; someone had pasted
a stray byte.

The guard is in two places, each covering one boundary once:

    query strings   app.core.request_guard.RejectNulBytesMiddleware
    request bodies  app.schemas.common.RequestModel

so a new endpoint cannot reintroduce it by forgetting a decorator.

Reference: docs/10_API_SPECIFICATION.md sections 53, 57
           docs/13_TESTING_AND_ACCEPTANCE.md sections 53, 63, 64, 69
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.test_end_to_end import analyse, failure_named, upload

API = "/api/v1"

#: A NUL embedded in otherwise ordinary text, as a stray byte in a paste is.
NUL_TERM = "abc\x00def"

#: Every documented text filter, and the endpoint that owns it.
SEARCHABLE = [
    (f"{API}/failures", "search"),
    (f"{API}/failures", "framework"),
    (f"{API}/test-runs", "search"),
    (f"{API}/test-cases", "search"),
    (f"{API}/suites", "search"),
    (f"{API}/search", "q"),
    (f"{API}/failure-signatures", "search"),
    (f"{API}/failure-clusters", "search"),
    (f"{API}/flakiness/tests", "search"),
    (f"{API}/jira-drafts", "search"),
]


@pytest.mark.db
class TestNulBytesInQueryParameters:
    @pytest.mark.parametrize(("path", "param"), SEARCHABLE)
    def test_a_nul_byte_is_a_validation_error_not_an_outage(
        self, client: TestClient, path: str, param: str
    ):
        response = client.get(path, params={param: NUL_TERM})

        assert response.status_code == 422, response.text
        body = response.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        # The one thing it must never say, because it is not true.
        assert "unavailable" not in body["error"]["message"].lower()
        assert body["error"]["code"] != "DATABASE_ERROR"

    def test_the_refusal_leaks_no_internals(self, client: TestClient):
        """A rejected request must not describe the database that rejected it."""
        text = client.get(
            f"{API}/failures", params={"search": NUL_TERM}
        ).text.lower()

        for leak in ("psycopg", "sqlalchemy", "traceback", "select ", "postgres"):
            assert leak not in text, leak

    def test_an_ordinary_search_is_unaffected(self, client: TestClient):
        """The guard must not reject the text people actually search for."""
        for term in ("timeout", "java.lang.AssertionError", "50%", "a_b", "e\\x", "ü"):
            response = client.get(f"{API}/failures", params={"search": term})
            assert response.status_code == 200, (term, response.text)

    def test_a_rejected_request_does_not_break_the_next_one(
        self, client: TestClient
    ):
        """The cascade this fixes.

        The failed statement used to leave the transaction unusable, so an
        unrelated request that followed it also reported the database as
        unavailable.
        """
        client.get(f"{API}/failures", params={"search": NUL_TERM})

        assert client.get(f"{API}/failures").status_code == 200
        assert client.get(f"{API}/dashboard").status_code == 200


@pytest.mark.db
class TestNulBytesInRequestBodies:
    def test_review_text_is_refused_by_field(
        self, client: TestClient, session: Session
    ):
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyse(session, failure_id)

        response = client.post(
            f"{API}/failures/{failure_id}/review",
            json={"decision": "REJECT", "notes": NUL_TERM, "reviewer_id": "qa.lead"},
        )

        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_a_refused_review_records_nothing(
        self, client: TestClient, session: Session
    ):
        """Rejected input must not be half-written."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyse(session, failure_id)

        client.post(
            f"{API}/failures/{failure_id}/review",
            json={"decision": "REJECT", "notes": NUL_TERM, "reviewer_id": "qa.lead"},
        )

        state = client.get(f"{API}/failures/{failure_id}/review").json()["data"]
        assert state["has_been_reviewed"] is False
        assert state["human"] is None

    def test_feedback_text_is_refused(self, client: TestClient, session: Session):
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        outcome = analyse(session, failure_id)

        response = client.post(
            f"{API}/analysis/{outcome.analysis.id}/feedback",
            json={"feedback_type": "INCORRECT", "comment": NUL_TERM},
        )

        assert response.status_code == 422, response.text

    def test_jira_draft_text_is_refused(self, client: TestClient, session: Session):
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyse(session, failure_id)
        draft = client.post(f"{API}/failures/{failure_id}/jira-draft")
        assert draft.status_code in (200, 201), draft.text
        draft_id = draft.json()["data"]["id"]

        response = client.patch(
            f"{API}/jira-drafts/{draft_id}", json={"title": NUL_TERM}
        )

        assert response.status_code == 422, response.text
        # And the draft is unchanged.
        after = client.get(f"{API}/jira-drafts/{draft_id}").json()["data"]
        assert "\x00" not in (after["title"] or "")

    def test_ordinary_review_text_still_saves(
        self, client: TestClient, session: Session
    ):
        """The guard must not reject a normal rationale."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyse(session, failure_id)

        response = client.post(
            f"{API}/failures/{failure_id}/review",
            json={
                "decision": "REJECT",
                "notes": "Selector changed in build 2.7.4 — 100% reproducible.",
                "reviewer_id": "qa.lead",
            },
        )

        assert response.status_code == 201, response.text
