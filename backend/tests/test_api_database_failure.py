"""API behaviour when PostgreSQL is unreachable.

Deliberately not in tests/api/: these run without the ``db`` marker, so
DATABASE_URL points at a closed port and the application really cannot reach a
database. That is the condition under test.

An outage must produce an honest, retryable error - never a 200 with empty
data, and never a leaked driver message
(docs/05_SYSTEM_ARCHITECTURE.md section 33; docs/16 section 52).
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

API = "/api/v1"


class TestDatabaseUnavailable:
    @pytest.mark.parametrize(
        "path",
        [
            f"{API}/test-runs",
            f"{API}/test-cases",
            f"{API}/failures",
        ],
    )
    def test_collection_reports_unavailable_not_empty(
        self, client: TestClient, path: str
    ) -> None:
        """An outage must never look like "there is no data"."""
        response = client.get(path)
        assert response.status_code == 503
        body = response.json()
        assert body["error"]["code"] == "DATABASE_ERROR"
        # Critically, not a valid-looking empty collection.
        assert "data" not in body

    def test_detail_reports_unavailable_not_not_found(
        self, client: TestClient
    ) -> None:
        """An outage is not the same as the resource not existing."""
        response = client.get(f"{API}/test-runs/{uuid.uuid4()}")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_ERROR"

    def test_error_uses_the_standard_envelope(self, client: TestClient) -> None:
        error = client.get(f"{API}/test-runs").json()["error"]
        assert set(error) == {"code", "message", "details"}
        assert "retry" in error["message"].lower()

    def test_no_connection_details_leak(self, client: TestClient) -> None:
        body = client.get(f"{API}/test-runs").text.lower()
        for leaked in (
            "postgresql", "psycopg", "password", "5432", "testsentinel:",
            "traceback", "connection refused",
        ):
            assert leaked not in body

    def test_readiness_still_answers_honestly(self, client: TestClient) -> None:
        """Health reporting keeps working while the database is down."""
        response = client.get("/health/ready")
        assert response.status_code == 503
        database = response.json()["dependencies"]["database"]
        assert database["status"] == "UNAVAILABLE"
        assert database["verified"] is True

    def test_liveness_is_unaffected(self, client: TestClient) -> None:
        """The process is alive even when its database is not."""
        assert client.get("/health").json() == {"status": "healthy"}

    def test_validation_still_precedes_database_access(
        self, client: TestClient
    ) -> None:
        """A malformed request is rejected without ever touching the database."""
        response = client.get(f"{API}/test-runs/not-a-uuid")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"


class TestHumanReviewDuringOutage:
    """A human decision must never appear to have been recorded when it was not.

    This is the review workflow's version of docs/16 section 52: the request
    reaching the backend is not the decision being stored.
    """

    def test_submitting_a_review_reports_unavailable(
        self, client: TestClient
    ) -> None:
        response = client.post(
            f"{API}/failures/{uuid.uuid4()}/review", json={"decision": "REJECT"}
        )
        assert response.status_code == 503
        body = response.json()
        assert body["error"]["code"] == "DATABASE_ERROR"
        # Not a 201 with an invented decision record.
        assert "data" not in body

    def test_review_state_reports_unavailable_not_not_found(
        self, client: TestClient
    ) -> None:
        """An outage is not "this failure has never been reviewed"."""
        response = client.get(f"{API}/failures/{uuid.uuid4()}/review")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_ERROR"

    def test_submitting_feedback_reports_unavailable(
        self, client: TestClient
    ) -> None:
        response = client.post(
            f"{API}/analysis/{uuid.uuid4()}/feedback",
            json={"feedback_type": "CORRECT"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_ERROR"

    def test_quarantine_listing_reports_unavailable_not_empty(
        self, client: TestClient
    ) -> None:
        response = client.get(f"{API}/quarantine/recommendations")
        assert response.status_code == 503
        assert "data" not in response.json()

    def test_deciding_a_quarantine_review_reports_unavailable(
        self, client: TestClient
    ) -> None:
        response = client.post(
            f"{API}/quarantine/{uuid.uuid4()}", json={"decision": "ACCEPT"}
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_ERROR"

    def test_review_outage_leaks_no_connection_details(
        self, client: TestClient
    ) -> None:
        body = client.post(
            f"{API}/failures/{uuid.uuid4()}/review", json={"decision": "REJECT"}
        ).text.lower()
        for leaked in ("postgresql", "psycopg", "password", "5432", "traceback"):
            assert leaked not in body

    def test_review_validation_still_precedes_database_access(
        self, client: TestClient
    ) -> None:
        """An undocumented decision is refused without reaching the database."""
        response = client.post(
            f"{API}/failures/{uuid.uuid4()}/review",
            json={"decision": "APPROVE_EVERYTHING"},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
