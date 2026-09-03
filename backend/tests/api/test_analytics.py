"""Dashboard and analytics against real PostgreSQL.

Every test seeds real rows and reads them back through HTTP inside one
rolled-back transaction, so each figure is proved against data the test
itself created rather than against a mock.

The tests are grouped by the property they defend:

  * counts trace to the rows that produced them;
  * the effective classification matches the Python rule the rest of the
    product uses, rather than being a second definition;
  * a rate over nothing is null, never zero;
  * a period nobody ran tests in is absent, never zero-filled;
  * no composite health score is invented;
  * search is bounded, scoped and parameterised.

Reference: docs/10_API_SPECIFICATION.md sections 44, 45, 46, 47, 18, 19, 65
           docs/02_REQUIREMENTS.md FR-035..FR-040
           docs/13_TESTING_AND_ACCEPTANCE.md
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
)

API = "/api/v1"
BASE = datetime(2026, 5, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def seed_failure(
    session: Session,
    *,
    suite=None,
    test_case=None,
    run=None,
    status="FAIL",
    executed_at: datetime = BASE,
    analysis_status=None,
    **failure_overrides,
):
    """One execution plus its failure, wired to a real suite and test case."""
    from app.db.models import AnalysisStatus, ExecutionStatus

    if suite is None:
        suite = make_suite(session)
    if test_case is None:
        test_case = make_test_case(session, suite=suite)
    if run is None:
        run = make_run(session, suite=suite, started_at=executed_at)

    execution = make_execution(
        session,
        run=run,
        test_case=test_case,
        status=ExecutionStatus[status],
        executed_at=executed_at,
    )
    overrides = dict(failure_overrides)
    if analysis_status is not None:
        overrides["analysis_status"] = AnalysisStatus[analysis_status]
    overrides.setdefault("failure_timestamp", executed_at)
    failure = make_failure(session, execution=execution, **overrides)
    return failure, execution, test_case, suite, run


def add_review(session: Session, failure, *, decision, classification=None):
    """Record a human decision the way the review service records one."""
    from sqlalchemy import func

    from app.db.models import FailureClassification, HumanReview, HumanReviewDecision

    review = HumanReview(
        failure_id=failure.id,
        decision=HumanReviewDecision[decision],
        final_classification=(
            FailureClassification[classification] if classification else None
        ),
        created_at=func.clock_timestamp(),
    )
    session.add(review)
    session.flush()
    return review


def dashboard(client: TestClient, **params) -> dict:
    response = client.get(f"{API}/dashboard", params=params)
    assert response.status_code == 200, response.text
    return response.json()["data"]


# ---------------------------------------------------------------------------
# Empty database
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestEmptyDatabase:
    """With no data, every count is zero and every rate is null."""

    def test_dashboard_reports_zero_counts(self, client: TestClient):
        data = dashboard(client)

        assert data["total_runs"] == 0
        assert data["total_failures"] == 0
        assert data["executions"]["total_executions"] == 0

    def test_rates_are_null_not_zero_when_nothing_ran(self, client: TestClient):
        data = dashboard(client)

        # The distinction this whole schema exists for: no executions means
        # there is no pass rate, not a pass rate of nought.
        assert data["executions"]["pass_rate"] is None
        assert data["executions"]["failure_rate"] is None

    def test_agreement_rate_is_null_with_no_reviews(self, client: TestClient):
        assert dashboard(client)["coverage"]["agreement_rate"] is None

    def test_empty_classification_distribution_is_not_an_error(
        self, client: TestClient
    ):
        data = dashboard(client)

        assert data["classifications"]["counts"] == []
        assert data["classifications"]["unclassified"] == 0

    def test_trends_return_no_points_rather_than_failing(self, client: TestClient):
        response = client.get(f"{API}/dashboard/trends")

        assert response.status_code == 200
        assert response.json()["data"]["points"] == []


# ---------------------------------------------------------------------------
# Counts trace to real rows
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestExecutionTotals:
    def test_counts_match_the_seeded_executions(
        self, client: TestClient, session: Session
    ):
        suite = make_suite(session)
        run = make_run(session, suite=suite)
        test_case = make_test_case(session, suite=suite)
        from app.db.models import ExecutionStatus

        for index, status in enumerate(("PASS", "PASS", "FAIL", "SKIPPED")):
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus[status],
                executed_at=BASE,
                sequence_index=index,
            )
        session.flush()

        executions = dashboard(client)["executions"]

        assert executions["total_executions"] == 4
        assert executions["passed"] == 2
        assert executions["failed"] == 1
        assert executions["skipped"] == 1

    def test_rates_exclude_skipped_from_the_denominator(
        self, client: TestClient, session: Session
    ):
        """A skipped test was not observed, so it must not dilute a rate."""
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        run = make_run(session, suite=suite)
        test_case = make_test_case(session, suite=suite)
        for index, status in enumerate(("PASS", "FAIL", "SKIPPED", "SKIPPED")):
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus[status],
                executed_at=BASE,
                sequence_index=index,
            )
        session.flush()

        executions = dashboard(client)["executions"]

        assert executions["valid_executions"] == 2
        # 1 of 2, not 1 of 4.
        assert executions["pass_rate"] == "50.00"
        assert executions["failure_rate"] == "50.00"

    def test_run_count_matches_seeded_runs(
        self, client: TestClient, session: Session
    ):
        suite = make_suite(session)
        for _ in range(3):
            make_run(session, suite=suite)
        session.flush()

        assert dashboard(client)["total_runs"] == 3


# ---------------------------------------------------------------------------
# Classification distribution — the Phase 11 gap
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestClassificationDistribution:
    def test_uses_the_ai_classification_not_the_unwritten_column(
        self, client: TestClient, session: Session
    ):
        """`failures.failure_type` is never written; the analysis is the source."""
        from app.db.models import AIAnalysisStatus, FailureClassification, FailureType

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        session.flush()

        # The column really is untouched...
        session.refresh(failure)
        assert failure.failure_type is FailureType.UNCLASSIFIED

        # ...and the distribution still reports the classification.
        counts = dashboard(client)["classifications"]["counts"]
        assert counts == [
            {
                "classification": "GENUINE_FUNCTIONAL_DEFECT",
                "total": 1,
                "human_decided": 0,
            }
        ]

    def test_human_override_wins_over_the_ai_classification(
        self, client: TestClient, session: Session
    ):
        """Human review is authoritative for the final decision (docs/06 s56)."""
        from app.db.models import AIAnalysisStatus, FailureClassification

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.FLAKY_UNSTABLE_TEST,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        add_review(
            session,
            failure,
            decision="OVERRIDE",
            classification="TEST_SCRIPT_ISSUE",
        )
        session.flush()

        counts = dashboard(client)["classifications"]["counts"]

        assert counts == [
            {
                "classification": "TEST_SCRIPT_ISSUE",
                "total": 1,
                "human_decided": 1,
            }
        ]

    def test_the_latest_review_stands_not_the_first(
        self, client: TestClient, session: Session
    ):
        """Reviews are append-only; the most recent one is the decision."""
        from app.db.models import AIAnalysisStatus, FailureClassification

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        add_review(
            session, failure, decision="OVERRIDE", classification="TEST_SCRIPT_ISSUE"
        )
        add_review(
            session,
            failure,
            decision="OVERRIDE",
            classification="ENVIRONMENT_DATA_ISSUE",
        )
        session.flush()

        counts = dashboard(client)["classifications"]["counts"]

        assert counts == [
            {
                "classification": "ENVIRONMENT_DATA_ISSUE",
                "total": 1,
                "human_decided": 1,
            }
        ]

    def test_a_reject_falls_back_to_the_ai_classification(
        self, client: TestClient, session: Session
    ):
        """REJECT records no classification, so the AI's still stands."""
        from app.db.models import AIAnalysisStatus, FailureClassification

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        add_review(session, failure, decision="REJECT")
        session.flush()

        counts = dashboard(client)["classifications"]["counts"]

        assert counts[0]["classification"] == "GENUINE_FUNCTIONAL_DEFECT"
        assert counts[0]["human_decided"] == 0

    def test_the_sql_rule_agrees_with_the_python_rule(self, session: Session):
        """The aggregate must not become a second definition.

        Compares the SQL COALESCE against
        ``JiraDraftService._effective_classification`` — the rule the rest of
        the product applies per failure — for every combination that matters.
        """
        from app.db.models import AIAnalysisStatus, FailureClassification
        from app.repositories import analytics as repo
        from app.repositories.review import latest_review
        from app.repositories.analysis import get_current_analysis
        from app.services.jira import JiraDraftService

        cases = [
            ("GENUINE_FUNCTIONAL_DEFECT", None, None),
            ("FLAKY_UNSTABLE_TEST", "OVERRIDE", "TEST_SCRIPT_ISSUE"),
            ("GENUINE_FUNCTIONAL_DEFECT", "ACCEPT", "GENUINE_FUNCTIONAL_DEFECT"),
            ("ENVIRONMENT_DATA_ISSUE", "REJECT", None),
        ]
        expected: dict[str, int] = {}
        for ai_class, decision, human_class in cases:
            failure, *_ = seed_failure(session)
            make_analysis(
                session,
                failure=failure,
                classification=FailureClassification[ai_class],
                status=AIAnalysisStatus.COMPLETED,
                is_current=True,
            )
            if decision:
                add_review(
                    session, failure, decision=decision, classification=human_class
                )
            session.flush()

            python_rule = JiraDraftService._effective_classification(
                get_current_analysis(session, failure.id),
                latest_review(session, failure.id),
            )
            key = python_rule.value if python_rule else "NONE"
            expected[key] = expected.get(key, 0) + 1

        rows = repo.classification_distribution(session, is_demo_data=False)
        actual = {
            (row.classification.value if row.classification else "NONE"): row.total
            for row in rows
        }

        assert actual == expected

    def test_unanalysed_failures_are_reported_as_unclassified(
        self, client: TestClient, session: Session
    ):
        seed_failure(session)
        seed_failure(session)
        session.flush()

        distribution = dashboard(client)["classifications"]

        assert distribution["unclassified"] == 2
        assert distribution["total_failures"] == 2
        assert distribution["counts"] == []

    def test_a_superseded_analysis_is_not_counted(
        self, client: TestClient, session: Session
    ):
        """Only the current analysis contributes to the distribution."""
        from app.db.models import AIAnalysisStatus, FailureClassification

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.FLAKY_UNSTABLE_TEST,
            status=AIAnalysisStatus.COMPLETED,
            is_current=False,
            analysis_version=1,
        )
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
            analysis_version=2,
        )
        session.flush()

        counts = dashboard(client)["classifications"]["counts"]

        assert len(counts) == 1
        assert counts[0]["classification"] == "GENUINE_FUNCTIONAL_DEFECT"


