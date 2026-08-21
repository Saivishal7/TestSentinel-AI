"""The confidence rubric, tested without a database or a model.

Confidence is the number a QA engineer will read next to a classification. If
it is wrong the product misleads people about how much to trust an AI
conclusion, so the locked rubric is asserted component by component and at
every boundary.

The six golden cases are transcribed from docs/07_AI_ARCHITECTURE.md
section 28.4.

Reference: docs/07_AI_ARCHITECTURE.md sections 27, 28
"""

from __future__ import annotations

import pytest

from app.ai.confidence import (
    BASE_SCORE,
    CONTRADICTION_CAP,
    EVIDENCE_CAP,
    HISTORICAL_ONLY_CEILING,
    MISSING_EVIDENCE_CAP,
    RUBRIC_VERSION,
    EvidenceTier,
    classify_level,
    derive_confidence,
    validate_confidence,
)
from app.db.models import ConfidenceLevel

D = EvidenceTier.DIRECT
V = EvidenceTier.DERIVED
H = EvidenceTier.HISTORICAL


def score_for(tiers, missing=0, contradictions=0):
    return derive_confidence(
        supporting_tiers=list(tiers),
        missing_evidence_count=missing,
        contradiction_count=contradictions,
    )


class TestGoldenCases:
    """The six worked examples in docs/07 section 28.4. Exact values."""

    @pytest.mark.parametrize(
        ("name", "tiers", "missing", "contradictions", "score", "level"),
        [
            ("genuine defect", [D, D, H], 0, 0, 76, ConfidenceLevel.HIGH),
            ("flaky", [D, V, V], 0, 0, 72, ConfidenceLevel.HIGH),
            ("environment", [D, D, H], 0, 0, 76, ConfidenceLevel.HIGH),
            ("test script", [D, D, H], 0, 0, 76, ConfidenceLevel.HIGH),
            ("needs review", [], 3, 0, 0, ConfidenceLevel.LOW),
            ("contradiction", [D, D], 0, 1, 41, ConfidenceLevel.MEDIUM),
        ],
    )
    def test_documented_example(
        self, name, tiers, missing, contradictions, score, level
    ) -> None:
        result = score_for(tiers, missing, contradictions)
        assert result.score == score, name
        assert result.level is level, name


class TestTierContributions:
    def test_direct_evidence_contributes_eighteen(self) -> None:
        assert score_for([D]).score == BASE_SCORE + 18

    def test_derived_evidence_contributes_twelve(self) -> None:
        assert score_for([V]).score == BASE_SCORE + 12

    def test_historical_evidence_contributes_ten(self) -> None:
        assert score_for([H]).score == BASE_SCORE + 10

    def test_tiers_are_strictly_ordered(self) -> None:
        """Direct evidence must always outweigh derived, and derived history."""
        assert score_for([D]).score > score_for([V]).score > score_for([H]).score

    def test_contributions_accumulate(self) -> None:
        assert score_for([D, D]).score == BASE_SCORE + 36

    def test_no_evidence_leaves_the_base(self) -> None:
        assert score_for([]).score == BASE_SCORE

    def test_evidence_contribution_is_capped(self) -> None:
        """A long list of findings cannot manufacture certainty."""
        result = score_for([D] * 20)
        assert result.breakdown.evidence_points == 360
        assert result.breakdown.evidence_points_capped == EVIDENCE_CAP
        assert result.score == BASE_SCORE + EVIDENCE_CAP


class TestPenalties:
    def test_missing_evidence_costs_ten_each(self) -> None:
        assert score_for([D, D], missing=1).score == BASE_SCORE + 36 - 10

    def test_missing_evidence_penalty_is_capped(self) -> None:
        result = score_for([D, D, D], missing=10)
        assert result.breakdown.missing_evidence_penalty == MISSING_EVIDENCE_CAP

    def test_contradictions_cost_twenty_five_each(self) -> None:
        assert score_for([D, D], contradictions=1).score == BASE_SCORE + 36 - 25

    def test_contradiction_penalty_is_capped(self) -> None:
        result = score_for([D, D, D], contradictions=10)
        assert result.breakdown.contradiction_penalty == CONTRADICTION_CAP

    def test_missing_evidence_lowers_confidence(self) -> None:
        """docs/07 section 31: absence must reduce confidence."""
        assert score_for([D, D], missing=2).score < score_for([D, D]).score

    def test_contradictions_lower_confidence(self) -> None:
        """docs/07 section 50."""
        assert (
            score_for([D, D], contradictions=1).score < score_for([D, D]).score
        )

    def test_negative_counts_are_rejected(self) -> None:
        """A negative count is a caller bug, not something to clamp away."""
        with pytest.raises(ValueError):
            score_for([D], missing=-1)
        with pytest.raises(ValueError):
            score_for([D], contradictions=-1)


class TestHistoricalOnlyCeiling:
    def test_history_alone_cannot_reach_high(self) -> None:
        """docs/07 sections 18, 28.3."""
        result = score_for([H] * 6)
        assert result.score == HISTORICAL_ONLY_CEILING
        assert result.level is ConfidenceLevel.MEDIUM
        assert result.breakdown.historical_only_ceiling_applied is True

    def test_ceiling_does_not_apply_with_direct_evidence(self) -> None:
        result = score_for([H, H, H, H, D])
        assert result.breakdown.historical_only_ceiling_applied is False
        assert result.level is ConfidenceLevel.HIGH

    def test_ceiling_does_not_apply_with_derived_evidence(self) -> None:
        result = score_for([H, H, H, H, V])
        assert result.breakdown.historical_only_ceiling_applied is False

    def test_ceiling_does_not_inflate_a_low_score(self) -> None:
        """The ceiling is a cap, never a floor."""
        result = score_for([H], missing=2)
        assert result.score == BASE_SCORE + 10 - 20
        assert result.breakdown.historical_only_ceiling_applied is False

    def test_no_findings_at_all_is_not_treated_as_historical_only(self) -> None:
        result = score_for([], missing=0)
        assert result.breakdown.historical_only_ceiling_applied is False


