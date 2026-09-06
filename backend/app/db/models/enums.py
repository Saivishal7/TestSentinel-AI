"""Controlled values for the TestSentinel AI domain.

Every value here is a controlled enumeration rather than free text, and each
becomes a native PostgreSQL enum type so the database itself rejects anything
outside the documented set.

Most are enumerated verbatim in the documentation. Where a document names a
field but does not enumerate its values, the docstring says so and records how
the value set was derived - nothing here silently invents product behaviour.

Reference: docs/06_DATA_MODEL.md sections 5.3, 8.2, 10, 11.2, 16, 20.2, 21.2,
                                    23.2, 24.2, 27, 31
           docs/07_AI_ARCHITECTURE.md sections 26, 27
           docs/08_FLAKINESS_ENGINE.md sections 15, 30
           docs/04_USER_WORKFLOWS.md section 17
           docs/09_INGESTION_AND_PARSING.md sections 15, 30
"""

from __future__ import annotations

import enum


class _StrEnum(str, enum.Enum):
    """Base for enums whose stored value equals its name."""

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return self.value


# ---------------------------------------------------------------------------
# Execution and run lifecycle
# ---------------------------------------------------------------------------


class ExecutionStatus(_StrEnum):
    """Normalized outcome of one test execution.

    Enumerated in docs/06_DATA_MODEL.md section 8.2 and
    docs/09_INGESTION_AND_PARSING.md section 15. Only PASS and FAIL are valid
    outcomes for the flakiness calculation (docs/08_FLAKINESS_ENGINE.md
    section 6).
    """

    PASS = "PASS"
    FAIL = "FAIL"
    SKIPPED = "SKIPPED"
    BLOCKED = "BLOCKED"
    ERROR = "ERROR"
    UNKNOWN = "UNKNOWN"


class TestRunStatus(_StrEnum):
    """Lifecycle of an ingested test run.

    Enumerated in docs/06_DATA_MODEL.md section 5.3.
    """

    INGESTED = "INGESTED"
    PARSING = "PARSING"
    PARSED = "PARSED"
    ANALYSIS_PENDING = "ANALYSIS_PENDING"
    ANALYZING = "ANALYZING"
    COMPLETED = "COMPLETED"
    PARTIALLY_ANALYZED = "PARTIALLY_ANALYZED"
    FAILED = "FAILED"


class IngestionStatus(_StrEnum):
    """Progress of the ingestion pipeline for a run.

    Enumerated in docs/09_INGESTION_AND_PARSING.md section 30 and
    docs/10_API_SPECIFICATION.md section 13.
    """

    UPLOADED = "UPLOADED"
    VALIDATING = "VALIDATING"
    PARSING = "PARSING"
    NORMALIZING = "NORMALIZING"
    PERSISTING = "PERSISTING"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    UNSUPPORTED = "UNSUPPORTED"


class AnalysisStatus(_StrEnum):
    """Whether AI triage has been performed for a run or a failure.

    DERIVED: docs/06_DATA_MODEL.md sections 5.2 and 9.2 name an
    `analysis_status` field but do not enumerate its values. These are the
    minimal set implied by the documented run states ANALYSIS_PENDING,
    ANALYZING, PARTIALLY_ANALYZED, COMPLETED and FAILED (section 5.3).
    """

    NOT_ANALYZED = "NOT_ANALYZED"
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"


# ---------------------------------------------------------------------------
# Failure classification
# ---------------------------------------------------------------------------


class FailureClassification(_StrEnum):
    """The four required categories plus the uncertainty outcome.

    Enumerated in docs/06_DATA_MODEL.md section 10 and
    docs/07_AI_ARCHITECTURE.md section 26. NEEDS_HUMAN_REVIEW is a legitimate
    result, not a failure of the system.
    """

    GENUINE_FUNCTIONAL_DEFECT = "GENUINE_FUNCTIONAL_DEFECT"
    FLAKY_UNSTABLE_TEST = "FLAKY_UNSTABLE_TEST"
    ENVIRONMENT_DATA_ISSUE = "ENVIRONMENT_DATA_ISSUE"
    TEST_SCRIPT_ISSUE = "TEST_SCRIPT_ISSUE"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class FailureType(_StrEnum):
    """A failure's current effective classification.

    Identical to FailureClassification plus UNCLASSIFIED, the state before any
    analysis has run (docs/06_DATA_MODEL.md section 9.2). An AI analysis can
    never produce UNCLASSIFIED, which is why this is a separate controlled set.
    """

    UNCLASSIFIED = "UNCLASSIFIED"
    GENUINE_FUNCTIONAL_DEFECT = "GENUINE_FUNCTIONAL_DEFECT"
    FLAKY_UNSTABLE_TEST = "FLAKY_UNSTABLE_TEST"
    ENVIRONMENT_DATA_ISSUE = "ENVIRONMENT_DATA_ISSUE"
    TEST_SCRIPT_ISSUE = "TEST_SCRIPT_ISSUE"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class FailureStatus(_StrEnum):
    """Where a failure sits in the investigation workflow.

    Taken from the state model in docs/04_USER_WORKFLOWS.md section 17. Not
    every failure passes through every state.
    """

    INGESTED = "INGESTED"
    PARSED = "PARSED"
    ANALYSIS_PENDING = "ANALYSIS_PENDING"
    ANALYZED = "ANALYZED"
    CLASSIFIED = "CLASSIFIED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    RESOLVED = "RESOLVED"
    OVERRIDDEN = "OVERRIDDEN"
    ACTION_PENDING = "ACTION_PENDING"
    ACTIONED = "ACTIONED"


