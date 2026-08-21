"""The flakiness formula, tested without a database.

These are the tests that matter most in the whole project: if a number here is
wrong, every flakiness claim the product makes is wrong, and a QA team is
told a stable test is unstable or the reverse.

The golden cases are transcribed from the specification
(docs/08_FLAKINESS_ENGINE.md sections 8, 32, 33, 39;
docs/13_TESTING_AND_ACCEPTANCE.md sections 29, 30) and are asserted field by
field rather than on the score alone.

Reference: docs/08_FLAKINESS_ENGINE.md sections 6, 7, 9, 10, 19, 33, 35, 39
           docs/13_TESTING_AND_ACCEPTANCE.md sections 29-36
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.db.models import ExecutionStatus, FlakinessLevel, FlakinessTrend
from app.flakiness.calculator import (
    CALCULATION_VERSION,
    FlakinessConfig,
    LevelThresholds,
    LongTermTotals,
    calculate,
    calculate_from_statuses,
    classify_level,
    count_transitions,
    determine_trend,
    percentage,
    valid_statuses_only,
)

P = ExecutionStatus.PASS
F = ExecutionStatus.FAIL
SKIP = ExecutionStatus.SKIPPED
BLOCK = ExecutionStatus.BLOCKED
ERR = ExecutionStatus.ERROR
UNK = ExecutionStatus.UNKNOWN


def assess(statuses, **config_overrides):
    config = FlakinessConfig(**config_overrides) if config_overrides else None
    return calculate_from_statuses(statuses, config=config)


# ---------------------------------------------------------------------------
# Golden cases
# ---------------------------------------------------------------------------


class TestGoldenCases:
    """Exact values required by the specification. No approximation."""

    def test_documented_worked_example(self) -> None:
        """docs/08 section 39 / docs/13 section 30: the canonical sequence.

        Note this is the example whose failure count the documentation stated
        as 3 (50%). The sequence contains 2 failures, so the correct rate is
        33.33%; the documentation was corrected to match in Phase 6. The
        transitions, possible transitions and 80% score were always right.
        """
        result = assess([P, F, P, P, F, P])

        assert result.total_valid_executions == 6
        assert result.passed_executions == 4
        assert result.failed_executions == 2
        assert result.failure_rate == Decimal("33.33")
        assert result.possible_transitions == 5
        assert result.transition_count == 4
        assert result.flakiness_score == Decimal("80.00")
        assert result.flakiness_level is FlakinessLevel.CRITICAL

    def test_consistently_failing_test_is_not_flaky(self) -> None:
        """docs/08 section 33: the distinction the engine exists to make."""
        result = assess([F, F, F, F, F])

        assert result.failed_executions == 5
        assert result.failure_rate == Decimal("100.00")
        assert result.transition_count == 0
        assert result.flakiness_score == Decimal("0.00")
        assert result.flakiness_level is FlakinessLevel.LOW

    def test_perfect_alternation_is_maximally_flaky(self) -> None:
        result = assess([P, F, P, F, P])

        assert result.total_valid_executions == 5
        assert result.passed_executions == 3
        assert result.failed_executions == 2
        assert result.failure_rate == Decimal("40.00")
        assert result.transition_count == 4
        assert result.possible_transitions == 4
        assert result.flakiness_score == Decimal("100.00")
        assert result.flakiness_level is FlakinessLevel.CRITICAL

    def test_ten_step_alternation(self) -> None:
        """docs/08 section 32: 9 transitions over 9 possible."""
        result = assess([P, F] * 5)

        assert result.total_valid_executions == 10
        assert result.transition_count == 9
        assert result.possible_transitions == 9
        assert result.flakiness_score == Decimal("100.00")

    def test_ten_consecutive_failures(self) -> None:
        """docs/08 section 33: 100% failure rate, 0% flakiness."""
        result = assess([F] * 10)

        assert result.transition_count == 0
        assert result.flakiness_score == Decimal("0.00")
        assert result.failure_rate == Decimal("100.00")
        assert result.flakiness_level is FlakinessLevel.LOW

    def test_explainability_example(self) -> None:
        """docs/08 section 13: 24 transitions over 49 possible is 48.98%."""
        totals = LongTermTotals(
            total_valid_executions=50,
            passed_executions=38,
            failed_executions=12,
            transition_count=24,
        )
        result = calculate(
            totals,
            recent_statuses=[P] * 10,
            calculated_at=_now(),
        )

        assert result.possible_transitions == 49
        assert result.flakiness_score == Decimal("48.98")
        assert result.flakiness_level is FlakinessLevel.HIGH
        assert result.failure_rate == Decimal("24.00")

    def test_all_pass_is_perfectly_stable(self) -> None:
        result = assess([P] * 5)

        assert result.flakiness_score == Decimal("0.00")
        assert result.failure_rate == Decimal("0.00")
        assert result.flakiness_level is FlakinessLevel.LOW


# ---------------------------------------------------------------------------
# Status filtering
# ---------------------------------------------------------------------------


class TestStatusFiltering:
    """Only PASS and FAIL may establish PASS/FAIL instability."""

    @pytest.mark.parametrize("excluded", [SKIP, BLOCK, ERR, UNK])
    def test_excluded_statuses_leave_the_sequence(self, excluded) -> None:
        assert valid_statuses_only([P, excluded, F]) == [P, F]

    def test_documented_filtering_example(self) -> None:
        """PASS ERROR FAIL SKIPPED PASS collapses to PASS FAIL PASS."""
        result = assess([P, ERR, F, SKIP, P])

        assert result.total_valid_executions == 3
        assert result.passed_executions == 2
        assert result.failed_executions == 1
        assert result.failure_rate == Decimal("33.33")
        assert result.transition_count == 2
        assert result.possible_transitions == 2

    def test_error_does_not_manufacture_transitions(self) -> None:
        """The reason filtering must happen before counting, not after.

        PASS ERROR PASS is a stable run interrupted by a diagnostic. Counting
        transitions on the raw sequence would report two.
        """
        assert count_transitions([P, ERR, P]) == 2  # raw, wrong
        assert assess([P, ERR, P, P, P, P]).transition_count == 0  # filtered

    def test_error_is_excluded_from_the_rate_denominator(self) -> None:
        result = assess([P, F, ERR, ERR, ERR, P, F])

        # 4 valid executions, not 7.
        assert result.total_valid_executions == 4
        assert result.failure_rate == Decimal("50.00")

    def test_only_excluded_statuses_yields_no_history(self) -> None:
        result = assess([SKIP, BLOCK, ERR, UNK] * 3)

        assert result.total_valid_executions == 0
        assert result.failure_rate is None
        assert result.flakiness_score is None
        assert result.flakiness_level is FlakinessLevel.INSUFFICIENT_HISTORY

    def test_excluded_statuses_do_not_count_toward_the_minimum(self) -> None:
        result = assess([P, F, P, SKIP, BLOCK, ERR, UNK])

        assert result.total_valid_executions == 3
        assert result.flakiness_level is FlakinessLevel.INSUFFICIENT_HISTORY


# ---------------------------------------------------------------------------
# Minimum history
# ---------------------------------------------------------------------------


class TestMinimumHistory:
    def test_four_valid_executions_is_insufficient(self) -> None:
        result = assess([P, F, P, F])

        assert result.flakiness_level is FlakinessLevel.INSUFFICIENT_HISTORY
        assert result.flakiness_score is None
        assert result.recent_flakiness_score is None
        assert result.trend is FlakinessTrend.INSUFFICIENT_DATA
        assert result.has_sufficient_history is False

    def test_five_valid_executions_is_sufficient(self) -> None:
        result = assess([P, F, P, F, P])

        assert result.flakiness_level is not FlakinessLevel.INSUFFICIENT_HISTORY
        assert result.flakiness_score is not None
        assert result.has_sufficient_history is True

    def test_counts_and_failure_rate_survive_insufficient_history(self) -> None:
        """History is still legitimate information; a stability claim is not."""
        result = assess([P, F, F])

        assert result.total_valid_executions == 3
        assert result.passed_executions == 1
        assert result.failed_executions == 2
        assert result.failure_rate == Decimal("66.67")
        assert result.transition_count == 1
        assert result.flakiness_score is None

    def test_no_score_is_fabricated_when_history_is_short(self) -> None:
        for length in range(0, 5):
            result = assess([P, F] * length)
            if result.total_valid_executions < 5:
                assert result.flakiness_score is None, length

    def test_minimum_is_configurable(self) -> None:
        result = assess([P, F, P], minimum_valid_executions=3)
        assert result.flakiness_score == Decimal("100.00")

    def test_single_execution_has_no_possible_transitions(self) -> None:
        result = assess([P], minimum_valid_executions=1)

        assert result.possible_transitions == 0
        assert result.flakiness_score is None
        assert result.flakiness_level is FlakinessLevel.INSUFFICIENT_HISTORY

    def test_empty_history(self) -> None:
        result = assess([])

        assert result.total_valid_executions == 0
        assert result.possible_transitions == 0
        assert result.failure_rate is None
        assert result.flakiness_score is None


# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------


class TestFlakinessLevels:
    @pytest.mark.parametrize(
        ("score", "expected"),
        [
            ("0", FlakinessLevel.LOW),
            ("19.00", FlakinessLevel.LOW),
            ("19.99", FlakinessLevel.LOW),
            ("20.00", FlakinessLevel.MODERATE),
            ("39.99", FlakinessLevel.MODERATE),
            ("40.00", FlakinessLevel.HIGH),
            ("59.99", FlakinessLevel.HIGH),
            ("60.00", FlakinessLevel.CRITICAL),
            ("100.00", FlakinessLevel.CRITICAL),
        ],
    )
    def test_documented_boundaries(self, score: str, expected) -> None:
        assert classify_level(Decimal(score)) is expected

    def test_absent_score_is_insufficient_history(self) -> None:
        assert classify_level(None) is FlakinessLevel.INSUFFICIENT_HISTORY

    def test_stable_level_is_never_produced(self) -> None:
        """Section 30 lists STABLE; section 10 defines no band for it.

        Inventing a band would be inventing product behaviour, so the engine
        never returns it. The enum member survives for schema compatibility.
        """
        assert FlakinessLevel.STABLE in set(FlakinessLevel)
        produced = {
            classify_level(Decimal(str(value)) / 100) for value in range(0, 10_001)
        }
        assert FlakinessLevel.STABLE not in produced

    def test_every_score_maps_to_exactly_one_band(self) -> None:
        for value in range(0, 10_001):
            level = classify_level(Decimal(str(value)) / 100)
            assert level in {
                FlakinessLevel.LOW,
                FlakinessLevel.MODERATE,
                FlakinessLevel.HIGH,
                FlakinessLevel.CRITICAL,
            }

    def test_thresholds_are_configurable(self) -> None:
        strict = LevelThresholds(
            moderate=Decimal("10"), high=Decimal("20"), critical=Decimal("30")
        )
        assert classify_level(Decimal("25"), strict) is FlakinessLevel.HIGH
        assert classify_level(Decimal("25")) is FlakinessLevel.MODERATE

    @pytest.mark.parametrize(
        "bad",
        [
            (Decimal("40"), Decimal("20"), Decimal("60")),
            (Decimal("20"), Decimal("20"), Decimal("60")),
            (Decimal("0"), Decimal("40"), Decimal("60")),
            (Decimal("20"), Decimal("40"), Decimal("101")),
        ],
    )
    def test_invalid_thresholds_are_rejected(self, bad) -> None:
        with pytest.raises(ValueError):
            LevelThresholds(moderate=bad[0], high=bad[1], critical=bad[2])

    def test_level_is_consistent_with_the_reported_score(self) -> None:
        """A user must never see a score and a level that disagree."""
        for length in range(5, 40):
            statuses = [P if index % 3 else F for index in range(length)]
            result = assess(statuses)
            assert result.flakiness_level is classify_level(result.flakiness_score)


# ---------------------------------------------------------------------------
# Failure rate
# ---------------------------------------------------------------------------


class TestFailureRate:
    def test_denominator_is_valid_executions_not_all_executions(self) -> None:
        result = assess([P, F, ERR, P, SKIP])

        assert result.total_valid_executions == 3
        assert result.failure_rate == Decimal("33.33")

    def test_failure_rate_and_flakiness_are_independent(self) -> None:
        """docs/08 section 9: the two metrics measure different things."""
        consistent = assess([F, F, F, F, P])
        unstable = assess([P, F, P, F, P])

        assert consistent.failure_rate == Decimal("80.00")
        assert consistent.flakiness_score == Decimal("25.00")

        assert unstable.failure_rate == Decimal("40.00")
        assert unstable.flakiness_score == Decimal("100.00")

        # Higher failure rate, dramatically lower instability.
        assert consistent.failure_rate > unstable.failure_rate
        assert consistent.flakiness_score < unstable.flakiness_score

    def test_rate_is_null_not_zero_without_valid_executions(self) -> None:
        assert percentage(0, 0) is None
        assert assess([SKIP, ERR]).failure_rate is None

    def test_rounds_to_two_decimals(self) -> None:
        assert percentage(1, 3) == Decimal("33.33")
        assert percentage(2, 3) == Decimal("66.67")
        assert percentage(24, 49) == Decimal("48.98")


# ---------------------------------------------------------------------------
# Transitions
# ---------------------------------------------------------------------------


class TestTransitions:
    @pytest.mark.parametrize(
        ("sequence", "expected"),
        [
            ([], 0),
            ([P], 0),
            ([P, P], 0),
            ([F, F], 0),
            ([P, F], 1),
            ([F, P], 1),
            ([P, F, P], 2),
            ([P, P, F, F, P], 2),
            ([P, F, P, P, F, P], 4),
        ],
    )
    def test_counts_adjacent_differences(self, sequence, expected) -> None:
        assert count_transitions(sequence) == expected

    def test_possible_transitions_is_one_less_than_valid(self) -> None:
        for length in range(0, 20):
            totals = LongTermTotals(
                total_valid_executions=length,
                passed_executions=length,
                failed_executions=0,
                transition_count=0,
            )
            assert totals.possible_transitions == max(length - 1, 0)

    def test_possible_transitions_never_negative(self) -> None:
        totals = LongTermTotals(0, 0, 0, 0)
        assert totals.possible_transitions == 0

    def test_transitions_never_exceed_possible(self) -> None:
        """The invariant that keeps the score inside 0-100."""
        for length in range(1, 30):
            result = assess([P, F] * length)
            assert result.transition_count <= result.possible_transitions
            if result.flakiness_score is None:
                # Below the minimum history there is no score to bound.
                assert result.total_valid_executions < 5
                continue
            assert Decimal("0") <= result.flakiness_score <= Decimal("100.00")


# ---------------------------------------------------------------------------
# Recent window and trend
# ---------------------------------------------------------------------------


class TestRecentWindow:
    def test_uses_the_latest_ten_when_available(self) -> None:
        """docs/08 section 35."""
        result = assess([P, F] * 10 + [P] * 10)

        assert result.total_valid_executions == 30
        assert result.recent_execution_count == 10
        # The trailing ten are all passes, so the recent window is stable.
        assert result.recent_transition_count == 0
        assert result.recent_flakiness_score == Decimal("0.00")

    def test_uses_all_when_between_five_and_ten(self) -> None:
        result = assess([P, F, P, F, P, F])

        assert result.total_valid_executions == 6
        assert result.recent_execution_count == 6
        assert result.recent_flakiness_score == Decimal("100.00")

    def test_recent_never_replaces_long_term(self) -> None:
        """docs/08 section 14: both must be visible, separately."""
        result = assess([P] * 20 + [P, F] * 5)

        assert result.recent_flakiness_score == Decimal("100.00")
        assert result.flakiness_score < result.recent_flakiness_score
        assert result.flakiness_score == Decimal("31.03")

    def test_window_is_configurable(self) -> None:
        result = assess([P] * 10 + [F] * 10, recent_window=4)
        assert result.recent_execution_count == 4

    def test_recent_window_excludes_non_valid_statuses(self) -> None:
        """Trailing non-valid executions must not shrink or dilute the window.

        Ten alternating outcomes followed by four excluded statuses still
        yields a full ten-element window scoring 100%, not a window padded
        with statuses that cannot express instability.
        """
        result = assess([P, F] * 5 + [SKIP, ERR, BLOCK, UNK])

        assert result.recent_execution_count == 10
        assert result.recent_transition_count == 9
        assert result.recent_flakiness_score == Decimal("100.00")


class TestTrend:
    def test_insufficient_data_without_a_comparable_window(self) -> None:
        result = assess([P, F, P, F, P])
        assert result.trend is FlakinessTrend.INSUFFICIENT_DATA

    def test_worsening_when_instability_crosses_up(self) -> None:
        """Stable earlier window, alternating recent one."""
        result = assess([P] * 10 + [P, F] * 5)
        assert result.trend is FlakinessTrend.WORSENING

    def test_improving_when_instability_crosses_down(self) -> None:
        result = assess([P, F] * 5 + [P] * 10)
        assert result.trend is FlakinessTrend.IMPROVING

    def test_stable_when_both_windows_share_a_band(self) -> None:
        result = assess([P] * 20)
        assert result.trend is FlakinessTrend.STABLE

    def test_documented_example_is_worsening(self) -> None:
        """docs/08 section 15: 15% then 55% is WORSENING."""
        assert (
            determine_trend(Decimal("55"), Decimal("15"))
            is FlakinessTrend.WORSENING
        )

    def test_documented_progression_is_worsening_at_every_step(self) -> None:
        """docs/08 section 61: 12 -> 20 -> 43 -> 68 walks the bands upward."""
        steps = [Decimal(v) for v in ("12", "20", "43", "68")]
        for previous, recent in zip(steps, steps[1:]):
            assert determine_trend(recent, previous) is FlakinessTrend.WORSENING

    def test_missing_either_window_is_insufficient_data(self) -> None:
        assert determine_trend(None, Decimal("50")) is FlakinessTrend.INSUFFICIENT_DATA
        assert determine_trend(Decimal("50"), None) is FlakinessTrend.INSUFFICIENT_DATA

    def test_small_change_within_a_band_is_stable(self) -> None:
        """Ordinary noise must not be presented as a direction."""
        assert (
            determine_trend(Decimal("21"), Decimal("22")) is FlakinessTrend.STABLE
        )

    def test_trend_is_not_level(self) -> None:
        """A test can be badly flaky and improving at the same time."""
        result = assess([P, F] * 10 + [P, P, F, P, P, P, P, P, P, P])

        assert result.flakiness_level in {
            FlakinessLevel.HIGH,
            FlakinessLevel.CRITICAL,
        }
        assert result.trend is FlakinessTrend.IMPROVING

    def test_uncomparable_window_sizes_do_not_produce_a_trend(self) -> None:
        totals = LongTermTotals(20, 10, 10, 10)
        result = calculate(
            totals,
            recent_statuses=[P, F] * 5,
            previous_window_statuses=[P, F],  # wrong size
            calculated_at=_now(),
        )
        assert result.trend is FlakinessTrend.INSUFFICIENT_DATA


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


class TestDeterminism:
    def test_identical_input_gives_identical_output(self) -> None:
        """docs/08 section 49."""
        sequence = [P, F, P, P, F, P, F, F, P, F, P, P]
        first = calculate_from_statuses(sequence, calculated_at=_now())
        second = calculate_from_statuses(list(sequence), calculated_at=_now())

        assert first == second

    def test_repeated_calculation_is_stable(self) -> None:
        sequence = [P, F] * 8
        scores = {assess(sequence).flakiness_score for _ in range(20)}
        assert len(scores) == 1

    def test_calculation_version_is_recorded(self) -> None:
        assert assess([P, F, P, F, P]).calculation_version == CALCULATION_VERSION
        assert CALCULATION_VERSION == "1.0"

    def test_result_is_immutable(self) -> None:
        result = assess([P, F, P, F, P])
        with pytest.raises((AttributeError, TypeError)):
            result.flakiness_score = Decimal("1")  # type: ignore[misc]

    def test_order_matters_to_transitions_but_not_to_counts(self) -> None:
        """Reordering changes instability without changing the failure rate."""
        alternating = assess([P, F, P, F, P, F])
        grouped = assess([P, P, P, F, F, F])

        assert alternating.failure_rate == grouped.failure_rate
        assert alternating.flakiness_score == Decimal("100.00")
        assert grouped.flakiness_score == Decimal("20.00")

    def test_calculator_never_sorts_its_input(self) -> None:
        """Ordering is decided once, in app.history.ordering."""
        assert assess([F, P, P, P, P]).transition_count == 1
        assert assess([P, P, P, P, F]).transition_count == 1
        assert assess([P, F, P, F, P]).transition_count == 4


def _now():
    from datetime import UTC, datetime

    return datetime(2026, 1, 1, tzinfo=UTC)
