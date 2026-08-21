"""The flakiness engine against real PostgreSQL.

The unit tests in tests/flakiness prove the formula. These prove everything
around it: that the sequence fed to the formula is the correctly ordered,
correctly filtered one; that results persist under the one-current-result
constraint; that recalculation is scoped to tests whose history actually
changed; and that the endpoints report the authoritative numbers.

Every test seeds real rows and reads them back through HTTP inside one
rolled-back transaction.

Reference: docs/08_FLAKINESS_ENGINE.md sections 6, 35, 49, 50, 51, 53, 54, 55
           docs/10_API_SPECIFICATION.md sections 29, 30
           docs/13_TESTING_AND_ACCEPTANCE.md sections 29-38
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_execution,
    make_run,
    make_suite,
    make_test_case,
)

API = "/api/v1"
BASE = datetime(2026, 4, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def seed_sequence(
    session: Session,
    statuses: list[str],
    *,
    test_case=None,
    is_demo_data: bool = False,
    start: datetime = BASE,
    step: timedelta = timedelta(hours=1),
):
    """One execution per status, each in its own run, in chronological order.

    Timestamps are explicit so ordering never depends on clock resolution or
    on the order rows happened to be inserted.
    """
    from app.db.models import ExecutionStatus

    suite = make_suite(session)
    if test_case is None:
        test_case = make_test_case(session, suite=suite, is_demo_data=is_demo_data)

    executions = []
    for index, status in enumerate(statuses):
        run = make_run(session, suite=suite, is_demo_data=is_demo_data)
        executions.append(
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus(status),
                executed_at=start + step * index,
                sequence_index=0,
                is_demo_data=is_demo_data,
            )
        )
    session.flush()
    return test_case, executions


def flakiness_of(client: TestClient, test_case_id) -> dict:
    response = client.get(f"{API}/test-cases/{test_case_id}/flakiness")
    assert response.status_code == 200, response.text
    return response.json()["data"]


def recalculate(session: Session, test_case_id):
    from app.services.flakiness import FlakinessService

    return FlakinessService(session).recalculate(test_case_id)


def current_result(session: Session, test_case_id):
    from app.repositories import flakiness as flakiness_repo

    return flakiness_repo.get_current_result(session, test_case_id)


def result_count(session: Session, test_case_id=None) -> int:
    from app.db.models import FlakinessResult

    statement = select(func.count()).select_from(FlakinessResult)
    if test_case_id is not None:
        statement = statement.where(FlakinessResult.test_case_id == test_case_id)
    return session.execute(statement).scalar_one()


# ---------------------------------------------------------------------------
# Golden cases, end to end
# ---------------------------------------------------------------------------


class TestGoldenCasesOverRealData:
    """The specification's worked examples, computed from persisted rows."""

    def test_documented_worked_example(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS"]
        )

        data = flakiness_of(client, test_case.id)
        assert data["total_valid_executions"] == 6
        assert data["passed_executions"] == 4
        assert data["failed_executions"] == 2
        assert Decimal(data["failure_rate"]) == Decimal("33.33")
        assert data["transition_count"] == 4
        assert data["possible_transitions"] == 5
        assert Decimal(data["flakiness_score"]) == Decimal("80.00")
        assert data["flakiness_level"] == "CRITICAL"

    def test_consistently_failing_test_is_not_flaky(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["FAIL"] * 5)

        data = flakiness_of(client, test_case.id)
        assert Decimal(data["failure_rate"]) == Decimal("100.00")
        assert data["transition_count"] == 0
        assert Decimal(data["flakiness_score"]) == Decimal("0.00")
        assert data["flakiness_level"] == "LOW"

    def test_perfect_alternation(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL", "PASS", "FAIL", "PASS"]
        )

        data = flakiness_of(client, test_case.id)
        assert Decimal(data["failure_rate"]) == Decimal("40.00")
        assert data["transition_count"] == 4
        assert data["possible_transitions"] == 4
        assert Decimal(data["flakiness_score"]) == Decimal("100.00")
        assert data["flakiness_level"] == "CRITICAL"


