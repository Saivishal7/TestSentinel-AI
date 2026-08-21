"""Source data survives everything that happens downstream.

The rule under test throughout: derived records - analyses, signatures,
clusters, reviews, Jira drafts - are added alongside source evidence and can
never overwrite or silently delete it (docs/06_DATA_MODEL.md sections 35, 39).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_failure,
    make_run,
    make_test_case,
    unique_suffix,
)


class TestSourceDataPreservation:
    def test_analysis_does_not_alter_the_execution(self, session: Session) -> None:
        from app.db.models import ExecutionStatus, FailureClassification

        original_error = "AssertionError: expected 200 but got 500"
        original_trace = "at com.example.Checkout.pay(Checkout.java:42)"
        execution = make_execution(
            session,
            status=ExecutionStatus.FAIL,
            error_message=original_error,
            stack_trace=original_trace,
            stdout="synthetic stdout",
        )
        failure = make_failure(
            session,
            execution=execution,
            raw_error_message=original_error,
            stack_trace=original_trace,
        )

        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            summary="An AI-authored summary that must not touch the source.",
            is_current=True,
        )
        session.flush()
        session.refresh(execution)
        session.refresh(failure)

        assert execution.error_message == original_error
        assert execution.stack_trace == original_trace
        assert execution.stdout == "synthetic stdout"
        assert execution.status is ExecutionStatus.FAIL
        assert failure.raw_error_message == original_error

    def test_normalization_is_stored_beside_the_raw_value(
        self, session: Session
    ) -> None:
        raw = "FAILED: AssertionError: Expected 200 but got 500"
        failure = make_failure(session, raw_error_message=raw)

        failure.normalized_error_message = "Expected 200 but got 500"
        failure.exception_type = "AssertionError"
        session.flush()
        session.refresh(failure)

        # Both representations coexist; the raw one is untouched.
        assert failure.raw_error_message == raw
        assert failure.normalized_error_message == "Expected 200 but got 500"

    def test_evidence_is_untouched_by_analysis(self, session: Session) -> None:
        from app.db.models import Evidence, EvidenceType

        failure = make_failure(session)
        evidence = Evidence(
            test_execution_id=failure.test_execution_id,
            failure_id=failure.id,
            evidence_type=EvidenceType.LOG,
            content="synthetic log line",
        )
        session.add(evidence)
        session.flush()

        make_analysis(session, failure=failure, is_current=True)
        session.flush()
        session.refresh(evidence)

        assert evidence.content == "synthetic log line"
        assert evidence.is_available is True

    def test_reanalysis_leaves_source_and_prior_analysis_intact(
        self, session: Session
    ) -> None:
        from app.db.models import AIAnalysis, FailureClassification

        execution = make_execution(session, error_message="original source error")
        failure = make_failure(
            session, execution=execution, raw_error_message="original source error"
        )
        v1 = make_analysis(
            session,
            failure=failure,
            analysis_version=1,
            classification=FailureClassification.NEEDS_HUMAN_REVIEW,
        )
        make_analysis(
            session,
            failure=failure,
            analysis_version=2,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            is_current=True,
        )
        session.flush()
        session.refresh(execution)
        session.refresh(v1)

        assert execution.error_message == "original source error"
        assert v1.classification is FailureClassification.NEEDS_HUMAN_REVIEW
        assert (
            session.execute(
                select(AIAnalysis).where(AIAnalysis.failure_id == failure.id)
            ).scalars().all().__len__()
            == 2
        )


class TestDeletionBehaviour:
    def test_run_with_executions_cannot_be_deleted(self, session: Session) -> None:
        """Historical intelligence is protected by RESTRICT, not cascade."""
        run = make_run(session)
        make_execution(session, run=run)
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.delete(run)
            session.flush()

    def test_execution_with_a_failure_cannot_be_deleted(
        self, session: Session
    ) -> None:
        execution = make_execution(session)
        make_failure(session, execution=execution)
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.delete(execution)
            session.flush()

    def test_failure_with_an_analysis_cannot_be_deleted(
        self, session: Session
    ) -> None:
        failure = make_failure(session)
        make_analysis(session, failure=failure)
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.delete(failure)
            session.flush()

    def test_analysis_with_human_feedback_cannot_be_deleted(
        self, session: Session
    ) -> None:
        """A human decision must not be erasable by pruning the analysis."""
        from app.db.models import HumanFeedback, HumanFeedbackType

        analysis = make_analysis(session)
        session.add(
            HumanFeedback(
                analysis_id=analysis.id,
                failure_id=analysis.failure_id,
                feedback_type=HumanFeedbackType.CORRECT,
            )
        )
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.delete(analysis)
            session.flush()

    def test_draft_with_an_issue_cannot_be_deleted(self, session: Session) -> None:
        from app.db.models import JiraDraft, JiraDraftStatus, JiraIssue

        failure = make_failure(session)
        draft = JiraDraft(
            failure_id=failure.id,
            status=JiraDraftStatus.SUBMITTED,
            approved_at=datetime.now(UTC),
        )
        session.add(draft)
        session.flush()
        session.add(
            JiraIssue(
                jira_draft_id=draft.id,
                failure_id=failure.id,
                external_issue_key="PROJ-777",
            )
        )
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.delete(draft)
            session.flush()

    def test_deleting_a_signature_keeps_the_failure(self, session: Session) -> None:
        """Losing a derived grouping must not destroy source data."""
        from app.db.models import Failure, FailureSignature

        signature = FailureSignature(
            signature_key=f"TIMEOUT::{unique_suffix()}", exception_type="TimeoutError"
        )
        session.add(signature)
        session.flush()

        failure = make_failure(
            session,
            failure_signature_id=signature.id,
            raw_error_message="synthetic timeout",
        )
        session.flush()
        failure_id = failure.id

        session.delete(signature)
        session.flush()
        session.expire_all()

        survivor = session.get(Failure, failure_id)
        assert survivor is not None
        assert survivor.failure_signature_id is None
        assert survivor.raw_error_message == "synthetic timeout"

    def test_deleting_a_cluster_keeps_the_failure(self, session: Session) -> None:
        from app.db.models import Failure, FailureCluster

        cluster = FailureCluster(name=f"cluster-{unique_suffix()}")
        session.add(cluster)
        session.flush()

        failure = make_failure(session, failure_cluster_id=cluster.id)
        session.flush()
        failure_id = failure.id

        session.delete(cluster)
        session.flush()
        session.expire_all()

        survivor = session.get(Failure, failure_id)
        assert survivor is not None
        assert survivor.failure_cluster_id is None

    def test_unreferenced_records_can_still_be_deleted(
        self, session: Session
    ) -> None:
        """RESTRICT protects history; it does not make the schema immovable."""
        from app.db.models import TestRun

        run = make_run(session)
        run_id = run.id
        session.delete(run)
        session.flush()
        assert session.get(TestRun, run_id) is None


class TestDerivedFieldsDoNotReplaceRecords:
    def test_failure_type_is_a_view_not_a_replacement(
        self, session: Session
    ) -> None:
        """The denormalized classification never stands in for the records."""
        from app.db.models import (
            FailureClassification,
            FailureType,
            HumanReview,
            HumanReviewDecision,
        )

        failure = make_failure(session)
        analysis = make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.ENVIRONMENT_DATA_ISSUE,
            is_current=True,
        )
        failure.failure_type = FailureType.ENVIRONMENT_DATA_ISSUE
        session.flush()

        review = HumanReview(
            failure_id=failure.id,
            analysis_id=analysis.id,
            decision=HumanReviewDecision.OVERRIDE,
            final_classification=FailureClassification.TEST_SCRIPT_ISSUE,
        )
        session.add(review)
        failure.failure_type = FailureType.TEST_SCRIPT_ISSUE
        session.flush()
        session.refresh(analysis)

        # The effective view moved; the AI's record did not.
        assert failure.failure_type is FailureType.TEST_SCRIPT_ISSUE
        assert analysis.classification is FailureClassification.ENVIRONMENT_DATA_ISSUE
        assert review.final_classification is FailureClassification.TEST_SCRIPT_ISSUE

    def test_flakiness_result_never_replaces_the_executions(
        self, session: Session
    ) -> None:
        from decimal import Decimal

        from app.db.models import (
            FlakinessLevel,
            FlakinessResult,
            FlakinessTrend,
            TestExecution,
        )
        from tests.db.conftest import make_execution_sequence

        test_case, _ = make_execution_sequence(
            session, ["PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS"]
        )
        session.add(
            FlakinessResult(
                test_case_id=test_case.id,
                is_current=True,
                total_valid_executions=6,
                passed_executions=4,
                failed_executions=2,
                transition_count=4,
                possible_transitions=5,
                failure_rate=Decimal("33.33"),
                flakiness_score=Decimal("80.00"),
                flakiness_level=FlakinessLevel.CRITICAL,
                trend=FlakinessTrend.WORSENING,
                calculation_version="1.0",
            )
        )
        session.flush()

        # The summary exists, and so does everything it was computed from.
        executions = session.execute(
            select(TestExecution)
            .where(TestExecution.test_case_id == test_case.id)
            .order_by(TestExecution.executed_at)
        ).scalars().all()
        assert [e.status.value for e in executions] == [
            "PASS", "FAIL", "PASS", "PASS", "FAIL", "PASS",
        ]

    def test_only_one_current_flakiness_result_per_case(
        self, session: Session
    ) -> None:
        from app.db.models import FlakinessLevel, FlakinessResult, FlakinessTrend

        test_case = make_test_case(session)

        def _result(**kwargs):
            return FlakinessResult(
                test_case_id=test_case.id,
                total_valid_executions=5,
                passed_executions=3,
                failed_executions=2,
                transition_count=2,
                possible_transitions=4,
                flakiness_level=FlakinessLevel.MODERATE,
                trend=FlakinessTrend.STABLE,
                calculation_version="1.0",
                **kwargs,
            )

        session.add(_result(is_current=True))
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(_result(is_current=True))
            session.flush()
