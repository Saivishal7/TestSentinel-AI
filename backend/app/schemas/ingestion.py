"""Ingestion response schemas.

The summary reports what was actually persisted. Every count is derived from
stored rows, never from a summary attribute in the source report and never
estimated (docs/09_INGESTION_AND_PARSING.md section 31).

Reference: docs/10_API_SPECIFICATION.md sections 11, 12
           docs/11_FRONTEND_UI.md sections 15, 16
"""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.db.models.enums import IngestionStatus, TestRunStatus
from app.schemas.common import ApiModel


class ParseIssueItem(BaseModel):
    """One record the parser could not read.

    Surfaced so a partially completed ingestion can tell the user exactly what
    was skipped, rather than silently discarding it
    (docs/09_INGESTION_AND_PARSING.md section 27).
    """

    location: str = Field(description="Where in the report the problem was.")
    reason: str = Field(description="Why the record could not be parsed.")


class IngestionSummary(ApiModel):
    """The result of one ingestion attempt."""

    run_id: uuid.UUID
    status: IngestionStatus
    run_status: TestRunStatus

    framework: str
    source_format: str
    suite_name: str | None = None
    run_name: str | None = None

    total_tests: int
    passed: int
    failed: int
    skipped: int

    parsed_records: int = Field(
        description="Executions successfully parsed and persisted."
    )
    failed_to_parse_records: int = Field(
        description="Records the parser could not read. Zero on a clean parse."
    )
    failures_ready_for_analysis: int = Field(
        description=(
            "Failure records created and awaiting triage. Ingestion does not "
            "analyse them; classification happens in a later phase."
        )
    )
    issues: list[ParseIssueItem] = Field(default_factory=list)
