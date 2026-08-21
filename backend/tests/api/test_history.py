"""Historical intelligence over real PostgreSQL.

Every test seeds real rows through the ORM and reads them back through HTTP,
inside one rolled-back transaction. Nothing is mocked and no history is
fabricated: each assertion is about executions the test itself persisted
(docs/16_CLAUDE_DEVELOPMENT_RULES.md section 28).

The suite is organised around the questions the historical layer exists to
answer, plus the data-quality cases that must not break it: no history, one
execution, equal timestamps, out-of-order insertion, missing environment,
missing evidence, and demo records alongside real ones.

Reference: docs/10_API_SPECIFICATION.md sections 14, 15, 17, 60
           docs/13_TESTING_AND_ACCEPTANCE.md sections 35, 36, 39, 68
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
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
BASE = datetime(2026, 3, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Local factories
# ---------------------------------------------------------------------------


def make_environment(session: Session, **overrides):
    from app.db.models import Environment

    environment = Environment(
        **{
            "name": f"env-{unique_suffix()}",
            "environment_type": "QA",
            **overrides,
        }
    )
    session.add(environment)
    session.flush()
    return environment


def make_evidence(session: Session, failure, execution, **overrides):
    from app.db.models import Evidence, EvidenceType

    evidence = Evidence(
        **{
            "test_execution_id": execution.id,
            "failure_id": failure.id,
            "evidence_type": EvidenceType.ERROR_MESSAGE,
            "content": "synthetic evidence content",
            **overrides,
        }
    )
    session.add(evidence)
    session.flush()
    return evidence


def seed_history(
    session: Session,
    statuses: list[str],
    *,
    test_case=None,
    environments=None,
    is_demo_data: bool = False,
    start: datetime = BASE,
    step: timedelta = timedelta(hours=1),
):
    """Create one execution per status, each in its own run, in order.

    Timestamps advance explicitly so ordering never depends on wall-clock
    resolution or on the order rows were inserted.
    """
    from app.db.models import ExecutionStatus

    suite = make_suite(session)
    if test_case is None:
        test_case = make_test_case(
            session, suite=suite, is_demo_data=is_demo_data
        )

    executions = []
    for index, status in enumerate(statuses):
        run = make_run(session, suite=suite, is_demo_data=is_demo_data)
        environment = None
        if environments:
            environment = environments[index % len(environments)]
        executions.append(
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus(status),
                executed_at=start + step * index,
                sequence_index=0,
                environment_id=environment.id if environment else None,
                is_demo_data=is_demo_data,
            )
        )
    session.flush()
    return test_case, executions


def fail_execution(session: Session, execution, **overrides):
    """Attach a Failure to an already-created execution."""
    return make_failure(session, execution=execution, **overrides)


def history_of(client: TestClient, test_case_id) -> dict:
    response = client.get(f"{API}/test-cases/{test_case_id}/history")
    assert response.status_code == 200, response.text
    return response.json()["data"]


def failure_history_of(client: TestClient, failure_id) -> dict:
    response = client.get(f"{API}/failures/{failure_id}/history")
    assert response.status_code == 200, response.text
    return response.json()["data"]


# ---------------------------------------------------------------------------
# Chronological reconstruction
# ---------------------------------------------------------------------------


class TestChronologicalReconstruction:
    def test_sequence_matches_the_order_executions_happened(
        self, client: TestClient, session: Session
    ) -> None:
        """The canonical example from docs/06 section 33."""
        test_case, _ = seed_history(
            session, ["PASS", "PASS", "FAIL", "PASS", "FAIL", "PASS"]
        )

        data = history_of(client, test_case.id)
        assert data["timeline"]["recent_valid_statuses"] == [
            "PASS",
            "PASS",
            "FAIL",
            "PASS",
            "FAIL",
            "PASS",
        ]

    def test_out_of_order_insertion_does_not_change_the_sequence(
        self, client: TestClient, session: Session
    ) -> None:
        """Insertion order is not chronological order (docs/08 section 54)."""
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)

        # Rows inserted 3rd, 1st, 2nd - timestamps say otherwise.
        for offset, status in ((2, "FAIL"), (0, "PASS"), (1, "PASS")):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus(status),
                executed_at=BASE + timedelta(hours=offset),
            )
        session.flush()

        data = history_of(client, test_case.id)
        assert data["timeline"]["recent_valid_statuses"] == [
            "PASS",
            "PASS",
            "FAIL",
        ]
        assert data["milestones"]["most_recent"]["status"] == "FAIL"
        assert data["milestones"]["first_observed"]["status"] == "PASS"

    def test_equal_timestamps_order_by_sequence_index(
        self, client: TestClient, session: Session
    ) -> None:
        """Reports without per-test times still have a source ordering."""
        from app.db.models import ExecutionStatus

        run = make_run(session)
        test_case = make_test_case(session)
        shared = BASE

        # Created in reverse, so only sequence_index can produce the right order.
        for sequence_index, status in ((2, "FAIL"), (1, "PASS"), (0, "PASS")):
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus(status),
                executed_at=shared,
                sequence_index=sequence_index,
            )
        session.flush()

        data = history_of(client, test_case.id)
        assert data["timeline"]["recent_valid_statuses"] == [
            "PASS",
            "PASS",
            "FAIL",
        ]

    def test_ordering_is_reproducible_across_repeated_requests(
        self, client: TestClient, session: Session
    ) -> None:
        """Identical timestamps AND sequence indices still order stably.

        Without the execution-id tie-breaker the database is free to return
        these in any order, and two identical requests could disagree.
        """
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for _ in range(6):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus.PASS,
                executed_at=BASE,
                sequence_index=0,
            )
        session.flush()

        first = history_of(client, test_case.id)["timeline"]["recent_valid"]
        second = history_of(client, test_case.id)["timeline"]["recent_valid"]
        assert [item["id"] for item in first] == [item["id"] for item in second]

    def test_execution_endpoint_pagination_does_not_repeat_rows(
        self, client: TestClient, session: Session
    ) -> None:
        """A total order is what makes OFFSET pagination safe."""
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for _ in range(6):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus.PASS,
                executed_at=BASE,
                sequence_index=0,
            )
        session.flush()

        seen: list[str] = []
        for page in (1, 2, 3):
            body = client.get(
                f"{API}/test-cases/{test_case.id}/executions",
                params={"page": page, "page_size": 2},
            ).json()
            seen.extend(row["id"] for row in body["data"])
        assert len(seen) == len(set(seen)) == 6


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------


class TestHistoricalStatistics:
    def test_no_history(self, client: TestClient, session: Session) -> None:
        """A test that has never run is a valid state, not an error."""
        test_case = make_test_case(session)
        session.flush()

        data = history_of(client, test_case.id)
        statistics = data["statistics"]
        assert statistics["total_executions"] == 0
        assert statistics["total_valid_executions"] == 0
        assert statistics["pass_rate"] is None
        assert statistics["failure_rate"] is None
        assert statistics["meets_minimum_history"] is False
        assert data["milestones"]["first_observed"] is None
        assert data["milestones"]["most_recent"] is None
        assert data["timeline"]["recent_valid"] == []
        assert data["environments"] == []
        assert data["recent_failures"] == []

    def test_single_execution(self, client: TestClient, session: Session) -> None:
        test_case, _ = seed_history(session, ["FAIL"])

        statistics = history_of(client, test_case.id)["statistics"]
        assert statistics["total_executions"] == 1
        assert statistics["failed"] == 1
        assert statistics["failure_rate"] == 100.0
        assert statistics["meets_minimum_history"] is False

    def test_all_pass(self, client: TestClient, session: Session) -> None:
        test_case, _ = seed_history(session, ["PASS"] * 5)

        statistics = history_of(client, test_case.id)["statistics"]
        assert statistics["passed"] == 5
        assert statistics["pass_rate"] == 100.0
        assert statistics["failure_rate"] == 0.0
        assert statistics["meets_minimum_history"] is True

    def test_all_fail(self, client: TestClient, session: Session) -> None:
        """A consistently failing test - high failure rate, no instability."""
        test_case, _ = seed_history(session, ["FAIL"] * 5)

        statistics = history_of(client, test_case.id)["statistics"]
        assert statistics["failed"] == 5
        assert statistics["failure_rate"] == 100.0
        assert statistics["pass_rate"] == 0.0

    def test_mixed_pass_fail(self, client: TestClient, session: Session) -> None:
        test_case, _ = seed_history(
            session, ["PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS"]
        )

        statistics = history_of(client, test_case.id)["statistics"]
        assert statistics["total_valid_executions"] == 6
        assert statistics["passed"] == 4
        assert statistics["failed"] == 2
        assert statistics["failure_rate"] == 33.33

    def test_pass_skipped_fail(self, client: TestClient, session: Session) -> None:
        """Skipped executions stay visible but leave the rate denominator."""
        test_case, _ = seed_history(
            session, ["PASS", "SKIPPED", "FAIL", "BLOCKED", "PASS"]
        )

        data = history_of(client, test_case.id)
        statistics = data["statistics"]
        assert statistics["total_executions"] == 5
        assert statistics["total_valid_executions"] == 3
        assert statistics["skipped"] == 1
        assert statistics["blocked"] == 1
        assert statistics["pass_rate"] == 66.67

        # The valid window holds only PASS/FAIL; the full timeline holds all.
        assert data["timeline"]["recent_valid_statuses"] == [
            "PASS",
            "FAIL",
            "PASS",
        ]
        assert [item["status"] for item in data["timeline"]["recent_all"]] == [
            "PASS",
            "SKIPPED",
            "FAIL",
            "BLOCKED",
            "PASS",
        ]

    def test_error_status_is_counted_separately(
        self, client: TestClient, session: Session
    ) -> None:
        """ERROR is visible and excluded from the valid-execution total."""
        test_case, _ = seed_history(session, ["PASS", "ERROR", "FAIL"])

        statistics = history_of(client, test_case.id)["statistics"]
        assert statistics["errored"] == 1
        assert statistics["total_executions"] == 3
        assert statistics["total_valid_executions"] == 2

    def test_statistics_match_the_underlying_executions(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/13 section 39: summaries must correspond to real executions."""
        sequence = ["PASS", "FAIL", "PASS", "SKIPPED", "FAIL", "PASS", "PASS"]
        test_case, executions = seed_history(session, sequence)

        data = history_of(client, test_case.id)
        statistics = data["statistics"]
        assert statistics["total_executions"] == len(executions)
        assert statistics["passed"] == sequence.count("PASS")
        assert statistics["failed"] == sequence.count("FAIL")
        assert statistics["skipped"] == sequence.count("SKIPPED")

        # And the same numbers are reachable through the execution endpoint.
        listed = client.get(
            f"{API}/test-cases/{test_case.id}/executions",
            params={"page_size": 100},
        ).json()
        assert listed["pagination"]["total"] == statistics["total_executions"]

    def test_reports_no_flakiness_values(
        self, client: TestClient, session: Session
    ) -> None:
        """Phase 5 supplies history; Phase 6 computes flakiness."""
        test_case, _ = seed_history(
            session, ["PASS", "FAIL", "PASS", "FAIL", "PASS", "FAIL"]
        )

        body = client.get(f"{API}/test-cases/{test_case.id}/history").text
        for forbidden in (
            "flakiness_score",
            "flakiness_level",
            "transition_count",
            "possible_transitions",
            "recent_flakiness",
        ):
            assert forbidden not in body


