"""Historical intelligence service.

Answers, for one test or one failure:

    What happened to this test before?
    When did it last pass, and when did it last fail?
    How long has the current streak run?
    Which environments has it passed and failed in?
    Which earlier failures resemble this one on stated criteria?
    How does the current execution compare with the one before it?

Everything is derived from persisted rows by deterministic code. This service
makes no AI call, computes no flakiness score, and stores nothing: history is
reconstructed on demand, so it can never drift from the executions it
describes (docs/06_DATA_MODEL.md section 33;
docs/16_CLAUDE_DEVELOPMENT_RULES.md section 28).

The boundary with Phase 6 is deliberate. This layer supplies counts, the
ordered pass/fail sequence and the recent window. The flakiness engine turns
those into transitions, a score, a level and a trend
(docs/08_FLAKINESS_ENGINE.md section 64).

Reference: docs/05_SYSTEM_ARCHITECTURE.md sections 12, 26
           docs/07_AI_ARCHITECTURE.md sections 16, 17, 18
           docs/15_IMPLEMENTATION_PLAN.md section 13
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.db.models import (
    Environment,
    Evidence,
    ExecutionStatus,
    Failure,
    TestCase,
    TestExecution,
)
from app.history.statistics import (
    ExecutionStatistics,
    statistics_from_status_counts,
    statistics_from_statuses,
)
from app.repositories import history as history_repo

#: How much of a failure's error message a historical list carries. The full
#: message is always available from the failure itself; a history view only
#: needs enough to recognise the failure.
ERROR_EXCERPT_LENGTH = 500

#: Deterministic criteria a historical failure can match. Each is a fact about
#: two persisted rows - never a judgement that two failures are "similar".
MATCH_SAME_TEST_CASE = "SAME_TEST_CASE"
MATCH_SAME_FRAMEWORK = "SAME_FRAMEWORK"
MATCH_SAME_ENVIRONMENT = "SAME_ENVIRONMENT"
MATCH_SAME_EXCEPTION_TYPE = "SAME_EXCEPTION_TYPE"
MATCH_SAME_FAILURE_SIGNATURE = "SAME_FAILURE_SIGNATURE"


@dataclass(frozen=True, slots=True)
class _Scope:
    """The single data scope a historical view is computed over."""

    is_demo_data: bool
    excluded: int


class HistoricalIntelligenceService:
    """Read-only historical retrieval for a test case or a failure."""

    def __init__(self, session: Session) -> None:
        self._session = session
        settings = get_settings()
        self._window = settings.history_recent_window
        self._minimum = settings.history_minimum_valid_executions
        self._failure_limit = settings.history_max_related_failures

    # -- entry points ----------------------------------------------------

    def get_test_case_history(
        self, test_case_id: uuid.UUID, *, failure_limit: int | None = None
    ) -> dict:
        """The complete historical view of one test case."""
        test_case = self._require_test_case(test_case_id)
        scope = self._scope_for(test_case)
        limit = failure_limit or self._failure_limit

        statistics = self._statistics(test_case_id, scope)
        return {
            "test_case": test_case,
            "scope": {
                "is_demo_data": scope.is_demo_data,
                "excluded_executions_in_other_scope": scope.excluded,
            },
            "statistics": statistics,
            "milestones": self._milestones(test_case_id, scope),
            "timeline": self._timeline(test_case_id, scope),
            "environments": self._environment_history(test_case_id, scope),
            "failure_count": history_repo.count_failures(
                self._session, test_case_id, is_demo_data=scope.is_demo_data
            ),
            "recent_failures": [
                self._historical_failure(failure)
                for failure in history_repo.list_failure_history(
                    self._session,
                    test_case_id,
                    is_demo_data=scope.is_demo_data,
                    limit=limit,
                )
            ],
        }

    def get_failure_history(
        self, failure: Failure, *, failure_limit: int | None = None
    ) -> dict:
        """Historical context for one failure under investigation.

        The failure being investigated is excluded from every historical list,
        so it is never presented as part of its own history.
        """
        execution = failure.test_execution
        test_case = self._require_test_case(execution.test_case_id)
        scope = self._scope_for(test_case)
        limit = failure_limit or self._failure_limit

        previous_failures = history_repo.list_failure_history(
            self._session,
            execution.test_case_id,
            is_demo_data=scope.is_demo_data,
            limit=limit,
            exclude_failure_id=failure.id,
        )

        return {
            "failure_id": failure.id,
            "test_case": test_case,
            "scope": {
                "is_demo_data": scope.is_demo_data,
                "excluded_executions_in_other_scope": scope.excluded,
            },
            "statistics": self._statistics(execution.test_case_id, scope),
            "milestones": self._milestones(execution.test_case_id, scope),
            "timeline": self._timeline(execution.test_case_id, scope),
            "comparison": self._comparison(failure, execution, scope),
            "environment_history": self._environment_history_for(
                execution.test_case_id, scope, execution.environment_id
            ),
            "previous_failure_count": max(
                history_repo.count_failures(
                    self._session,
                    execution.test_case_id,
                    is_demo_data=scope.is_demo_data,
                )
                - 1,
                0,
            ),
            "previous_failures": [
                self._historical_failure(item) for item in previous_failures
            ],
            "related_candidates": self._related_candidates(
                failure, execution, scope, previous_failures, limit
            ),
        }

    # -- scope -----------------------------------------------------------

    def _require_test_case(self, test_case_id: uuid.UUID) -> TestCase:
        test_case = history_repo.get_test_case(self._session, test_case_id)
        if test_case is None:
            raise NotFoundError(
                "The requested test case does not exist.",
                code="TEST_CASE_NOT_FOUND",
            )
        return test_case

    def _scope_for(self, test_case: TestCase) -> _Scope:
        """Scope a test's history to its own demo flag.

        A demo test case has demo executions and a real one has real
        executions, so following the subject keeps the two apart without
        inventing a Demo Mode architecture. Anything the scope leaves out is
        counted and reported rather than dropped
        (docs/10_API_SPECIFICATION.md section 64).
        """
        return _Scope(
            is_demo_data=test_case.is_demo_data,
            excluded=history_repo.count_executions_in_other_scope(
                self._session, test_case.id, is_demo_data=test_case.is_demo_data
            ),
        )

    # -- statistics ------------------------------------------------------

    def _statistics(self, test_case_id: uuid.UUID, scope: _Scope) -> dict:
        counts = history_repo.status_counts(
            self._session, test_case_id, is_demo_data=scope.is_demo_data
        )
        return self._statistics_payload(statistics_from_status_counts(counts))

    def _statistics_payload(self, statistics: ExecutionStatistics) -> dict:
        return {
            "total_executions": statistics.total_executions,
            "total_valid_executions": statistics.total_valid_executions,
            "passed": statistics.passed,
            "failed": statistics.failed,
            "skipped": statistics.skipped,
            "blocked": statistics.blocked,
            "errored": statistics.errored,
            "unknown": statistics.unknown,
            "pass_rate": statistics.pass_rate,
            "failure_rate": statistics.failure_rate,
            "minimum_valid_executions": self._minimum,
            "meets_minimum_history": (
                statistics.total_valid_executions >= self._minimum
            ),
        }

    # -- milestones ------------------------------------------------------

    def _milestones(self, test_case_id: uuid.UUID, scope: _Scope) -> dict:
        first = history_repo.boundary_execution(
            self._session,
            test_case_id,
            is_demo_data=scope.is_demo_data,
            newest_first=False,
        )
        latest = history_repo.boundary_execution(
            self._session,
            test_case_id,
            is_demo_data=scope.is_demo_data,
            newest_first=True,
        )
        last_pass = history_repo.boundary_execution(
            self._session,
            test_case_id,
            is_demo_data=scope.is_demo_data,
            newest_first=True,
            statuses=[ExecutionStatus.PASS],
        )
        last_failure = history_repo.boundary_execution(
            self._session,
            test_case_id,
            is_demo_data=scope.is_demo_data,
            newest_first=True,
            statuses=[ExecutionStatus.FAIL],
        )

        return {
            "first_observed": self._execution_reference(first),
            "most_recent": self._execution_reference(latest),
            "most_recent_pass": self._execution_reference(last_pass),
            "most_recent_failure": self._execution_reference(last_failure),
            # Everything that failed after the last pass is the current
            # streak: no pass can lie between them by construction.
            "consecutive_failures": history_repo.count_executions_after(
                self._session,
                test_case_id,
                is_demo_data=scope.is_demo_data,
                status=ExecutionStatus.FAIL,
                after=last_pass,
            ),
            "consecutive_passes": history_repo.count_executions_after(
                self._session,
                test_case_id,
                is_demo_data=scope.is_demo_data,
                status=ExecutionStatus.PASS,
                after=last_failure,
            ),
        }

    @staticmethod
    def _execution_reference(execution: TestExecution | None) -> dict | None:
        if execution is None:
            return None
        return {
            "id": execution.id,
            "status": execution.status,
            "executed_at": execution.executed_at,
            "test_run": execution.test_run,
        }

    # -- timeline --------------------------------------------------------

    def _timeline(self, test_case_id: uuid.UUID, scope: _Scope) -> dict:
        recent_valid = history_repo.recent_valid_executions(
            self._session,
            test_case_id,
            is_demo_data=scope.is_demo_data,
            limit=self._window,
        )
        recent_all = history_repo.full_execution_timeline(
            self._session,
            test_case_id,
            is_demo_data=scope.is_demo_data,
            limit=self._window,
        )
        statuses = [execution.status for execution in recent_valid]
        return {
            "window_size": self._window,
            "recent_valid": [
                self._historical_execution(item) for item in recent_valid
            ],
            "recent_valid_statuses": statuses,
            "recent_all": [
                self._historical_execution(item) for item in recent_all
            ],
            "recent_statistics": self._statistics_payload(
                statistics_from_statuses(statuses)
            ),
        }

    @staticmethod
    def _historical_execution(execution: TestExecution) -> dict:
        return {
            "id": execution.id,
            "status": execution.status,
            "executed_at": execution.executed_at,
            "sequence_index": execution.sequence_index,
            "started_at": execution.started_at,
            "duration_ms": execution.duration_ms,
            "has_failure": execution.failure is not None,
            "test_run": execution.test_run,
            "environment_id": execution.environment_id,
            "is_demo_data": execution.is_demo_data,
        }

    # -- environment history ---------------------------------------------

    def _environment_history(
        self, test_case_id: uuid.UUID, scope: _Scope
    ) -> list[dict]:
        """Per-environment behaviour, ordered by most recently used first."""
        rows = history_repo.environment_status_breakdown(
            self._session, test_case_id, is_demo_data=scope.is_demo_data
        )
        if not rows:
            return []

        grouped: dict[uuid.UUID | None, dict] = {}
        for environment_id, status, count, first_at, last_at in rows:
            entry = grouped.setdefault(
                environment_id,
                {"counts": {}, "first_at": first_at, "last_at": last_at},
            )
            entry["counts"][status] = entry["counts"].get(status, 0) + count
            entry["first_at"] = min(entry["first_at"], first_at)
            entry["last_at"] = max(entry["last_at"], last_at)

        environments = history_repo.load_environments(
            self._session,
            [key for key in grouped if key is not None],
        )

        results = []
        for environment_id, entry in grouped.items():
            counts = entry["counts"]
            statistics = statistics_from_status_counts(counts)
            results.append(
                {
                    "environment": environments.get(environment_id)
                    if environment_id
                    else None,
                    "statistics": self._statistics_payload(statistics),
                    "first_executed_at": entry["first_at"],
                    "last_executed_at": entry["last_at"],
                    "has_passed": statistics.passed > 0,
                    "has_failed": statistics.failed > 0,
                }
            )

        results.sort(key=lambda item: item["last_executed_at"], reverse=True)
        return results

    def _environment_history_for(
        self,
        test_case_id: uuid.UUID,
        scope: _Scope,
        environment_id: uuid.UUID | None,
    ) -> dict | None:
        """The one environment entry matching the failing execution."""
        if environment_id is None:
            return None
        for entry in self._environment_history(test_case_id, scope):
            environment = entry["environment"]
            if environment is not None and environment.id == environment_id:
                return entry
        return None

    # -- failures --------------------------------------------------------

    def _historical_failure(self, failure: Failure) -> dict:
        execution = failure.test_execution
        run = execution.test_run if execution else None
        message = failure.raw_error_message or failure.normalized_error_message

        return {
            "id": failure.id,
            "test_execution_id": failure.test_execution_id,
            "failure_timestamp": failure.failure_timestamp,
            "executed_at": execution.executed_at,
            "failure_type": failure.failure_type,
            "exception_type": failure.exception_type,
            "error_message_excerpt": (
                message[:ERROR_EXCERPT_LENGTH] if message else None
            ),
            "error_message_truncated": bool(
                message and len(message) > ERROR_EXCERPT_LENGTH
            ),
            "stack_trace_available": bool(
                failure.stack_trace or execution.stack_trace
            ),
            "test_run": run,
            "environment": execution.environment,
            "framework": run.framework if run else None,
            "source_format": run.source_format if run else None,
            "failure_signature_id": failure.failure_signature_id,
            "evidence": [
                self._evidence_reference(item)
                for item in sorted(
                    failure.evidence, key=lambda e: e.evidence_type.value
                )
            ],
            "is_demo_data": failure.is_demo_data,
        }

    @staticmethod
    def _evidence_reference(evidence: Evidence) -> dict:
        return {
            "id": evidence.id,
            "evidence_type": evidence.evidence_type,
            "is_available": evidence.is_available,
            "has_file_reference": evidence.file_reference is not None,
        }

    # -- comparison ------------------------------------------------------

    def _comparison(
        self, failure: Failure, execution: TestExecution, scope: _Scope
    ) -> dict:
        previous = history_repo.previous_execution(self._session, execution)
        previous_failure = history_repo.previous_failure_before(
            self._session, failure, execution
        )
        last_pass = history_repo.boundary_execution(
            self._session,
            execution.test_case_id,
            is_demo_data=scope.is_demo_data,
            newest_first=True,
            statuses=[ExecutionStatus.PASS],
        )

        matches_exception: bool | None = None
        if previous_failure is not None:
            if failure.exception_type and previous_failure.exception_type:
                matches_exception = (
                    failure.exception_type == previous_failure.exception_type
                )

        return {
            "current": self._execution_reference(execution),
            "previous": self._execution_reference(previous),
            "is_first_execution": previous is None,
            "status_changed": (
                None if previous is None else previous.status != execution.status
            ),
            "is_first_failure": previous_failure is None,
            "executions_since_last_pass": history_repo.count_executions_after(
                self._session,
                execution.test_case_id,
                is_demo_data=scope.is_demo_data,
                status=ExecutionStatus.FAIL,
                after=last_pass,
            ),
            "previous_failure": (
                self._historical_failure(previous_failure)
                if previous_failure is not None
                else None
            ),
            "matches_previous_exception_type": matches_exception,
        }

    # -- related candidates ----------------------------------------------

    def _related_candidates(
        self,
        failure: Failure,
        execution: TestExecution,
        scope: _Scope,
        previous_failures: list[Failure],
        limit: int,
    ) -> list[dict]:
        """Historical failures matching the current one on stated criteria.

        The pool is bounded and factual: this test's earlier failures, plus -
        once Phase 8 writes signatures - failures of other tests sharing the
        current failure's persisted signature. Ranking is by how many criteria
        matched, then by recency. There is no similarity score, no semantic
        comparison and no model call; that algorithm belongs to Phase 8.
        """
        pool: list[Failure] = list(previous_failures)
        seen = {item.id for item in pool}

        if failure.failure_signature_id is not None:
            for candidate in history_repo.list_failures_with_signature(
                self._session,
                failure.failure_signature_id,
                is_demo_data=scope.is_demo_data,
                limit=limit,
                exclude_failure_id=failure.id,
                exclude_test_case_id=execution.test_case_id,
            ):
                if candidate.id not in seen:
                    seen.add(candidate.id)
                    pool.append(candidate)

        run = execution.test_run
        candidates = []
        for candidate in pool:
            reasons = self._match_reasons(failure, execution, run, candidate)
            if not reasons:
                continue
            candidates.append(
                {
                    "failure": self._historical_failure(candidate),
                    "match_reasons": reasons,
                    "match_count": len(reasons),
                }
            )

        candidates.sort(
            key=lambda item: (
                item["match_count"],
                item["failure"]["executed_at"],
            ),
            reverse=True,
        )
        return candidates[:limit]

    @staticmethod
    def _match_reasons(
        failure: Failure,
        execution: TestExecution,
        run,
        candidate: Failure,
    ) -> list[str]:
        candidate_execution = candidate.test_execution
        candidate_run = candidate_execution.test_run if candidate_execution else None
        reasons: list[str] = []

        if candidate_execution.test_case_id == execution.test_case_id:
            reasons.append(MATCH_SAME_TEST_CASE)
        if (
            run is not None
            and candidate_run is not None
            and run.framework == candidate_run.framework
        ):
            reasons.append(MATCH_SAME_FRAMEWORK)
        if (
            execution.environment_id is not None
            and candidate_execution.environment_id == execution.environment_id
        ):
            reasons.append(MATCH_SAME_ENVIRONMENT)
        if (
            failure.exception_type
            and candidate.exception_type == failure.exception_type
        ):
            reasons.append(MATCH_SAME_EXCEPTION_TYPE)
        if (
            failure.failure_signature_id is not None
            and candidate.failure_signature_id == failure.failure_signature_id
        ):
            reasons.append(MATCH_SAME_FAILURE_SIGNATURE)

        return reasons
