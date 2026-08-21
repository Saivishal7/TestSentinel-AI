"""Resource endpoints over real PostgreSQL data.

Every test seeds rows through the ORM, then reads them back over HTTP. That
exercises the whole stack - route, schema, service, repository, SQL - against
the real database, with no mocking and no fabricated fixtures.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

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


class TestTestRunEndpoints:
    def test_created_run_is_retrievable(
        self, client: TestClient, session: Session
    ) -> None:
        """Persistence and retrieval work end to end."""
        suite = make_suite(session, name=f"Checkout-{unique_suffix()}")
        run = make_run(
            session, suite=suite, total_tests=10, passed_tests=7, failed_tests=3
        )
        session.flush()

        response = client.get(f"{API}/test-runs/{run.id}")
        assert response.status_code == 200

        data = response.json()["data"]
        assert data["id"] == str(run.id)
        assert data["total_tests"] == 10
        assert data["passed_tests"] == 7
        assert data["failed_tests"] == 3
        assert data["suite"]["name"] == suite.name

    def test_list_returns_the_documented_columns(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        make_run(session, suite=suite)
        session.flush()

        item = client.get(
            f"{API}/test-runs", params={"suite_id": str(suite.id)}
        ).json()["data"][0]

        # The columns the Test Runs table needs (docs/11_FRONTEND_UI.md s12).
        for field in (
            "id", "framework", "status", "analysis_status", "total_tests",
            "passed_tests", "failed_tests", "skipped_tests", "suite",
        ):
            assert field in item

    def test_filters_narrow_the_result(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestRunStatus

        suite = make_suite(session)
        make_run(session, suite=suite, status=TestRunStatus.COMPLETED)
        make_run(session, suite=suite, status=TestRunStatus.INGESTED)
        session.flush()

        completed = client.get(
            f"{API}/test-runs",
            params={"suite_id": str(suite.id), "status": "COMPLETED"},
        ).json()
        assert completed["pagination"]["total"] == 1
        assert completed["data"][0]["status"] == "COMPLETED"

    def test_search_matches_run_name(
        self, client: TestClient, session: Session
    ) -> None:
        token = unique_suffix()
        make_run(session, name=f"regression-{token}")
        make_run(session, name=f"smoke-{unique_suffix()}")
        session.flush()

        body = client.get(f"{API}/test-runs", params={"search": token}).json()
        assert body["pagination"]["total"] == 1

    def test_newest_run_is_listed_first(
        self, client: TestClient, session: Session
    ) -> None:
        # Explicit, well-separated start times. Wall-clock resolution on
        # Windows is ~15ms, so two runs created back to back can share a
        # timestamp and fall back to the random-UUID tie-breaker.
        base = datetime.now(UTC) - timedelta(hours=2)
        suite = make_suite(session)
        older = make_run(session, suite=suite, started_at=base)
        newer = make_run(session, suite=suite, started_at=base + timedelta(hours=1))
        session.flush()

        ids = [
            r["id"]
            for r in client.get(
                f"{API}/test-runs", params={"suite_id": str(suite.id)}
            ).json()["data"]
        ]
        assert ids.index(str(newer.id)) < ids.index(str(older.id))

    def test_run_executions_are_listed(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import ExecutionStatus

        run = make_run(session)
        for index in range(3):
            make_execution(
                session,
                run=run,
                test_case=make_test_case(session),
                status=ExecutionStatus.PASS,
                sequence_index=index,
            )
        session.flush()

        body = client.get(f"{API}/test-runs/{run.id}/executions").json()
        assert body["pagination"]["total"] == 3
        assert all(item["test_run_id"] == str(run.id) for item in body["data"])

    def test_failure_only_filter_selects_triageable_executions(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import ExecutionStatus

        run = make_run(session)
        make_execution(
            session, run=run, test_case=make_test_case(session),
            status=ExecutionStatus.PASS, sequence_index=0,
        )
        failing = make_execution(
            session, run=run, test_case=make_test_case(session),
            status=ExecutionStatus.FAIL, sequence_index=1,
        )
        make_failure(session, execution=failing)
        session.flush()

        body = client.get(
            f"{API}/test-runs/{run.id}/executions", params={"failure_only": True}
        ).json()
        assert body["pagination"]["total"] == 1
        assert body["data"][0]["has_failure"] is True


class TestTestCaseEndpoints:
    def test_case_detail_includes_execution_counts(
        self, client: TestClient, session: Session
    ) -> None:
        """Counts come from persisted executions, not from a stored summary."""
        from tests.db.conftest import make_execution_sequence

        test_case, _ = make_execution_sequence(
            session, ["PASS", "PASS", "FAIL", "SKIPPED", "PASS"]
        )
        session.flush()

        data = client.get(f"{API}/test-cases/{test_case.id}").json()["data"]
        counts = data["execution_counts"]
        assert counts["total_executions"] == 5
        assert counts["passed"] == 3
        assert counts["failed"] == 1
        assert counts["skipped"] == 1

    def test_detail_reports_no_flakiness(
        self, client: TestClient, session: Session
    ) -> None:
        """Flakiness is Phase 6; the API must not approximate it here."""
        test_case = make_test_case(session)
        session.flush()

        data = client.get(f"{API}/test-cases/{test_case.id}").json()["data"]
        for absent in ("flakiness_score", "flakiness_level", "flakiness", "trend"):
            assert absent not in data

    def test_execution_history_is_chronological(
        self, client: TestClient, session: Session
    ) -> None:
        """The pass/fail sequence the product reasons about."""
        from tests.db.conftest import make_execution_sequence

        sequence = ["PASS", "PASS", "FAIL", "PASS", "FAIL"]
        test_case, _ = make_execution_sequence(session, sequence)
        session.flush()

        body = client.get(
            f"{API}/test-cases/{test_case.id}/executions",
            params={"newest_first": False},
        ).json()
        assert [e["status"] for e in body["data"]] == sequence

    def test_execution_history_defaults_to_newest_first(
        self, client: TestClient, session: Session
    ) -> None:
        from tests.db.conftest import make_execution_sequence

        test_case, _ = make_execution_sequence(session, ["PASS", "PASS", "FAIL"])
        session.flush()

        body = client.get(
            f"{API}/test-cases/{test_case.id}/executions"
        ).json()
        assert body["data"][0]["status"] == "FAIL"

    def test_history_ordering_ignores_insertion_order(
        self, client: TestClient, session: Session
    ) -> None:
        """Ordering is by execution timestamp, never by row insertion."""
        from app.db.models import ExecutionStatus

        test_case = make_test_case(session)
        base = datetime.now(UTC) - timedelta(hours=5)
        make_execution(
            session, run=make_run(session), test_case=test_case,
            status=ExecutionStatus.FAIL, executed_at=base + timedelta(hours=2),
        )
        make_execution(
            session, run=make_run(session), test_case=test_case,
            status=ExecutionStatus.PASS, executed_at=base,
        )
        session.flush()

        body = client.get(
            f"{API}/test-cases/{test_case.id}/executions",
            params={"newest_first": False},
        ).json()
        assert [e["status"] for e in body["data"]] == ["PASS", "FAIL"]

    def test_same_case_across_runs_returns_one_case(
        self, client: TestClient, session: Session
    ) -> None:
        from tests.db.conftest import make_execution_sequence

        test_case, executions = make_execution_sequence(
            session, ["PASS", "FAIL", "PASS"]
        )
        session.flush()

        body = client.get(
            f"{API}/test-cases",
            params={"search": test_case.stable_test_identifier},
        ).json()
        assert body["pagination"]["total"] == 1
        assert len({e.test_run_id for e in executions}) == 3


class TestFailureEndpoints:
    def test_failure_detail_separates_source_from_derived(
        self, client: TestClient, session: Session
    ) -> None:
        """Provenance must survive the API boundary."""
        raw = "AssertionError: expected 200 but got 500"
        failure = make_failure(session, raw_error_message=raw)
        failure.normalized_error_message = "expected 200 but got 500"
        failure.exception_type = "AssertionError"
        session.flush()

        data = client.get(f"{API}/failures/{failure.id}").json()["data"]
        assert data["raw_error_message"] == raw
        assert data["normalized_error_message"] == "expected 200 but got 500"
        # Two distinct fields, not one merged value.
        assert data["raw_error_message"] != data["normalized_error_message"]

    def test_unanalysed_failure_is_reported_unclassified(
        self, client: TestClient, session: Session
    ) -> None:
        """The API never presents an unanalysed failure as triaged."""
        failure = make_failure(session)
        session.flush()

        data = client.get(f"{API}/failures/{failure.id}").json()["data"]
        assert data["failure_type"] == "UNCLASSIFIED"
        assert data["analysis_status"] == "NOT_ANALYZED"

    def test_failure_links_back_to_execution_case_and_run(
        self, client: TestClient, session: Session
    ) -> None:
        """Traceability is visible in the response, not just the database."""
        suite = make_suite(session)
        run = make_run(session, suite=suite)
        test_case = make_test_case(session, suite=suite)
        execution = make_execution(session, run=run, test_case=test_case)
        failure = make_failure(session, execution=execution)
        session.flush()

        data = client.get(f"{API}/failures/{failure.id}").json()["data"]
        assert data["test_execution_id"] == str(execution.id)
        assert data["test_case"]["id"] == str(test_case.id)
        assert data["test_run"]["id"] == str(run.id)
        assert data["test_execution"]["id"] == str(execution.id)

    def test_ai_sections_are_absent_not_stubbed(
        self, client: TestClient, session: Session
    ) -> None:
        """Phase 3 has no AI data, so it claims none."""
        failure = make_failure(session)
        session.flush()

        data = client.get(f"{API}/failures/{failure.id}").json()["data"]
        for absent in (
            "classification", "confidence", "confidence_score", "summary",
            "explanation", "recommended_action", "evidence", "analyses",
        ):
            assert absent not in data

    def test_filter_by_classification(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import FailureType

        run = make_run(session)
        case_a = make_test_case(session)
        case_b = make_test_case(session)
        make_failure(
            session,
            execution=make_execution(session, run=run, test_case=case_a),
        )
        classified = make_failure(
            session,
            execution=make_execution(session, run=run, test_case=case_b),
            failure_type=FailureType.GENUINE_FUNCTIONAL_DEFECT,
        )
        session.flush()

        body = client.get(
            f"{API}/failures",
            params={
                "test_run_id": str(run.id),
                "classification": "GENUINE_FUNCTIONAL_DEFECT",
            },
        ).json()
        assert body["pagination"]["total"] == 1
        assert body["data"][0]["id"] == str(classified.id)

    def test_filter_by_test_run(self, client: TestClient, session: Session) -> None:
        run = make_run(session)
        make_failure(
            session,
            execution=make_execution(
                session, run=run, test_case=make_test_case(session)
            ),
        )
        make_failure(session)  # belongs to a different run
        session.flush()

        body = client.get(
            f"{API}/failures", params={"test_run_id": str(run.id)}
        ).json()
        assert body["pagination"]["total"] == 1

    def test_search_matches_error_text(
        self, client: TestClient, session: Session
    ) -> None:
        token = unique_suffix()
        make_failure(session, raw_error_message=f"ConnectionRefused {token}")
        make_failure(session, raw_error_message="unrelated error")
        session.flush()

        body = client.get(f"{API}/failures", params={"search": token}).json()
        assert body["pagination"]["total"] == 1


class TestDemoDataVisibility:
    def test_demo_flag_is_always_exposed(
        self, client: TestClient, session: Session
    ) -> None:
        """Demo rows can never be silently presented as real test data."""
        suite = make_suite(session)
        make_run(session, suite=suite, is_demo_data=True)
        session.flush()

        item = client.get(
            f"{API}/test-runs", params={"suite_id": str(suite.id)}
        ).json()["data"][0]
        assert item["is_demo_data"] is True

    def test_real_data_is_flagged_false(
        self, client: TestClient, session: Session
    ) -> None:
        failure = make_failure(session)
        session.flush()

        data = client.get(f"{API}/failures/{failure.id}").json()["data"]
        assert data["is_demo_data"] is False


class TestDatabaseInteraction:
    def test_api_reads_reflect_committed_relationships(
        self, client: TestClient, session: Session
    ) -> None:
        """The API/database relationship holds across the whole chain."""
        suite = make_suite(session)
        run = make_run(session, suite=suite)
        test_case = make_test_case(session, suite=suite)
        execution = make_execution(session, run=run, test_case=test_case)
        make_failure(session, execution=execution)
        session.flush()

        run_body = client.get(f"{API}/test-runs/{run.id}").json()["data"]
        exec_body = client.get(
            f"{API}/test-runs/{run.id}/executions"
        ).json()["data"][0]
        failures = client.get(
            f"{API}/failures", params={"test_run_id": str(run.id)}
        ).json()["data"]

        assert run_body["suite"]["id"] == str(suite.id)
        assert exec_body["test_case"]["id"] == str(test_case.id)
        assert failures[0]["test_execution_id"] == str(execution.id)

    def test_failed_request_does_not_break_the_next_one(
        self, client: TestClient, session: Session
    ) -> None:
        """A rolled-back request must not poison the session for later ones."""
        run = make_run(session)
        session.flush()

        assert client.get(f"{API}/test-runs/{uuid.uuid4()}").status_code == 404
        assert client.get(f"{API}/test-runs/not-a-uuid").status_code == 422
        # The connection is still usable.
        assert client.get(f"{API}/test-runs/{run.id}").status_code == 200

    def test_reads_do_not_mutate_source_data(
        self, client: TestClient, session: Session
    ) -> None:
        original = "AssertionError: original source text"
        failure = make_failure(session, raw_error_message=original)
        session.flush()

        client.get(f"{API}/failures/{failure.id}")
        client.get(f"{API}/failures")
        session.refresh(failure)

        assert failure.raw_error_message == original
        assert failure.normalized_error_message is None