class PriorityLevel(_StrEnum):
    """Severity / priority ranking.

    DERIVED: docs/06_DATA_MODEL.md sections 9.2 and 20.2 name `severity` and
    `priority` without enumerating them. These four levels match the severity
    vocabulary in docs/13_TESTING_AND_ACCEPTANCE.md section 84. Always
    optional - set only where the source or analysis actually supports it.
    """

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------


class EvidenceType(_StrEnum):
    """Kind of evidence attached to an execution or failure.

    Enumerated in docs/06_DATA_MODEL.md section 11.2.
    """

    ERROR_MESSAGE = "ERROR_MESSAGE"
    LOG = "LOG"
    STACK_TRACE = "STACK_TRACE"
    SCREENSHOT = "SCREENSHOT"
    TEST_METADATA = "TEST_METADATA"
    ENVIRONMENT_METADATA = "ENVIRONMENT_METADATA"
    HTTP_RESPONSE = "HTTP_RESPONSE"
    ASSERTION_RESULT = "ASSERTION_RESULT"
    LOCATOR_ERROR = "LOCATOR_ERROR"
    TIMEOUT = "TIMEOUT"
    EXECUTION_METADATA = "EXECUTION_METADATA"
    HISTORICAL_RESULT = "HISTORICAL_RESULT"
    OTHER = "OTHER"


# ---------------------------------------------------------------------------
# AI analysis
# ---------------------------------------------------------------------------


class AIAnalysisStatus(_StrEnum):
    """Lifecycle of one AI analysis attempt.

    Enumerated in docs/06_DATA_MODEL.md section 16. A FAILED or INVALID_OUTPUT
    analysis must never be treated as a completed classification.
    """

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    INVALID_OUTPUT = "INVALID_OUTPUT"
    CANCELLED = "CANCELLED"


class ConfidenceLevel(_StrEnum):
    """Coarse confidence band for an AI classification.

    Enumerated in docs/07_AI_ARCHITECTURE.md section 27. How a score maps onto
    a level is the confidence methodology, which that document explicitly
    defers; this phase provides storage only.
    """

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class RecommendationType(_StrEnum):
    """Action recommended by the system.

    Enumerated in docs/06_DATA_MODEL.md section 20.2.
    """

    REVIEW_JIRA_DRAFT = "REVIEW_JIRA_DRAFT"
    QUARANTINE_REVIEW = "QUARANTINE_REVIEW"
    INVESTIGATE_ENVIRONMENT = "INVESTIGATE_ENVIRONMENT"
    INVESTIGATE_TEST_DATA = "INVESTIGATE_TEST_DATA"
    REVIEW_TEST_SCRIPT = "REVIEW_TEST_SCRIPT"
    COLLECT_ADDITIONAL_EVIDENCE = "COLLECT_ADDITIONAL_EVIDENCE"
    HUMAN_INVESTIGATION = "HUMAN_INVESTIGATION"


class RecommendationStatus(_StrEnum):
    """Whether a recommendation has been acted on.

    DERIVED: docs/06_DATA_MODEL.md section 20.2 names `status` without
    enumerating it. This is the minimal set needed to honour the documented
    rule that a recommendation is not the same as a completed action.
    """

    OPEN = "OPEN"
    ACTIONED = "ACTIONED"
    DISMISSED = "DISMISSED"


# ---------------------------------------------------------------------------
# Human decisions
# ---------------------------------------------------------------------------


class HumanReviewDecision(_StrEnum):
    """A reviewer decision about an AI analysis.

    Enumerated in docs/06_DATA_MODEL.md section 21.2 and
    docs/10_API_SPECIFICATION.md section 27.
    """

    ACCEPT = "ACCEPT"
    OVERRIDE = "OVERRIDE"
    REJECT = "REJECT"
    NEEDS_MORE_INVESTIGATION = "NEEDS_MORE_INVESTIGATION"


class HumanFeedbackType(_StrEnum):
    """Whether an AI classification was judged correct.

    Enumerated in docs/06_DATA_MODEL.md section 23.2.
    """

    CORRECT = "CORRECT"
    INCORRECT = "INCORRECT"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class QuarantineReviewStatus(_StrEnum):
    """State of a quarantine recommendation.

    Enumerated in docs/06_DATA_MODEL.md section 24.2. RECOMMENDED and ACCEPTED
    are deliberately distinct: accepting a recommendation is a human decision
    and still does not disable the test (section 25).
    """

    RECOMMENDED = "RECOMMENDED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    REVIEWED = "REVIEWED"


