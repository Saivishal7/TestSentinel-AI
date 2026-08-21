"""Persistence for ingestion.

Turns a NormalizedTestRun into rows, reusing the entities that already exist
so history accumulates instead of fragmenting:

* a TestSuite is looked up by (name, framework);
* a TestCase is looked up by its stable identifier, so the same logical test
  executing again adds a TestExecution rather than a second TestCase
  (docs/06_DATA_MODEL.md section 7.3);
* an Environment is looked up by its derived key.

Reference: docs/09_INGESTION_AND_PARSING.md sections 13, 14, 16, 17, 18, 32, 33
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Environment,
    Evidence,
    Failure,
    TestCase,
    TestExecution,
    TestRun,
    TestSuite,
)
from app.ingestion.normalized import (
    NormalizedExecution,
    NormalizedTestRun,
)


def find_existing_run(
    session: Session, *, framework: str, external_run_id: str | None
) -> TestRun | None:
    """Find a previously ingested run with the same source run id.

    Only meaningful when the source supplied an id. Runs without one are never
    treated as duplicates of each other, because two genuine executions of the
    same suite look identical without it
    (docs/09_INGESTION_AND_PARSING.md section 32).
    """
    if not external_run_id:
        return None
    return session.execute(
        select(TestRun).where(
            TestRun.framework == framework,
            TestRun.external_run_id == external_run_id,
        )
    ).scalar_one_or_none()


def get_or_create_suite(
    session: Session, *, name: str | None, framework: str
) -> TestSuite | None:
    """Reuse the suite of this name within this framework, or create it."""
    if not name or not name.strip():
        return None
    suite_name = name.strip()

    existing = session.execute(
        select(TestSuite).where(
            TestSuite.name == suite_name, TestSuite.framework == framework
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    suite = TestSuite(name=suite_name, framework=framework)
    session.add(suite)
    session.flush()
    return suite


def get_or_create_test_case(
    session: Session,
    normalized: NormalizedExecution,
    *,
    framework: str,
    suite: TestSuite | None,
) -> TestCase:
    """Reuse the logical test if it already exists, else create it.

    This is the guarantee that a test executing across many runs accumulates
    one history rather than spawning a TestCase per run.
    """
    existing = session.execute(
        select(TestCase).where(
            TestCase.stable_test_identifier == normalized.stable_test_identifier
        )
    ).scalar_one_or_none()
    if existing is not None:
        # An existing case keeps its original attributes. Ingestion adds
        # history; it does not rewrite the test's identity.
        return existing

    test_case = TestCase(
        stable_test_identifier=normalized.stable_test_identifier,
        name=normalized.name,
        suite_id=suite.id if suite else None,
        framework=framework,
        test_path=normalized.test_path,
        test_class=normalized.test_class,
        test_method=normalized.test_method,
        automation_type=normalized.automation_type,
    )
    session.add(test_case)
    session.flush()
    return test_case


def persist_run(
    session: Session,
    normalized: NormalizedTestRun,
    *,
    run_status,
    ingestion_status,
    environment: Environment | None,
    source_file_name: str | None,
    source_file_reference: str | None,
    run_name_override: str | None = None,
) -> TestRun:
    """Create the TestRun row and everything beneath it.

    Counts are computed from the normalized executions, never copied from
    summary attributes in the source, so the stored totals always agree with
    the stored rows.
    """
    from app.db.models import ExecutionStatus

    suite = get_or_create_suite(
        session, name=normalized.suite_name, framework=normalized.framework
    )
    counts = normalized.status_counts()
    now = datetime.now(UTC)

    run = TestRun(
        external_run_id=normalized.external_run_id,
        name=run_name_override or normalized.name or normalized.suite_name,
        suite_id=suite.id if suite else None,
        environment_id=environment.id if environment else None,
        framework=normalized.framework,
        source_format=normalized.source_format,
        status=run_status,
        ingestion_status=ingestion_status,
        started_at=normalized.started_at,
        completed_at=normalized.completed_at,
        duration_ms=normalized.duration_ms,
        total_tests=len(normalized.executions),
        passed_tests=counts.get(ExecutionStatus.PASS, 0),
        failed_tests=(
            counts.get(ExecutionStatus.FAIL, 0) + counts.get(ExecutionStatus.ERROR, 0)
        ),
        skipped_tests=(
            counts.get(ExecutionStatus.SKIPPED, 0)
            + counts.get(ExecutionStatus.BLOCKED, 0)
        ),
        source_file_name=source_file_name,
        source_file_reference=source_file_reference,
        parser_version=normalized.parser_version,
        ingested_at=now,
    )
    session.add(run)
    session.flush()

    for sequence_index, execution in enumerate(normalized.executions):
        _persist_execution(
            session,
            execution,
            run=run,
            suite=suite,
            environment=environment,
            sequence_index=sequence_index,
            fallback_timestamp=normalized.started_at or now,
        )

    return run


def _persist_execution(
    session: Session,
    normalized: NormalizedExecution,
    *,
    run: TestRun,
    suite: TestSuite | None,
    environment: Environment | None,
    sequence_index: int,
    fallback_timestamp: datetime,
) -> TestExecution:
    test_case = get_or_create_test_case(
        session, normalized, framework=run.framework, suite=suite
    )

    # executed_at is the normalized ordering timestamp and must always exist.
    # Prefer the execution's own start time, then the run's, then ingestion
    # time - and record which was used so the value is never mistaken for
    # something the source stated (docs/08_FLAKINESS_ENGINE.md section 54).
    executed_at = normalized.started_at or fallback_timestamp
    metadata = dict(normalized.execution_metadata or {})
    if normalized.started_at is None:
        metadata["executed_at_source"] = "run_start_or_ingestion_time"

    execution = TestExecution(
        test_run_id=run.id,
        test_case_id=test_case.id,
        environment_id=environment.id if environment else None,
        status=normalized.status,
        executed_at=executed_at,
        sequence_index=sequence_index,
        started_at=normalized.started_at,
        completed_at=normalized.completed_at,
        duration_ms=normalized.duration_ms,
        error_message=normalized.error_message,
        stack_trace=normalized.stack_trace,
        stdout=normalized.stdout,
        stderr=normalized.stderr,
        execution_metadata=metadata or None,
        external_execution_id=normalized.external_execution_id,
    )
    session.add(execution)
    session.flush()

    failure: Failure | None = None
    if normalized.failure is not None:
        failure = Failure(
            test_execution_id=execution.id,
            raw_error_message=normalized.failure.raw_error_message,
            stack_trace=normalized.failure.stack_trace,
            exception_type=normalized.failure.exception_type,
            normalized_error_message=normalized.failure.normalized_error_message,
            failure_timestamp=normalized.failure.failure_timestamp or executed_at,
        )
        session.add(failure)
        session.flush()

    for item in normalized.evidence:
        session.add(
            Evidence(
                test_execution_id=execution.id,
                failure_id=failure.id if failure else None,
                evidence_type=item.evidence_type,
                source=item.source,
                content=item.content,
                file_reference=item.file_reference,
                content_size_bytes=len(item.content.encode("utf-8")) if item.content else None,
                mime_type=item.mime_type,
                evidence_metadata=item.metadata,
                is_available=item.is_available,
            )
        )

    return execution


def count_failures_for_run(session: Session, run_id: uuid.UUID) -> int:
    """How many failures from this run are available for triage."""
    from sqlalchemy import func

    return session.execute(
        select(func.count())
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .where(TestExecution.test_run_id == run_id)
    ).scalar_one()
