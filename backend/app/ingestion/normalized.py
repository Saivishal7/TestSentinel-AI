"""The normalized representation every parser produces.

This is the contract that decouples the rest of TestSentinel AI from source
formats. A parser's only job is to turn its format into these objects;
everything downstream - persistence, historical intelligence, flakiness, AI -
reads only from here and never branches on the originating format
(docs/09_INGESTION_AND_PARSING.md sections 10, 38, 39;
 docs/16_CLAUDE_DEVELOPMENT_RULES.md section 32).

Plain dataclasses rather than ORM objects or Pydantic models: parsing must be
able to run and be tested with no database and no HTTP layer involved.

Absence is represented as ``None``. A parser that cannot find a value leaves it
unset - it never substitutes a placeholder
(docs/06_DATA_MODEL.md sections 37, 51).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.db.models.enums import EvidenceType, ExecutionStatus


@dataclass(slots=True)
class NormalizedEvidence:
    """One artifact a parser actually found in the report.

    Created only when the underlying evidence exists. Nothing here is ever
    synthesised to fill a gap.
    """

    evidence_type: EvidenceType
    #: Where in the source this came from, e.g. "testcase/failure/@message".
    source: str | None = None
    content: str | None = None
    #: Reference to an external artifact the report pointed at, such as a
    #: screenshot path. The parser records the reference; it does not read or
    #: fetch the artifact.
    file_reference: str | None = None
    mime_type: str | None = None
    metadata: dict[str, Any] | None = None
    #: False when the report referenced an artifact that is not available.
    is_available: bool = True


@dataclass(slots=True)
class NormalizedFailure:
    """Failure information exactly as the test system reported it.

    Deliberately carries no classification. Ingestion answers "what did the
    test system report?"; what the failure *means* is the AI's question in a
    later phase (docs/09_INGESTION_AND_PARSING.md section 41).
    """

    raw_error_message: str | None = None
    normalized_error_message: str | None = None
    exception_type: str | None = None
    stack_trace: str | None = None
    failure_timestamp: datetime | None = None


@dataclass(slots=True)
class NormalizedExecution:
    """One occurrence of one test within the report."""

    #: Identity of the logical test, stable across runs. Built by the parser
    #: from the strongest identifying information the format offers.
    stable_test_identifier: str
    name: str
    status: ExecutionStatus

    test_path: str | None = None
    test_class: str | None = None
    test_method: str | None = None
    automation_type: str | None = None

    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None

    #: Raw diagnostics copied verbatim from the source.
    error_message: str | None = None
    stack_trace: str | None = None
    stdout: str | None = None
    stderr: str | None = None

    external_execution_id: str | None = None
    #: Source-specific detail worth keeping but with no dedicated column.
    execution_metadata: dict[str, Any] | None = None

    failure: NormalizedFailure | None = None
    evidence: list[NormalizedEvidence] = field(default_factory=list)

    @property
    def is_failure(self) -> bool:
        """Whether this execution should produce a Failure record.

        FAIL and ERROR both represent a test that did not pass and carry
        diagnostics worth triaging. SKIPPED and BLOCKED do not.
        """
        return self.status in (ExecutionStatus.FAIL, ExecutionStatus.ERROR)


@dataclass(slots=True)
class NormalizedEnvironment:
    """Environment attributes the report actually stated.

    Every field is optional. An environment is only created when the report
    genuinely described one (docs/09_INGESTION_AND_PARSING.md section 22).
    """

    name: str | None = None
    environment_type: str | None = None
    browser: str | None = None
    browser_version: str | None = None
    os: str | None = None
    os_version: str | None = None
    application_version: str | None = None
    build_version: str | None = None
    configuration_metadata: dict[str, Any] | None = None

    def is_empty(self) -> bool:
        """True when the report said nothing about the environment."""
        return all(
            value is None
            for value in (
                self.name,
                self.environment_type,
                self.browser,
                self.browser_version,
                self.os,
                self.os_version,
                self.application_version,
                self.build_version,
                self.configuration_metadata,
            )
        )


@dataclass(slots=True)
class ParseIssue:
    """A record that could not be parsed.

    Collected rather than raised so a mostly-valid report can still be
    ingested, with the user told exactly what was skipped
    (docs/09_INGESTION_AND_PARSING.md section 27).
    """

    #: Where the problem was, e.g. "testcase[7]".
    location: str
    reason: str


@dataclass(slots=True)
class NormalizedTestRun:
    """A whole parsed report.

    ``external_run_id`` is set only when the source genuinely provided a run
    identifier. A generated internal id is never written here, because that
    would misrepresent it as having come from the external system
    (docs/09_INGESTION_AND_PARSING.md section 12).
    """

    framework: str
    source_format: str
    parser_version: str

    name: str | None = None
    external_run_id: str | None = None
    suite_name: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None

    environment: NormalizedEnvironment | None = None
    executions: list[NormalizedExecution] = field(default_factory=list)
    #: Records the parser could not read. Empty means a fully clean parse.
    issues: list[ParseIssue] = field(default_factory=list)

    def status_counts(self) -> dict[ExecutionStatus, int]:
        """Tally executions by status. Deterministic, computed from the data."""
        counts: dict[ExecutionStatus, int] = {}
        for execution in self.executions:
            counts[execution.status] = counts.get(execution.status, 0) + 1
        return counts