# ---------------------------------------------------------------------------
# Backlogs
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestBacklogs:
    def test_awaiting_analysis_counts_failures_with_no_completed_analysis(
        self, client: TestClient, session: Session
    ):
        """Derived from the analysis rows, not the unwritten status column."""
        from app.db.models import AIAnalysisStatus, FailureClassification

        seed_failure(session)
        seed_failure(session)
        analysed, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=analysed,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        session.flush()

        assert dashboard(client)["backlog"]["failures_awaiting_analysis"] == 2

    def test_awaiting_review_excludes_unanalysed_failures(
        self, client: TestClient, session: Session
    ):
        """A failure with no analysis waits on the AI, not on a person."""
        from app.db.models import AIAnalysisStatus, FailureClassification

        seed_failure(session)
        analysed, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=analysed,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        session.flush()

        assert dashboard(client)["backlog"]["failures_awaiting_review"] == 1

    def test_a_reviewed_failure_leaves_the_review_backlog(
        self, client: TestClient, session: Session
    ):
        from app.db.models import AIAnalysisStatus, FailureClassification

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        session.flush()
        assert dashboard(client)["backlog"]["failures_awaiting_review"] == 1

        add_review(session, failure, decision="ACCEPT", classification=None)
        session.flush()

        assert dashboard(client)["backlog"]["failures_awaiting_review"] == 0

    def test_quarantine_backlog_counts_only_open_recommendations(
        self, client: TestClient, session: Session
    ):
        from app.db.models import QuarantineReview, QuarantineReviewStatus

        _, _, test_case, _, _ = seed_failure(session)
        session.add(
            QuarantineReview(
                test_case_id=test_case.id, status=QuarantineReviewStatus.RECOMMENDED
            )
        )
        other = make_test_case(session)
        session.add(
            QuarantineReview(
                test_case_id=other.id, status=QuarantineReviewStatus.ACCEPTED
            )
        )
        session.flush()

        assert dashboard(client)["backlog"]["quarantine_open"] == 1

    def test_jira_backlog_separates_open_from_failed_submission(
        self, client: TestClient, session: Session
    ):
        from app.db.models import JiraDraft, JiraDraftStatus

        failure_a, *_ = seed_failure(session)
        failure_b, *_ = seed_failure(session)
        session.add(
            JiraDraft(
                failure_id=failure_a.id,
                status=JiraDraftStatus.APPROVED,
                approved_at=datetime.now(UTC),
            )
        )
        session.add(
            JiraDraft(
                failure_id=failure_b.id, status=JiraDraftStatus.FAILED_SUBMISSION
            )
        )
        session.flush()

        backlog = dashboard(client)["backlog"]

        assert backlog["jira_drafts_open"] == 1
        assert backlog["jira_drafts_failed_submission"] == 1