# ---------------------------------------------------------------------------
# Milestones and streaks
# ---------------------------------------------------------------------------


class TestMilestones:
    def test_first_and_most_recent_reference_real_executions(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["PASS", "FAIL", "PASS"])

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["first_observed"]["id"] == str(executions[0].id)
        assert milestones["most_recent"]["id"] == str(executions[-1].id)

    def test_most_recent_pass_and_failure(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(
            session, ["FAIL", "PASS", "FAIL", "PASS", "FAIL"]
        )

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["most_recent_pass"]["id"] == str(executions[3].id)
        assert milestones["most_recent_failure"]["id"] == str(executions[4].id)

    def test_consecutive_failures(
        self, client: TestClient, session: Session
    ) -> None:
        """A sustained failure period, not alternating instability."""
        test_case, _ = seed_history(
            session, ["PASS", "PASS", "FAIL", "FAIL", "FAIL"]
        )

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["consecutive_failures"] == 3
        assert milestones["consecutive_passes"] == 0

    def test_consecutive_passes(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(
            session, ["FAIL", "PASS", "PASS", "PASS", "PASS"]
        )

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["consecutive_passes"] == 4
        assert milestones["consecutive_failures"] == 0

    def test_streak_with_no_pass_at_all_counts_every_failure(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(session, ["FAIL"] * 4)

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["most_recent_pass"] is None
        assert milestones["consecutive_failures"] == 4

    def test_alternating_history_has_a_streak_of_one(
        self, client: TestClient, session: Session
    ) -> None:
        """Distinguishes instability from a sustained outage."""
        test_case, _ = seed_history(
            session, ["PASS", "FAIL", "PASS", "FAIL", "PASS", "FAIL"]
        )

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["consecutive_failures"] == 1

    def test_skipped_runs_do_not_break_a_failure_streak(
        self, client: TestClient, session: Session
    ) -> None:
        """A skipped run is not a pass, so the streak continues through it."""
        test_case, _ = seed_history(
            session, ["PASS", "FAIL", "SKIPPED", "FAIL"]
        )

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["consecutive_failures"] == 2


# ---------------------------------------------------------------------------
# Recent window
# ---------------------------------------------------------------------------


class TestRecentWindow:
    def test_window_defaults_to_the_documented_ten(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/08 sections 14 and 35 set the recent window at 10."""
        test_case, _ = seed_history(session, ["PASS"] * 15)

        timeline = history_of(client, test_case.id)["timeline"]
        assert timeline["window_size"] == 10
        assert len(timeline["recent_valid"]) == 10

    def test_window_holds_the_latest_executions(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(
            session, ["FAIL"] * 4 + ["PASS"] * 10
        )

        timeline = history_of(client, test_case.id)["timeline"]
        assert timeline["recent_valid_statuses"] == ["PASS"] * 10
        assert timeline["recent_valid"][-1]["id"] == str(executions[-1].id)

    def test_short_history_uses_everything_available(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(session, ["PASS", "FAIL", "PASS"])

        timeline = history_of(client, test_case.id)["timeline"]
        assert len(timeline["recent_valid"]) == 3

    def test_window_is_chronological_not_reversed(
        self, client: TestClient, session: Session
    ) -> None:
        """A pass/fail sequence only reads correctly forwards."""
        test_case, _ = seed_history(session, ["FAIL", "PASS", "PASS"])

        timeline = history_of(client, test_case.id)["timeline"]
        stamps = [item["executed_at"] for item in timeline["recent_valid"]]
        assert stamps == sorted(stamps)

    def test_recent_statistics_cover_the_window_only(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(session, ["FAIL"] * 5 + ["PASS"] * 10)

        data = history_of(client, test_case.id)
        assert data["statistics"]["total_valid_executions"] == 15
        assert data["statistics"]["failed"] == 5
        # The window sees only the trailing ten passes.
        assert data["timeline"]["recent_statistics"]["total_valid_executions"] == 10
        assert data["timeline"]["recent_statistics"]["failed"] == 0

    def test_minimum_history_threshold_is_reported(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/08 section 5 sets the minimum at 5 valid executions."""
        below, _ = seed_history(session, ["PASS"] * 4)
        at, _ = seed_history(session, ["PASS"] * 5)

        below_stats = history_of(client, below.id)["statistics"]
        at_stats = history_of(client, at.id)["statistics"]
        assert below_stats["minimum_valid_executions"] == 5
        assert below_stats["meets_minimum_history"] is False
        assert at_stats["meets_minimum_history"] is True

    def test_non_valid_statuses_do_not_count_toward_the_minimum(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(
            session, ["PASS", "PASS", "SKIPPED", "SKIPPED", "SKIPPED"]
        )

        statistics = history_of(client, test_case.id)["statistics"]
        assert statistics["total_executions"] == 5
        assert statistics["meets_minimum_history"] is False


# ---------------------------------------------------------------------------
# Failure history
# ---------------------------------------------------------------------------


class TestFailureHistory:
    def test_multiple_failures_for_one_test_case(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(
            session, ["PASS", "FAIL", "PASS", "FAIL"]
        )
        for execution in (executions[1], executions[3]):
            fail_execution(session, execution)
        session.flush()

        data = history_of(client, test_case.id)
        assert data["failure_count"] == 2
        assert len(data["recent_failures"]) == 2
        # Most recent first.
        stamps = [item["executed_at"] for item in data["recent_failures"]]
        assert stamps == sorted(stamps, reverse=True)

    def test_failure_history_carries_run_and_framework(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL"])
        fail_execution(session, executions[0], exception_type="TimeoutException")
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        assert entry["exception_type"] == "TimeoutException"
        assert entry["framework"] == "JUNIT"
        assert entry["source_format"] == "JUNIT_XML"
        assert entry["test_run"]["id"] == str(executions[0].test_run_id)
        assert entry["failure_type"] == "UNCLASSIFIED"

    def test_same_failure_pattern_across_runs_is_visible(
        self, client: TestClient, session: Session
    ) -> None:
        """Recurrence is shown as repetition, not asserted as a root cause."""
        test_case, executions = seed_history(
            session, ["FAIL", "PASS", "FAIL", "PASS", "FAIL"]
        )
        for index in (0, 2, 4):
            fail_execution(
                session,
                executions[index],
                exception_type="TimeoutException",
                raw_error_message="Timed out waiting for element",
            )
        session.flush()

        failures = history_of(client, test_case.id)["recent_failures"]
        assert len(failures) == 3
        assert {item["exception_type"] for item in failures} == {
            "TimeoutException"
        }
        # Three distinct runs, so this is recurrence rather than one event.
        assert len({item["test_run"]["id"] for item in failures}) == 3

    def test_error_message_is_an_excerpt_not_the_whole_payload(
        self, client: TestClient, session: Session
    ) -> None:
        """A history list carries references, not artifacts."""
        test_case, executions = seed_history(session, ["FAIL"])
        fail_execution(session, executions[0], raw_error_message="x" * 2000)
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        assert len(entry["error_message_excerpt"]) == 500
        assert entry["error_message_truncated"] is True

    def test_short_error_message_is_not_marked_truncated(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL"])
        fail_execution(session, executions[0], raw_error_message="short")
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        assert entry["error_message_excerpt"] == "short"
        assert entry["error_message_truncated"] is False

    def test_missing_evidence_stays_missing(
        self, client: TestClient, session: Session
    ) -> None:
        """No placeholder evidence is invented for a failure that had none."""
        test_case, executions = seed_history(session, ["FAIL"])
        fail_execution(session, executions[0], raw_error_message=None)
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        assert entry["evidence"] == []
        assert entry["error_message_excerpt"] is None
        assert entry["stack_trace_available"] is False

    def test_evidence_is_returned_as_references(
        self, client: TestClient, session: Session
    ) -> None:
        """Identifiers preserve the navigation path without the payload."""
        from app.db.models import EvidenceType

        test_case, executions = seed_history(session, ["FAIL"])
        failure = fail_execution(session, executions[0])
        stored = make_evidence(session, failure, executions[0])
        make_evidence(
            session,
            failure,
            executions[0],
            evidence_type=EvidenceType.SCREENSHOT,
            content=None,
            file_reference="storage/screens/abc.png",
        )
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        by_type = {item["evidence_type"]: item for item in entry["evidence"]}
        assert by_type["ERROR_MESSAGE"]["id"] == str(stored.id)
        assert by_type["ERROR_MESSAGE"]["has_file_reference"] is False
        assert by_type["SCREENSHOT"]["has_file_reference"] is True
        # The artifact itself is not inlined.
        assert "content" not in by_type["ERROR_MESSAGE"]
        assert "synthetic evidence content" not in str(entry)

    def test_unavailable_evidence_is_reported_as_unavailable(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import EvidenceType

        test_case, executions = seed_history(session, ["FAIL"])
        failure = fail_execution(session, executions[0])
        make_evidence(
            session,
            failure,
            executions[0],
            evidence_type=EvidenceType.SCREENSHOT,
            content=None,
            file_reference=None,
            is_available=False,
        )
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        assert entry["evidence"][0]["is_available"] is False

    def test_failure_limit_bounds_the_response(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL"] * 8)
        for execution in executions:
            fail_execution(session, execution)
        session.flush()

        response = client.get(
            f"{API}/test-cases/{test_case.id}/history",
            params={"failure_limit": 3},
        )
        data = response.json()["data"]
        assert len(data["recent_failures"]) == 3
        # The full count is still reported honestly.
        assert data["failure_count"] == 8

    def test_full_failure_list_remains_paginated_elsewhere(
        self, client: TestClient, session: Session
    ) -> None:
        """History bounds its own list; the paginated endpoint has them all."""
        test_case, executions = seed_history(session, ["FAIL"] * 6)
        for execution in executions:
            fail_execution(session, execution)
        session.flush()

        body = client.get(
            f"{API}/failures",
            params={"test_case_id": str(test_case.id), "page_size": 2},
        ).json()
        assert body["pagination"]["total"] == 6
        assert len(body["data"]) == 2


# ---------------------------------------------------------------------------
# Environment history
# ---------------------------------------------------------------------------


class TestEnvironmentHistory:
    def test_missing_environment_is_a_valid_state(
        self, client: TestClient, session: Session
    ) -> None:
        """Not every execution records where it ran."""
        test_case, _ = seed_history(session, ["PASS", "FAIL"])

        environments = history_of(client, test_case.id)["environments"]
        assert len(environments) == 1
        assert environments[0]["environment"] is None
        assert environments[0]["statistics"]["total_executions"] == 2

    def test_multiple_environments_are_reported_separately(
        self, client: TestClient, session: Session
    ) -> None:
        qa = make_environment(session, name="QA")
        staging = make_environment(session, name="Staging")
        # Alternates QA, Staging, QA, Staging.
        test_case, _ = seed_history(
            session,
            ["PASS", "FAIL", "PASS", "FAIL"],
            environments=[qa, staging],
        )

        environments = history_of(client, test_case.id)["environments"]
        by_name = {
            item["environment"]["name"]: item
            for item in environments
            if item["environment"]
        }
        assert set(by_name) == {"QA", "Staging"}
        assert by_name["QA"]["has_passed"] is True
        assert by_name["QA"]["has_failed"] is False
        assert by_name["Staging"]["has_failed"] is True
        assert by_name["Staging"]["has_passed"] is False

    def test_answers_whether_the_test_failed_in_this_environment(
        self, client: TestClient, session: Session
    ) -> None:
        chrome = make_environment(session, name="QA", browser="Chrome")
        test_case, _ = seed_history(
            session, ["PASS", "FAIL", "PASS"], environments=[chrome]
        )

        entry = history_of(client, test_case.id)["environments"][0]
        assert entry["environment"]["browser"] == "Chrome"
        assert entry["has_passed"] is True
        assert entry["has_failed"] is True
        assert entry["statistics"]["failed"] == 1
        assert entry["statistics"]["passed"] == 2

    def test_environment_windows_reflect_real_timestamps(
        self, client: TestClient, session: Session
    ) -> None:
        environment = make_environment(session)
        test_case, executions = seed_history(
            session, ["PASS", "PASS", "PASS"], environments=[environment]
        )

        entry = history_of(client, test_case.id)["environments"][0]
        # Compared as instants: PostgreSQL may render the same moment in the
        # server's offset rather than UTC.
        assert (
            datetime.fromisoformat(entry["first_executed_at"])
            == executions[0].executed_at
        )
        assert (
            datetime.fromisoformat(entry["last_executed_at"])
            == executions[-1].executed_at
        )

    def test_mixed_known_and_unknown_environments(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import ExecutionStatus

        environment = make_environment(session, name="QA")
        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)

        make_execution(
            session,
            run=make_run(session, suite=suite),
            test_case=test_case,
            status=ExecutionStatus.PASS,
            executed_at=BASE,
            environment_id=environment.id,
        )
        make_execution(
            session,
            run=make_run(session, suite=suite),
            test_case=test_case,
            status=ExecutionStatus.FAIL,
            executed_at=BASE + timedelta(hours=1),
        )
        session.flush()

        environments = history_of(client, test_case.id)["environments"]
        assert len(environments) == 2
        assert sum(1 for item in environments if item["environment"] is None) == 1

    def test_environment_history_makes_no_causal_claim(
        self, client: TestClient, session: Session
    ) -> None:
        """Correlation is evidence, not proof (docs/08 section 56)."""
        environment = make_environment(session)
        test_case, _ = seed_history(
            session, ["FAIL", "FAIL"], environments=[environment]
        )

        body = client.get(f"{API}/test-cases/{test_case.id}/history").text.lower()
        for forbidden in ("root_cause", "caused_by", "root cause"):
            assert forbidden not in body


# ---------------------------------------------------------------------------
# Failure comparison and candidates
# ---------------------------------------------------------------------------


class TestFailureComparison:
    def test_compares_with_the_previous_execution(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["PASS", "PASS", "FAIL"])
        failure = fail_execution(session, executions[2])
        session.flush()

        comparison = failure_history_of(client, failure.id)["comparison"]
        assert comparison["current"]["id"] == str(executions[2].id)
        assert comparison["previous"]["id"] == str(executions[1].id)
        assert comparison["previous"]["status"] == "PASS"
        assert comparison["status_changed"] is True
        assert comparison["is_first_execution"] is False
        assert comparison["is_first_failure"] is True

    def test_first_ever_execution_has_no_previous(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL"])
        failure = fail_execution(session, executions[0])
        session.flush()

        comparison = failure_history_of(client, failure.id)["comparison"]
        assert comparison["previous"] is None
        assert comparison["is_first_execution"] is True
        assert comparison["status_changed"] is None
        assert comparison["previous_failure"] is None

    def test_unchanged_status_is_reported_as_unchanged(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL", "FAIL"])
        fail_execution(session, executions[0])
        failure = fail_execution(session, executions[1])
        session.flush()

        comparison = failure_history_of(client, failure.id)["comparison"]
        assert comparison["status_changed"] is False
        assert comparison["is_first_failure"] is False
        assert comparison["executions_since_last_pass"] == 2

    def test_matching_exception_type_with_the_previous_failure(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL", "PASS", "FAIL"])
        fail_execution(session, executions[0], exception_type="TimeoutException")
        failure = fail_execution(
            session, executions[2], exception_type="TimeoutException"
        )
        session.flush()

        comparison = failure_history_of(client, failure.id)["comparison"]
        assert comparison["matches_previous_exception_type"] is True
        assert comparison["previous_failure"]["id"] == str(
            executions[0].failure.id
        )

    def test_differing_exception_type_is_reported_as_differing(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL", "FAIL"])
        fail_execution(session, executions[0], exception_type="TimeoutException")
        failure = fail_execution(
            session, executions[1], exception_type="AssertionError"
        )
        session.flush()

        comparison = failure_history_of(client, failure.id)["comparison"]
        assert comparison["matches_previous_exception_type"] is False

    def test_unknown_exception_type_yields_null_not_false(
        self, client: TestClient, session: Session
    ) -> None:
        """Absent evidence must not read as a negative finding."""
        test_case, executions = seed_history(session, ["FAIL", "FAIL"])
        fail_execution(session, executions[0], exception_type=None)
        failure = fail_execution(session, executions[1], exception_type=None)
        session.flush()

        comparison = failure_history_of(client, failure.id)["comparison"]
        assert comparison["matches_previous_exception_type"] is None


class TestRelatedCandidates:
    def test_current_failure_never_appears_in_its_own_history(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL", "FAIL"])
        fail_execution(session, executions[0])
        failure = fail_execution(session, executions[1])
        session.flush()

        data = failure_history_of(client, failure.id)
        assert str(failure.id) not in [
            item["id"] for item in data["previous_failures"]
        ]
        assert str(failure.id) not in [
            item["failure"]["id"] for item in data["related_candidates"]
        ]
        assert data["previous_failure_count"] == 1

    def test_candidates_state_the_criteria_they_matched(
        self, client: TestClient, session: Session
    ) -> None:
        environment = make_environment(session)
        test_case, executions = seed_history(
            session, ["FAIL", "FAIL"], environments=[environment]
        )
        fail_execution(session, executions[0], exception_type="TimeoutException")
        failure = fail_execution(
            session, executions[1], exception_type="TimeoutException"
        )
        session.flush()

        candidate = failure_history_of(client, failure.id)["related_candidates"][0]
        assert set(candidate["match_reasons"]) == {
            "SAME_TEST_CASE",
            "SAME_FRAMEWORK",
            "SAME_ENVIRONMENT",
            "SAME_EXCEPTION_TYPE",
        }
        assert candidate["match_count"] == 4

    def test_candidates_rank_by_how_many_criteria_matched(
        self, client: TestClient, session: Session
    ) -> None:
        environment = make_environment(session)
        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)

        from app.db.models import ExecutionStatus

        def failing(offset: int, *, with_environment: bool, exception: str):
            execution = make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus.FAIL,
                executed_at=BASE + timedelta(hours=offset),
                environment_id=environment.id if with_environment else None,
            )
            return fail_execution(session, execution, exception_type=exception)

        weak = failing(0, with_environment=False, exception="AssertionError")
        strong = failing(1, with_environment=True, exception="TimeoutException")
        current = failing(2, with_environment=True, exception="TimeoutException")
        session.flush()

        candidates = failure_history_of(client, current.id)["related_candidates"]
        assert candidates[0]["failure"]["id"] == str(strong.id)
        assert candidates[-1]["failure"]["id"] == str(weak.id)
        assert candidates[0]["match_count"] > candidates[-1]["match_count"]

    def test_candidates_carry_no_similarity_score(
        self, client: TestClient, session: Session
    ) -> None:
        """Similarity scoring is the Phase 8 clustering problem."""
        test_case, executions = seed_history(session, ["FAIL", "FAIL"])
        fail_execution(session, executions[0])
        failure = fail_execution(session, executions[1])
        session.flush()

        body = client.get(f"{API}/failures/{failure.id}/history").text
        for forbidden in ("similarity_score", "cluster_id", "confidence"):
            assert forbidden not in body

    def test_signature_is_null_until_phase_eight_populates_it(
        self, client: TestClient, session: Session
    ) -> None:
        """An unextracted signature is null, not an invented value."""
        test_case, executions = seed_history(session, ["FAIL"])
        failure = fail_execution(session, executions[0])
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        assert entry["failure_signature_id"] is None
        assert failure.failure_signature_id is None

    def test_failure_history_reuses_the_test_case_statistics(
        self, client: TestClient, session: Session
    ) -> None:
        """One source of truth: both endpoints report the same numbers."""
        test_case, executions = seed_history(
            session, ["PASS", "FAIL", "PASS", "FAIL", "PASS"]
        )
        failure = fail_execution(session, executions[3])
        session.flush()

        case_stats = history_of(client, test_case.id)["statistics"]
        failure_stats = failure_history_of(client, failure.id)["statistics"]
        assert case_stats == failure_stats


# ---------------------------------------------------------------------------
# Demo / real separation
# ---------------------------------------------------------------------------


class TestDemoDataSeparation:
    def test_real_history_excludes_demo_executions(
        self, client: TestClient, session: Session
    ) -> None:
        """Seeded demo rows must never inflate a real metric."""
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for offset in range(3):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus.PASS,
                executed_at=BASE + timedelta(hours=offset),
            )
        # A demo execution attached to the same real test case.
        make_execution(
            session,
            run=make_run(session, suite=suite, is_demo_data=True),
            test_case=test_case,
            status=ExecutionStatus.FAIL,
            executed_at=BASE + timedelta(hours=9),
            is_demo_data=True,
        )
        session.flush()

        data = history_of(client, test_case.id)
        assert data["scope"]["is_demo_data"] is False
        assert data["statistics"]["total_executions"] == 3
        assert data["statistics"]["failed"] == 0
        # The excluded row is reported, not silently dropped.
        assert data["scope"]["excluded_executions_in_other_scope"] == 1

    def test_demo_history_is_scoped_to_demo_rows(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(
            session, ["PASS", "FAIL", "PASS"], is_demo_data=True
        )

        data = history_of(client, test_case.id)
        assert data["scope"]["is_demo_data"] is True
        assert data["statistics"]["total_executions"] == 3
        assert data["scope"]["excluded_executions_in_other_scope"] == 0

    def test_every_historical_execution_is_labelled(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(session, ["PASS", "FAIL"], is_demo_data=True)

        timeline = history_of(client, test_case.id)["timeline"]
        assert all(item["is_demo_data"] is True for item in timeline["recent_all"])

    def test_demo_failures_are_labelled(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(
            session, ["FAIL"], is_demo_data=True
        )
        fail_execution(session, executions[0], is_demo_data=True)
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]
        assert entry["is_demo_data"] is True

    def test_test_case_detail_counts_are_scoped_too(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        make_execution(
            session,
            run=make_run(session, suite=suite),
            test_case=test_case,
            status=ExecutionStatus.PASS,
            executed_at=BASE,
        )
        make_execution(
            session,
            run=make_run(session, suite=suite, is_demo_data=True),
            test_case=test_case,
            status=ExecutionStatus.FAIL,
            executed_at=BASE + timedelta(hours=1),
            is_demo_data=True,
        )
        session.flush()

        counts = client.get(f"{API}/test-cases/{test_case.id}").json()["data"][
            "execution_counts"
        ]
        assert counts["total_executions"] == 1
        assert counts["failed"] == 0


# ---------------------------------------------------------------------------
# Test case detail extension
# ---------------------------------------------------------------------------


class TestTestCaseDetailRates:
    def test_detail_reports_pass_and_failure_rate(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/10 section 14.2 lists both rates on the test case response."""
        test_case, _ = seed_history(
            session, ["PASS", "PASS", "PASS", "FAIL", "SKIPPED"]
        )

        counts = client.get(f"{API}/test-cases/{test_case.id}").json()["data"][
            "execution_counts"
        ]
        assert counts["total_executions"] == 5
        assert counts["total_valid_executions"] == 4
        assert counts["pass_rate"] == 75.0
        assert counts["failure_rate"] == 25.0

    def test_rates_are_null_without_valid_executions(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(session, ["SKIPPED", "SKIPPED"])

        counts = client.get(f"{API}/test-cases/{test_case.id}").json()["data"][
            "execution_counts"
        ]
        assert counts["pass_rate"] is None
        assert counts["failure_rate"] is None

    def test_every_status_is_reported_individually(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_history(
            session, ["PASS", "FAIL", "SKIPPED", "BLOCKED", "ERROR", "UNKNOWN"]
        )

        counts = client.get(f"{API}/test-cases/{test_case.id}").json()["data"][
            "execution_counts"
        ]
        assert counts["passed"] == 1
        assert counts["failed"] == 1
        assert counts["skipped"] == 1
        assert counts["blocked"] == 1
        assert counts["errored"] == 1
        assert counts["unknown"] == 1
        assert counts["total_executions"] == 6


# ---------------------------------------------------------------------------
# Errors, traceability and scale
# ---------------------------------------------------------------------------


class TestErrorsAndTraceability:
    def test_unknown_test_case_returns_404(self, client: TestClient) -> None:
        response = client.get(f"{API}/test-cases/{uuid.uuid4()}/history")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "TEST_CASE_NOT_FOUND"

    def test_unknown_failure_returns_404(self, client: TestClient) -> None:
        response = client.get(f"{API}/failures/{uuid.uuid4()}/history")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "FAILURE_NOT_FOUND"

    def test_malformed_identifier_is_rejected(self, client: TestClient) -> None:
        response = client.get(f"{API}/test-cases/not-a-uuid/history")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_failure_limit_above_the_cap_is_rejected(
        self, client: TestClient, session: Session
    ) -> None:
        test_case = make_test_case(session)
        session.flush()

        response = client.get(
            f"{API}/test-cases/{test_case.id}/history",
            params={"failure_limit": 5000},
        )
        assert response.status_code == 422

    def test_history_exposes_no_internal_details(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["FAIL"])
        fail_execution(session, executions[0])
        session.flush()

        body = client.get(f"{API}/test-cases/{test_case.id}/history").text.lower()
        for leaked in (
            "postgresql",
            "password",
            "psycopg",
            "5432",
            "source_file_reference",
            "traceback",
        ):
            assert leaked not in body

    def test_navigation_path_stays_intact(
        self, client: TestClient, session: Session
    ) -> None:
        """historical failure -> execution -> run, all fetchable."""
        test_case, executions = seed_history(session, ["PASS", "FAIL"])
        failure = fail_execution(session, executions[1])
        make_evidence(session, failure, executions[1])
        session.flush()

        entry = history_of(client, test_case.id)["recent_failures"][0]

        # Every identifier the UI needs to drill down is present and real.
        assert client.get(f"{API}/failures/{entry['id']}").status_code == 200
        assert entry["test_execution_id"] == str(executions[1].id)
        assert (
            client.get(f"{API}/test-runs/{entry['test_run']['id']}").status_code
            == 200
        )
        assert entry["evidence"][0]["id"]

    def test_timeline_points_back_to_their_executions(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = seed_history(session, ["PASS", "FAIL"])
        fail_execution(session, executions[1])
        session.flush()

        timeline = history_of(client, test_case.id)["timeline"]["recent_valid"]
        persisted = {str(execution.id) for execution in executions}
        assert {item["id"] for item in timeline} == persisted
        assert timeline[0]["has_failure"] is False
        assert timeline[1]["has_failure"] is True


class TestScaleAndQueryShape:
    """History must stay bounded as an execution history grows."""

    @staticmethod
    def _seed_bulk(session: Session, count: int, *, runs: int = 5):
        from app.db.models import ExecutionStatus, TestExecution

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        run_rows = [make_run(session, suite=suite) for _ in range(runs)]
        session.flush()

        per_run = count // runs
        executions = []
        for index in range(count):
            run = run_rows[index // per_run] if per_run else run_rows[0]
            executions.append(
                TestExecution(
                    test_run_id=run.id,
                    test_case_id=test_case.id,
                    # A repeating PASS PASS FAIL pattern.
                    status=(
                        ExecutionStatus.FAIL
                        if index % 3 == 2
                        else ExecutionStatus.PASS
                    ),
                    executed_at=BASE + timedelta(minutes=index),
                    sequence_index=index % per_run if per_run else index,
                )
            )
        session.add_all(executions)
        session.flush()
        return test_case, executions

    def test_large_history_is_summarised_correctly(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, executions = self._seed_bulk(session, 300)

        data = history_of(client, test_case.id)
        statistics = data["statistics"]
        assert statistics["total_executions"] == 300
        assert statistics["failed"] == 100
        assert statistics["passed"] == 200
        assert statistics["failure_rate"] == 33.33
        # Windows stay bounded no matter how long the history is.
        assert len(data["timeline"]["recent_valid"]) == 10
        assert len(data["timeline"]["recent_all"]) == 10
        assert data["milestones"]["most_recent"]["id"] == str(executions[-1].id)
        assert data["milestones"]["first_observed"]["id"] == str(executions[0].id)

    def test_query_count_does_not_grow_with_history_size(
        self, client: TestClient, session: Session
    ) -> None:
        """The N+1 guard: 30 executions and 300 must cost the same queries."""
        small, _ = self._seed_bulk(session, 30, runs=3)
        large, _ = self._seed_bulk(session, 300, runs=3)

        def count_queries(test_case_id) -> int:
            statements: list[str] = []

            def record(conn, cursor, statement, *args):  # noqa: ANN001
                statements.append(statement)

            connection = session.connection()
            event.listen(connection.engine, "before_cursor_execute", record)
            try:
                history_of(client, test_case_id)
            finally:
                event.remove(connection.engine, "before_cursor_execute", record)
            return len(statements)

        assert count_queries(small.id) == count_queries(large.id)

    def test_large_history_response_stays_bounded(
        self, client: TestClient, session: Session
    ) -> None:
        """A long history must not produce an unbounded payload."""
        test_case, executions = self._seed_bulk(session, 300)
        for execution in executions[:40]:
            if execution.status.value == "FAIL":
                fail_execution(session, execution)
        session.flush()

        data = history_of(client, test_case.id)
        assert len(data["recent_failures"]) <= 20
        assert data["failure_count"] >= len(data["recent_failures"])

    def test_streaks_are_correct_over_a_long_history(
        self, client: TestClient, session: Session
    ) -> None:
        """Streaks are counted in SQL, so a long tail must still be exact."""
        from app.db.models import ExecutionStatus, TestExecution

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        run = make_run(session, suite=suite)
        session.flush()

        statuses = [ExecutionStatus.PASS] * 100 + [ExecutionStatus.FAIL] * 50
        session.add_all(
            [
                TestExecution(
                    test_run_id=run.id,
                    test_case_id=test_case.id,
                    status=status,
                    executed_at=BASE + timedelta(minutes=index),
                    sequence_index=index,
                )
                for index, status in enumerate(statuses)
            ]
        )
        session.flush()

        milestones = history_of(client, test_case.id)["milestones"]
        assert milestones["consecutive_failures"] == 50
        assert milestones["consecutive_passes"] == 0


# ---------------------------------------------------------------------------
# Scope guards
# ---------------------------------------------------------------------------


class TestPhaseBoundary:
    #: Every module that makes up the historical intelligence layer. Paths are
    #: absolute because the test process runs from a scratch directory.
    HISTORY_SOURCES = (
        "app/services/history.py",
        "app/repositories/history.py",
        "app/history/statistics.py",
        "app/history/ordering.py",
    )

    @classmethod
    def _executable_lines(cls, relative_path: str) -> str:
        """Source with comments and docstrings removed.

        The prose in this layer discusses the AI and flakiness boundaries
        deliberately - "no LLM", "not a flakiness score" - so a plain text
        search would flag the very comments that document the rule. Parsing
        and re-emitting the module drops comments, and docstring nodes are
        stripped explicitly, leaving executable code with its string literals
        intact.
        """
        import ast

        from tests.conftest import BACKEND_DIR

        tree = ast.parse((BACKEND_DIR / relative_path).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(
                node,
                (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
            ):
                continue
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
        return ast.unparse(ast.fix_missing_locations(tree))

    def test_history_layer_performs_no_ai_calls(self) -> None:
        """Historical retrieval is deterministic (docs/16 section 16)."""
        forbidden = ("anthropic", "openai", "llm", "completion")
        for source in self.HISTORY_SOURCES:
            code = self._executable_lines(source).lower()
            for term in forbidden:
                assert term not in code, f"{source}: {term}"

    def test_history_layer_computes_no_flakiness(self) -> None:
        """The Phase 6 metrics must not appear early (docs/08 section 64)."""
        forbidden = (
            "flakiness_score",
            "transition_count",
            "possible_transitions",
            "flakiness_level",
        )
        for source in self.HISTORY_SOURCES:
            code = self._executable_lines(source)
            for term in forbidden:
                assert term not in code, f"{source}: {term}"

    def test_history_endpoints_are_read_only(self, client: TestClient) -> None:
        spec = client.get("/openapi.json").json()
        for path in (
            f"{API}/test-cases/{{test_case_id}}/history",
            f"{API}/failures/{{failure_id}}/history",
        ):
            assert set(spec["paths"][path]) == {"get"}

    def test_history_writes_nothing(
        self, client: TestClient, session: Session
    ) -> None:
        """Reconstructed on demand, never cached into a table."""
        from sqlalchemy import func, select

        from app.db.models import TestExecution

        test_case, executions = seed_history(session, ["PASS", "FAIL"])
        fail_execution(session, executions[1])
        session.flush()

        def execution_count() -> int:
            return session.execute(
                select(func.count()).select_from(TestExecution)
            ).scalar_one()

        before = execution_count()
        history_of(client, test_case.id)
        history_of(client, test_case.id)
        assert execution_count() == before
