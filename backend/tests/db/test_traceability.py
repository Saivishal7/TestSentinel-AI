"""The chain the product is built on must hold end to end.

TestRun -> TestExecution -> Failure -> Evidence
                               |
                               +-> AIAnalysis (versioned) -> Recommendation
                               +-> HumanReview / HumanFeedback
                               +-> JiraDraft -> JiraIssue

These tests walk that chain in both directions, and check that later stages
never destroy earlier ones.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_execution_sequence,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
)


class TestAnalysisVersionHistory:
    def test_reanalysis_adds_a_version_and_keeps_the_old_one(
        self, session: Session
    ) -> None:
        from app.db.models import AIAnalysis, FailureClassification

        failure = make_failure(session)
        v1 = make_analysis(
            session,
            failure=failure,
            analysis_version=1,
            classification=FailureClassification.ENVIRONMENT_DATA_ISSUE,
            confidence_score=60,
        )
        v2 = make_analysis(
            session,
            failure=failure,
            analysis_version=2,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            confidence_score=91,
        )
        v3 = make_analysis(
            session, failure=failure, analysis_version=3, is_current=True
        )
        session.flush()

        stored = session.execute(
            select(AIAnalysis)
            .where(AIAnalysis.failure_id == failure.id)
            .order_by(AIAnalysis.analysis_version)
        ).scalars().all()

        assert [a.analysis_version for a in stored] == [1, 2, 3]
        # v1's conclusion survives untouched after two re-analyses.
        assert stored[0].classification is FailureClassification.ENVIRONMENT_DATA_ISSUE
        assert stored[0].confidence_score == 60
        assert {v1.id, v2.id, v3.id} == {a.id for a in stored}

    def test_version_numbers_are_unique_per_failure(self, session: Session) -> None:
        failure = make_failure(session)
        make_analysis(session, failure=failure, analysis_version=1)

        with pytest.raises(IntegrityError), session.begin_nested():
            make_analysis(session, failure=failure, analysis_version=1)

    def test_only_one_analysis_can_be_current(self, session: Session) -> None:
        failure = make_failure(session)
        make_analysis(session, failure=failure, analysis_version=1, is_current=True)

        with pytest.raises(IntegrityError), session.begin_nested():
            make_analysis(session, failure=failure, analysis_version=2, is_current=True)

    def test_current_analysis_is_findable_without_deleting_history(
        self, session: Session
    ) -> None:
        from app.db.models import AIAnalysis

        failure = make_failure(session)
        make_analysis(session, failure=failure, analysis_version=1, is_current=False)
        current = make_analysis(
            session, failure=failure, analysis_version=2, is_current=True
        )
        session.flush()

        found = session.execute(
            select(AIAnalysis).where(
                AIAnalysis.failure_id == failure.id, AIAnalysis.is_current.is_(True)
            )
        ).scalar_one()

        assert found.id == current.id
        assert len(failure.analyses) == 2

    def test_different_failures_may_each_have_a_current_analysis(
        self, session: Session
    ) -> None:
        first = make_analysis(session, is_current=True)
        second = make_analysis(session, is_current=True)
        session.flush()
        assert first.failure_id != second.failure_id


class TestHumanDecisionsStaySeparate:
    def test_override_does_not_touch_the_ai_analysis(self, session: Session) -> None:
        """The canonical case: AI said one thing, a human decided another."""
        from app.db.models import (
            FailureClassification,
            HumanReview,
            HumanReviewDecision,
        )

        failure = make_failure(session)
        analysis = make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.ENVIRONMENT_DATA_ISSUE,
            confidence_score=82,
            is_current=True,
        )

        review = HumanReview(
            failure_id=failure.id,
            analysis_id=analysis.id,
            reviewer_id="qa-reviewer-1",
            decision=HumanReviewDecision.OVERRIDE,
            final_classification=FailureClassification.TEST_SCRIPT_ISSUE,
            notes="locator no longer matches the UI",
        )
        session.add(review)
        session.flush()
        session.refresh(analysis)

        # Both decisions remain readable, side by side.
        assert analysis.classification is FailureClassification.ENVIRONMENT_DATA_ISSUE
        assert analysis.confidence_score == 82
        assert review.final_classification is FailureClassification.TEST_SCRIPT_ISSUE
        assert review.analysis_id == analysis.id

    def test_accept_records_agreement_without_editing_the_analysis(
        self, session: Session
    ) -> None:
        from app.db.models import (
            FailureClassification,
            HumanReview,
            HumanReviewDecision,
        )

        analysis = make_analysis(
            session, classification=FailureClassification.FLAKY_UNSTABLE_TEST
        )
        review = HumanReview(
            failure_id=analysis.failure_id,
            analysis_id=analysis.id,
            decision=HumanReviewDecision.ACCEPT,
        )
        session.add(review)
        session.flush()

        assert analysis.classification is FailureClassification.FLAKY_UNSTABLE_TEST
        assert review.final_classification is None

    def test_multiple_reviews_accumulate(self, session: Session) -> None:
        from app.db.models import (
            FailureClassification,
            HumanReview,
            HumanReviewDecision,
        )

        failure = make_failure(session)
        analysis = make_analysis(session, failure=failure)
        session.add_all(
            [
                HumanReview(
                    failure_id=failure.id,
                    analysis_id=analysis.id,
                    decision=HumanReviewDecision.NEEDS_MORE_INVESTIGATION,
                ),
                HumanReview(
                    failure_id=failure.id,
                    analysis_id=analysis.id,
                    decision=HumanReviewDecision.OVERRIDE,
                    final_classification=FailureClassification.TEST_SCRIPT_ISSUE,
                ),
            ]
        )
        session.flush()
        assert len(failure.human_reviews) == 2

    def test_feedback_is_stored_against_the_analysis_it_judges(
        self, session: Session
    ) -> None:
        from app.db.models import (
            FailureClassification,
            HumanFeedback,
            HumanFeedbackType,
        )

        analysis = make_analysis(
            session, classification=FailureClassification.ENVIRONMENT_DATA_ISSUE
        )
        feedback = HumanFeedback(
            analysis_id=analysis.id,
            failure_id=analysis.failure_id,
            feedback_type=HumanFeedbackType.INCORRECT,
            correct_classification=FailureClassification.TEST_SCRIPT_ISSUE,
            comment="outdated locator",
        )
        session.add(feedback)
        session.flush()
        session.refresh(analysis)

        assert feedback in analysis.human_feedback
        # Feedback is evaluation data; it never rewrites the analysis.
        assert analysis.classification is FailureClassification.ENVIRONMENT_DATA_ISSUE

    def test_quarantine_review_separates_recommended_from_accepted(
        self, session: Session
    ) -> None:
        from decimal import Decimal

        from app.db.models import QuarantineReview, QuarantineReviewStatus

        test_case = make_test_case(session)
        failure = make_failure(session)
        review = QuarantineReview(
            test_case_id=test_case.id,
            triggering_failure_id=failure.id,
            status=QuarantineReviewStatus.RECOMMENDED,
            reason="high historical instability",
            flakiness_value=Decimal("68.00"),
        )
        session.add(review)
        session.flush()

        assert review.status is QuarantineReviewStatus.RECOMMENDED
        assert review.reviewed_at is None

        # A human accepting is a separate, recorded step - and still does not
        # disable the test.
        review.status = QuarantineReviewStatus.ACCEPTED
        review.reviewer_id = "qa-lead-1"
        review.reviewed_at = datetime.now(UTC)
        session.flush()

        assert review.status is QuarantineReviewStatus.ACCEPTED
        assert test_case.quarantine_reviews == [review]


class TestJiraTraceability:
    def test_full_chain_from_issue_back_to_run(self, session: Session) -> None:
        from app.db.models import (
            FailureClassification,
            JiraDraft,
            JiraDraftStatus,
            JiraIssue,
        )

        suite = make_suite(session)
        run = make_run(session, suite=suite)
        test_case = make_test_case(session, suite=suite)
        execution = make_execution(session, run=run, test_case=test_case)
        failure = make_failure(session, execution=execution)
        analysis = make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            is_current=True,
        )

        draft = JiraDraft(
            failure_id=failure.id,
            analysis_id=analysis.id,
            test_run_id=run.id,
            title="Checkout fails with HTTP 500",
            status=JiraDraftStatus.APPROVED,
            approved_by="qa-reviewer-1",
            approved_at=datetime.now(UTC),
        )
        session.add(draft)
        session.flush()

        issue = JiraIssue(
            jira_draft_id=draft.id,
            failure_id=failure.id,
            external_issue_key="PROJ-1245",
            jira_project="PROJ",
        )
        session.add(issue)
        session.flush()

        # Walk backwards, exactly as the UI must be able to.
        assert issue.jira_draft is draft
        assert issue.jira_draft.failure is failure
        assert failure.test_execution is execution
        assert execution.test_run is run
        assert execution.test_case is test_case
        assert run.suite is suite

    def test_draft_records_approval_for_backend_verification(
        self, session: Session
    ) -> None:
        """Approval is data the backend can check, not frontend state."""
        from app.db.models import JiraDraft, JiraDraftStatus

        failure = make_failure(session)
        draft = JiraDraft(failure_id=failure.id, status=JiraDraftStatus.DRAFT)
        session.add(draft)
        session.flush()

        assert draft.status is JiraDraftStatus.DRAFT
        assert draft.approved_at is None
        assert draft.approved_by is None

        draft.status = JiraDraftStatus.APPROVED
        draft.approved_by = "qa-reviewer-1"
        draft.approved_at = datetime.now(UTC)
        session.flush()

        assert draft.approved_by == "qa-reviewer-1"

    def test_ai_draft_content_survives_human_editing(self, session: Session) -> None:
        from app.db.models import JiraDraft, JiraDraftStatus

        failure = make_failure(session)
        ai_summary = "Checkout returned HTTP 500 during payment processing."
        draft = JiraDraft(
            failure_id=failure.id,
            summary=ai_summary,
            status=JiraDraftStatus.DRAFT,
            ai_generated_snapshot={"summary": ai_summary},
        )
        session.add(draft)
        session.flush()

        draft.summary = "Payment fails at checkout (edited by QA)"
        draft.status = JiraDraftStatus.EDITED
        session.flush()
        session.refresh(draft)

        assert draft.summary != ai_summary
        assert draft.ai_generated_snapshot["summary"] == ai_summary

    def test_unpopulated_draft_fields_stay_null(self, session: Session) -> None:
        """Unsupported fields are left empty, never filled with invention."""
        from app.db.models import JiraDraft

        failure = make_failure(session)
        draft = JiraDraft(failure_id=failure.id, title="Only what evidence supports")
        session.add(draft)
        session.flush()

        assert draft.steps_to_reproduce is None
        assert draft.expected_result is None


class TestHistoricalReconstruction:
    def test_pass_fail_sequence_is_reconstructable(self, session: Session) -> None:
        from app.db.models import ExecutionStatus, TestExecution

        sequence = ["PASS", "PASS", "FAIL", "PASS", "FAIL"]
        test_case, _ = make_execution_sequence(session, sequence)
        session.flush()

        stored = session.execute(
            select(TestExecution)
            .where(TestExecution.test_case_id == test_case.id)
            .order_by(TestExecution.executed_at, TestExecution.sequence_index)
        ).scalars().all()

        assert [e.status.value for e in stored] == sequence

    def test_ordering_uses_timestamps_not_insertion_order(
        self, session: Session
    ) -> None:
        """Transitions must never be computed from insertion order."""
        from app.db.models import ExecutionStatus, TestExecution

        test_case = make_test_case(session)
        base = datetime.now(UTC) - timedelta(hours=10)

        # Insert deliberately out of chronological order.
        make_execution(
            session, run=make_run(session), test_case=test_case,
            status=ExecutionStatus.FAIL, executed_at=base + timedelta(hours=2),
        )
        make_execution(
            session, run=make_run(session), test_case=test_case,
            status=ExecutionStatus.PASS, executed_at=base,
        )
        make_execution(
            session, run=make_run(session), test_case=test_case,
            status=ExecutionStatus.PASS, executed_at=base + timedelta(hours=1),
        )
        session.flush()

        ordered = session.execute(
            select(TestExecution)
            .where(TestExecution.test_case_id == test_case.id)
            .order_by(TestExecution.executed_at, TestExecution.sequence_index)
        ).scalars().all()

        assert [e.status.value for e in ordered] == ["PASS", "PASS", "FAIL"]

    def test_non_pass_fail_statuses_remain_visible(self, session: Session) -> None:
        """Skipped and blocked stay as history even though flakiness ignores them."""
        from app.db.models import ExecutionStatus, TestExecution

        test_case, _ = make_execution_sequence(
            session, ["PASS", "SKIPPED", "FAIL", "BLOCKED", "PASS"]
        )
        session.flush()

        stored = session.execute(
            select(TestExecution)
            .where(TestExecution.test_case_id == test_case.id)
            .order_by(TestExecution.executed_at)
        ).scalars().all()
        assert [e.status.value for e in stored] == [
            "PASS", "SKIPPED", "FAIL", "BLOCKED", "PASS",
        ]

        valid = [
            e for e in stored
            if e.status in (ExecutionStatus.PASS, ExecutionStatus.FAIL)
        ]
        assert len(valid) == 3

    def test_history_spans_runs_for_one_test_case(self, session: Session) -> None:
        test_case, executions = make_execution_sequence(
            session, ["PASS", "FAIL", "PASS", "FAIL", "PASS", "FAIL"]
        )
        session.flush()
        assert len(test_case.executions) == 6
        assert len({e.test_run_id for e in executions}) == 6