# ---------------------------------------------------------------------------
# Flakiness — read, never recomputed
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestFlakinessAnalytics:
    def test_counts_persisted_results_by_level(
        self, client: TestClient, session: Session
    ):
        from decimal import Decimal

        from app.db.models import FlakinessLevel, FlakinessResult, FlakinessTrend

        for level in (
            FlakinessLevel.CRITICAL,
            FlakinessLevel.HIGH,
            FlakinessLevel.STABLE,
        ):
            test_case = make_test_case(session)
            session.add(
                FlakinessResult(
                    test_case_id=test_case.id,
                    total_valid_executions=10,
                    passed_executions=5,
                    failed_executions=5,
                    transition_count=5,
                    possible_transitions=9,
                    flakiness_score=Decimal("50.00"),
                    flakiness_level=level,
                    trend=FlakinessTrend.STABLE,
                    calculation_version="test",
                    calculated_at=datetime.now(UTC),
                    is_current=True,
                )
            )
        session.flush()

        flakiness = dashboard(client)["flakiness"]

        assert flakiness["assessed_tests"] == 3
        # HIGH and CRITICAL are the attention set the quarantine service uses.
        assert flakiness["attention_tests"] == 2

    def test_superseded_results_are_excluded(
        self, client: TestClient, session: Session
    ):
        from decimal import Decimal

        from app.db.models import FlakinessLevel, FlakinessResult, FlakinessTrend

        test_case = make_test_case(session)
        for is_current in (False, True):
            session.add(
                FlakinessResult(
                    test_case_id=test_case.id,
                    total_valid_executions=10,
                    passed_executions=5,
                    failed_executions=5,
                    transition_count=5,
                    possible_transitions=9,
                    flakiness_score=Decimal("50.00"),
                    flakiness_level=FlakinessLevel.HIGH,
                    trend=FlakinessTrend.STABLE,
                    calculation_version="test",
                    calculated_at=datetime.now(UTC),
                    is_current=is_current,
                )
            )
        session.flush()

        assert dashboard(client)["flakiness"]["assessed_tests"] == 1

    def test_analytics_publishes_no_flakiness_formula(self):
        """Analytics must not contain a second flakiness calculation."""
        from pathlib import Path

        backend_root = Path(__file__).resolve().parents[2]
        source = (backend_root / "app/repositories/analytics.py").read_text(
            encoding="utf-8"
        )
        code = "\n".join(
            line for line in source.splitlines() if not line.strip().startswith("#")
        )

        # No transition-based arithmetic anywhere in the analytics queries.
        assert "transition_count /" not in code
        assert "possible_transitions" not in code


