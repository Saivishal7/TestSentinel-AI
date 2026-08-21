"""API response schemas for the resources Phase 3 exposes.

Each schema lists its fields explicitly. Nothing is serialised by reflecting
over an ORM object, so a column added to the database never leaks into an API
response by accident (docs/10_API_SPECIFICATION.md section 57).

Two conventions that carry product meaning rather than being cosmetic:

* ``is_demo_data`` appears on every resource, so a client can never mistake
  seeded demonstration data for real test results
  (docs/06_DATA_MODEL.md section 41).
* Source fields and derived fields are grouped and labelled separately, so the
  provenance of a value stays visible in the API, not just in the database
  (docs/10_API_SPECIFICATION.md section 58).

Reference: docs/10_API_SPECIFICATION.md sections 8, 9, 10, 14, 15, 16, 17
           docs/11_FRONTEND_UI.md sections 12, 13, 17, 29, 35
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from app.db.models.enums import (
    AnalysisStatus,
    ExecutionStatus,
    FailureStatus,
    FailureType,
    IngestionStatus,
    PriorityLevel,
    TestRunStatus,
)
from app.schemas.common import ApiModel

# ---------------------------------------------------------------------------
# Nested summaries
#
# Small, embeddable views used to give a resource its context without forcing
# the frontend to make follow-up requests for a name.
# ---------------------------------------------------------------------------


class TestSuiteSummary(ApiModel):
    """Enough of a suite to label and link to it."""

    id: uuid.UUID
    name: str
    framework: str


class EnvironmentSummary(ApiModel):
    """Enough of an environment to label it. Absent values stay null."""

    id: uuid.UUID
    name: str
    environment_type: str | None = None
    browser: str | None = None
    os: str | None = None


class TestCaseSummary(ApiModel):
    """Enough of a test case to label and link to it."""

    id: uuid.UUID
    name: str
    framework: str
    suite_id: uuid.UUID | None = None


class TestRunSummary(ApiModel):
    """Enough of a run to label and link to it."""

    id: uuid.UUID
    name: str | None = None
    external_run_id: str | None = None
    framework: str
    started_at: datetime | None = None


# ---------------------------------------------------------------------------
# Test runs
# ---------------------------------------------------------------------------


class TestRunListItem(ApiModel):
    """A row in the Test Runs table (docs/11_FRONTEND_UI.md section 12)."""

    id: uuid.UUID
    name: str | None = None
    external_run_id: str | None = None
    framework: str
    source_format: str
    status: TestRunStatus
    analysis_status: AnalysisStatus
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None

    total_tests: int
    passed_tests: int
    failed_tests: int
    skipped_tests: int

    suite: TestSuiteSummary | None = None
    is_demo_data: bool
    created_at: datetime


class TestRunDetail(TestRunListItem):
    """Full run view, including ingestion provenance.

    Provenance answers "how did this data get here?"
    (docs/09_INGESTION_AND_PARSING.md section 51). The storage reference itself
    is deliberately not exposed - only the original file name - so internal
    artifact paths stay server-side.
    """

    ingestion_status: IngestionStatus
    source_file_name: str | None = None
    parser_version: str | None = None
    ingested_at: datetime | None = None
    ingestion_error: str | None = None
    environment: EnvironmentSummary | None = None
    updated_at: datetime


# ---------------------------------------------------------------------------
# Test executions
# ---------------------------------------------------------------------------


class TestExecutionListItem(ApiModel):
    """One execution, as shown in a run's execution list or a test timeline.

    ``executed_at`` is the normalized ordering timestamp the backend sorts by;
    ``started_at`` is what the source reported and may be absent.
    """

    id: uuid.UUID
    test_run_id: uuid.UUID
    test_case_id: uuid.UUID
    status: ExecutionStatus
    executed_at: datetime
    sequence_index: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    has_failure: bool = Field(
        description="Whether a Failure record exists for this execution."
    )
    test_case: TestCaseSummary | None = None
    test_run: TestRunSummary | None = None
    is_demo_data: bool


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------


class TestCaseListItem(ApiModel):
    """A test case in a list view."""

    id: uuid.UUID
    stable_test_identifier: str
    name: str
    framework: str
    automation_type: str | None = None
    suite: TestSuiteSummary | None = None
    is_demo_data: bool
    created_at: datetime


class TestCaseExecutionCounts(ApiModel):
    """Execution tallies and rates computed from persisted TestExecution rows.

    Every documented execution status is reported individually, and the six
    of them account for ``total_executions`` exactly.

    ``total_valid_executions`` is PASS + FAIL, the denominator both rates use
    (docs/08_FLAKINESS_ENGINE.md sections 6, 19). A rate is null rather than
    0.0 when there are no valid executions: unknown and zero are different
    facts.

    These are simple counts over source data. They are NOT flakiness: the
    flakiness score, level and trend are produced by the flakiness engine in
    Phase 6 and are absent here rather than approximated
    (docs/08_FLAKINESS_ENGINE.md section 47).
    """

    total_executions: int
    total_valid_executions: int
    passed: int
    failed: int
    skipped: int
    blocked: int
    errored: int
    unknown: int
    pass_rate: float | None = None
    failure_rate: float | None = None


class TestCaseDetail(TestCaseListItem):
    """Full test case view."""

    test_path: str | None = None
    test_class: str | None = None
    test_method: str | None = None
    description: str | None = None
    execution_counts: TestCaseExecutionCounts
    updated_at: datetime


# ---------------------------------------------------------------------------
# Failures
# ---------------------------------------------------------------------------


class FailureListItem(ApiModel):
    """A failure in the triage list (docs/11_FRONTEND_UI.md section 17).

    ``failure_type`` is the current effective classification. Until a failure
    has been analysed it is UNCLASSIFIED - the API never presents an
    unanalysed failure as though it had been triaged.
    """

    id: uuid.UUID
    test_execution_id: uuid.UUID
    failure_type: FailureType
    failure_status: FailureStatus
    analysis_status: AnalysisStatus
    severity: PriorityLevel | None = None
    exception_type: str | None = None
    failure_timestamp: datetime | None = None
    test_case: TestCaseSummary | None = None
    test_run: TestRunSummary | None = None
    is_demo_data: bool
    created_at: datetime


class FailureDetail(FailureListItem):
    """Full failure view.

    Source and derived error text are separate fields on purpose. Merging them
    would lose the provenance the product depends on
    (docs/10_API_SPECIFICATION.md section 58).

    AI analysis, evidence, historical context, signature, cluster, review and
    Jira sections are added by the phases that implement them; they are absent
    here rather than stubbed with empty placeholders.
    """

    # SOURCE - exactly what the test system reported.
    raw_error_message: str | None = None
    stack_trace: str | None = None

    # DERIVED - produced by normalization, not by the test system.
    normalized_error_message: str | None = None
    failure_signature_id: uuid.UUID | None = None
    failure_cluster_id: uuid.UUID | None = None

    test_execution: TestExecutionListItem | None = None
    updated_at: datetime
