"""Analytics response schemas.

Two conventions run through every model here, and both exist so the frontend
can tell "measured zero" apart from "not measurable":

  - A COUNT is an int. Zero failures means zero.
  - A RATE is ``Decimal | None``. It is null when the denominator is zero,
    because a pass rate over no executions is not 0% — it does not exist
    (docs/10_API_SPECIFICATION.md section 65; Phase 12 brief "empty data").

Rates are expressed on a 0–100 scale, matching every other rate the API
already returns (``HistoricalStatistics.pass_rate``, ``FlakinessResult``), so
the frontend never has to know which endpoint uses which scale.

Reference: docs/10_API_SPECIFICATION.md sections 44, 45, 46, 47
           docs/02_REQUIREMENTS.md FR-035..FR-040
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.db.models.enums import (
    FailureClassification,
    FlakinessLevel,
)
from app.schemas.resources import TestSuiteSummary

# --------------------------------------------------------------------- #
# Shared                                                                #
# --------------------------------------------------------------------- #


class AnalyticsScope(BaseModel):
    """What the numbers on this response actually cover.

    Always returned, so a figure is never read out of context: a dashboard
    scoped to one suite and a window is not the same as an all-time total,
    and the response says which it is.
    """

    is_demo_data: bool = Field(
        description="True when these figures cover seeded demonstration data."
    )
    date_from: datetime | None = None
    date_to: datetime | None = None
    suite_id: uuid.UUID | None = None


class ExecutionSummary(BaseModel):
    """Outcome counts, and the rates derived from them."""

    total_executions: int
    passed: int
    failed: int
    skipped: int
    other: int
    valid_executions: int = Field(
        description="PASS + FAIL. The denominator for both rates below."
    )
    pass_rate: Decimal | None = Field(
        default=None,
        description="Percentage 0-100, or null when no valid execution exists.",
    )
    failure_rate: Decimal | None = Field(
        default=None,
        description="Percentage 0-100, or null when no valid execution exists.",
    )


class ClassificationCount(BaseModel):
    """One bucket of the classification distribution."""

    classification: FailureClassification | None = Field(
        default=None,
        description="Null means the failure has no classification on record yet.",
    )
    total: int
    human_decided: int = Field(
        description="How many of these were decided by a person, not the AI."
    )


class ClassificationDistribution(BaseModel):
    """Failures by effective classification (docs/02 FR-036)."""

    total_failures: int
    unclassified: int = Field(
        description="Failures with neither a human decision nor an AI classification."
    )
    counts: list[ClassificationCount] = Field(default_factory=list)
    source_note: str = Field(
        default=(
            "Each failure is counted under the classification that currently "
            "stands: the human decision where one has been recorded, otherwise "
            "the current AI analysis."
        )
    )


class BacklogSummary(BaseModel):
    """Work waiting on a person."""

    failures_awaiting_analysis: int
    analyses_failed: int
    failures_awaiting_review: int
    quarantine_open: int
    jira_drafts_open: int
    jira_drafts_failed_submission: int
    jira_issues_created: int


class FlakinessLevelCount(BaseModel):
    level: FlakinessLevel
    total: int


class FlakinessSummary(BaseModel):
    """Counts over the persisted flakiness results. Never recomputed here."""

    assessed_tests: int
    attention_tests: int = Field(
        description="Tests at HIGH or CRITICAL flakiness."
    )
    by_level: list[FlakinessLevelCount] = Field(default_factory=list)
    source_note: str = Field(
        default=(
            "Produced by the flakiness engine and read as stored. Analytics "
            "does not recalculate a flakiness score."
        )
    )


class PatternSummary(BaseModel):
    signature_count: int
    cluster_count: int
    recurring_signature_count: int = Field(
        description="Signatures seen more than once."
    )
    similarity_note: str = Field(
        default=(
            "Signatures and clusters group failures that look alike. That is a "
            "potential common failure pattern, not a confirmed shared cause."
        )
    )


class AnalysisCoverageSummary(BaseModel):
    """How much of the failure population has been assessed and reviewed."""

    failures_total: int
    failures_analysed: int
    analysis_coverage_rate: Decimal | None = Field(
        default=None,
        description="Percentage 0-100, or null when there are no failures.",
    )
    analyses_completed: int
    reviews_recorded: int
    human_agreed: int
    human_overrode: int
    agreement_rate: Decimal | None = Field(
        default=None,
        description=(
            "Percentage of reviews that accepted the AI assessment, or null "
            "when no review has been recorded."
        ),
    )


# --------------------------------------------------------------------- #
# Dashboard                                                             #
# --------------------------------------------------------------------- #


class DashboardResponse(BaseModel):
    """The dashboard payload (docs/10 section 44, docs/02 FR-035)."""

    scope: AnalyticsScope
    generated_at: datetime
    total_runs: int
    executions: ExecutionSummary
    total_failures: int
    classifications: ClassificationDistribution
    backlog: BacklogSummary
    flakiness: FlakinessSummary
    patterns: PatternSummary
    coverage: AnalysisCoverageSummary


# --------------------------------------------------------------------- #
# Trends                                                                #
# --------------------------------------------------------------------- #


class TrendPointResponse(BaseModel):
    """One period that actually contains observations."""

    period_start: datetime
    runs: int
    executions: int
    passed: int
    failed: int
    skipped: int
    failures: int
    pass_rate: Decimal | None = None
    failure_rate: Decimal | None = None


class ClassificationTrendPoint(BaseModel):
    period_start: datetime
    counts: list[ClassificationCount] = Field(default_factory=list)


class TrendResponse(BaseModel):
    """Time series over observed periods only.

    Periods in which nothing ran are ABSENT, not zero-filled: a gap means no
    tests ran, and a zero would assert that they ran and all passed.
    """

    scope: AnalyticsScope
    granularity: str
    points: list[TrendPointResponse] = Field(default_factory=list)
    classification_points: list[ClassificationTrendPoint] = Field(default_factory=list)
    gap_note: str = Field(
        default=(
            "Only periods containing recorded executions are returned. A "
            "missing period means nothing ran then; it is not a zero."
        )
    )


# --------------------------------------------------------------------- #
# Suites                                                                #
# --------------------------------------------------------------------- #


class SuiteListItem(BaseModel):
    suite: TestSuiteSummary
    test_count: int


class SuiteHealthResponse(BaseModel):
    """Suite-level health (docs/10 section 45, docs/02 FR-038).

    Note the absence of a composite health score. docs/03 section 17.3,
    docs/00 section 13 and docs/10 section 45 all permit one ONLY if the
    scoring formula is explicitly documented, and no document defines one.
    Inventing a weighting would create product behaviour the specification
    does not sanction, so the components are reported and the reader draws
    the conclusion.
    """

    scope: AnalyticsScope
    suite: TestSuiteSummary
    generated_at: datetime
    total_tests: int
    executions: ExecutionSummary
    total_failures: int
    classifications: ClassificationDistribution
    flakiness: FlakinessSummary
    tests_requiring_review: int
    trend: list[TrendPointResponse] = Field(default_factory=list)
    health_score: None = Field(
        default=None,
        description=(
            "Always null. A composite score is permitted only where the "
            "scoring formula is documented (docs/03 section 17.3); none is, "
            "so none is invented."
        ),
    )
    health_score_note: str = Field(
        default=(
            "No composite health score is published: the product "
            "specification permits one only when its formula is documented, "
            "and no formula is defined. The component metrics above are the "
            "documented suite health information."
        )
    )


# --------------------------------------------------------------------- #
# Run comparison                                                        #
# --------------------------------------------------------------------- #


class RunComparisonSide(BaseModel):
    run_id: uuid.UUID
    name: str | None = None
    started_at: datetime | None = None
    executions: ExecutionSummary


class RunComparisonResponse(BaseModel):
    """Two runs, compared (docs/10 section 46)."""

    run_a: RunComparisonSide
    run_b: RunComparisonSide
    total_test_change: int
    new_failures: list[uuid.UUID] = Field(
        default_factory=list,
        description="Test cases that failed in run B but not in run A.",
    )
    resolved_failures: list[uuid.UUID] = Field(
        default_factory=list,
        description="Test cases that failed in run A but pass in run B.",
    )
    still_failing: list[uuid.UUID] = Field(default_factory=list)
    new_failure_signature_ids: list[uuid.UUID] = Field(default_factory=list)
    pass_rate_change: Decimal | None = None
    failure_rate_change: Decimal | None = None


# --------------------------------------------------------------------- #
# Search                                                                #
# --------------------------------------------------------------------- #


class SearchResult(BaseModel):
    """One matched record, with everything needed to link straight to it."""

    resource_type: str
    id: uuid.UUID
    title: str
    subtitle: str | None = None
    matched_on: str


class SearchResponse(BaseModel):
    query: str
    total: int
    results: list[SearchResult] = Field(default_factory=list)
    searched_types: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------- #
# Evidence                                                              #
# --------------------------------------------------------------------- #


class EvidenceItem(BaseModel):
    """One evidence record.

    ``content`` carries the stored text when there is any and it is within
    the inline limit. It is never synthesised: an evidence record with no
    stored content reports ``has_content: false`` and a null body, and the UI
    says so rather than showing an empty box that looks like empty output.
    """

    id: uuid.UUID
    evidence_type: str
    source: str | None = None
    is_available: bool
    has_content: bool
    content: str | None = None
    content_truncated: bool = False
    content_size_bytes: int | None = None
    mime_type: str | None = None
    has_file_reference: bool
    #: Whether the referenced artifact can actually be served right now.
    artifact_retrievable: bool = False
    collected_at: datetime | None = None


class EvidenceGroup(BaseModel):
    """Evidence of one type, grouped as docs/10 section 18 requires."""

    evidence_type: str
    label: str
    items: list[EvidenceItem] = Field(default_factory=list)


class FailureEvidenceResponse(BaseModel):
    failure_id: uuid.UUID
    total: int
    groups: list[EvidenceGroup] = Field(default_factory=list)
    provenance_note: str = Field(
        default=(
            "Everything here is recorded output from the test run. It is "
            "source evidence, never AI interpretation, and no analysis or "
            "review modifies it."
        )
    )