# ---------------------------------------------------------------------------
# Trends
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestTrends:
    def test_points_are_returned_oldest_first(
        self, client: TestClient, session: Session
    ):
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for offset in (2, 0, 1):
            run = make_run(session, suite=suite)
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus.PASS,
                executed_at=BASE + timedelta(days=offset),
            )
        session.flush()

        points = client.get(f"{API}/dashboard/trends").json()["data"]["points"]

        starts = [point["period_start"] for point in points]
        assert starts == sorted(starts)

    def test_a_day_with_no_executions_is_absent_not_zero(
        self, client: TestClient, session: Session
    ):
        """A gap means nothing ran; a zero would claim a run that all passed."""
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for offset in (0, 2):  # day 1 deliberately skipped
            run = make_run(session, suite=suite)
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus.PASS,
                executed_at=BASE + timedelta(days=offset),
            )
        session.flush()

        points = client.get(f"{API}/dashboard/trends").json()["data"]["points"]

        assert len(points) == 2

    def test_per_period_rates_use_that_period_only(
        self, client: TestClient, session: Session
    ):
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        run_one = make_run(session, suite=suite)
        for index, status in enumerate((ExecutionStatus.PASS, ExecutionStatus.FAIL)):
            make_execution(
                session,
                run=run_one,
                test_case=test_case,
                status=status,
                executed_at=BASE,
                sequence_index=index,
            )
        run_two = make_run(session, suite=suite)
        make_execution(
            session,
            run=run_two,
            test_case=test_case,
            status=ExecutionStatus.PASS,
            executed_at=BASE + timedelta(days=1),
        )
        session.flush()

        points = client.get(f"{API}/dashboard/trends").json()["data"]["points"]

        assert points[0]["pass_rate"] == "50.00"
        assert points[1]["pass_rate"] == "100.00"

    def test_week_granularity_is_supported(self, client: TestClient):
        response = client.get(f"{API}/dashboard/trends", params={"granularity": "week"})

        assert response.status_code == 200
        assert response.json()["data"]["granularity"] == "week"

    def test_an_unsupported_granularity_is_rejected(self, client: TestClient):
        response = client.get(f"{API}/dashboard/trends", params={"granularity": "hour"})

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_an_inverted_window_is_rejected(self, client: TestClient):
        response = client.get(
            f"{API}/dashboard/trends",
            params={"date_from": "2026-06-01T00:00:00Z", "date_to": "2026-05-01T00:00:00Z"},
        )

        assert response.status_code == 422

    def test_the_window_filters_the_points(
        self, client: TestClient, session: Session
    ):
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for offset in (0, 10):
            run = make_run(session, suite=suite)
            make_execution(
                session,
                run=run,
                test_case=test_case,
                status=ExecutionStatus.PASS,
                executed_at=BASE + timedelta(days=offset),
            )
        session.flush()

        points = (
            client.get(
                f"{API}/dashboard/trends",
                params={
                    "date_from": (BASE - timedelta(days=1)).isoformat(),
                    "date_to": (BASE + timedelta(days=1)).isoformat(),
                },
            )
            .json()["data"]["points"]
        )

        assert len(points) == 1


