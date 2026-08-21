"""Creating the core entities and walking the relationships between them."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_execution_sequence,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
    unique_suffix,
)


class TestOrganizationEntities:
    def test_create_test_suite(self, session: Session) -> None:
        from app.db.models import TestSuite

        suite = make_suite(session, name="Checkout Regression", framework="SELENIUM")
        assert suite.id is not None
        assert suite.created_at is not None
        assert suite.is_demo_data is False
        assert session.get(TestSuite, suite.id) is suite

    def test_create_environment(self, session: Session) -> None:
        from app.db.models import Environment

        environment = Environment(name="QA", environment_type="QA", browser="Chrome")
        session.add(environment)
        session.flush()
        assert environment.id is not None
        # Unreported attributes stay null rather than being guessed.
        assert environment.os is None

    def test_create_test_case_within_a_suite(self, session: Session) -> None:
        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite, name="Checkout_ValidCard")
        assert test_case.suite is suite
        assert test_case in suite.test_cases

    def test_test_case_survives_without_a_suite(self, session: Session) -> None:
        # Not every source report groups tests into a suite.
        test_case = make_test_case(session, suite_id=None)
        assert test_case.suite_id is None


class TestRunAndExecution:
    def test_create_test_run(self, session: Session) -> None:
        run = make_run(session, total_tests=10, passed_tests=8, failed_tests=2)
        from app.db.models import IngestionStatus, TestRunStatus

        assert run.status is TestRunStatus.INGESTED
        assert run.ingestion_status is IngestionStatus.UPLOADED
        assert run.total_tests == 10

    def test_execution_links_run_and_case(self, session: Session) -> None:
        run = make_run(session)
        test_case = make_test_case(session)
        execution = make_execution(session, run=run, test_case=test_case)

        assert execution.test_run is run
        assert execution.test_case is test_case
        assert execution in run.executions
        assert execution in test_case.executions

    def test_passed_executions_are_persisted(self, session: Session) -> None:
        """History and flakiness both depend on passes being stored."""
        from app.db.models import ExecutionStatus

        execution = make_execution(session, status=ExecutionStatus.PASS)
        assert execution.status is ExecutionStatus.PASS
        assert execution.failure is None

    def test_one_test_case_reused_across_many_runs(self, session: Session) -> None:
        """The central rule: a repeat execution must not clone the TestCase."""
        from app.db.models import ExecutionStatus, TestCase

        test_case, executions = make_execution_sequence(
            session,
            [ExecutionStatus.PASS, ExecutionStatus.FAIL, ExecutionStatus.PASS],
        )
        session.flush()

        matching = session.execute(
            select(TestCase).where(
                TestCase.stable_test_identifier == test_case.stable_test_identifier
            )
        ).scalars().all()

        assert len(matching) == 1
        assert len(executions) == 3
        assert len({e.test_run_id for e in executions}) == 3


class TestFailureAndEvidence:
    def test_failure_traces_to_its_execution(self, session: Session) -> None:
        execution = make_execution(session)
        failure = make_failure(session, execution=execution)

        assert failure.test_execution is execution
        assert execution.failure is failure

    def test_failure_starts_unclassified(self, session: Session) -> None:
        from app.db.models import AnalysisStatus, FailureType

        failure = make_failure(session)
        assert failure.failure_type is FailureType.UNCLASSIFIED
        assert failure.analysis_status is AnalysisStatus.NOT_ANALYZED

    def test_evidence_attaches_to_failure_and_execution(
        self, session: Session
    ) -> None:
        from app.db.models import Evidence, EvidenceType

        failure = make_failure(session)
        evidence = Evidence(
            test_execution_id=failure.test_execution_id,
            failure_id=failure.id,
            evidence_type=EvidenceType.STACK_TRACE,
            content="synthetic stack trace",
        )
        session.add(evidence)
        session.flush()

        assert evidence in failure.evidence
        assert evidence.test_execution_id == failure.test_execution_id
        assert evidence.is_available is True

    def test_missing_evidence_is_representable(self, session: Session) -> None:
        """Absence is recorded as absence, never as invented content."""
        from app.db.models import Evidence, EvidenceType

        failure = make_failure(session)
        evidence = Evidence(
            test_execution_id=failure.test_execution_id,
            failure_id=failure.id,
            evidence_type=EvidenceType.SCREENSHOT,
            is_available=False,
        )
        session.add(evidence)
        session.flush()

        assert evidence.is_available is False
        assert evidence.content is None
        assert evidence.file_reference is None

    def test_large_artifacts_use_a_reference(self, session: Session) -> None:
        from app.db.models import Evidence, EvidenceType

        failure = make_failure(session)
        evidence = Evidence(
            test_execution_id=failure.test_execution_id,
            failure_id=failure.id,
            evidence_type=EvidenceType.SCREENSHOT,
            file_reference="artifacts/screenshots/abc123.png",
            content_size_bytes=245_760,
            mime_type="image/png",
        )
        session.add(evidence)
        session.flush()

        assert evidence.content is None
        assert evidence.file_reference is not None


class TestPatterns:
    def test_many_failures_share_one_signature(self, session: Session) -> None:
        from app.db.models import FailureSignature

        signature = FailureSignature(
            signature_key=f"HTTP_500::PaymentService::{unique_suffix()}",
            exception_type="HttpResponseException",
            http_status=500,
        )
        session.add(signature)
        session.flush()

        first = make_failure(session, failure_signature_id=signature.id)
        second = make_failure(session, failure_signature_id=signature.id)
        session.flush()

        assert first.signature is signature
        assert {f.id for f in signature.failures} == {first.id, second.id}

    def test_cluster_groups_failures(self, session: Session) -> None:
        from app.db.models import FailureCluster, FailureClusterStatus

        cluster = FailureCluster(
            name="Potential common failure pattern",
            occurrence_count=2,
            affected_test_count=2,
        )
        session.add(cluster)
        session.flush()

        failure = make_failure(session, failure_cluster_id=cluster.id)
        session.flush()

        assert failure.cluster is cluster
        assert cluster.status is FailureClusterStatus.ACTIVE


class TestFlakinessResultStorage:
    def test_stores_every_documented_field(self, session: Session) -> None:
        from decimal import Decimal

        from app.db.models import FlakinessLevel, FlakinessResult, FlakinessTrend

        test_case = make_test_case(session)
        result = FlakinessResult(
            test_case_id=test_case.id,
            is_current=True,
            total_valid_executions=50,
            passed_executions=38,
            failed_executions=12,
            transition_count=24,
            possible_transitions=49,
            failure_rate=Decimal("24.00"),
            flakiness_score=Decimal("48.98"),
            flakiness_level=FlakinessLevel.HIGH,
            recent_execution_count=10,
            recent_transition_count=6,
            recent_flakiness_score=Decimal("60.00"),
            trend=FlakinessTrend.WORSENING,
            calculation_version="1.0",
        )
        session.add(result)
        session.flush()
        session.refresh(result)

        # Failure rate and flakiness are distinct measurements.
        assert result.failure_rate == Decimal("24.00")
        assert result.flakiness_score == Decimal("48.98")
        assert result.calculation_version == "1.0"
        assert result.calculated_at is not None

    def test_history_is_retained_per_test_case(self, session: Session) -> None:
        from decimal import Decimal

        from app.db.models import FlakinessLevel, FlakinessResult, FlakinessTrend

        test_case = make_test_case(session)
        base = datetime.now(UTC) - timedelta(days=21)
        for week, score in enumerate([Decimal("12.00"), Decimal("43.00")]):
            session.add(
                FlakinessResult(
                    test_case_id=test_case.id,
                    is_current=False,
                    total_valid_executions=20,
                    passed_executions=15,
                    failed_executions=5,
                    transition_count=4,
                    possible_transitions=19,
                    flakiness_score=score,
                    flakiness_level=FlakinessLevel.MODERATE,
                    trend=FlakinessTrend.WORSENING,
                    calculation_version="1.0",
                    calculated_at=base + timedelta(days=7 * week),
                )
            )
        session.flush()

        stored = session.execute(
            select(FlakinessResult)
            .where(FlakinessResult.test_case_id == test_case.id)
            .order_by(FlakinessResult.calculated_at)
        ).scalars().all()

        # Trend analysis needs prior values, so results accumulate.
        assert [r.flakiness_score for r in stored] == [
            Decimal("12.00"),
            Decimal("43.00"),
        ]


class TestIntegrationEntity:
    def test_defaults_to_not_configured(self, session: Session) -> None:
        from app.db.models import Integration, IntegrationStatus, IntegrationType

        integration = Integration(integration_type=IntegrationType.JIRA, name="Primary")
        session.add(integration)
        session.flush()

        # Configuration alone never means connected.
        assert integration.status is IntegrationStatus.NOT_CONFIGURED
        assert integration.last_connection_test_at is None

    def test_connected_requires_a_recorded_verification(self, session: Session) -> None:
        from app.db.models import Integration, IntegrationStatus, IntegrationType

        integration = Integration(
            integration_type=IntegrationType.JIRA,
            name="Primary",
            status=IntegrationStatus.CONNECTED,
            last_connection_test_at=datetime.now(UTC),
        )
        session.add(integration)
        session.flush()

        assert integration.status is IntegrationStatus.CONNECTED
        assert integration.last_connection_test_at is not None


class TestDemoDataSeparation:
    def test_demo_rows_are_distinguishable(self, session: Session) -> None:
        from app.db.models import TestRun

        real_run = make_run(session)
        demo_run = make_run(session, is_demo_data=True)
        session.flush()

        real_only = session.execute(
            select(TestRun).where(
                TestRun.is_demo_data.is_(False),
                TestRun.id.in_([real_run.id, demo_run.id]),
            )
        ).scalars().all()

        assert [r.id for r in real_only] == [real_run.id]

    def test_demo_flag_defaults_to_false(self, session: Session) -> None:
        failure = make_failure(session)
        analysis = make_analysis(session, failure=failure)
        assert failure.is_demo_data is False
        assert analysis.is_demo_data is False
