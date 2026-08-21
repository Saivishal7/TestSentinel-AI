"""Application services for the resources Phase 3 exposes.

Services sit between the API and persistence. They decide what a missing
resource means, assemble anything a response needs from more than one query,
and keep route handlers free of business decisions
(docs/05_SYSTEM_ARCHITECTURE.md section 26).

Right now each service is thin, because reading a resource is a thin
operation. They exist as the seam that later phases extend: analysis
orchestration, historical retrieval, flakiness refresh, review handling and
Jira approval all belong at this layer, not in routes.

Reference: docs/05_SYSTEM_ARCHITECTURE.md section 26
           docs/10_API_SPECIFICATION.md sections 68, 71
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models import (
    AnalysisStatus,
    ExecutionStatus,
    Failure,
    FailureType,
    TestCase,
    TestRun,
    TestRunStatus,
)
from app.repositories import failures as failure_repo
from app.repositories import test_cases as test_case_repo
from app.repositories import test_runs as test_run_repo
from app.schemas.common import Page


class TestRunService:
    """Read access to ingested test runs."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_runs(self, **filters) -> Page:
        return test_run_repo.list_test_runs(self._session, **filters)

    def get_run(self, run_id: uuid.UUID) -> TestRun:
        run = test_run_repo.get_test_run(self._session, run_id)
        if run is None:
            raise NotFoundError(
                "The requested test run does not exist.", code="TEST_RUN_NOT_FOUND"
            )
        return run

    def list_executions(self, run_id: uuid.UUID, **filters) -> Page:
        # Confirm the run exists first, so a caller asking about a run that was
        # never ingested gets 404 rather than a misleading empty page.
        self.get_run(run_id)
        return test_run_repo.list_run_executions(self._session, run_id, **filters)


class TestCaseService:
    """Read access to logical test cases and their execution history."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_cases(self, **filters) -> Page:
        return test_case_repo.list_test_cases(self._session, **filters)

    def get_case(self, test_case_id: uuid.UUID) -> TestCase:
        test_case = test_case_repo.get_test_case(self._session, test_case_id)
        if test_case is None:
            raise NotFoundError(
                "The requested test case does not exist.",
                code="TEST_CASE_NOT_FOUND",
            )
        return test_case

    def get_execution_counts(
        self, test_case_id: uuid.UUID, *, is_demo_data: bool = False
    ) -> dict[str, int | float | None]:
        return test_case_repo.get_execution_counts(
            self._session, test_case_id, is_demo_data=is_demo_data
        )

    def get_case_detail(self, test_case_id: uuid.UUID) -> TestCase:
        """A test case with its execution tallies assembled for the API.

        The counts come from a separate aggregate query and are attached as a
        transient attribute - not a mapped column, never persisted - so the
        response schema can read the whole view from one object.

        Counts are scoped to the test case's own demo flag, so a real test's
        totals can never absorb seeded demonstration executions
        (docs/10_API_SPECIFICATION.md section 64).
        """
        test_case = self.get_case(test_case_id)
        test_case.execution_counts = self.get_execution_counts(
            test_case_id, is_demo_data=test_case.is_demo_data
        )
        return test_case

    def list_executions(self, test_case_id: uuid.UUID, **filters) -> Page:
        self.get_case(test_case_id)
        return test_case_repo.list_case_executions(
            self._session, test_case_id, **filters
        )


class FailureService:
    """Read access to failures awaiting or having completed triage."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_failures(self, **filters) -> Page:
        return failure_repo.list_failures(self._session, **filters)

    def get_failure(self, failure_id: uuid.UUID) -> Failure:
        failure = failure_repo.get_failure(self._session, failure_id)
        if failure is None:
            raise NotFoundError(
                "The requested failure does not exist.", code="FAILURE_NOT_FOUND"
            )
        return failure
