"""The confidence rubric, as pure deterministic functions.

Confidence is **derived by the application, never emitted by the model**
(docs/07_AI_ARCHITECTURE.md section 27.3). The AI declares findings; the
arithmetic below turns those declarations into a score. Given identical
findings the result is identical - there is no randomness here and no model
call.

WHAT CONFIDENCE MEANS
---------------------
"The strength and consistency of the available evidence supporting the
selected AI classification" (section 27.1).

It is explicitly not a calibrated probability, not a probability of
correctness, and not certainty. Nothing in this module should ever be
presented as one.

THE RUBRIC (section 28.3)
-------------------------
::

    score = 30 (BASE)
          + evidence contribution   DIRECT +18, DERIVED +12, HISTORICAL +10
                                    capped at +60
          - missing evidence        10 each, capped at 30
          - contradictions          25 each, capped at 50
          clamped to 0-100, integer

Level 4 (AI Inference) and Level 5 (Recommendation) of the evidence hierarchy
in section 11 contribute nothing: an inference must never raise confidence in
itself.

**Historical-only ceiling.** With no DIRECT and no DERIVED finding, the score
is capped at 69 - the top of MEDIUM - so historical correlation alone can
never reach HIGH (sections 18, 28.1).

LEVELS (section 27.2)
---------------------
``LOW 0-39 · MEDIUM 40-69 · HIGH 70-100``. The level is always derived from
the score, so the two can never disagree.

Reference: docs/07_AI_ARCHITECTURE.md sections 11, 18, 27, 28
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from app.db.models import ConfidenceLevel

#: Version of this rubric, persisted with every score so a stored value stays
#: interpretable if the methodology changes
#: (docs/07_AI_ARCHITECTURE.md section 28.6).
RUBRIC_VERSION = "1.0"


class EvidenceTier(str, Enum):
    """Where a supporting finding sits in the evidence hierarchy.

    Mirrors levels 1-3 of docs/07_AI_ARCHITECTURE.md section 11. Levels 4 and
    5 (inference, recommendation) are deliberately absent: they are not
    evidence and cannot be declared as supporting findings.
    """

    DIRECT = "DIRECT"
    DERIVED = "DERIVED"
    HISTORICAL = "HISTORICAL"


#: Points contributed per supporting finding, by tier (section 28.2).
TIER_WEIGHTS: dict[EvidenceTier, int] = {
    EvidenceTier.DIRECT: 18,
    EvidenceTier.DERIVED: 12,
    EvidenceTier.HISTORICAL: 10,
}

BASE_SCORE = 30
EVIDENCE_CAP = 60
MISSING_EVIDENCE_PENALTY = 10
MISSING_EVIDENCE_CAP = 30
CONTRADICTION_PENALTY = 25
CONTRADICTION_CAP = 50

#: Ceiling applied when nothing but historical pattern supports the
#: classification. 69 is the top of MEDIUM, so HIGH becomes unreachable.
HISTORICAL_ONLY_CEILING = 69

#: Lower bounds of the confidence bands (section 27.2).
MEDIUM_THRESHOLD = 40
HIGH_THRESHOLD = 70

#: Tiers that count as first-hand support for a classification. A finding in
#: neither tier leaves the conclusion resting on history alone.
_SUBSTANTIVE_TIERS = frozenset({EvidenceTier.DIRECT, EvidenceTier.DERIVED})


@dataclass(frozen=True, slots=True)
class ConfidenceBreakdown:
    """How a score was reached, component by component.

    Persisted alongside the score so the UI can show the arithmetic rather
    than an unexplained percentage (section 28.5).
    """

    base: int
    evidence_points: int
    evidence_points_capped: int
    missing_evidence_penalty: int
    contradiction_penalty: int
    historical_only_ceiling_applied: bool
    tier_counts: dict[str, int] = field(default_factory=dict)
    missing_evidence_count: int = 0
    contradiction_count: int = 0

    def as_dict(self) -> dict:
        """A JSON-serialisable view, for persistence and API responses."""
        return {
            "base": self.base,
            "evidence_points": self.evidence_points,
            "evidence_points_capped": self.evidence_points_capped,
            "missing_evidence_penalty": self.missing_evidence_penalty,
            "contradiction_penalty": self.contradiction_penalty,
            "historical_only_ceiling_applied": (
                self.historical_only_ceiling_applied
            ),
            "tier_counts": dict(self.tier_counts),
            "missing_evidence_count": self.missing_evidence_count,
            "contradiction_count": self.contradiction_count,
            "rubric_version": RUBRIC_VERSION,
        }


@dataclass(frozen=True, slots=True)
class ConfidenceResult:
    """A derived confidence value and the reasoning behind it."""

    score: int
    level: ConfidenceLevel
    breakdown: ConfidenceBreakdown
    rubric_version: str = RUBRIC_VERSION


def classify_level(score: int) -> ConfidenceLevel:
    """Map a score onto its band.

    Always derived from the score, never supplied independently, so the two
    can never disagree (section 27.2).
    """
    if score >= HIGH_THRESHOLD:
        return ConfidenceLevel.HIGH
    if score >= MEDIUM_THRESHOLD:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


def derive_confidence(
    *,
    supporting_tiers: list[EvidenceTier],
    missing_evidence_count: int,
    contradiction_count: int,
) -> ConfidenceResult:
    """Apply the rubric to a set of declared findings.

    Inputs are counts and tiers, not prose: whatever the model wrote, only
    what it *declared* can move the number.

    Negative counts are rejected rather than silently clamped - a caller
    passing one has a bug, and quietly treating it as zero would hide it.
    """
    if missing_evidence_count < 0 or contradiction_count < 0:
        raise ValueError(
            "Finding counts cannot be negative: "
            f"missing={missing_evidence_count}, "
            f"contradictions={contradiction_count}."
        )

    evidence_points = sum(TIER_WEIGHTS[tier] for tier in supporting_tiers)
    evidence_capped = min(evidence_points, EVIDENCE_CAP)

    missing_penalty = min(
        missing_evidence_count * MISSING_EVIDENCE_PENALTY, MISSING_EVIDENCE_CAP
    )
    contradiction_penalty = min(
        contradiction_count * CONTRADICTION_PENALTY, CONTRADICTION_CAP
    )

    score = BASE_SCORE + evidence_capped - missing_penalty - contradiction_penalty
    score = max(0, min(100, score))

    # History alone cannot establish HIGH confidence. Applied after clamping
    # so it binds on the value that would otherwise be reported.
    has_substantive = any(tier in _SUBSTANTIVE_TIERS for tier in supporting_tiers)
    ceiling_applied = False
    if supporting_tiers and not has_substantive and score > HISTORICAL_ONLY_CEILING:
        score = HISTORICAL_ONLY_CEILING
        ceiling_applied = True

    tier_counts: dict[str, int] = {}
    for tier in supporting_tiers:
        tier_counts[tier.value] = tier_counts.get(tier.value, 0) + 1

    return ConfidenceResult(
        score=score,
        level=classify_level(score),
        breakdown=ConfidenceBreakdown(
            base=BASE_SCORE,
            evidence_points=evidence_points,
            evidence_points_capped=evidence_capped,
            missing_evidence_penalty=missing_penalty,
            contradiction_penalty=contradiction_penalty,
            historical_only_ceiling_applied=ceiling_applied,
            tier_counts=tier_counts,
            missing_evidence_count=missing_evidence_count,
            contradiction_count=contradiction_count,
        ),
    )


def validate_confidence(score: int, level: ConfidenceLevel) -> None:
    """Assert a score/level pair is storable (section 27.5).

    Raises ValueError rather than returning a flag: an unstorable confidence
    value must stop the analysis becoming COMPLETED, never be corrected into
    something plausible.
    """
    if not isinstance(score, int) or isinstance(score, bool):
        raise ValueError(f"Confidence score must be an integer, got {score!r}.")
    if not 0 <= score <= 100:
        raise ValueError(f"Confidence score {score} is outside 0-100.")
    if level is not classify_level(score):
        raise ValueError(
            f"Confidence level {level} does not match the band for score "
            f"{score} ({classify_level(score)})."
        )