# ---------------------------------------------------------------------------
# Ordering
# ---------------------------------------------------------------------------


class TestOrdering:
    def test_out_of_order_insertion_does_not_change_transitions(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/08 section 54: never use database insertion order."""
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)

        # Chronologically PASS PASS PASS FAIL FAIL - one transition. Inserted
        # in an order that would give four if insertion order were used.
        for offset, status in (
            (3, "FAIL"),
            (0, "PASS"),
            (4, "FAIL"),
            (1, "PASS"),
            (2, "PASS"),
        ):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus(status),
                executed_at=BASE + timedelta(hours=offset),
            )
        session.flush()

        data = flakiness_of(client, test_case.id)
        assert data["transition_count"] == 1
        assert Decimal(data["flakiness_score"]) == Decimal("25.00")

    def test_equal_timestamps_order_by_sequence_index(
        self, client: TestClient, session: Session
    ) -> None:
        """Reports with no per-test times still have a source ordering."""
        from app.db.models import ExecutionStatus

        run = make_run(session)
        test_case = make_test_case(session)

        # Created in reverse; only sequence_index yields PASS PASS PASS FAIL FAIL.
        for sequence_index, status in (
            (4, "FAIL"),
            (3, "FAIL"),
            (2, "PASS"),
            (1, "PASS"),
            (0, "PASS"),
        ):
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus(status),
                executed_at=BASE,
                sequence_index=sequence_index,
            )
        session.flush()

        data = flakiness_of(client, test_case.id)
        assert data["transition_count"] == 1

    def test_ordering_is_reproducible_with_identical_keys(
        self, client: TestClient, session: Session
    ) -> None:
        """The id tie-breaker makes the sequence total, hence repeatable."""
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for status in ("PASS", "FAIL", "PASS", "FAIL", "PASS", "FAIL"):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus(status),
                executed_at=BASE,
                sequence_index=0,
            )
        session.flush()

        scores = {
            flakiness_of(client, test_case.id)["flakiness_score"]
            for _ in range(5)
        }
        assert len(scores) == 1

    def test_engine_and_timeline_agree_on_the_sequence(
        self, client: TestClient, session: Session
    ) -> None:
        """The engine must score exactly the sequence the UI displays.

        Both layers share app.history.ordering; this proves they have not
        drifted apart.
        """
        sequence = ["PASS", "FAIL", "SKIPPED", "PASS", "ERROR", "FAIL", "PASS"]
        test_case, _ = seed_sequence(session, sequence)

        timeline = client.get(f"{API}/test-cases/{test_case.id}/history").json()[
            "data"
        ]["timeline"]["recent_valid_statuses"]
        assert timeline == ["PASS", "FAIL", "PASS", "FAIL", "PASS"]

        data = flakiness_of(client, test_case.id)
        assert data["total_valid_executions"] == len(timeline)
        assert data["transition_count"] == 4


# ---------------------------------------------------------------------------
# Status filtering
# ---------------------------------------------------------------------------


class TestStatusFiltering:
    def test_documented_filtering_example(
        self, client: TestClient, session: Session
    ) -> None:
        """PASS ERROR FAIL SKIPPED PASS scores as PASS FAIL PASS."""
        test_case, _ = seed_sequence(
            session, ["PASS", "ERROR", "FAIL", "SKIPPED", "PASS"]
        )

        data = flakiness_of(client, test_case.id)
        assert data["total_valid_executions"] == 3
        assert data["passed_executions"] == 2
        assert data["failed_executions"] == 1
        assert Decimal(data["failure_rate"]) == Decimal("33.33")
        assert data["transition_count"] == 2

    @pytest.mark.parametrize("excluded", ["SKIPPED", "BLOCKED", "ERROR", "UNKNOWN"])
    def test_each_excluded_status_leaves_the_sequence(
        self, client: TestClient, session: Session, excluded: str
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", excluded, "PASS", "PASS", "PASS", "PASS"]
        )

        data = flakiness_of(client, test_case.id)
        assert data["total_valid_executions"] == 5
        # An excluded status between two passes must not create transitions.
        assert data["transition_count"] == 0
        assert Decimal(data["flakiness_score"]) == Decimal("0.00")

    def test_error_stays_visible_in_historical_statistics(
        self, client: TestClient, session: Session
    ) -> None:
        """Excluded from the score, never hidden from the user.

        This is the boundary the ERROR rule draws: diagnostic information
        remains fully reportable while being unable to establish PASS/FAIL
        instability.
        """
        test_case, _ = seed_sequence(
            session, ["PASS", "ERROR", "ERROR", "FAIL", "PASS", "PASS", "PASS"]
        )

        history = client.get(f"{API}/test-cases/{test_case.id}/history").json()[
            "data"
        ]["statistics"]
        assert history["errored"] == 2
        assert history["total_executions"] == 7
        assert history["total_valid_executions"] == 5

        flakiness = flakiness_of(client, test_case.id)
        assert flakiness["total_valid_executions"] == 5
        assert "errored" not in flakiness

    def test_only_excluded_statuses_yields_insufficient_history(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["ERROR", "SKIPPED", "BLOCKED", "UNKNOWN"] * 3
        )

        data = flakiness_of(client, test_case.id)
        assert data["total_valid_executions"] == 0
        assert data["flakiness_level"] == "INSUFFICIENT_HISTORY"
        assert data["flakiness_score"] is None
        assert data["failure_rate"] is None


# ---------------------------------------------------------------------------
# Minimum history and windows
# ---------------------------------------------------------------------------


class TestMinimumHistoryAndWindows:
    def test_four_valid_executions_is_insufficient(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS", "FAIL", "PASS", "FAIL"])

        data = flakiness_of(client, test_case.id)
        assert data["flakiness_level"] == "INSUFFICIENT_HISTORY"
        assert data["flakiness_score"] is None
        assert data["recent_flakiness_score"] is None
        assert data["trend"] == "INSUFFICIENT_DATA"
        # Counts and failure rate remain available.
        assert data["total_valid_executions"] == 4
        assert Decimal(data["failure_rate"]) == Decimal("50.00")

    def test_five_valid_executions_is_sufficient(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL", "PASS", "FAIL", "PASS"]
        )

        data = flakiness_of(client, test_case.id)
        assert data["flakiness_level"] != "INSUFFICIENT_HISTORY"
        assert data["flakiness_score"] is not None

    def test_no_score_is_fabricated_below_the_minimum(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/16 section 9: absence must not become a plausible-looking 0."""
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"])

        data = flakiness_of(client, test_case.id)
        assert data["flakiness_score"] is None
        assert data["recent_flakiness_score"] is None
        assert data["recent_execution_count"] is None

    def test_recent_window_uses_the_latest_ten(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL"] * 10 + ["PASS"] * 10
        )

        data = flakiness_of(client, test_case.id)
        assert data["total_valid_executions"] == 30
        assert data["recent_execution_count"] == 10
        assert data["recent_window_size"] == 10
        assert Decimal(data["recent_flakiness_score"]) == Decimal("0.00")

    def test_recent_window_uses_all_when_between_five_and_ten(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        data = flakiness_of(client, test_case.id)
        assert data["recent_execution_count"] == 6

    def test_long_term_is_not_replaced_by_recent(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/08 section 14: both must be reported, separately."""
        test_case, _ = seed_sequence(
            session, ["PASS"] * 20 + ["PASS", "FAIL"] * 5
        )

        data = flakiness_of(client, test_case.id)
        assert Decimal(data["recent_flakiness_score"]) == Decimal("100.00")
        assert Decimal(data["flakiness_score"]) < Decimal("100.00")
        assert data["total_valid_executions"] == 30

    def test_thresholds_are_reported_for_explainability(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS"] * 5)

        data = flakiness_of(client, test_case.id)
        assert data["minimum_valid_executions"] == 5
        assert data["recent_window_size"] == 10


# ---------------------------------------------------------------------------
# Trend
# ---------------------------------------------------------------------------


class TestTrend:
    def test_insufficient_data_without_a_comparable_window(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        assert flakiness_of(client, test_case.id)["trend"] == "INSUFFICIENT_DATA"

    def test_worsening(self, client: TestClient, session: Session) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS"] * 10 + ["PASS", "FAIL"] * 5
        )

        assert flakiness_of(client, test_case.id)["trend"] == "WORSENING"

    def test_improving(self, client: TestClient, session: Session) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL"] * 5 + ["PASS"] * 10
        )

        assert flakiness_of(client, test_case.id)["trend"] == "IMPROVING"

    def test_stable(self, client: TestClient, session: Session) -> None:
        test_case, _ = seed_sequence(session, ["PASS"] * 20)

        assert flakiness_of(client, test_case.id)["trend"] == "STABLE"

    def test_trend_is_distinct_from_level(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/08 section 15: a test can be HIGH and IMPROVING at once."""
        test_case, _ = seed_sequence(
            session,
            ["PASS", "FAIL"] * 10 + ["PASS", "PASS", "FAIL"] + ["PASS"] * 7,
        )

        data = flakiness_of(client, test_case.id)
        assert data["flakiness_level"] in {"HIGH", "CRITICAL", "MODERATE"}
        assert data["trend"] == "IMPROVING"


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


class TestPersistence:
    def test_recalculation_stores_a_current_result(
        self, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS"]
        )

        result = recalculate(session, test_case.id)

        assert result.is_current is True
        assert result.test_case_id == test_case.id
        assert result.total_valid_executions == 6
        assert result.passed_executions == 4
        assert result.failed_executions == 2
        assert result.transition_count == 4
        assert result.possible_transitions == 5
        assert result.failure_rate == Decimal("33.33")
        assert result.flakiness_score == Decimal("80.00")
        assert result.flakiness_level.value == "CRITICAL"
        assert result.calculation_version == "1.0"
        assert result.calculated_at is not None

    def test_recent_window_fields_are_persisted(
        self, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 8)

        result = recalculate(session, test_case.id)

        assert result.recent_execution_count == 10
        assert result.recent_transition_count == 9
        assert result.recent_flakiness_score == Decimal("100.00")
        assert result.trend.value in {
            "IMPROVING",
            "STABLE",
            "WORSENING",
            "INSUFFICIENT_DATA",
        }

    def test_at_most_one_current_result_per_test_case(
        self, session: Session
    ) -> None:
        """The Phase 2 partial unique index must never be violated."""
        from app.db.models import ExecutionStatus, FlakinessResult

        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
        suite = make_suite(session)

        for extra in range(4):
            recalculate(session, test_case.id)
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus.FAIL if extra % 2 else ExecutionStatus.PASS,
                executed_at=BASE + timedelta(days=1, hours=extra),
            )
            session.flush()
        recalculate(session, test_case.id)

        current = session.execute(
            select(func.count())
            .select_from(FlakinessResult)
            .where(
                FlakinessResult.test_case_id == test_case.id,
                FlakinessResult.is_current.is_(True),
            )
        ).scalar_one()
        assert current == 1

    def test_prior_results_are_preserved_as_history(
        self, session: Session
    ) -> None:
        """docs/08 sections 61, 70: stability history must remain inspectable."""
        from app.db.models import ExecutionStatus
        from app.services.flakiness import FlakinessService

        test_case, _ = seed_sequence(session, ["PASS"] * 6)
        first = recalculate(session, test_case.id)

        # Change the history so the next assessment genuinely differs.
        suite = make_suite(session)
        for index in range(6):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=(
                    ExecutionStatus.FAIL if index % 2 else ExecutionStatus.PASS
                ),
                executed_at=BASE + timedelta(days=1, hours=index),
            )
        session.flush()
        second = recalculate(session, test_case.id)

        assert second.id != first.id
        assert second.is_current is True

        history = FlakinessService(session).list_history(test_case.id)
        assert len(history) == 2
        superseded = next(item for item in history if item.id == first.id)
        assert superseded.is_current is False
        assert superseded.flakiness_score == Decimal("0.00")

    def test_unchanged_history_does_not_create_a_duplicate_row(
        self, session: Session
    ) -> None:
        """docs/08 section 50: avoid unnecessary recalculation.

        The formula is deterministic, so re-running it over an unchanged
        history yields an identical row. Storing it again would grow the
        result history without recording any change.
        """
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        first = recalculate(session, test_case.id)
        for _ in range(4):
            repeated = recalculate(session, test_case.id)

        assert repeated.id == first.id
        assert result_count(session, test_case.id) == 1

    def test_result_is_deterministic_across_recalculations(
        self, session: Session
    ) -> None:
        """docs/08 section 49."""
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS"]
        )

        scores = set()
        levels = set()
        for _ in range(5):
            result = recalculate(session, test_case.id)
            scores.add(result.flakiness_score)
            levels.add(result.flakiness_level)
        assert scores == {Decimal("80.00")}
        assert len(levels) == 1

    def test_demo_scope_is_recorded_on_the_result(
        self, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL"] * 3, is_demo_data=True
        )

        result = recalculate(session, test_case.id)
        assert result.is_demo_data is True

    def test_unknown_test_case_raises_not_found(self, session: Session) -> None:
        from app.core.errors import NotFoundError

        with pytest.raises(NotFoundError):
            recalculate(session, uuid.uuid4())


