"""Provider-agnostic types exchanged across the AI boundary.

Everything above the provider adapters speaks in these dataclasses. No
service, repository or route ever sees an Anthropic or OpenAI object, which
is what lets the configured provider change without touching the application
(docs/07_AI_ARCHITECTURE.md sections 5, 6; docs/05 section 4.7).

Two directions:

* :class:`AnalysisContext` and below - what the application gives the model.
  Assembled from persisted rows only.
* :class:`ModelFindings` and below - what the model declared, after strict
  validation. Deliberately contains **no confidence value**: the score is the
  application's to derive (section 27.3).

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 9, 10, 25, 27
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from app.ai.confidence import EvidenceTier
from app.db.models import FailureClassification, RecommendationType

# ---------------------------------------------------------------------------
# Input: what the application supplies
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    """One stored artifact offered to the model.

    ``evidence_id`` is a real database identifier. The model may cite only
    identifiers that appear here, which is how a cited artifact is guaranteed
    to exist (docs/07 section 30).

    ``content`` may have been truncated for context control; ``truncated``
    records that, and the stored artifact is never altered
    (docs/07 sections 12, 13).
    """

    evidence_id: uuid.UUID
    evidence_type: str
    tier: EvidenceTier
    content: str | None = None
    source: str | None = None
    is_available: bool = True
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class FlakinessContext:
    """Authoritative flakiness values from the Phase 6 engine.

    These are inputs. The model may interpret them in prose but must never
    recompute or contradict them (docs/08 sections 47, 48).
    """

    flakiness_score: Decimal | None
    flakiness_level: str
    failure_rate: Decimal | None
    transition_count: int
    possible_transitions: int
    total_valid_executions: int
    passed_executions: int
    failed_executions: int
    recent_flakiness_score: Decimal | None
    trend: str
    calculation_version: str

    def as_dict(self) -> dict:
        """JSON-serialisable snapshot, for persistence and prompting."""
        return {
            "flakiness_score": (
                str(self.flakiness_score)
                if self.flakiness_score is not None
                else None
            ),
            "flakiness_level": self.flakiness_level,
            "failure_rate": (
                str(self.failure_rate) if self.failure_rate is not None else None
            ),
            "transition_count": self.transition_count,
            "possible_transitions": self.possible_transitions,
            "total_valid_executions": self.total_valid_executions,
            "passed_executions": self.passed_executions,
            "failed_executions": self.failed_executions,
            "recent_flakiness_score": (
                str(self.recent_flakiness_score)
                if self.recent_flakiness_score is not None
                else None
            ),
            "trend": self.trend,
            "calculation_version": self.calculation_version,
        }


@dataclass(frozen=True, slots=True)
class HistoricalContext:
    """Persisted execution history relevant to this failure.

    Bounded by the historical intelligence layer before it reaches here; the
    model never receives an unbounded dump (docs/07 sections 16, 17, 64).
    """

    total_executions: int
    total_valid_executions: int
    passed: int
    failed: int
    errored: int
    skipped: int
    pass_rate: float | None
    failure_rate: float | None
    recent_sequence: list[str] = field(default_factory=list)
    consecutive_failures: int = 0
    consecutive_passes: int = 0
    previous_failure_summaries: list[dict] = field(default_factory=list)
    environment_summaries: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "total_executions": self.total_executions,
            "total_valid_executions": self.total_valid_executions,
            "passed": self.passed,
            "failed": self.failed,
            "errored": self.errored,
            "skipped": self.skipped,
            "pass_rate": self.pass_rate,
            "failure_rate": self.failure_rate,
            "recent_sequence": list(self.recent_sequence),
            "consecutive_failures": self.consecutive_failures,
            "consecutive_passes": self.consecutive_passes,
            "previous_failure_count": len(self.previous_failure_summaries),
        }


@dataclass(frozen=True, slots=True)
class AnalysisContext:
    """Everything the model is given about one failure.

    Assembled entirely from persisted rows. Nothing here is invented, and
    absent information is represented as absent rather than filled in
    (docs/07 sections 9, 14).
    """

    failure_id: uuid.UUID
    test_case_name: str
    test_case_id: uuid.UUID
    suite_name: str | None
    framework: str
    source_format: str
    run_name: str | None
    run_id: uuid.UUID
    executed_at: datetime
    execution_status: str
    duration_ms: int | None

    raw_error_message: str | None
    normalized_error_message: str | None
    exception_type: str | None
    stack_trace: str | None

    environment: dict | None
    evidence: list[EvidenceItem] = field(default_factory=list)
    historical: HistoricalContext | None = None
    flakiness: FlakinessContext | None = None
    failure_signature: dict | None = None

    def evidence_ids(self) -> set[uuid.UUID]:
        """Identifiers the model is permitted to cite."""
        return {item.evidence_id for item in self.evidence}

    def tier_for(self, evidence_id: uuid.UUID) -> EvidenceTier | None:
        """The tier of a supplied artifact, or None if it was not supplied."""
        for item in self.evidence:
            if item.evidence_id == evidence_id:
                return item.tier
        return None

    def snapshot(self) -> dict:
        """The authoritative values handed to the model, for persistence.

        Recorded so a stored analysis can always be checked against the
        numbers it was actually given - in particular the flakiness values,
        which the model must not have altered (docs/08 section 48).
        """
        return {
            "evidence_ids": [str(item.evidence_id) for item in self.evidence],
            "evidence_tiers": {
                str(item.evidence_id): item.tier.value for item in self.evidence
            },
            "flakiness": self.flakiness.as_dict() if self.flakiness else None,
            "historical": self.historical.as_dict() if self.historical else None,
            "environment": self.environment,
            "framework": self.framework,
            "source_format": self.source_format,
        }


# ---------------------------------------------------------------------------
# Output: what the model declared
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SupportingFinding:
    """One piece of evidence the model says supports its classification.

    ``evidence_id`` must match an artifact that was supplied. ``tier`` is
    resolved by the application from its own records, not taken from the
    model, so the model cannot inflate its own confidence by claiming a
    stronger tier.
    """

    evidence_id: uuid.UUID
    tier: EvidenceTier
    evidence_type: str
    reason: str

    def as_dict(self) -> dict:
        return {
            "evidence_id": str(self.evidence_id),
            "tier": self.tier.value,
            "evidence_type": self.evidence_type,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class MissingEvidenceFinding:
    """Something the model says it needed and did not have."""

    kind: str
    reason: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "reason": self.reason}


@dataclass(frozen=True, slots=True)
class ContradictionFinding:
    """Two pieces of evidence the model says point different ways."""

    description: str

    def as_dict(self) -> dict:
        return {"description": self.description}


@dataclass(frozen=True, slots=True)
class ModelFindings:
    """A validated model response.

    Carries no confidence score and no confidence level - by construction,
    not by omission. The application derives both from the findings here
    (docs/07 section 27.3).
    """

    classification: FailureClassification
    summary: str
    explanation: str
    recommended_action: RecommendationType
    supporting_evidence: list[SupportingFinding] = field(default_factory=list)
    missing_evidence: list[MissingEvidenceFinding] = field(default_factory=list)
    contradictions: list[ContradictionFinding] = field(default_factory=list)
    historical_context_summary: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    """Raw text from a provider plus the metadata worth recording."""

    text: str
    provider: str
    model: str


@dataclass(frozen=True, slots=True)
class ProviderRequest:
    """A provider-agnostic completion request."""

    system_prompt: str
    user_content: str
    max_output_tokens: int
    timeout_seconds: float
    #: JSON Schema the response must conform to, for providers that can
    #: constrain their output to one. It removes malformed JSON as a failure
    #: mode; it does NOT replace validation - ``schema.parse_model_output``
    #: still checks every field, every evidence citation and every enum,
    #: because the application never trusts provider output as state
    #: (docs/07 section 43; docs/16 section 18). Adapters that cannot apply
    #: a schema ignore it.
    response_schema: dict | None = None