# ---------------------------------------------------------------------------
# Suite health
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestSuiteHealth:
    def test_lists_suites_with_their_test_counts(
        self, client: TestClient, session: Session
    ):
        suite = make_suite(session, name="Checkout Regression")
        make_test_case(session, suite=suite)
        make_test_case(session, suite=suite)
        session.flush()

        rows = client.get(f"{API}/suites").json()["data"]
        match = next(row for row in rows if row["suite"]["name"] == "Checkout Regression")

        assert match["test_count"] == 2

    def test_health_reports_the_documented_components(
        self, client: TestClient, session: Session
    ):
        suite = make_suite(session)
        seed_failure(session, suite=suite)
        session.flush()

        data = client.get(f"{API}/suites/{suite.id}/health").json()["data"]

        # docs/02 FR-038 / docs/10 section 45.
        for key in (
            "total_tests",
            "executions",
            "classifications",
            "flakiness",
            "tests_requiring_review",
            "trend",
        ):
            assert key in data

    def test_no_composite_health_score_is_invented(
        self, client: TestClient, session: Session
    ):
        """Permitted only where the formula is documented; none is."""
        suite = make_suite(session)
        session.flush()

        data = client.get(f"{API}/suites/{suite.id}/health").json()["data"]

        assert data["health_score"] is None
        assert "formula" in data["health_score_note"].lower()

    def test_health_is_scoped_to_the_suite(
        self, client: TestClient, session: Session
    ):
        suite_a = make_suite(session)
        suite_b = make_suite(session)
        seed_failure(session, suite=suite_a)
        seed_failure(session, suite=suite_b)
        seed_failure(session, suite=suite_b)
        session.flush()

        data = client.get(f"{API}/suites/{suite_b.id}/health").json()["data"]

        assert data["total_failures"] == 2

    def test_tests_requiring_review_counts_distinct_tests(
        self, client: TestClient, session: Session
    ):
        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        # Two failures of the SAME test must count as one test needing review.
        from app.db.models import AIAnalysisStatus, FailureClassification

        for _ in range(2):
            failure, *_ = seed_failure(session, suite=suite, test_case=test_case)
            make_analysis(
                session,
                failure=failure,
                classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
                status=AIAnalysisStatus.COMPLETED,
                is_current=True,
            )
        session.flush()

        data = client.get(f"{API}/suites/{suite.id}/health").json()["data"]

        assert data["tests_requiring_review"] == 1

    def test_unknown_suite_is_a_clean_404(self, client: TestClient):
        response = client.get(f"{API}/suites/{uuid.uuid4()}/health")

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "TEST_SUITE_NOT_FOUND"