# ---------------------------------------------------------------------------
# Recalculation scope
# ---------------------------------------------------------------------------


class TestRecalculationScope:
    def test_ingestion_recalculates_the_tests_that_ran(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/09 section 55: recalculation is part of post-ingestion work."""
        report = _junit_report(
            [("login_test", "PASS"), ("checkout_test", "FAIL")]
        )
        response = client.post(
            f"{API}/test-runs/ingest",
            files={"file": ("results.xml", report, "application/xml")},
        )
        assert response.status_code == 201, response.text

        assert result_count(session) == 2

    def test_ingestion_does_not_touch_unrelated_test_cases(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/08 section 51: only affected TestCases are recalculated."""
        unrelated, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
        recalculate(session, unrelated.id)
        before = current_result(session, unrelated.id)
        assert before is not None
        before_id, before_calculated = before.id, before.calculated_at

        client.post(
            f"{API}/test-runs/ingest",
            files={
                "file": (
                    "results.xml",
                    _junit_report([("some_other_test", "PASS")]),
                    "application/xml",
                )
            },
        )

        after = current_result(session, unrelated.id)
        assert after.id == before_id
        assert after.calculated_at == before_calculated

    def test_service_recalculates_only_the_run_it_is_given(
        self, session: Session
    ) -> None:
        from app.services.flakiness import FlakinessService

        first, executions = seed_sequence(session, ["PASS", "FAIL"] * 3)
        second, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        run_id = executions[0].test_run_id
        results = FlakinessService(session).recalculate_for_run(run_id)

        assert [result.test_case_id for result in results] == [first.id]
        assert current_result(session, second.id) is None

    def test_repeated_ingestion_updates_the_same_current_result(
        self, client: TestClient, session: Session
    ) -> None:
        report = _junit_report([("repeat_test", "PASS")])
        for _ in range(3):
            response = client.post(
                f"{API}/test-runs/ingest",
                files={"file": ("results.xml", report, "application/xml")},
            )
            assert response.status_code == 201

        from app.db.models import FlakinessResult, TestCase

        test_case = session.execute(
            select(TestCase).where(TestCase.name == "repeat_test")
        ).scalar_one()
        current = session.execute(
            select(func.count())
            .select_from(FlakinessResult)
            .where(
                FlakinessResult.test_case_id == test_case.id,
                FlakinessResult.is_current.is_(True),
            )
        ).scalar_one()
        assert current == 1


def _junit_report(tests: list[tuple[str, str]]) -> bytes:
    """A minimal valid JUnit report with the given outcomes."""
    cases = []
    for name, status in tests:
        if status == "PASS":
            cases.append(f'<testcase classname="Suite" name="{name}" time="1.0"/>')
        else:
            cases.append(
                f'<testcase classname="Suite" name="{name}" time="1.0">'
                '<failure message="synthetic">trace</failure></testcase>'
            )
    body = "".join(cases)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<testsuite name="FlakinessSuite" tests="{len(tests)}">{body}</testsuite>'
    ).encode("utf-8")