# ---------------------------------------------------------------------------
# Flakiness
# ---------------------------------------------------------------------------


class FlakinessLevel(_StrEnum):
    """Banding of a computed flakiness score.

    Enumerated in docs/08_FLAKINESS_ENGINE.md section 30. The score thresholds
    that select a level - including the boundary between STABLE and LOW, which
    the documentation leaves open - belong to the flakiness engine in Phase 6.
    """

    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    STABLE = "STABLE"
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class FlakinessTrend(_StrEnum):
    """Direction of change in stability across comparable windows.

    Enumerated in docs/08_FLAKINESS_ENGINE.md section 15.
    """

    IMPROVING = "IMPROVING"
    STABLE = "STABLE"
    WORSENING = "WORSENING"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


# ---------------------------------------------------------------------------
# Failure patterns
# ---------------------------------------------------------------------------


class FailureClusterStatus(_StrEnum):
    """Whether a cluster is still being tracked.

    DERIVED: docs/06_DATA_MODEL.md section 14.2 names `status` without
    enumerating it.
    """

    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


# ---------------------------------------------------------------------------
# Jira and integrations
# ---------------------------------------------------------------------------


class JiraDraftStatus(_StrEnum):
    """Lifecycle of a Jira defect draft.

    Enumerated in docs/06_DATA_MODEL.md section 27. SUBMITTING is added from
    the state model in docs/12_JIRA INTEGRATION.md section 59, where it guards
    against duplicate submission during a retry.

    Note: section 59 of the Jira document calls the post-creation state
    CREATED, while section 27 of the data model calls it SUBMITTED. The data
    model is the higher authority, so SUBMITTED is used.
    """

    DRAFT = "DRAFT"
    UNDER_REVIEW = "UNDER_REVIEW"
    EDITED = "EDITED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUBMITTING = "SUBMITTING"
    SUBMITTED = "SUBMITTED"
    FAILED_SUBMISSION = "FAILED_SUBMISSION"


class IntegrationType(_StrEnum):
    """External systems TestSentinel AI can integrate with.

    Enumerated in docs/06_DATA_MODEL.md section 30.1 and
    docs/11_FRONTEND_UI.md section 44.
    """

    JIRA = "JIRA"
    JENKINS = "JENKINS"
    AZURE_DEVOPS = "AZURE_DEVOPS"


class IntegrationStatus(_StrEnum):
    """Verified state of an external integration.

    Enumerated in docs/06_DATA_MODEL.md section 31. CONNECTED may only be
    stored after a real connection check has succeeded.
    """

    CONNECTED = "CONNECTED"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    DISCONNECTED = "DISCONNECTED"
    ERROR = "ERROR"


# ---------------------------------------------------------------------------
# Derived filter vocabularies
# ---------------------------------------------------------------------------
#
# docs/10_API_SPECIFICATION.md section 16.1 and docs/11_FRONTEND_UI.md section
# 18 both require `review_status` and `jira_status` as failure-list filters,
# but neither document enumerates their values. The two sets below are
# DERIVED: each is the documented state enum for the underlying record, plus
# one explicit value for "no such record exists". No new state is invented -
# a failure either has a standing review/draft, whose documented state is the
# filter value, or it has none, which is itself the most useful thing to
# filter on.


class ReviewStatusFilter(_StrEnum):
    """Whether a failure has a standing human decision, and which.

    DERIVED from HumanReviewDecision (docs/06 section 21.2). NOT_REVIEWED
    covers a failure with no HumanReview row at all; the remaining values
    match the decision on the review that currently stands, which is the most
    recent one (docs/06 section 55).
    """

    NOT_REVIEWED = "NOT_REVIEWED"
    ACCEPT = "ACCEPT"
    OVERRIDE = "OVERRIDE"
    REJECT = "REJECT"
    NEEDS_MORE_INVESTIGATION = "NEEDS_MORE_INVESTIGATION"


class JiraStatusFilter(_StrEnum):
    """Where a failure stands in the Jira defect workflow.

    DERIVED from JiraDraftStatus (docs/06 section 27, docs/12 section 59).
    NOT_DRAFTED covers a failure for which no draft was ever created. The
    remaining values are the draft's own documented states, so a failure is
    only ever reported as SUBMITTED where a draft actually reached that state
    against a confirmed Jira response.
    """

    NOT_DRAFTED = "NOT_DRAFTED"
    DRAFT = "DRAFT"
    UNDER_REVIEW = "UNDER_REVIEW"
    EDITED = "EDITED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUBMITTING = "SUBMITTING"
    SUBMITTED = "SUBMITTED"
    FAILED_SUBMISSION = "FAILED_SUBMISSION"