# ---------------------------------------------------------------------------
# Run comparison
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestRunComparison:
    def test_identifies_new_and_resolved_failures(
        self, client: TestClient, session: Session
    ):
        from app.db.models import ExecutionStatus

        suite = make_suite(session)
        stays = make_test_case(session, suite=suite)
        fixed = make_test_case(session, suite=suite)
        broke = make_test_case(session, suite=suite)

        run_a = make_run(session, suite=suite)
        run_b = make_run(session, suite=suite)

        for test_case, status_a, status_b in (
            (stays, ExecutionStatus.FAIL, ExecutionStatus.FAIL),
            (fixed, ExecutionStatus.FAIL, ExecutionStatus.PASS),
            (broke, ExecutionStatus.PASS, ExecutionStatus.FAIL),
        ):
            make_execution(
                session, run=run_a, test_case=test_case, status=status_a
            )
            make_execution(
                session, run=run_b, test_case=test_case, status=status_b
            )
        session.flush()

        data = (
            client.get(
                f"{API}/test-runs/compare",
                params={"run_a": str(run_a.id), "run_b": str(run_b.id)},
            )
            .json()["data"]
        )

        assert data["new_failures"] == [str(broke.id)]
        assert data["resolved_failures"] == [str(fixed.id)]
        assert data["still_failing"] == [str(stays.id)]

    def test_comparing_a_run_with_itself_is_rejected(
        self, client: TestClient, session: Session
    ):
        run = make_run(session)
        session.flush()

        response = client.get(
            f"{API}/test-runs/compare",
            params={"run_a": str(run.id), "run_b": str(run.id)},
        )

        assert response.status_code == 422

    def test_unknown_run_is_a_clean_404(self, client: TestClient, session: Session):
        run = make_run(session)
        session.flush()

        response = client.get(
            f"{API}/test-runs/compare",
            params={"run_a": str(run.id), "run_b": str(uuid.uuid4())},
        )

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "TEST_RUN_NOT_FOUND"

    def test_compare_is_not_shadowed_by_the_run_detail_route(
        self, client: TestClient, session: Session
    ):
        """`/test-runs/compare` must not be parsed as a {run_id}."""
        run = make_run(session)
        session.flush()

        response = client.get(
            f"{API}/test-runs/compare",
            params={"run_a": str(run.id), "run_b": str(run.id)},
        )

        # 422 for "same run", not 422 for "compare is not a UUID".
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
        assert "different runs" in response.json()["error"]["message"]


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestSearch:
    def test_finds_a_test_case_by_name(self, client: TestClient, session: Session):
        make_test_case(session, name="checkout_pays_with_card")
        session.flush()

        data = client.get(f"{API}/search", params={"q": "checkout_pays"}).json()["data"]

        assert any(
            result["resource_type"] == "test_case"
            and result["title"] == "checkout_pays_with_card"
            for result in data["results"]
        )

    def test_finds_a_failure_by_error_text(
        self, client: TestClient, session: Session
    ):
        seed_failure(session, raw_error_message="Gateway timeout while paying")
        session.flush()

        data = client.get(f"{API}/search", params={"q": "Gateway timeout"}).json()["data"]

        assert any(result["resource_type"] == "failure" for result in data["results"])

    def test_type_restricts_the_search(self, client: TestClient, session: Session):
        make_test_case(session, name="checkout_only")
        seed_failure(session, raw_error_message="checkout exploded")
        session.flush()

        data = (
            client.get(f"{API}/search", params={"q": "checkout", "type": "failure"})
            .json()["data"]
        )

        assert data["searched_types"] == ["failure"]
        assert all(
            result["resource_type"] == "failure" for result in data["results"]
        )

    def test_a_short_term_is_rejected(self, client: TestClient):
        response = client.get(f"{API}/search", params={"q": "a"})

        assert response.status_code == 422

    def test_an_overlong_term_is_rejected(self, client: TestClient):
        response = client.get(f"{API}/search", params={"q": "x" * 500})

        assert response.status_code == 422

    def test_an_unsupported_type_is_rejected(self, client: TestClient):
        response = client.get(
            f"{API}/search", params={"q": "checkout", "type": "secrets"}
        )

        assert response.status_code == 422

    def test_like_wildcards_are_escaped_not_honoured(
        self, client: TestClient, session: Session
    ):
        """A literal % must not turn into "match everything"."""
        make_test_case(session, name="plain_name_without_percent")
        session.flush()

        data = client.get(f"{API}/search", params={"q": "%%"}).json()["data"]

        assert data["results"] == []

    def test_sql_metacharacters_are_inert(
        self, client: TestClient, session: Session
    ):
        """The term is a parameter, never SQL. The table must survive."""
        make_test_case(session, name="safe_case")
        session.flush()

        response = client.get(
            f"{API}/search", params={"q": "'; DROP TABLE test_cases; --"}
        )

        assert response.status_code == 200
        assert response.json()["data"]["results"] == []
        # And the table is still there.
        assert client.get(f"{API}/search", params={"q": "safe_case"}).status_code == 200

    def test_results_are_bounded_per_type(
        self, client: TestClient, session: Session
    ):
        for index in range(8):
            make_test_case(session, name=f"bounded_case_{index}")
        session.flush()

        data = (
            client.get(f"{API}/search", params={"q": "bounded_case", "limit": 3})
            .json()["data"]
        )

        assert len(data["results"]) == 3


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestEvidence:
    def _add_evidence(self, session: Session, failure, execution, **overrides):
        from app.db.models import Evidence, EvidenceType

        evidence = Evidence(
            **{
                "test_execution_id": execution.id,
                "failure_id": failure.id,
                "evidence_type": EvidenceType.ERROR_MESSAGE,
                "content": "Connection refused",
                "content_size_bytes": 18,
                "is_available": True,
                **overrides,
            }
        )
        session.add(evidence)
        session.flush()
        return evidence

    def test_groups_evidence_by_type(self, client: TestClient, session: Session):
        from app.db.models import EvidenceType

        failure, execution, *_ = seed_failure(session)
        self._add_evidence(session, failure, execution)
        self._add_evidence(
            session,
            failure,
            execution,
            evidence_type=EvidenceType.STACK_TRACE,
            content="at Foo.bar(Foo.java:1)",
        )

        data = client.get(f"{API}/failures/{failure.id}/evidence").json()["data"]

        assert data["total"] == 2
        labels = [group["label"] for group in data["groups"]]
        assert labels == ["Error message", "Stack trace"]

    def test_returns_the_stored_content(self, client: TestClient, session: Session):
        failure, execution, *_ = seed_failure(session)
        self._add_evidence(session, failure, execution)

        data = client.get(f"{API}/failures/{failure.id}/evidence").json()["data"]
        item = data["groups"][0]["items"][0]

        assert item["has_content"] is True
        assert item["content"] == "Connection refused"

    def test_reports_absent_content_as_absent(
        self, client: TestClient, session: Session
    ):
        """No content must not become an empty string that reads as empty output."""
        from app.db.models import EvidenceType

        failure, execution, *_ = seed_failure(session)
        self._add_evidence(
            session,
            failure,
            execution,
            evidence_type=EvidenceType.SCREENSHOT,
            content=None,
            file_reference="screenshots/missing.png",
            content_size_bytes=None,
        )

        data = client.get(f"{API}/failures/{failure.id}/evidence").json()["data"]
        item = data["groups"][0]["items"][0]

        assert item["has_content"] is False
        assert item["content"] is None
        # The reference exists but no file does, so nothing is promised.
        assert item["has_file_reference"] is True
        assert item["artifact_retrievable"] is False

    def test_a_traversal_reference_is_never_retrievable(self, session: Session):
        """A tampered reference must not escape the storage root."""
        from app.services.evidence import artifact_is_retrievable

        assert artifact_is_retrievable("../../../../etc/passwd") is False
        assert artifact_is_retrievable("/etc/passwd") is False
        assert artifact_is_retrievable(None) is False

    def test_oversized_content_is_truncated_and_flagged(
        self, client: TestClient, session: Session
    ):
        from app.services.evidence import MAX_INLINE_CHARS

        failure, execution, *_ = seed_failure(session)
        self._add_evidence(
            session, failure, execution, content="x" * (MAX_INLINE_CHARS + 500)
        )

        data = client.get(f"{API}/failures/{failure.id}/evidence").json()["data"]
        entry = data["groups"][0]["items"][0]

        assert entry["content_truncated"] is True
        assert len(entry["content"]) == MAX_INLINE_CHARS

    def test_single_evidence_record_is_retrievable(
        self, client: TestClient, session: Session
    ):
        failure, execution, *_ = seed_failure(session)
        evidence = self._add_evidence(session, failure, execution)

        data = client.get(f"{API}/evidence/{evidence.id}").json()["data"]

        assert data["id"] == str(evidence.id)
        assert data["content"] == "Connection refused"

    def test_unknown_evidence_is_a_clean_404(self, client: TestClient):
        response = client.get(f"{API}/evidence/{uuid.uuid4()}")

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "EVIDENCE_NOT_FOUND"

    def test_unknown_failure_is_a_clean_404(self, client: TestClient):
        response = client.get(f"{API}/failures/{uuid.uuid4()}/evidence")

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "FAILURE_NOT_FOUND"


