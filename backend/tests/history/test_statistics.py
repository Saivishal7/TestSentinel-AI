"""The deterministic core of historical intelligence.

These tests need no database: ordering and statistics are pure functions over
counts, which is exactly why they live in their own module. If a number here
is wrong, every historical view and the Phase 6 flakiness engine are wrong
too.

Reference: docs/08_FLAKINESS_ENGINE.md sections 6, 19, 54, 55
           docs/13_TESTING_AND_ACCEPTANCE.md sections 4, 39
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.db.models import ExecutionStatus
from app.history.ordering import (
    VALID_EXECUTION_STATUSES,
    execution_order_key,
    is_valid_execution_status,
    order_executions_chronologically,
)
from app.history.statistics import (
    percentage,
    statistics_from_status_counts,
    statistics_from_statuses,
)

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def fake_execution(
    *, hours: int = 0, sequence_index: int = 0, id_: uuid.UUID | None = None
) -> SimpleNamespace:
    """A stand-in carrying only the three columns ordering depends on."""
    return SimpleNamespace(
        executed_at=BASE + timedelta(hours=hours),
        sequence_index=sequence_index,
        id=id_ or uuid.uuid4(),
    )


def statuses(*names: str) -> list[ExecutionStatus]:
    return [ExecutionStatus(name) for name in names]


class TestValidExecutionStatuses:
    def test_only_pass_and_fail_are_valid(self) -> None:
        """docs/08 section 6 gives the valid outcomes exhaustively."""
        assert VALID_EXECUTION_STATUSES == {
            ExecutionStatus.PASS,
            ExecutionStatus.FAIL,
        }

    @pytest.mark.parametrize(
        "status",
        [
            ExecutionStatus.SKIPPED,
            ExecutionStatus.BLOCKED,
            ExecutionStatus.UNKNOWN,
            ExecutionStatus.ERROR,
        ],
    )
    def test_other_statuses_are_excluded(self, status: ExecutionStatus) -> None:
        assert not is_valid_execution_status(status)

    def test_error_is_excluded_but_still_counted(self) -> None:
        """ERROR leaves the rate denominator, it does not leave the history.

        docs/08 section 6 names SKIPPED, BLOCKED and UNKNOWN as excluded and
        does not mention ERROR. Following the exhaustive list of valid values
        keeps it out of the pass/fail sequence, but it stays visible as its
        own count.
        """
        statistics = statistics_from_statuses(
            statuses("PASS", "FAIL", "ERROR", "ERROR")
        )
        assert statistics.errored == 2
        assert statistics.total_executions == 4
        assert statistics.total_valid_executions == 2
        assert statistics.pass_rate == 50.0
        assert statistics.failure_rate == 50.0


class TestOrdering:
    def test_orders_by_timestamp_first(self) -> None:
        later = fake_execution(hours=2)
        earlier = fake_execution(hours=1)
        assert order_executions_chronologically([later, earlier]) == [
            earlier,
            later,
        ]

    def test_equal_timestamps_fall_back_to_sequence_index(self) -> None:
        """A report with no per-test times still has a source ordering."""
        second = fake_execution(hours=1, sequence_index=1)
        first = fake_execution(hours=1, sequence_index=0)
        assert order_executions_chronologically([second, first]) == [
            first,
            second,
        ]

    def test_identical_timestamp_and_sequence_break_on_id(self) -> None:
        """The final tie-break makes the order total, hence reproducible."""
        low = uuid.UUID(int=1)
        high = uuid.UUID(int=2)
        a = fake_execution(hours=1, sequence_index=0, id_=high)
        b = fake_execution(hours=1, sequence_index=0, id_=low)
        assert order_executions_chronologically([a, b]) == [b, a]

    def test_order_key_uses_exactly_the_three_documented_columns(self) -> None:
        execution = fake_execution(hours=3, sequence_index=7)
        assert execution_order_key(execution) == (
            execution.executed_at,
            execution.sequence_index,
            execution.id,
        )

    def test_insertion_order_is_irrelevant(self) -> None:
        """Shuffled input, identical output - the point of the whole rule."""
        executions = [fake_execution(hours=h) for h in range(6)]
        shuffled = [executions[i] for i in (3, 0, 5, 1, 4, 2)]
        assert order_executions_chronologically(shuffled) == executions


class TestPercentage:
    def test_computes_to_two_decimals(self) -> None:
        """Matches the worked example in docs/08 section 13."""
        assert percentage(24, 49) == 48.98

    def test_empty_denominator_is_unknown_not_zero(self) -> None:
        assert percentage(0, 0) is None

    def test_negative_denominator_is_unknown(self) -> None:
        assert percentage(1, -1) is None

    def test_whole_numbers_stay_exact(self) -> None:
        assert percentage(1, 2) == 50.0
        assert percentage(3, 3) == 100.0
        assert percentage(0, 5) == 0.0


class TestStatistics:
    def test_no_history(self) -> None:
        statistics = statistics_from_statuses([])
        assert statistics.total_executions == 0
        assert statistics.total_valid_executions == 0
        assert statistics.pass_rate is None
        assert statistics.failure_rate is None
        assert statistics.has_history is False

    def test_single_execution(self) -> None:
        statistics = statistics_from_statuses(statuses("FAIL"))
        assert statistics.total_executions == 1
        assert statistics.failed == 1
        assert statistics.failure_rate == 100.0
        assert statistics.pass_rate == 0.0

    def test_all_pass(self) -> None:
        statistics = statistics_from_statuses(statuses(*["PASS"] * 5))
        assert statistics.pass_rate == 100.0
        assert statistics.failure_rate == 0.0

    def test_all_fail(self) -> None:
        statistics = statistics_from_statuses(statuses(*["FAIL"] * 5))
        assert statistics.pass_rate == 0.0
        assert statistics.failure_rate == 100.0

    def test_mixed_pass_fail(self) -> None:
        """The docs/08 section 39 sequence: 3 failures out of 6 executions."""
        statistics = statistics_from_statuses(
            statuses("PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS")
        )
        assert statistics.total_valid_executions == 6
        assert statistics.passed == 4
        assert statistics.failed == 2
        assert statistics.failure_rate == 33.33

    def test_skipped_and_blocked_leave_the_denominator(self) -> None:
        statistics = statistics_from_statuses(
            statuses("PASS", "SKIPPED", "FAIL", "BLOCKED", "PASS")
        )
        assert statistics.total_executions == 5
        assert statistics.total_valid_executions == 3
        assert statistics.skipped == 1
        assert statistics.blocked == 1
        # 2 of 3 valid, not 2 of 5.
        assert statistics.pass_rate == 66.67

    def test_only_non_valid_statuses_yield_unknown_rates(self) -> None:
        statistics = statistics_from_statuses(statuses("SKIPPED", "UNKNOWN"))
        assert statistics.total_executions == 2
        assert statistics.total_valid_executions == 0
        assert statistics.pass_rate is None
        assert statistics.failure_rate is None

    def test_statuses_account_for_the_total_exactly(self) -> None:
        """No bucket is lost: the six documented statuses sum to the total."""
        statistics = statistics_from_statuses(
            statuses("PASS", "FAIL", "SKIPPED", "BLOCKED", "ERROR", "UNKNOWN")
        )
        parts = (
            statistics.passed
            + statistics.failed
            + statistics.skipped
            + statistics.blocked
            + statistics.errored
            + statistics.unknown
        )
        assert parts == statistics.total_executions == 6

    def test_absent_status_counts_as_zero(self) -> None:
        statistics = statistics_from_status_counts({ExecutionStatus.PASS: 3})
        assert statistics.failed == 0
        assert statistics.total_executions == 3

    def test_identical_counts_give_identical_results(self) -> None:
        """Determinism: the same input always produces the same numbers."""
        counts = {ExecutionStatus.PASS: 38, ExecutionStatus.FAIL: 12}
        first = statistics_from_status_counts(counts)
        second = statistics_from_status_counts(dict(counts))
        assert first == second
        assert first.failure_rate == 24.0

    def test_result_is_immutable(self) -> None:
        statistics = statistics_from_statuses(statuses("PASS"))
        with pytest.raises((AttributeError, TypeError)):
            statistics.passed = 99  # type: ignore[misc]


class TestNoFlakinessLeakage:
    def test_statistics_expose_no_flakiness_fields(self) -> None:
        """Phase 5 supplies the facts; Phase 6 computes the score.

        A flakiness value appearing here would mean the boundary in
        docs/08 section 64 had been crossed early.
        """
        statistics = statistics_from_statuses(
            statuses("PASS", "FAIL", "PASS", "FAIL")
        )
        forbidden = (
            "flakiness_score",
            "flakiness_level",
            "transition_count",
            "possible_transitions",
            "recent_flakiness_score",
            "trend",
        )
        for name in forbidden:
            assert not hasattr(statistics, name), name
