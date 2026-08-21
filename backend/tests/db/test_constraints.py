"""Constraints the database itself enforces.

Each test drives real PostgreSQL DDL, so these verify actual database
behaviour rather than ORM-side validation that an application bug could
bypass. Violations run inside a savepoint so the surrounding transaction stays
usable.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
    unique_suffix,
)


class TestForeignKeyEnforcement:
    def test_execution_requires_an_existing_run(self, session: Session) -> None:
        from app.db.models import ExecutionStatus, TestExecution

        test_case = make_test_case(session)
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                TestExecution(
                    test_run_id=uuid.uuid4(),  # does not exist
                    test_case_id=test_case.id,
                    status=ExecutionStatus.FAIL,
                    executed_at=datetime.now(UTC),
                )
            )
            session.flush()

    def test_execution_requires_an_existing_test_case(self, session: Session) -> None:
        from app.db.models import ExecutionStatus, TestExecution

        run = make_run(session)
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                TestExecution(
                    test_run_id=run.id,
                    test_case_id=uuid.uuid4(),
                    status=ExecutionStatus.FAIL,
                    executed_at=datetime.now(UTC),
                )
            )
            session.flush()

    def test_failure_cannot_be_orphaned(self, session: Session) -> None:
        from app.db.models import Failure

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(Failure(test_execution_id=uuid.uuid4()))
            session.flush()

    def test_analysis_cannot_exist_without_a_failure(self, session: Session) -> None:
        from app.db.models import AIAnalysis, AIAnalysisStatus

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                AIAnalysis(
                    failure_id=uuid.uuid4(),
                    analysis_version=1,
                    status=AIAnalysisStatus.PENDING,
                )
            )
            session.flush()

    def test_jira_issue_requires_a_draft(self, session: Session) -> None:
        from app.db.models import JiraIssue

        failure = make_failure(session)
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                JiraIssue(
                    jira_draft_id=uuid.uuid4(),
                    failure_id=failure.id,
                    external_issue_key="PROJ-1",
                )
            )
            session.flush()


class TestUniqueConstraints:
    def test_stable_test_identifier_is_unique(self, session: Session) -> None:
        """The duplicate-TestCase guard."""
        from app.db.models import TestCase

        identifier = f"junit::suite::dup-{unique_suffix()}"
        make_test_case(session, stable_test_identifier=identifier)

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                TestCase(
                    stable_test_identifier=identifier,
                    name="a different display name",
                    framework="JUNIT",
                )
            )
            session.flush()

    def test_suite_name_unique_within_framework(self, session: Session) -> None:
        from app.db.models import TestSuite

        name = f"suite-{unique_suffix()}"
        make_suite(session, name=name, framework="JUNIT")
        # Same name under a different framework is a different suite.
        make_suite(session, name=name, framework="TESTNG")

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(TestSuite(name=name, framework="JUNIT"))
            session.flush()

    def test_one_failure_per_execution(self, session: Session) -> None:
        from app.db.models import Failure

        execution = make_execution(session)
        make_failure(session, execution=execution)

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(Failure(test_execution_id=execution.id))
            session.flush()

    def test_one_jira_issue_per_draft(self, session: Session) -> None:
        """Retry protection: an approved draft yields at most one issue."""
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
                external_issue_key="PROJ-1245",
            )
        )
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                JiraIssue(
                    jira_draft_id=draft.id,
                    failure_id=failure.id,
                    external_issue_key="PROJ-9999",
                )
            )
            session.flush()

    def test_integration_unique_per_type_and_name(self, session: Session) -> None:
        from app.db.models import Integration, IntegrationType

        name = f"instance-{unique_suffix()}"
        session.add(Integration(integration_type=IntegrationType.JIRA, name=name))
        session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(Integration(integration_type=IntegrationType.JIRA, name=name))
            session.flush()


class TestDuplicateExecutionHandling:
    def test_same_slot_twice_in_one_run_is_rejected(self, session: Session) -> None:
        run = make_run(session)
        test_case = make_test_case(session)
        make_execution(session, run=run, test_case=test_case, sequence_index=0)

        with pytest.raises(IntegrityError), session.begin_nested():
            make_execution(session, run=run, test_case=test_case, sequence_index=0)

    def test_repeat_within_a_run_is_allowed_at_a_new_index(
        self, session: Session
    ) -> None:
        """Retries and parameterised repeats are legitimate, not duplicates."""
        run = make_run(session)
        test_case = make_test_case(session)
        first = make_execution(session, run=run, test_case=test_case, sequence_index=0)
        second = make_execution(session, run=run, test_case=test_case, sequence_index=1)

        assert first.id != second.id

    def test_same_test_in_two_runs_is_not_a_duplicate(self, session: Session) -> None:
        from app.db.models import ExecutionStatus

        test_case = make_test_case(session)
        first = make_execution(
            session, run=make_run(session), test_case=test_case,
            status=ExecutionStatus.PASS,
        )
        second = make_execution(
            session, run=make_run(session), test_case=test_case,
            status=ExecutionStatus.FAIL,
        )

        assert first.test_case_id == second.test_case_id
        assert first.test_run_id != second.test_run_id

    def test_external_run_id_unique_per_framework(self, session: Session) -> None:
        external_id = f"build-{unique_suffix()}"
        make_run(session, external_run_id=external_id, framework="JUNIT")

        with pytest.raises(IntegrityError), session.begin_nested():
            make_run(session, external_run_id=external_id, framework="JUNIT")

    def test_runs_without_external_id_are_unconstrained(
        self, session: Session
    ) -> None:
        """The partial index must not block runs whose source has no id."""
        first = make_run(session, external_run_id=None)
        second = make_run(session, external_run_id=None)
        assert first.id != second.id


class TestControlledClassificationValues:
    def test_database_rejects_an_invented_classification(
        self, session: Session
    ) -> None:
        """Classifications are a native enum; free text cannot be stored."""
        from sqlalchemy import text

        failure = make_failure(session)
        with pytest.raises((DataError, IntegrityError)), session.begin_nested():
            session.execute(
                text(
                    "INSERT INTO ai_analyses "
                    "(id, failure_id, analysis_version, is_current, status, "
                    " classification, is_demo_data, created_at) "
                    "VALUES (gen_random_uuid(), :fid, 1, false, 'COMPLETED', "
                    "'DATABASE_BUG', false, now())"
                ),
                {"fid": failure.id},
            )

    def test_database_rejects_an_invented_execution_status(
        self, session: Session
    ) -> None:
        from sqlalchemy import text

        run = make_run(session)
        test_case = make_test_case(session)
        with pytest.raises((DataError, IntegrityError)), session.begin_nested():
            session.execute(
                text(
                    "INSERT INTO test_executions "
                    "(id, test_run_id, test_case_id, status, executed_at, "
                    " sequence_index, is_demo_data, created_at) "
                    "VALUES (gen_random_uuid(), :rid, :cid, 'ALMOST_PASSED', "
                    "now(), 0, false, now())"
                ),
                {"rid": run.id, "cid": test_case.id},
            )

    def test_all_four_classifications_plus_review_are_accepted(
        self, session: Session
    ) -> None:
        from app.db.models import FailureClassification

        expected = {
            "GENUINE_FUNCTIONAL_DEFECT",
            "FLAKY_UNSTABLE_TEST",
            "ENVIRONMENT_DATA_ISSUE",
            "TEST_SCRIPT_ISSUE",
            "NEEDS_HUMAN_REVIEW",
        }
        assert {c.value for c in FailureClassification} == expected

        for classification in FailureClassification:
            analysis = make_analysis(session, classification=classification)
            assert analysis.classification is classification


class TestCheckConstraints:
    def test_confidence_score_must_be_within_range(self, session: Session) -> None:
        with pytest.raises(IntegrityError), session.begin_nested():
            make_analysis(session, confidence_score=500)

    def test_completed_analysis_must_have_a_classification(
        self, session: Session
    ) -> None:
        """A failed analysis can never masquerade as a verdict."""
        from app.db.models import AIAnalysisStatus

        with pytest.raises(IntegrityError), session.begin_nested():
            make_analysis(
                session, status=AIAnalysisStatus.COMPLETED, classification=None
            )

    def test_incomplete_analysis_must_not_carry_a_classification(
        self, session: Session
    ) -> None:
        from app.db.models import AIAnalysisStatus, FailureClassification

        with pytest.raises(IntegrityError), session.begin_nested():
            make_analysis(
                session,
                status=AIAnalysisStatus.FAILED,
                classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            )

    def test_failed_analysis_without_classification_is_allowed(
        self, session: Session
    ) -> None:
        from app.db.models import AIAnalysisStatus

        analysis = make_analysis(
            session,
            status=AIAnalysisStatus.FAILED,
            classification=None,
            confidence_score=None,
            error_reason="provider unavailable",
        )
        assert analysis.classification is None

    def test_available_evidence_must_have_content_or_reference(
        self, session: Session
    ) -> None:
        """Guards against a placeholder row standing in for a real artifact."""
        from app.db.models import Evidence, EvidenceType

        failure = make_failure(session)
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                Evidence(
                    test_execution_id=failure.test_execution_id,
                    failure_id=failure.id,
                    evidence_type=EvidenceType.SCREENSHOT,
                    is_available=True,
                    content=None,
                    file_reference=None,
                )
            )
            session.flush()

    def test_override_must_state_the_final_classification(
        self, session: Session
    ) -> None:
        from app.db.models import HumanReview, HumanReviewDecision

        failure = make_failure(session)
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                HumanReview(
                    failure_id=failure.id,
                    decision=HumanReviewDecision.OVERRIDE,
                    final_classification=None,
                )
            )
            session.flush()

    def test_approved_draft_must_record_when(self, session: Session) -> None:
        from app.db.models import JiraDraft, JiraDraftStatus

        failure = make_failure(session)
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                JiraDraft(
                    failure_id=failure.id,
                    status=JiraDraftStatus.APPROVED,
                    approved_at=None,
                )
            )
            session.flush()

    def test_flakiness_score_must_be_a_percentage(self, session: Session) -> None:
        from decimal import Decimal

        from app.db.models import FlakinessLevel, FlakinessResult, FlakinessTrend

        test_case = make_test_case(session)
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                FlakinessResult(
                    test_case_id=test_case.id,
                    total_valid_executions=10,
                    passed_executions=6,
                    failed_executions=4,
                    transition_count=6,
                    possible_transitions=9,
                    flakiness_score=Decimal("150.00"),
                    flakiness_level=FlakinessLevel.CRITICAL,
                    trend=FlakinessTrend.WORSENING,
                    calculation_version="1.0",
                )
            )
            session.flush()

    def test_negative_run_counts_are_rejected(self, session: Session) -> None:
        with pytest.raises(IntegrityError), session.begin_nested():
            make_run(session, total_tests=-1)