# ---------------------------------------------------------------------------
# Scope and truthfulness
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestScopeAndTruthfulness:
    def test_demo_records_are_not_mixed_into_real_figures(
        self, client: TestClient, session: Session
    ):
        """docs/10 section 64: demo and real must never be blended."""
        seed_failure(session, is_demo_data=False)
        seed_failure(session, is_demo_data=True)
        session.flush()

        # Default settings have demo_mode off, so only the real one counts.
        assert dashboard(client)["total_failures"] == 1

    def test_the_scope_is_stated_on_every_response(self, client: TestClient):
        data = dashboard(client)

        assert data["scope"]["is_demo_data"] is False

    def test_the_window_is_echoed_back_in_the_scope(self, client: TestClient):
        data = dashboard(
            client,
            date_from="2026-05-01T00:00:00Z",
            date_to="2026-06-01T00:00:00Z",
        )

        assert data["scope"]["date_from"] is not None
        assert data["scope"]["date_to"] is not None

    def test_no_hardcoded_metric_values_exist_in_the_analytics_layer(self):
        """Every figure must come from a query, never from a literal."""
        from pathlib import Path

        backend_root = Path(__file__).resolve().parents[2]
        for path in (
            "app/repositories/analytics.py",
            "app/services/analytics.py",
        ):
            source = (backend_root / path).read_text(encoding="utf-8")
            code_lines = [
                line
                for line in source.splitlines()
                if not line.strip().startswith("#") and '"""' not in line
            ]
            code = "\n".join(code_lines)
            # No fabricated sample series or placeholder totals.
            assert "sample" not in code.lower()
            assert "placeholder" not in code.lower()
            assert "dummy" not in code.lower()

    def test_percentage_returns_none_for_a_zero_denominator(self):
        from app.services.analytics import percentage

        assert percentage(0, 0) is None
        assert percentage(5, 0) is None
        assert percentage(0, 10) is not None  # a real, measured zero

    def test_coverage_rate_is_null_with_no_failures(self, client: TestClient):
        assert dashboard(client)["coverage"]["analysis_coverage_rate"] is None


