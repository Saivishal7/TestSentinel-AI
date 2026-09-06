"""The ingestion service.

Runs the documented pipeline, synchronously:

    validate -> detect format -> select parser -> parse -> normalize
             -> validate normalized -> persist -> summarise

Order matters. Nothing is written until the whole report has been parsed and
the normalized result validated, so a report that fails halfway cannot leave
partial rows behind (docs/09_INGESTION_AND_PARSING.md section 28).

What this service must not do: classify failures, decide whether a test is
flaky, call an LLM, or touch Jira. Ingestion answers "what did the test system
report?" and stops there
(docs/09_INGESTION_AND_PARSING.md sections 39, 40, 41).

It does, however, *trigger* the flakiness engine once the executions are
persisted, because a new execution changes the history a test's stability is
derived from (docs/09_INGESTION_AND_PARSING.md section 55;
docs/08_FLAKINESS_ENGINE.md section 51). The trigger is a single delegation to
FlakinessService: no part of the calculation happens here, and the scope is
limited to the test cases that actually executed in this run.

Reference: docs/09_INGESTION_AND_PARSING.md sections 5, 6, 28, 29, 30, 31, 54,
                                            55, 57
           docs/08_FLAKINESS_ENGINE.md sections 50, 51
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import (
    AnalysisStatus,
    ExecutionStatus,
    IngestionStatus,
    TestRun,
    TestRunStatus,
)
from app.ingestion import storage
from app.ingestion.base import IngestionError, IngestionErrorCode, SourceFormat
from app.ingestion.detection import detect_format, get_parser, supported_formats
from app.ingestion.environment import resolve_environment
from app.ingestion.normalized import NormalizedTestRun
from app.repositories import ingestion as ingestion_repo
from app.services.flakiness import FlakinessService
from app.services.patterns import FailurePatternService
from app.services.quarantine import QuarantineReviewService

logger = get_logger(__name__)

#: How many skipped records are named in the persisted summary, and how long
#: each line may be.
#:
#: DERIVED: docs/09_INGESTION_AND_PARSING.md section 27 requires the user to
#: be told exactly what was skipped, but names no bound. These keep an
#: adversarial report - thousands of unparseable records, each with a long
#: message - from turning a diagnostic note into bulk storage. The full count
#: is always reported, so nothing is hidden by the cap.
MAX_PERSISTED_ISSUES = 20
MAX_PERSISTED_ISSUE_CHARS = 300


@dataclass(slots=True)
class IngestionResult:
    """Everything the caller needs to understand what happened.

    Every number here is counted from persisted rows. None is estimated, and
    none comes from a summary attribute in the source report.
    """

    run: TestRun
    parsed_count: int
    failed_to_parse_count: int
    failures_ready_for_analysis: int
    issues: list[dict[str, str]]


class IngestionService:
    """Ingests one uploaded test-result file."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._settings = get_settings()

    def ingest(
        self,
        content: bytes,
        *,
        source_file_name: str | None = None,
        run_name: str | None = None,
    ) -> IngestionResult:
        """Validate, parse and persist a report. Raises IngestionError."""
        self._validate_upload(content)

        source_format = detect_format(content)
        if source_format is SourceFormat.UNKNOWN:
            raise IngestionError(
                IngestionErrorCode.UNSUPPORTED_FORMAT,
                "The uploaded file is not a recognised test-result format.",
                details={
                    "supported_formats": [f.value for f in supported_formats()]
                },
            )

        parser = get_parser(source_format)
        normalized = parser.parse(content, source_file_name=source_file_name)
        self._validate_normalized(normalized)

        self._reject_duplicate_run(normalized)

        # Only now, with a fully validated normalized result in hand, does
        # anything get written.
        stored_reference = storage.store_source_file(
            content, original_file_name=source_file_name
        )

        environment = resolve_environment(self._session, normalized.environment)
        partially = bool(normalized.issues)

        run = ingestion_repo.persist_run(
            self._session,
            normalized,
            run_status=TestRunStatus.PARSED,
            ingestion_status=(
                IngestionStatus.PARTIALLY_COMPLETED
                if partially
                else IngestionStatus.COMPLETED
            ),
            environment=environment,
            source_file_name=source_file_name,
            source_file_reference=stored_reference,
            run_name_override=run_name,
        )
        # Failures exist but nothing has analysed them yet. Saying so plainly
        # is what stops the UI implying triage has happened.
        run.analysis_status = AnalysisStatus.NOT_ANALYZED
        # A run marked PARTIALLY_COMPLETED has to be able to say why. The
        # issues were previously returned in the ingestion response and then
        # discarded, so anyone opening the run later saw the status with no
        # explanation. Recorded here as ordinary text, from the same list the
        # response reports (docs/09 section 27).
        if partially:
            run.ingestion_error = _issue_summary(normalized)
        self._session.flush()

        # The executions this run added change the pass/fail history of the
        # tests that ran, so their stability is reassessed - and only theirs
        # (docs/09_INGESTION_AND_PARSING.md section 55;
        # docs/08_FLAKINESS_ENGINE.md sections 50, 51). Deterministic, and
        # inside the same transaction as the executions it describes.
        recalculated = FlakinessService(self._session).recalculate_for_run(run.id)

        # Every failure this run produced gets its normalized signature and
        # joins the cluster representing that pattern, so recurrence is
        # visible as soon as the run lands
        # (docs/05_SYSTEM_ARCHITECTURE.md section 20). Deterministic, scoped
        # to this run, and it writes only the two grouping keys - no source
        # artifact is touched.
        patterns = FailurePatternService(self._session).assign_for_run(run.id)

        # A test whose recalculated flakiness reaches HIGH or CRITICAL becomes
        # eligible for quarantine review, which is a recommendation awaiting a
        # human, never an action (docs/08_FLAKINESS_ENGINE.md sections 28, 29).
        # Nothing is disabled, skipped or modified; at most one open
        # recommendation exists per test, so repeated runs do not pile up.
        quarantine = QuarantineReviewService(self._session).evaluate_for_run(run.id)

        failures_ready = ingestion_repo.count_failures_for_run(self._session, run.id)

        logger.info(
            "Ingested test run",
            extra={
                "run_id": str(run.id),
                "source_format": normalized.source_format,
                "framework": normalized.framework,
                "parsed": len(normalized.executions),
                "unparsed": len(normalized.issues),
                "failures_ready": failures_ready,
                "flakiness_recalculated": len(recalculated),
                "patterns_assigned": len(patterns),
                "quarantine_recommendations": len(quarantine),
            },
        )

        return IngestionResult(
            run=run,
            parsed_count=len(normalized.executions),
            failed_to_parse_count=len(normalized.issues),
            failures_ready_for_analysis=failures_ready,
            issues=[
                {"location": issue.location, "reason": issue.reason}
                for issue in normalized.issues
            ],
        )

    # -- validation ------------------------------------------------------

    def _validate_upload(self, content: bytes) -> None:
        """Reject an upload before any parsing begins."""
        if not content:
            raise IngestionError(
                IngestionErrorCode.EMPTY_FILE, "The uploaded file is empty."
            )
        if not content.strip():
            raise IngestionError(
                IngestionErrorCode.EMPTY_FILE,
                "The uploaded file contains only whitespace.",
            )
        limit = self._settings.max_upload_size_bytes
        if len(content) > limit:
            raise IngestionError(
                IngestionErrorCode.FILE_TOO_LARGE,
                f"The uploaded file exceeds the {limit} byte limit.",
                details={"size_bytes": len(content), "limit_bytes": limit},
            )

    def _validate_normalized(self, normalized: NormalizedTestRun) -> None:
        """Check the parsed result before anything is written.

        A report the parser understood but which contains no usable execution
        is not a successful ingestion - persisting an empty run would create a
        record implying tests ran when none were readable.
        """
        if not normalized.executions:
            raise IngestionError(
                IngestionErrorCode.MISSING_REQUIRED_STRUCTURE,
                "The report contained no readable test executions.",
                details={
                    "unparsed_records": len(normalized.issues),
                    "issues": [
                        {"location": i.location, "reason": i.reason}
                        for i in normalized.issues[:10]
                    ],
                },
            )

        for index, execution in enumerate(normalized.executions):
            if not execution.stable_test_identifier:
                raise IngestionError(
                    IngestionErrorCode.PARSER_ERROR,
                    "A parsed execution has no stable test identifier.",
                    details={"index": index},
                )
            if not isinstance(execution.status, ExecutionStatus):
                raise IngestionError(
                    IngestionErrorCode.PARSER_ERROR,
                    "A parsed execution has an invalid status.",
                    details={"index": index},
                )

    def _reject_duplicate_run(self, normalized: NormalizedTestRun) -> None:
        """Refuse to ingest a run that is already stored.

        Only applies when the source gave a stable run id. Without one, two
        genuine executions of the same suite are indistinguishable, and
        rejecting the second would silently discard real history
        (docs/09_INGESTION_AND_PARSING.md sections 32, 33).
        """
        existing = ingestion_repo.find_existing_run(
            self._session,
            framework=normalized.framework,
            external_run_id=normalized.external_run_id,
        )
        if existing is not None:
            raise IngestionError(
                IngestionErrorCode.DUPLICATE_RUN,
                "This test run has already been ingested.",
                details={
                    "existing_run_id": str(existing.id),
                    "external_run_id": normalized.external_run_id,
                },
            )


def _issue_summary(normalized: NormalizedTestRun) -> str:
    """A bounded, human-readable note of what could not be parsed.

    The text comes from an uploaded file, so it is treated the way every
    other artifact-derived string is: stored as data, never interpreted, and
    bounded in size (docs/16 sections 48, 49).
    """
    total = len(normalized.issues)
    lines = [
        f"{total} record{'' if total == 1 else 's'} in this report could not "
        "be parsed and were skipped. The rest were ingested."
    ]
    for issue in normalized.issues[:MAX_PERSISTED_ISSUES]:
        line = f"{issue.location}: {issue.reason}"
        if len(line) > MAX_PERSISTED_ISSUE_CHARS:
            line = line[: MAX_PERSISTED_ISSUE_CHARS - 1] + "…"
        lines.append(line)
    if total > MAX_PERSISTED_ISSUES:
        lines.append(f"... and {total - MAX_PERSISTED_ISSUES} more.")
    return "\n".join(lines)
