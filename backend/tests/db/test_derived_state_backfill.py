"""The Phase 13 backfill agrees with the service that maintains the columns.

The rule "what classification does this failure carry" is now written down
three times: once in Python (``derived_state.effective_classification``), once
in the analytics aggregate SQL, and once more in the backfill migration. Three
expressions of one rule drift apart silently unless something checks them
against each other, and this is that check.

The migration is run here as SQL against real PostgreSQL - not re-implemented
- so what is under test is the statement that will actually run on a
production database.

Reference: docs/06_DATA_MODEL.md sections 9.2, 56
           alembic/versions/e5b7c19f4d02_phase_13_backfill_derived_failure_state.py
"""

from __future__ import annotations

import importlib.util
import pathlib

import pytest
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.db.models import (
    AIAnalysisStatus,
    AnalysisStatus,
    ExecutionStatus,
    FailureClassification,
    FailureType,
    HumanReview,
    HumanReviewDecision,
)
from app.services.derived_state import sync_failure_derived_state
from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
)

MIGRATION = (
    pathlib.Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "e5b7c19f4d02_phase_13_backfill_derived_failure_state.py"
)


def _migration_sql():
    """Load the migration module for its SQL, without running alembic."""
    spec = importlib.util.spec_from_file_location("backfill_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.BACKFILL_FAILURES, module.BACKFILL_RUNS


def seed(session: Session, *, run=None, suite=None):
    suite = suite or make_suite(session)
    run = run if run is not None else make_run(session, suite=suite)
    execution = make_execution(
        session,
        run=run,
        test_case=make_test_case(session, suite=suite),
        status=ExecutionStatus.FAIL,
    )
    return make_failure(session, execution=execution)


def add_review(session: Session, failure, decision, classification=None):
    """Insert a decision the way the service does.

    ``created_at`` is sent as ``clock_timestamp()``, not left to the column
    default. The default is PostgreSQL's transaction-scoped ``now()``, so two
    decisions written in one transaction would share it exactly and "which
    review stands" would fall to a random primary key. That is the ambiguity
    the review service exists to avoid, and a fixture that reintroduced it
    would be testing something the product never does.
    """
    review = HumanReview(
        failure_id=failure.id,
        decision=decision,
        final_classification=classification,
        reviewer_id="qa.lead",
        created_at=func.clock_timestamp(),
    )
    session.add(review)
    session.flush()
    session.refresh(review, ["created_at"])
    return review


@pytest.mark.db
class TestBackfillMatchesTheService:
    @pytest.mark.parametrize(
        ("analysis_status", "classification", "review", "review_class"),
        [
            # Never analysed, never reviewed.
            (None, None, None, None),
            # A completed analysis and nothing else.
            (
                AIAnalysisStatus.COMPLETED,
                FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
                None,
                None,
            ),
            # An analysis that did not produce a result.
            (AIAnalysisStatus.FAILED, None, None, None),
            (AIAnalysisStatus.INVALID_OUTPUT, None, None, None),
            (AIAnalysisStatus.CANCELLED, None, None, None),
            # A human agreeing with the AI.
            (
                AIAnalysisStatus.COMPLETED,
                FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
                HumanReviewDecision.ACCEPT,
                FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            ),
            # A human overriding it.
            (
                AIAnalysisStatus.COMPLETED,
                FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
                HumanReviewDecision.OVERRIDE,
                FailureClassification.TEST_SCRIPT_ISSUE,
            ),
            # Decisions that record no classification of their own.
            (
                AIAnalysisStatus.COMPLETED,
                FailureClassification.FLAKY_UNSTABLE_TEST,
                HumanReviewDecision.REJECT,
                None,
            ),
            (
                AIAnalysisStatus.COMPLETED,
                FailureClassification.FLAKY_UNSTABLE_TEST,
                HumanReviewDecision.NEEDS_MORE_INVESTIGATION,
                None,
            ),
            # A review with no analysis behind it at all.
            (None, None, HumanReviewDecision.OVERRIDE, FailureClassification.TEST_SCRIPT_ISSUE),
        ],
    )
    def test_every_combination_lands_on_the_same_answer(
        self, session, analysis_status, classification, review, review_class
    ):
        failure = seed(session)
        if analysis_status is not None:
            make_analysis(
                session,
                failure=failure,
                status=analysis_status,
                classification=classification,
                confidence_score=70 if classification else None,
                is_current=True,
            )
        if review is not None:
            add_review(session, failure, review, review_class)

        # What the service says.
        sync_failure_derived_state(session, failure)
        expected = (failure.failure_type, failure.analysis_status)

        # Reset the columns to the pre-Phase-13 defaults, then run the
        # migration's own SQL over them.
        session.execute(
            text(
                "UPDATE failures SET failure_type = 'UNCLASSIFIED', "
                "analysis_status = 'NOT_ANALYZED' WHERE id = :id"
            ),
            {"id": failure.id},
        )
        failures_sql, _ = _migration_sql()
        session.execute(text(failures_sql))
        session.expire(failure)

        assert (failure.failure_type, failure.analysis_status) == expected

    def test_the_latest_review_wins_in_both_expressions(self, session):
        """A superseded decision must not be resurrected by either path."""
        failure = seed(session)
        make_analysis(
            session,
            failure=failure,
            status=AIAnalysisStatus.COMPLETED,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            is_current=True,
        )
        add_review(
            session,
            failure,
            HumanReviewDecision.OVERRIDE,
            FailureClassification.TEST_SCRIPT_ISSUE,
        )
        # The reviewer changes their mind and records no classification. The
        # AI's conclusion stands again beneath the rejection.
        add_review(session, failure, HumanReviewDecision.REJECT, None)

        sync_failure_derived_state(session, failure)
        assert failure.failure_type is FailureType.GENUINE_FUNCTIONAL_DEFECT

        session.execute(
            text(
                "UPDATE failures SET failure_type = 'UNCLASSIFIED' WHERE id = :id"
            ),
            {"id": failure.id},
        )
        failures_sql, _ = _migration_sql()
        session.execute(text(failures_sql))
        session.expire(failure)

        assert failure.failure_type is FailureType.GENUINE_FUNCTIONAL_DEFECT

    def test_the_run_rollup_matches_too(self, session):
        suite = make_suite(session)
        run = make_run(session, suite=suite)
        analysed = seed(session, run=run, suite=suite)
        seed(session, run=run, suite=suite)
        make_analysis(
            session,
            failure=analysed,
            status=AIAnalysisStatus.COMPLETED,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            is_current=True,
        )

        sync_failure_derived_state(session, analysed)
        expected = run.analysis_status
        assert expected is AnalysisStatus.PARTIALLY_COMPLETED

        session.execute(
            text(
                "UPDATE test_runs SET analysis_status = 'NOT_ANALYZED' "
                "WHERE id = :id"
            ),
            {"id": run.id},
        )
        _, runs_sql = _migration_sql()
        session.execute(text(runs_sql))
        session.expire(run)

        assert run.analysis_status is expected

    def test_running_the_backfill_twice_changes_nothing(self, session):
        failure = seed(session)
        make_analysis(
            session,
            failure=failure,
            status=AIAnalysisStatus.COMPLETED,
            classification=FailureClassification.ENVIRONMENT_DATA_ISSUE,
            is_current=True,
        )

        failures_sql, runs_sql = _migration_sql()
        for _ in range(2):
            session.execute(text(failures_sql))
            session.execute(text(runs_sql))
        session.expire(failure)

        assert failure.failure_type is FailureType.ENVIRONMENT_DATA_ISSUE
        assert failure.analysis_status is AnalysisStatus.COMPLETED

    def test_the_backfill_does_not_touch_source_data(self, session):
        failure = seed(session)
        make_analysis(
            session,
            failure=failure,
            status=AIAnalysisStatus.COMPLETED,
            classification=FailureClassification.TEST_SCRIPT_ISSUE,
            is_current=True,
        )
        before = (
            failure.raw_error_message,
            failure.stack_trace,
            failure.failure_status,
        )

        failures_sql, runs_sql = _migration_sql()
        session.execute(text(failures_sql))
        session.execute(text(runs_sql))
        session.expire(failure)

        assert (
            failure.raw_error_message,
            failure.stack_trace,
            failure.failure_status,
        ) == before