class TestClamping:
    def test_score_never_exceeds_one_hundred(self) -> None:
        assert score_for([D] * 50).score <= 100

    def test_score_never_falls_below_zero(self) -> None:
        assert score_for([], missing=20, contradictions=20).score == 0

    def test_every_combination_stays_in_range(self) -> None:
        for direct in range(0, 5):
            for missing in range(0, 5):
                for contradictions in range(0, 3):
                    result = score_for(
                        [D] * direct, missing=missing, contradictions=contradictions
                    )
                    assert 0 <= result.score <= 100


class TestLevels:
    @pytest.mark.parametrize(
        ("score", "level"),
        [
            (0, ConfidenceLevel.LOW),
            (39, ConfidenceLevel.LOW),
            (40, ConfidenceLevel.MEDIUM),
            (69, ConfidenceLevel.MEDIUM),
            (70, ConfidenceLevel.HIGH),
            (100, ConfidenceLevel.HIGH),
        ],
    )
    def test_documented_boundaries(self, score, level) -> None:
        assert classify_level(score) is level

    def test_every_score_maps_to_exactly_one_band(self) -> None:
        for score in range(0, 101):
            assert classify_level(score) in {
                ConfidenceLevel.LOW,
                ConfidenceLevel.MEDIUM,
                ConfidenceLevel.HIGH,
            }

    def test_derived_level_always_matches_derived_score(self) -> None:
        for direct in range(0, 6):
            for missing in range(0, 4):
                result = score_for([D] * direct, missing=missing)
                assert result.level is classify_level(result.score)


class TestValidation:
    def test_accepts_a_consistent_pair(self) -> None:
        validate_confidence(76, ConfidenceLevel.HIGH)

    def test_rejects_a_mismatched_level(self) -> None:
        with pytest.raises(ValueError, match="does not match"):
            validate_confidence(76, ConfidenceLevel.LOW)

    @pytest.mark.parametrize("score", [-1, 101, 500])
    def test_rejects_out_of_range(self, score) -> None:
        with pytest.raises(ValueError, match="outside 0-100"):
            validate_confidence(score, ConfidenceLevel.HIGH)

    @pytest.mark.parametrize("score", ["banana", 76.5, None, True])
    def test_rejects_non_integers(self, score) -> None:
        """docs/13 section 25 names 'banana' explicitly."""
        with pytest.raises(ValueError):
            validate_confidence(score, ConfidenceLevel.HIGH)


class TestDeterminismAndExplainability:
    def test_identical_findings_give_identical_scores(self) -> None:
        first = score_for([D, V, H], missing=1, contradictions=1)
        second = score_for([D, V, H], missing=1, contradictions=1)
        assert first.score == second.score
        assert first.level is second.level

    def test_repeated_derivation_is_stable(self) -> None:
        scores = {score_for([D, V, H], missing=1).score for _ in range(20)}
        assert len(scores) == 1

    def test_breakdown_explains_the_arithmetic(self) -> None:
        """docs/07 section 28.5: the number must be showable, not asserted."""
        result = score_for([D, D, H], missing=1, contradictions=1)
        breakdown = result.breakdown.as_dict()

        assert breakdown["base"] == 30
        assert breakdown["evidence_points"] == 46
        assert breakdown["missing_evidence_penalty"] == 10
        assert breakdown["contradiction_penalty"] == 25
        assert breakdown["tier_counts"] == {"DIRECT": 2, "HISTORICAL": 1}
        assert breakdown["rubric_version"] == RUBRIC_VERSION

        recomputed = (
            breakdown["base"]
            + breakdown["evidence_points_capped"]
            - breakdown["missing_evidence_penalty"]
            - breakdown["contradiction_penalty"]
        )
        assert recomputed == result.score

    def test_rubric_version_is_recorded(self) -> None:
        assert score_for([D]).rubric_version == RUBRIC_VERSION
        assert RUBRIC_VERSION == "1.0"

    def test_result_is_immutable(self) -> None:
        result = score_for([D])
        with pytest.raises((AttributeError, TypeError)):
            result.score = 99  # type: ignore[misc]


class TestConfidenceSemantics:
    def test_inference_tiers_do_not_exist(self) -> None:
        """docs/07 section 28.2: an inference cannot raise its own confidence.

        Levels 4 and 5 of the evidence hierarchy have no EvidenceTier member,
        so there is no way to declare one as supporting evidence.
        """
        assert {tier.value for tier in EvidenceTier} == {
            "DIRECT",
            "DERIVED",
            "HISTORICAL",
        }

    def test_low_confidence_is_not_a_classification(self) -> None:
        """Confidence and NEEDS_HUMAN_REVIEW are separate concepts.

        The rubric returns a number and a band. It has no opinion about
        classification, which is what keeps section 27.4 enforceable.
        """
        result = score_for([], missing=3)
        assert result.level is ConfidenceLevel.LOW
        assert not hasattr(result, "classification")
        assert not hasattr(result, "needs_human_review")
