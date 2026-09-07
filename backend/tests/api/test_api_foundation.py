"""The backend foundation: startup, versioning, envelopes, errors, pagination.

These tests exercise the API over real PostgreSQL. Nothing is mocked, and no
data is fabricated - every row a test reads was written by that same test
through the ORM.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_execution,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
    unique_suffix,
)

API = "/api/v1"


def assert_error_envelope(payload: dict) -> dict:
    """Every error response uses exactly one shape."""
    assert set(payload) == {"error"}
    error = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert isinstance(error["code"], str) and error["code"]
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict)
    return error


def assert_collection_envelope(payload: dict) -> dict:
    """Every collection response carries data plus pagination metadata."""
    assert set(payload) == {"data", "pagination"}
    assert isinstance(payload["data"], list)
    pagination = payload["pagination"]
    assert set(pagination) == {"page", "page_size", "total"}
    assert isinstance(pagination["page"], int)
    assert isinstance(pagination["page_size"], int)
    assert isinstance(pagination["total"], int)
    return payload


class TestApplicationStartup:
    def test_application_builds_and_serves(self, client: TestClient) -> None:
        assert client.get("/health").status_code == 200

    def test_openapi_documents_every_endpoint(self, client: TestClient) -> None:
        spec = client.get("/openapi.json").json()
        assert {
            f"{API}/test-runs",
            f"{API}/test-runs/{{run_id}}",
            f"{API}/test-runs/{{run_id}}/executions",
            f"{API}/test-cases",
            f"{API}/test-cases/{{test_case_id}}",
            f"{API}/test-cases/{{test_case_id}}/executions",
            f"{API}/test-cases/{{test_case_id}}/history",
            f"{API}/test-cases/{{test_case_id}}/flakiness",
            f"{API}/failures",
            f"{API}/failures/{{failure_id}}",
            f"{API}/failures/{{failure_id}}/history",
            f"{API}/failures/{{failure_id}}/analyze",
            f"{API}/failures/{{failure_id}}/analyses",
            f"{API}/flakiness/tests",
            f"{API}/analysis/{{analysis_id}}",
            f"{API}/failure-signatures",
            f"{API}/failure-signatures/{{signature_id}}",
            f"{API}/failure-clusters",
            f"{API}/failure-clusters/{{cluster_id}}",
            f"{API}/failures/{{failure_id}}/review",
            f"{API}/analysis/{{analysis_id}}/feedback",
            f"{API}/quarantine/recommendations",
            f"{API}/quarantine/{{review_id}}",
            f"{API}/failures/{{failure_id}}/jira-draft",
            f"{API}/jira-drafts",
            f"{API}/jira-drafts/{{draft_id}}",
            f"{API}/jira-drafts/{{draft_id}}/approve",
            f"{API}/jira-drafts/{{draft_id}}/reject",
            f"{API}/jira-drafts/{{draft_id}}/submit",
            f"{API}/jira-issues/{{issue_id}}",
            f"{API}/integrations",
            f"{API}/integrations/{{integration_id}}/test",
        } <= set(spec["paths"])

    def test_the_published_description_does_not_understate_the_api(
        self, client: TestClient
    ) -> None:
        """The description is served to every consumer, so it must be true.

        It said "Foundation build: only health and readiness endpoints are
        available" from Phase 1 until Phase 14 - by which point it was
        rendered on /docs above forty-odd working endpoints. Prose in a
        published artefact goes stale silently, so this pins the one property
        that matters: it must not describe a smaller product than it exposes.
        """
        spec = client.get("/openapi.json").json()
        description = spec["info"]["description"].lower()

        assert len(spec["paths"]) > 10
        for understatement in ("foundation build", "only health", "coming soon"):
            assert understatement not in description, understatement

    def test_only_documented_endpoints_are_exposed(
        self, client: TestClient
    ) -> None:
        """No speculative or convenience routes beyond the implemented scope.

        Grows only when a phase implements a documented capability. Phase 4
        added exactly one route (ingestion), Phase 5 two historical-
        intelligence reads, Phase 6 two flakiness reads, Phase 7 the
        AI-analysis endpoints, Phase 8 six pattern reads, and Phase 9 the
        four documented human-review, feedback and quarantine paths, and
        Phase 10 the documented Jira draft and integration paths.
        """
        spec = client.get("/openapi.json").json()
        assert set(spec["paths"]) == {
            "/health",
            "/health/ready",
            f"{API}/test-runs",
            f"{API}/test-runs/ingest",
            f"{API}/test-runs/{{run_id}}",
            f"{API}/test-runs/{{run_id}}/executions",
            f"{API}/test-cases",
            f"{API}/test-cases/{{test_case_id}}",
            f"{API}/test-cases/{{test_case_id}}/executions",
            f"{API}/test-cases/{{test_case_id}}/history",
            f"{API}/test-cases/{{test_case_id}}/flakiness",
            f"{API}/failures",
            f"{API}/failures/{{failure_id}}",
            f"{API}/failures/{{failure_id}}/history",
            f"{API}/failures/{{failure_id}}/analyze",
            f"{API}/failures/{{failure_id}}/reanalyze",
            f"{API}/failures/{{failure_id}}/analyses",
            f"{API}/flakiness/tests",
            f"{API}/analysis/{{analysis_id}}",
            f"{API}/failure-signatures",
            f"{API}/failure-signatures/{{signature_id}}",
            f"{API}/failure-signatures/{{signature_id}}/failures",
            f"{API}/failure-clusters",
            f"{API}/failure-clusters/{{cluster_id}}",
            f"{API}/failure-clusters/{{cluster_id}}/failures",
            f"{API}/failures/{{failure_id}}/review",
            f"{API}/analysis/{{analysis_id}}/feedback",
            f"{API}/quarantine/recommendations",
            f"{API}/quarantine/{{review_id}}",
            f"{API}/failures/{{failure_id}}/jira-draft",
            f"{API}/jira-drafts",
            f"{API}/jira-drafts/{{draft_id}}",
            f"{API}/jira-drafts/{{draft_id}}/approve",
            f"{API}/jira-drafts/{{draft_id}}/reject",
            f"{API}/jira-drafts/{{draft_id}}/submit",
            f"{API}/jira-issues/{{issue_id}}",
            f"{API}/integrations",
            f"{API}/integrations/{{integration_id}}/test",
            # Phase 12 — dashboard and analytics. Each maps to a section of
            # docs/10_API_SPECIFICATION.md: 44 (dashboard), 45 (suite health),
            # 46 (run comparison), 47 (search), 18 and 19 (evidence). The one
            # path the specification does not name is /dashboard/trends, which
            # serves docs/02 FR-039 and is nested under the dashboard resource
            # rather than opening a new namespace.
            f"{API}/dashboard",
            f"{API}/dashboard/trends",
            f"{API}/suites",
            f"{API}/suites/{{suite_id}}/health",
            f"{API}/test-runs/compare",
            f"{API}/search",
            f"{API}/failures/{{failure_id}}/evidence",
            f"{API}/evidence/{{evidence_id}}",
        }

    def test_writes_are_limited_to_documented_workflows(
        self, client: TestClient
    ) -> None:
        """Every write arrives with the workflow that owns it.

        Analysis persists a new AIAnalysis version; the Phase 9 writes each
        persist a human decision; the Phase 10 writes prepare, review and
        submit a Jira defect. None mutates a failure's source data, an
        AIAnalysis, or any evidence.

        Exactly two of them reach an external system - the Jira submit and
        the integration connection test - and both require configuration the
        others do not (docs/12 sections 26, 27).
        """
        spec = client.get("/openapi.json").json()
        writes = {
            (path, method)
            for path, methods in spec["paths"].items()
            for method in methods
            if method != "get"
        }
        assert writes == {
            (f"{API}/test-runs/ingest", "post"),
            (f"{API}/failures/{{failure_id}}/analyze", "post"),
            (f"{API}/failures/{{failure_id}}/reanalyze", "post"),
            (f"{API}/failures/{{failure_id}}/review", "post"),
            (f"{API}/analysis/{{analysis_id}}/feedback", "post"),
            (f"{API}/quarantine/{{review_id}}", "post"),
            (f"{API}/failures/{{failure_id}}/jira-draft", "post"),
            (f"{API}/jira-drafts/{{draft_id}}", "patch"),
            (f"{API}/jira-drafts/{{draft_id}}/approve", "post"),
            (f"{API}/jira-drafts/{{draft_id}}/reject", "post"),
            (f"{API}/jira-drafts/{{draft_id}}/submit", "post"),
            (f"{API}/integrations/{{integration_id}}/test", "post"),
        }


class TestApiVersioning:
    def test_endpoints_live_under_the_versioned_prefix(
        self, client: TestClient
    ) -> None:
        assert client.get(f"{API}/test-runs").status_code == 200

    def test_unversioned_path_is_not_served(self, client: TestClient) -> None:
        assert client.get("/test-runs").status_code == 404

    def test_health_is_outside_the_version_prefix(self, client: TestClient) -> None:
        assert client.get("/health").status_code == 200
        assert client.get(f"{API}/health").status_code == 404


class TestHealthUnchanged:
    def test_health_still_reports_healthy(self, client: TestClient) -> None:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "healthy"}

    def test_readiness_reports_verified_database(self, client: TestClient) -> None:
        body = client.get("/health/ready").json()
        assert body["status"] == "ready"
        database = body["dependencies"]["database"]
        assert database["status"] == "CONNECTED"
        assert database["verified"] is True

    def test_readiness_still_refuses_to_claim_unverified_integrations(
        self, client: TestClient
    ) -> None:
        dependencies = client.get("/health/ready").json()["dependencies"]
        for name in ("ai_provider", "jira"):
            assert dependencies[name]["status"] == "NOT_CONFIGURED"
            assert dependencies[name]["verified"] is False


class TestErrorEnvelope:
    def test_unknown_route_uses_the_standard_envelope(
        self, client: TestClient
    ) -> None:
        response = client.get(f"{API}/no-such-resource")
        assert response.status_code == 404
        assert_error_envelope(response.json())

    @pytest.mark.parametrize(
        ("path", "code"),
        [
            ("/test-runs/{id}", "TEST_RUN_NOT_FOUND"),
            ("/test-cases/{id}", "TEST_CASE_NOT_FOUND"),
            ("/failures/{id}", "FAILURE_NOT_FOUND"),
        ],
    )
    def test_missing_resource_returns_a_specific_code(
        self, client: TestClient, path: str, code: str
    ) -> None:
        response = client.get(API + path.format(id=uuid.uuid4()))
        assert response.status_code == 404
        assert assert_error_envelope(response.json())["code"] == code

    def test_malformed_identifier_is_rejected_as_validation(
        self, client: TestClient
    ) -> None:
        response = client.get(f"{API}/test-runs/not-a-uuid")
        assert response.status_code == 422
        error = assert_error_envelope(response.json())
        assert error["code"] == "VALIDATION_ERROR"
        assert error["details"]["fields"]

    def test_invalid_enum_value_is_rejected(self, client: TestClient) -> None:
        response = client.get(f"{API}/failures", params={"classification": "NOPE"})
        assert response.status_code == 422
        assert assert_error_envelope(response.json())["code"] == "VALIDATION_ERROR"

    def test_executions_of_missing_run_returns_404_not_empty_page(
        self, client: TestClient
    ) -> None:
        """A run that was never ingested is not the same as a run with no rows."""
        response = client.get(f"{API}/test-runs/{uuid.uuid4()}/executions")
        assert response.status_code == 404
        assert assert_error_envelope(response.json())["code"] == "TEST_RUN_NOT_FOUND"


class TestPagination:
    def test_empty_collection_is_a_valid_result(self, client: TestClient) -> None:
        response = client.get(
            f"{API}/test-runs", params={"search": f"no-such-run-{unique_suffix()}"}
        )
        assert response.status_code == 200
        body = assert_collection_envelope(response.json())
        assert body["data"] == []
        assert body["pagination"]["total"] == 0

    def test_defaults_are_applied(self, client: TestClient) -> None:
        pagination = client.get(f"{API}/test-runs").json()["pagination"]
        assert pagination["page"] == 1
        assert pagination["page_size"] == 20

    def test_page_size_is_capped(self, client: TestClient) -> None:
        """A client cannot request an unbounded result set."""
        response = client.get(f"{API}/test-runs", params={"page_size": 5000})
        assert response.status_code == 422
        assert assert_error_envelope(response.json())["code"] == "VALIDATION_ERROR"

    @pytest.mark.parametrize("params", [{"page": 0}, {"page": -1}, {"page_size": 0}])
    def test_invalid_pagination_is_rejected(
        self, client: TestClient, params: dict
    ) -> None:
        assert client.get(f"{API}/test-runs", params=params).status_code == 422

    def test_pages_partition_the_result_set(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        for _ in range(5):
            make_run(session, suite=suite)
        session.flush()

        first = client.get(
            f"{API}/test-runs", params={"suite_id": str(suite.id), "page_size": 2}
        ).json()
        second = client.get(
            f"{API}/test-runs",
            params={"suite_id": str(suite.id), "page_size": 2, "page": 2},
        ).json()

        assert first["pagination"]["total"] == 5
        assert len(first["data"]) == 2
        assert len(second["data"]) == 2
        # Pages must not overlap.
        assert {r["id"] for r in first["data"]}.isdisjoint(
            {r["id"] for r in second["data"]}
        )

    def test_total_counts_all_matches_not_just_the_page(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        for _ in range(3):
            make_run(session, suite=suite)
        session.flush()

        body = client.get(
            f"{API}/test-runs", params={"suite_id": str(suite.id), "page_size": 1}
        ).json()
        assert len(body["data"]) == 1
        assert body["pagination"]["total"] == 3


class TestNoSensitiveLeakage:
    def test_responses_never_expose_connection_details(
        self, client: TestClient, session: Session
    ) -> None:
        run = make_run(session, source_file_reference="storage/internal/abc123.xml")
        session.flush()

        body = client.get(f"{API}/test-runs/{run.id}").text.lower()
        for leaked in ("postgresql", "password", "testsentinel:", "psycopg", "5432"):
            assert leaked not in body

    def test_internal_storage_paths_are_not_exposed(
        self, client: TestClient, session: Session
    ) -> None:
        """The original file name is useful; its storage location is not."""
        run = make_run(
            session,
            source_file_name="results.xml",
            source_file_reference="storage/test-results/secret-path/abc123.xml",
        )
        session.flush()

        payload = client.get(f"{API}/test-runs/{run.id}").json()["data"]
        assert payload["source_file_name"] == "results.xml"
        assert "source_file_reference" not in payload
        assert "secret-path" not in client.get(f"{API}/test-runs/{run.id}").text

    def test_error_responses_carry_no_stack_trace(
        self, client: TestClient
    ) -> None:
        body = client.get(f"{API}/test-runs/{uuid.uuid4()}").text
        assert "Traceback" not in body
        assert "sqlalchemy" not in body.lower()


class TestSearchSafety:
    def test_like_wildcards_in_search_are_treated_literally(
        self, client: TestClient, session: Session
    ) -> None:
        """A '%' typed by a user must not match everything."""
        suite = make_suite(session)
        make_run(session, suite=suite, name=f"plain-{unique_suffix()}")
        session.flush()

        body = client.get(f"{API}/test-runs", params={"search": "%"}).json()
        assert body["pagination"]["total"] == 0

    def test_underscore_in_search_is_treated_literally(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        make_run(session, suite=suite, name=f"abc-{unique_suffix()}")
        session.flush()

        body = client.get(f"{API}/test-runs", params={"search": "_bc"}).json()
        assert body["pagination"]["total"] == 0

    def test_overlong_search_is_rejected(self, client: TestClient) -> None:
        response = client.get(f"{API}/test-runs", params={"search": "x" * 500})
        assert response.status_code == 422
