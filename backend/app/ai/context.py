"""Assembles what the model is allowed to see.

Pulls together the current failure (Phase 4), its execution history (Phase 5)
and the authoritative flakiness result (Phase 6) into one
:class:`AnalysisContext`. Everything comes from persisted rows; nothing is
generated, and absent information stays absent (docs/07 sections 9, 12, 14).

CONTEXT IS CONTROLLED, NOT MAXIMAL
----------------------------------
The model gets relevant, bounded context - the current failure's evidence, a
short window of recent behaviour, a few previous failures, and the flakiness
numbers - never an unbounded dump of history or logs
(docs/07 sections 16, 17, 64; docs/05 section 12).

EVIDENCE TIERS
--------------
Each artifact is tagged with its tier from the evidence hierarchy in
docs/07 section 11, using the mapping documented in section 28.2. The tier is
assigned here, by the application, and is what the confidence rubric later
weighs - the model never gets to declare how strong its own evidence is.

Reference: docs/07_AI_ARCHITECTURE.md sections 9, 10, 11, 12, 13, 16, 17, 64
           docs/08_FLAKINESS_ENGINE.md section 48
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.ai.confidence import EvidenceTier
from app.ai.contracts import (
    AnalysisContext,
    EvidenceItem,
    FlakinessContext,
    HistoricalContext,
)
from app.core.config import get_settings
from app.db.models import Evidence, EvidenceType, Failure
from app.history.statistics import statistics_from_status_counts
from app.repositories import flakiness as flakiness_repo
from app.repositories import history as history_repo
from app.services.flakiness import FlakinessService

#: Evidence types mapped onto the hierarchy in docs/07 section 11, following
#: the assignment documented in section 28.2. Anything unlisted is treated as
#: DERIVED - the middle tier - rather than being given direct-evidence weight.
_TIER_BY_EVIDENCE_TYPE: dict[EvidenceType, EvidenceTier] = {
    EvidenceType.ERROR_MESSAGE: EvidenceTier.DIRECT,
    EvidenceType.STACK_TRACE: EvidenceTier.DIRECT,
    EvidenceType.LOG: EvidenceTier.DIRECT,
    EvidenceType.SCREENSHOT: EvidenceTier.DIRECT,
    EvidenceType.HTTP_RESPONSE: EvidenceTier.DIRECT,
    EvidenceType.ASSERTION_RESULT: EvidenceTier.DIRECT,
    EvidenceType.LOCATOR_ERROR: EvidenceTier.DIRECT,
    EvidenceType.TIMEOUT: EvidenceTier.DIRECT,
    EvidenceType.TEST_METADATA: EvidenceTier.DERIVED,
    EvidenceType.ENVIRONMENT_METADATA: EvidenceTier.DERIVED,
    EvidenceType.EXECUTION_METADATA: EvidenceTier.DERIVED,
    EvidenceType.HISTORICAL_RESULT: EvidenceTier.HISTORICAL,
    EvidenceType.OTHER: EvidenceTier.DERIVED,
}

#: Longest error excerpt carried per historical failure summary.
_HISTORY_EXCERPT_CHARS = 300


def tier_for_evidence_type(evidence_type: EvidenceType) -> EvidenceTier:
    """The confidence tier for one evidence type."""
    return _TIER_BY_EVIDENCE_TYPE.get(evidence_type, EvidenceTier.DERIVED)


class AnalysisContextBuilder:
    """Builds one analysis context from persisted data."""

    def __init__(self, session: Session) -> None:
        self._session = session
        settings = get_settings()
        self._max_evidence = settings.ai_max_evidence_items
        self._max_historical_failures = settings.ai_max_historical_failures
        self._current_failure_id: uuid.UUID | None = None

    def build(self, failure: Failure) -> AnalysisContext:
        """Gather everything the model may see about this failure."""
        execution = failure.test_execution
        test_case = execution.test_case
        run = execution.test_run
        # The failure under analysis is excluded from its own history, so the
        # model can never treat the current event as corroborating precedent.
        self._current_failure_id = failure.id

        return AnalysisContext(
            failure_id=failure.id,
            test_case_name=test_case.name,
            test_case_id=test_case.id,
            suite_name=test_case.suite.name if test_case.suite else None,
            framework=run.framework,
            source_format=run.source_format,
            run_name=run.name,
            run_id=run.id,
            executed_at=execution.executed_at,
            execution_status=execution.status.value,
            duration_ms=execution.duration_ms,
            raw_error_message=failure.raw_error_message,
            normalized_error_message=failure.normalized_error_message,
            exception_type=failure.exception_type,
            stack_trace=failure.stack_trace or execution.stack_trace,
            environment=_environment_dict(execution),
            evidence=self._evidence_for(failure),
            historical=self._history_for(test_case),
            flakiness=self._flakiness_for(test_case),
            failure_signature=_signature_dict(failure),
        )

    # -- evidence --------------------------------------------------------

    def _evidence_for(self, failure: Failure) -> list[EvidenceItem]:
        """Stored artifacts for this failure, bounded and tier-tagged.

        Ordered so the strongest evidence survives the bound: if a failure
        has more artifacts than the limit, direct evidence is what the model
        sees.
        """
        items = [
            EvidenceItem(
                evidence_id=record.id,
                evidence_type=record.evidence_type.value,
                tier=tier_for_evidence_type(record.evidence_type),
                content=record.content,
                source=record.source,
                is_available=record.is_available,
            )
            for record in failure.evidence
        ]

        tier_rank = {
            EvidenceTier.DIRECT: 0,
            EvidenceTier.DERIVED: 1,
            EvidenceTier.HISTORICAL: 2,
        }
        items.sort(key=lambda item: (tier_rank[item.tier], item.evidence_type))
        return items[: self._max_evidence]

    # -- history ---------------------------------------------------------

    def _history_for(self, test_case) -> HistoricalContext | None:
        """Bounded execution history for the same test."""
        scope = test_case.is_demo_data
        counts = history_repo.status_counts(
            self._session, test_case.id, is_demo_data=scope
        )
        statistics = statistics_from_status_counts(counts)
        if statistics.total_executions == 0:
            return None

        settings = get_settings()
        recent = history_repo.recent_valid_executions(
            self._session,
            test_case.id,
            is_demo_data=scope,
            limit=settings.history_recent_window,
        )

        last_pass = history_repo.boundary_execution(
            self._session,
            test_case.id,
            is_demo_data=scope,
            newest_first=True,
            statuses=[_status("PASS")],
        )
        last_failure = history_repo.boundary_execution(
            self._session,
            test_case.id,
            is_demo_data=scope,
            newest_first=True,
            statuses=[_status("FAIL")],
        )

        previous_failures = []
        if self._max_historical_failures:
            previous_failures = [
                {
                    "executed_at": item.test_execution.executed_at.isoformat(),
                    "exception_type": item.exception_type,
                    "error_excerpt": (
                        (item.raw_error_message or "")[:_HISTORY_EXCERPT_CHARS]
                        or None
                    ),
                }
                for item in history_repo.list_failure_history(
                    self._session,
                    test_case.id,
                    is_demo_data=scope,
                    limit=self._max_historical_failures,
                    exclude_failure_id=self._current_failure_id,
                )
            ]

        return HistoricalContext(
            total_executions=statistics.total_executions,
            total_valid_executions=statistics.total_valid_executions,
            passed=statistics.passed,
            failed=statistics.failed,
            errored=statistics.errored,
            skipped=statistics.skipped,
            pass_rate=statistics.pass_rate,
            failure_rate=statistics.failure_rate,
            recent_sequence=[item.status.value for item in recent],
            consecutive_failures=history_repo.count_executions_after(
                self._session,
                test_case.id,
                is_demo_data=scope,
                status=_status("FAIL"),
                after=last_pass,
            ),
            consecutive_passes=history_repo.count_executions_after(
                self._session,
                test_case.id,
                is_demo_data=scope,
                status=_status("PASS"),
                after=last_failure,
            ),
            previous_failure_summaries=previous_failures,
            environment_summaries=self._environment_summaries(test_case),
        )

    def _environment_summaries(self, test_case) -> list[dict]:
        """Per-environment pass/fail tallies. Correlation only."""
        rows = history_repo.environment_status_breakdown(
            self._session, test_case.id, is_demo_data=test_case.is_demo_data
        )
        if not rows:
            return []

        grouped: dict[uuid.UUID | None, dict[str, int]] = {}
        for environment_id, status, count, _first, _last in rows:
            entry = grouped.setdefault(environment_id, {"passed": 0, "failed": 0})
            if status.value == "PASS":
                entry["passed"] += count
            elif status.value == "FAIL":
                entry["failed"] += count

        environments = history_repo.load_environments(
            self._session, [key for key in grouped if key is not None]
        )
        summaries = []
        for environment_id, tally in grouped.items():
            environment = environments.get(environment_id) if environment_id else None
            summaries.append(
                {
                    "name": environment.name if environment else None,
                    "passed": tally["passed"],
                    "failed": tally["failed"],
                }
            )
        return summaries

    # -- flakiness -------------------------------------------------------

    def _flakiness_for(self, test_case) -> FlakinessContext | None:
        """The authoritative flakiness result, as an input.

        Read from the Phase 6 engine and passed through untouched. Nothing
        here recomputes any of it (docs/08 sections 47, 48).
        """
        stored = flakiness_repo.get_current_result(self._session, test_case.id)
        if stored is not None:
            assessment = stored
        else:
            # No stored result yet: ask the engine for the same deterministic
            # answer rather than leaving the model without the numbers.
            computed = FlakinessService(self._session).calculate(test_case)
            assessment = computed

        return FlakinessContext(
            flakiness_score=assessment.flakiness_score,
            flakiness_level=assessment.flakiness_level.value,
            failure_rate=assessment.failure_rate,
            transition_count=assessment.transition_count,
            possible_transitions=assessment.possible_transitions,
            total_valid_executions=assessment.total_valid_executions,
            passed_executions=assessment.passed_executions,
            failed_executions=assessment.failed_executions,
            recent_flakiness_score=assessment.recent_flakiness_score,
            trend=assessment.trend.value,
            calculation_version=assessment.calculation_version,
        )


def _status(name: str):
    from app.db.models import ExecutionStatus

    return ExecutionStatus(name)


def _environment_dict(execution) -> dict | None:
    """The recorded environment, or None. Never inferred."""
    environment = execution.environment
    if environment is None:
        return None
    return {
        "name": environment.name,
        "environment_type": environment.environment_type,
        "browser": environment.browser,
        "browser_version": environment.browser_version,
        "os": environment.os,
        "os_version": environment.os_version,
        "application_version": environment.application_version,
        "build_version": environment.build_version,
    }


def _signature_dict(failure: Failure) -> dict | None:
    """A persisted failure signature, if Phase 8 has produced one.

    Read-only: this phase supplies existing signature information to the
    model and does not create any.
    """
    signature = failure.signature
    if signature is None:
        return None
    return {
        "signature_key": signature.signature_key,
        "exception_type": signature.exception_type,
        "http_status": signature.http_status,
        "endpoint": signature.endpoint,
    }


def evidence_tier_map(evidence: list[Evidence]) -> dict[uuid.UUID, EvidenceTier]:
    """Tier lookup for a set of stored evidence rows."""
    return {
        record.id: tier_for_evidence_type(record.evidence_type)
        for record in evidence
    }