@pytest.mark.db
class TestDenormalisedColumnsAreNotTrusted:
    """Two columns on `failures` are declared but never written.

    `failure_type` and `analysis_status` both keep their defaults for the life
    of a row: no phase advances either. Analytics must therefore derive both
    the classification and the analysed/reviewed state from the AIAnalysis and
    HumanReview rows, which are the authoritative records
    (docs/06_DATA_MODEL.md section 56).

    These tests fail loudly if analytics is ever rewired back onto the dead
    columns, and would also fail if a later phase starts maintaining them —
    at which point the simplification becomes available deliberately rather
    than by accident.
    """

    def test_a_completed_analysis_counts_as_analysed(
        self, client: TestClient, session: Session
    ):
        from app.db.models import (
            AIAnalysisStatus,
            AnalysisStatus,
            FailureClassification,
        )

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
            status=AIAnalysisStatus.COMPLETED,
            is_current=True,
        )
        session.flush()
        session.refresh(failure)

        # The column still says NOT_ANALYZED...
        assert failure.analysis_status is AnalysisStatus.NOT_ANALYZED

        # ...but the coverage metric reads the analysis row and is right.
        coverage = dashboard(client)["coverage"]
        assert coverage["failures_analysed"] == 1
        assert coverage["analysis_coverage_rate"] == "100.00"
        assert dashboard(client)["backlog"]["failures_awaiting_analysis"] == 0

    def test_a_failed_analysis_is_counted_as_failed_not_as_pending(
        self, client: TestClient, session: Session
    ):
        from app.db.models import AIAnalysisStatus

        failure, *_ = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            classification=None,
            status=AIAnalysisStatus.FAILED,
            is_current=True,
        )
        session.flush()

        backlog = dashboard(client)["backlog"]
        assert backlog["analyses_failed"] == 1
        # It still needs analysing, because none completed.
        assert backlog["failures_awaiting_analysis"] == 1