# ---------------------------------------------------------------------------
# API behaviour
# ---------------------------------------------------------------------------


class TestFlakinessEndpoint:
    def test_reads_do_not_write(
        self, client: TestClient, session: Session
    ) -> None:
        """A GET must never quietly create rows."""
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        before = result_count(session)
        for _ in range(3):
            flakiness_of(client, test_case.id)
        assert result_count(session) == before

    def test_unstored_assessment_is_marked_as_computed(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        assert flakiness_of(client, test_case.id)["is_persisted"] is False

    def test_stored_assessment_is_marked_as_persisted(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
        recalculate(session, test_case.id)

        assert flakiness_of(client, test_case.id)["is_persisted"] is True

    def test_stored_and_computed_answers_are_identical(
        self, client: TestClient, session: Session
    ) -> None:
        """Determinism made visible: persisting changes nothing but provenance."""
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS"]
        )

        computed = flakiness_of(client, test_case.id)
        recalculate(session, test_case.id)
        persisted = flakiness_of(client, test_case.id)

        ignored = {"calculated_at", "is_persisted"}
        assert {k: v for k, v in computed.items() if k not in ignored} == {
            k: v for k, v in persisted.items() if k not in ignored
        }

    def test_response_carries_the_full_numerical_basis(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/08 section 46: the arithmetic must be inspectable."""
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 5)

        data = flakiness_of(client, test_case.id)
        for field in (
            "total_valid_executions",
            "passed_executions",
            "failed_executions",
            "transition_count",
            "possible_transitions",
            "failure_rate",
            "flakiness_score",
            "flakiness_level",
            "recent_flakiness_score",
            "trend",
            "calculation_version",
            "calculated_at",
        ):
            assert field in data, field
        assert data["test_case"]["id"] == str(test_case.id)

    def test_unknown_test_case_returns_404(self, client: TestClient) -> None:
        response = client.get(f"{API}/test-cases/{uuid.uuid4()}/flakiness")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "TEST_CASE_NOT_FOUND"

    def test_malformed_identifier_is_rejected(self, client: TestClient) -> None:
        response = client.get(f"{API}/test-cases/not-a-uuid/flakiness")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_endpoint_is_read_only(self, client: TestClient) -> None:
        spec = client.get("/openapi.json").json()
        assert set(
            spec["paths"][f"{API}/test-cases/{{test_case_id}}/flakiness"]
        ) == {"get"}

    def test_exposes_no_internal_details(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        body = client.get(
            f"{API}/test-cases/{test_case.id}/flakiness"
        ).text.lower()
        for leaked in ("postgresql", "password", "psycopg", "5432", "traceback"):
            assert leaked not in body

    def test_test_case_detail_still_reports_no_flakiness(
        self, client: TestClient, session: Session
    ) -> None:
        """Flakiness lives at its own endpoint, not smuggled into the detail."""
        test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)

        data = client.get(f"{API}/test-cases/{test_case.id}").json()["data"]
        for absent in ("flakiness_score", "flakiness_level", "trend"):
            assert absent not in data


class TestFlakyTestListing:
    def test_lists_current_results_least_stable_first(
        self, client: TestClient, session: Session
    ) -> None:
        stable, _ = seed_sequence(session, ["PASS"] * 6)
        unstable, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
        recalculate(session, stable.id)
        recalculate(session, unstable.id)

        rows = client.get(f"{API}/flakiness/tests").json()["data"]
        ids = [row["test_case"]["id"] for row in rows]
        assert ids.index(str(unstable.id)) < ids.index(str(stable.id))

    def test_filters_by_level(
        self, client: TestClient, session: Session
    ) -> None:
        stable, _ = seed_sequence(session, ["PASS"] * 6)
        unstable, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
        recalculate(session, stable.id)
        recalculate(session, unstable.id)

        rows = client.get(
            f"{API}/flakiness/tests", params={"level": "CRITICAL"}
        ).json()["data"]
        ids = {row["test_case"]["id"] for row in rows}
        assert str(unstable.id) in ids
        assert str(stable.id) not in ids

    def test_filters_by_score_range(
        self, client: TestClient, session: Session
    ) -> None:
        stable, _ = seed_sequence(session, ["PASS"] * 6)
        unstable, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
        recalculate(session, stable.id)
        recalculate(session, unstable.id)

        rows = client.get(
            f"{API}/flakiness/tests", params={"min_score": 60}
        ).json()["data"]
        ids = {row["test_case"]["id"] for row in rows}
        assert str(unstable.id) in ids
        assert str(stable.id) not in ids

    def test_tests_without_history_sort_last_and_keep_a_null_score(
        self, client: TestClient, session: Session
    ) -> None:
        """Never hidden, never given a fabricated number."""
        short, _ = seed_sequence(session, ["PASS", "FAIL"])
        unstable, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
        recalculate(session, short.id)
        recalculate(session, unstable.id)

        rows = client.get(f"{API}/flakiness/tests").json()["data"]
        by_id = {row["test_case"]["id"]: row for row in rows}
        assert by_id[str(short.id)]["flakiness_score"] is None
        assert by_id[str(short.id)]["flakiness_level"] == "INSUFFICIENT_HISTORY"

        ids = [row["test_case"]["id"] for row in rows]
        assert ids.index(str(unstable.id)) < ids.index(str(short.id))

    def test_superseded_results_are_not_listed(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import ExecutionStatus

        test_case, _ = seed_sequence(session, ["PASS"] * 6)
        recalculate(session, test_case.id)

        suite = make_suite(session)
        for index in range(6):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=(
                    ExecutionStatus.FAIL if index % 2 else ExecutionStatus.PASS
                ),
                executed_at=BASE + timedelta(days=1, hours=index),
            )
        session.flush()
        recalculate(session, test_case.id)

        rows = client.get(f"{API}/flakiness/tests").json()["data"]
        matching = [
            row for row in rows if row["test_case"]["id"] == str(test_case.id)
        ]
        assert len(matching) == 1

    def test_pagination_envelope(
        self, client: TestClient, session: Session
    ) -> None:
        for _ in range(3):
            test_case, _ = seed_sequence(session, ["PASS", "FAIL"] * 3)
            recalculate(session, test_case.id)

        body = client.get(
            f"{API}/flakiness/tests", params={"page_size": 2}
        ).json()
        assert set(body) == {"data", "pagination"}
        assert len(body["data"]) == 2
        assert body["pagination"]["total"] >= 3

    def test_empty_listing_is_not_an_error(self, client: TestClient) -> None:
        body = client.get(
            f"{API}/flakiness/tests", params={"search": f"none-{uuid.uuid4().hex}"}
        ).json()
        assert body["data"] == []
        assert body["pagination"]["total"] == 0

    def test_invalid_score_bound_is_rejected(self, client: TestClient) -> None:
        assert (
            client.get(
                f"{API}/flakiness/tests", params={"min_score": 500}
            ).status_code
            == 422
        )

    def test_listing_is_read_only(self, client: TestClient) -> None:
        spec = client.get("/openapi.json").json()
        assert set(spec["paths"][f"{API}/flakiness/tests"]) == {"get"}


# ---------------------------------------------------------------------------
# Demo / real separation
# ---------------------------------------------------------------------------


class TestDemoDataSeparation:
    def test_real_assessment_excludes_demo_executions(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for index in range(6):
            make_execution(
                session,
                run=make_run(session, suite=suite),
                test_case=test_case,
                status=ExecutionStatus.PASS,
                executed_at=BASE + timedelta(hours=index),
            )
        # Demo executions that would make the test look unstable.
        for index in range(6):
            make_execution(
                session,
                run=make_run(session, suite=suite, is_demo_data=True),
                test_case=test_case,
                status=(
                    ExecutionStatus.FAIL if index % 2 else ExecutionStatus.PASS
                ),
                executed_at=BASE + timedelta(days=1, hours=index),
                is_demo_data=True,
            )
        session.flush()

        data = flakiness_of(client, test_case.id)
        assert data["total_valid_executions"] == 6
        assert Decimal(data["flakiness_score"]) == Decimal("0.00")
        assert data["is_demo_data"] is False

    def test_demo_assessment_is_scoped_to_demo_rows(
        self, client: TestClient, session: Session
    ) -> None:
        test_case, _ = seed_sequence(
            session, ["PASS", "FAIL"] * 3, is_demo_data=True
        )

        data = flakiness_of(client, test_case.id)
        assert data["is_demo_data"] is True
        assert data["total_valid_executions"] == 6


# ---------------------------------------------------------------------------
# Phase boundary
# ---------------------------------------------------------------------------


class TestPhaseBoundary:
    #: Every module making up the flakiness engine.
    ENGINE_SOURCES = (
        "app/flakiness/calculator.py",
        "app/repositories/flakiness.py",
        "app/services/flakiness.py",
        "app/api/v1/flakiness.py",
    )

    @classmethod
    def _executable_lines(cls, relative_path: str) -> str:
        """Source with comments and docstrings removed.

        The prose in this layer discusses the AI and clustering boundaries on
        purpose, so a plain text search would flag the very comments that
        document the rule.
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

    def test_engine_makes_no_ai_calls(self) -> None:
        """docs/08 section 47: the LLM is not the authoritative calculator."""
        for source in self.ENGINE_SOURCES:
            code = self._executable_lines(source).lower()
            for term in ("anthropic", "openai", "llm", "completion"):
                assert term not in code, f"{source}: {term}"

    def test_engine_performs_no_root_cause_classification(self) -> None:
        """docs/08 sections 11, 40: high flakiness names no cause."""
        for source in self.ENGINE_SOURCES:
            code = self._executable_lines(source)
            for term in (
                "GENUINE_FUNCTIONAL_DEFECT",
                "TEST_SCRIPT_ISSUE",
                "ENVIRONMENT_DATA_ISSUE",
                "FLAKY_UNSTABLE_TEST",
            ):
                assert term not in code, f"{source}: {term}"

    def test_engine_touches_no_jira_or_quarantine(self) -> None:
        """Quarantine recommendations are Phase 9, behind human review."""
        for source in self.ENGINE_SOURCES:
            code = self._executable_lines(source).lower()
            for term in ("jira", "quarantine"):
                assert term not in code, f"{source}: {term}"

    def test_no_second_flakiness_storage_model(self) -> None:
        """One persisted model, the Phase 2 one."""
        from app.db import models

        flakiness_tables = [
            name
            for name in dir(models)
            if "flak" in name.lower() and name[0].isupper()
        ]
        assert flakiness_tables == ["FlakinessLevel", "FlakinessResult", "FlakinessTrend"]

    def test_stable_level_is_never_produced_over_real_data(
        self, client: TestClient, session: Session
    ) -> None:
        """FlakinessLevel.STABLE has no documented score band.

        The enum member is retained for schema compatibility, but no sequence
        can produce it. FlakinessTrend.STABLE is a different concept and is
        produced normally.
        """
        sequences = [
            ["PASS"] * 6,
            ["FAIL"] * 6,
            ["PASS", "FAIL"] * 5,
            ["PASS", "PASS", "FAIL"] * 4,
            ["PASS", "FAIL", "FAIL", "PASS", "PASS", "FAIL"],
        ]
        produced = set()
        for sequence in sequences:
            test_case, _ = seed_sequence(session, sequence)
            produced.add(flakiness_of(client, test_case.id)["flakiness_level"])

        assert "STABLE" not in produced
        assert produced <= {"LOW", "MODERATE", "HIGH", "CRITICAL"}
