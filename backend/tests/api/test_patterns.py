"""Failure signatures and clusters over real PostgreSQL.

The unit tests pin the extraction rules. These pin everything around them:
that recurring failures converge on one signature row, that clusters group
exactly those failures, that counts equal what the database holds, that source
evidence is never touched, and that nothing anywhere asserts a root cause.

Reference: docs/06_DATA_MODEL.md sections 13, 14, 35, 50
           docs/10_API_SPECIFICATION.md sections 32, 33
           docs/13_TESTING_AND_ACCEPTANCE.md sections 40, 41
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.db.conftest import (
    make_execution,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
)

API = "/api/v1"
BASE = datetime(2026, 7, 1, tzinfo=UTC)

HTTP_500 = "POST /api/orders/12345/pay returned HTTP 500 from PaymentService"
TRACE_500 = (
    "at com.example.payment.PaymentService.charge(PaymentService.java:88)\n"
    "at com.example.Checkout.pay(Checkout.java:42)"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def seed_failure(
    session: Session,
    *,
    error_message: str | None = HTTP_500,
    exception_type: str | None = None,
    stack_trace: str | None = TRACE_500,
    test_case=None,
    suite=None,
    environment=None,
    offset_hours: int = 0,
    is_demo_data: bool = False,
):
    """One failed execution with a failure attached."""
    from app.db.models import ExecutionStatus

    if suite is None:
        suite = make_suite(session)
    if test_case is None:
        test_case = make_test_case(session, suite=suite, is_demo_data=is_demo_data)

    execution = make_execution(
        session,
        run=make_run(session, suite=suite, is_demo_data=is_demo_data),
        test_case=test_case,
        status=ExecutionStatus.FAIL,
        executed_at=BASE + timedelta(hours=offset_hours),
        stack_trace=stack_trace,
        environment_id=environment.id if environment else None,
        is_demo_data=is_demo_data,
    )
    failure = make_failure(
        session,
        execution=execution,
        raw_error_message=error_message,
        exception_type=exception_type,
        stack_trace=stack_trace,
        is_demo_data=is_demo_data,
    )
    session.flush()
    return failure


def make_environment(session: Session, **overrides):
    from app.db.models import Environment

    environment = Environment(
        **{"name": f"env-{uuid.uuid4().hex[:8]}", "environment_type": "QA", **overrides}
    )
    session.add(environment)
    session.flush()
    return environment


def assign(session: Session, failure):
    from app.services.patterns import FailurePatternService

    return FailurePatternService(session).assign(failure)


def signature_count(session: Session) -> int:
    from app.db.models import FailureSignature

    return session.execute(
        select(func.count()).select_from(FailureSignature)
    ).scalar_one()


def cluster_count(session: Session) -> int:
    from app.db.models import FailureCluster

    return session.execute(
        select(func.count()).select_from(FailureCluster)
    ).scalar_one()


# ---------------------------------------------------------------------------
# Signature assignment
# ---------------------------------------------------------------------------


class TestSignatureAssignment:
    def test_a_failure_receives_a_signature_and_cluster(
        self, session: Session
    ) -> None:
        failure = seed_failure(session)

        result = assign(session, failure)

        assert failure.failure_signature_id == result.signature.id
        assert failure.failure_cluster_id == result.cluster.id
        assert result.created_signature is True
        assert result.created_cluster is True

    def test_the_same_pattern_reuses_one_signature_row(
        self, session: Session
    ) -> None:
        """docs/06 section 13.2: multiple failures may share a signature."""
        first = seed_failure(session, offset_hours=0)
        second = seed_failure(session, offset_hours=1)

        one = assign(session, first)
        two = assign(session, second)

        assert one.signature.id == two.signature.id
        assert two.created_signature is False
        assert signature_count(session) == 1

    def test_the_same_test_failing_repeatedly_converges(
        self, session: Session
    ) -> None:
        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)
        for index in range(5):
            failure = seed_failure(
                session, suite=suite, test_case=test_case, offset_hours=index
            )
            assign(session, failure)

        assert signature_count(session) == 1
        assert cluster_count(session) == 1

    def test_different_patterns_get_different_signatures(
        self, session: Session
    ) -> None:
        first = assign(session, seed_failure(session))
        second = assign(
            session,
            seed_failure(
                session,
                error_message="ElementNotFoundException: #checkout-button",
                exception_type="ElementNotFoundException",
                stack_trace=None,
                offset_hours=1,
            ),
        )

        assert first.signature.id != second.signature.id
        assert first.cluster.id != second.cluster.id
        assert signature_count(session) == 2

    def test_reassignment_is_idempotent(self, session: Session) -> None:
        """Re-running over an unchanged failure creates nothing new."""
        failure = seed_failure(session)
        first = assign(session, failure)
        for _ in range(3):
            repeat = assign(session, failure)

        assert repeat.signature.id == first.signature.id
        assert repeat.cluster.id == first.cluster.id
        assert signature_count(session) == 1
        assert cluster_count(session) == 1

    def test_signature_stores_the_normalized_attributes(
        self, session: Session
    ) -> None:
        result = assign(session, seed_failure(session))
        signature = result.signature

        assert signature.http_status == 500
        assert signature.endpoint == "/api/orders/{id}/pay"
        assert signature.application_component == (
            "com.example.payment.PaymentService"
        )
        assert "<NUM>" in signature.normalized_error_pattern
        assert signature.signature_key

    def test_environment_indicators_stay_null_by_design(
        self, session: Session
    ) -> None:
        """A signature spans environments, so none belongs on the row.

        The per-environment breakdown is derived from members instead.
        """
        result = assign(session, seed_failure(session))
        assert result.signature.environment_indicators is None


class TestCrossCuttingPatterns:
    def test_one_pattern_spans_many_tests(self, session: Session) -> None:
        """The documented view: one signature, many affected tests."""
        suite = make_suite(session)
        for index in range(4):
            assign(
                session,
                seed_failure(session, suite=suite, offset_hours=index),
            )

        assert signature_count(session) == 1

    def test_identical_traces_in_different_tests_share_a_pattern(
        self, session: Session
    ) -> None:
        suite = make_suite(session)
        first = assign(session, seed_failure(session, suite=suite))
        second = assign(
            session, seed_failure(session, suite=suite, offset_hours=1)
        )
        assert first.signature.id == second.signature.id

    def test_one_test_with_different_failures_gets_two_patterns(
        self, session: Session
    ) -> None:
        suite = make_suite(session)
        test_case = make_test_case(session, suite=suite)

        first = assign(
            session, seed_failure(session, suite=suite, test_case=test_case)
        )
        second = assign(
            session,
            seed_failure(
                session,
                suite=suite,
                test_case=test_case,
                error_message="Timed out after 30001ms",
                exception_type="TimeoutException",
                stack_trace=None,
                offset_hours=1,
            ),
        )
        assert first.signature.id != second.signature.id

    def test_the_same_pattern_across_environments_stays_one_signature(
        self, session: Session
    ) -> None:
        """Environment is not part of identity - that is what makes
        cross-environment recurrence visible."""
        suite = make_suite(session)
        qa = make_environment(session, name="QA")
        staging = make_environment(session, name="Staging")

        first = assign(
            session, seed_failure(session, suite=suite, environment=qa)
        )
        second = assign(
            session,
            seed_failure(
                session, suite=suite, environment=staging, offset_hours=1
            ),
        )
        assert first.signature.id == second.signature.id


# ---------------------------------------------------------------------------
# Clusters
# ---------------------------------------------------------------------------


class TestClusters:
    def test_a_cluster_represents_its_signature(self, session: Session) -> None:
        result = assign(session, seed_failure(session))

        assert result.cluster.representative_signature_id == result.signature.id
        assert result.cluster.similarity_score == 1
        assert result.cluster.status.value == "ACTIVE"

    def test_members_are_exactly_the_failures_sharing_the_pattern(
        self, session: Session
    ) -> None:
        from app.db.models import Failure

        suite = make_suite(session)
        shared = [
            assign(session, seed_failure(session, suite=suite, offset_hours=i))
            for i in range(3)
        ]
        other = assign(
            session,
            seed_failure(
                session,
                suite=suite,
                error_message="Connection refused to auth-service",
                stack_trace=None,
                offset_hours=9,
            ),
        )

        cluster_id = shared[0].cluster.id
        members = session.execute(
            select(Failure.id).where(Failure.failure_cluster_id == cluster_id)
        ).scalars().all()

        assert len(members) == 3
        assert other.failure_id not in members

    def test_counts_are_refreshed_from_membership(
        self, session: Session
    ) -> None:
        suite = make_suite(session)
        for index in range(4):
            result = assign(
                session, seed_failure(session, suite=suite, offset_hours=index)
            )

        assert result.cluster.occurrence_count == 4
        assert result.cluster.affected_test_count == 4
        assert result.cluster.affected_suite_count == 1

    def test_stored_counters_match_a_fresh_aggregate(
        self, session: Session
    ) -> None:
        """The counters are a materialised view, never a rival source of truth."""
        from app.repositories import patterns as patterns_repo

        suite = make_suite(session)
        for index in range(3):
            result = assign(
                session, seed_failure(session, suite=suite, offset_hours=index)
            )

        derived = patterns_repo.cluster_counts(session, result.cluster.id)
        assert result.cluster.occurrence_count == derived.occurrence_count
        assert result.cluster.affected_test_count == derived.affected_test_count
        assert result.cluster.affected_suite_count == derived.affected_suite_count

    def test_a_cluster_of_one_is_valid(self, session: Session) -> None:
        result = assign(session, seed_failure(session))
        assert result.cluster.occurrence_count == 1

    def test_a_large_cluster_counts_correctly(self, session: Session) -> None:
        suite = make_suite(session)
        for index in range(25):
            result = assign(
                session, seed_failure(session, suite=suite, offset_hours=index)
            )
        assert result.cluster.occurrence_count == 25

    def test_cluster_name_describes_without_claiming_a_cause(
        self, session: Session
    ) -> None:
        result = assign(session, seed_failure(session))
        text = f"{result.cluster.name} {result.cluster.description}".lower()

        assert "http 500" in text
        assert "not a confirmed common root cause" in text
        for forbidden in ("caused by", "root cause is"):
            assert forbidden not in text

    def test_archived_clusters_are_preserved_not_deleted(
        self, session: Session
    ) -> None:
        from app.db.models import FailureClusterStatus

        result = assign(session, seed_failure(session))
        result.cluster.status = FailureClusterStatus.ARCHIVED
        session.flush()

        repeat = assign(session, seed_failure(session, offset_hours=1))
        assert repeat.cluster.id == result.cluster.id
        assert repeat.cluster.status is FailureClusterStatus.ARCHIVED
        assert cluster_count(session) == 1


# ---------------------------------------------------------------------------
# Source data safety
# ---------------------------------------------------------------------------


class TestSourceDataSafety:
    def test_assignment_does_not_touch_source_evidence(
        self, session: Session
    ) -> None:
        """docs/06 section 35: derived data never overwrites source data."""
        failure = seed_failure(session)
        original_message = failure.raw_error_message
        original_trace = failure.stack_trace
        original_exception = failure.exception_type

        assign(session, failure)
        session.refresh(failure)

        assert failure.raw_error_message == original_message
        assert failure.stack_trace == original_trace
        assert failure.exception_type == original_exception

    def test_assignment_does_not_classify_the_failure(
        self, session: Session
    ) -> None:
        """Belonging to a cluster is not a triage verdict."""
        failure = seed_failure(session)
        assign(session, failure)
        session.refresh(failure)

        assert failure.failure_type.value == "UNCLASSIFIED"
        assert failure.analysis_status.value == "NOT_ANALYZED"

    def test_assignment_creates_no_analysis_or_review(
        self, session: Session
    ) -> None:
        from app.db.models import AIAnalysis, HumanReview, Recommendation

        assign(session, seed_failure(session))

        for model in (AIAnalysis, HumanReview, Recommendation):
            count = session.execute(
                select(func.count()).select_from(model)
            ).scalar_one()
            assert count == 0, model.__name__

    def test_clearing_a_grouping_leaves_the_failure_intact(
        self, session: Session
    ) -> None:
        """SET NULL semantics: losing a grouping must not lose evidence."""
        failure = seed_failure(session)
        assign(session, failure)

        failure.failure_cluster_id = None
        failure.failure_signature_id = None
        session.flush()
        session.refresh(failure)

        assert failure.raw_error_message
        assert failure.test_execution_id is not None

    def test_demo_scope_is_carried_onto_the_pattern(
        self, session: Session
    ) -> None:
        result = assign(session, seed_failure(session, is_demo_data=True))
        assert result.signature.is_demo_data is True
        assert result.cluster.is_demo_data is True


# ---------------------------------------------------------------------------
# Ingestion integration
# ---------------------------------------------------------------------------


def junit_report(cases: list[tuple[str, str | None]]) -> bytes:
    body = []
    for name, message in cases:
        if message is None:
            body.append(f'<testcase classname="Suite" name="{name}" time="1.0"/>')
        else:
            body.append(
                f'<testcase classname="Suite" name="{name}" time="1.0">'
                f'<failure message="{message}">at com.example.Svc.run'
                "(Svc.java:10)</failure></testcase>"
            )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<testsuite name="PatternSuite" tests="{len(cases)}">'
        f'{"".join(body)}</testsuite>'
    ).encode("utf-8")


class TestIngestionIntegration:
    def test_ingestion_assigns_patterns_to_new_failures(
        self, client: TestClient, session: Session
    ) -> None:
        report = junit_report(
            [("a_test", "Service returned HTTP 500"), ("b_test", None)]
        )
        response = client.post(
            f"{API}/test-runs/ingest",
            files={"file": ("results.xml", report, "application/xml")},
        )
        assert response.status_code == 201, response.text

        assert signature_count(session) == 1
        assert cluster_count(session) == 1

    def test_repeated_ingestion_converges_on_one_pattern(
        self, client: TestClient, session: Session
    ) -> None:
        report = junit_report([("a_test", "Service returned HTTP 500")])
        for _ in range(3):
            assert (
                client.post(
                    f"{API}/test-runs/ingest",
                    files={"file": ("results.xml", report, "application/xml")},
                ).status_code
                == 201
            )

        assert signature_count(session) == 1
        assert cluster_count(session) == 1

        from app.db.models import FailureCluster

        cluster = session.execute(select(FailureCluster)).scalar_one()
        assert cluster.occurrence_count == 3
        assert cluster.affected_test_count == 1

    def test_different_failures_in_one_run_get_different_patterns(
        self, client: TestClient, session: Session
    ) -> None:
        report = junit_report(
            [
                ("a_test", "Service returned HTTP 500"),
                ("b_test", "ElementNotFoundException: #pay-button"),
            ]
        )
        client.post(
            f"{API}/test-runs/ingest",
            files={"file": ("results.xml", report, "application/xml")},
        )
        assert signature_count(session) == 2

    def test_a_run_with_no_failures_creates_no_patterns(
        self, client: TestClient, session: Session
    ) -> None:
        client.post(
            f"{API}/test-runs/ingest",
            files={
                "file": (
                    "results.xml",
                    junit_report([("a_test", None)]),
                    "application/xml",
                )
            },
        )
        assert signature_count(session) == 0


# ---------------------------------------------------------------------------
# Historical and AI integration
# ---------------------------------------------------------------------------


class TestHistoricalIntegration:
    def test_history_exposes_the_persisted_signature(
        self, client: TestClient, session: Session
    ) -> None:
        """Phase 5 already reads this field; Phase 8 fills it in."""
        failure = seed_failure(session)
        result = assign(session, failure)
        test_case_id = failure.test_execution.test_case_id

        data = client.get(f"{API}/test-cases/{test_case_id}/history").json()["data"]
        entry = data["recent_failures"][0]
        assert entry["failure_signature_id"] == str(result.signature.id)

    def test_a_shared_signature_becomes_a_related_candidate(
        self, client: TestClient, session: Session
    ) -> None:
        """docs/07 section 39: recurrence across tests becomes visible."""
        suite = make_suite(session)
        first = seed_failure(session, suite=suite, offset_hours=0)
        second = seed_failure(session, suite=suite, offset_hours=1)
        assign(session, first)
        assign(session, second)

        data = client.get(f"{API}/failures/{second.id}/history").json()["data"]
        reasons = [
            reason
            for candidate in data["related_candidates"]
            for reason in candidate["match_reasons"]
        ]
        assert "SAME_FAILURE_SIGNATURE" in reasons

    def test_history_does_not_duplicate_execution_data(
        self, client: TestClient, session: Session
    ) -> None:
        """The Failure rows stay the single source of truth."""
        from app.db.models import TestExecution

        failure = seed_failure(session)
        before = session.execute(
            select(func.count()).select_from(TestExecution)
        ).scalar_one()

        assign(session, failure)

        after = session.execute(
            select(func.count()).select_from(TestExecution)
        ).scalar_one()
        assert after == before


class TestAIContextIntegration:
    def test_the_signature_reaches_the_ai_context(
        self, session: Session
    ) -> None:
        from app.ai.context import AnalysisContextBuilder
        from app.repositories import analysis as analysis_repo

        failure = seed_failure(session)
        result = assign(session, failure)

        loaded = analysis_repo.get_failure_for_analysis(session, failure.id)
        context = AnalysisContextBuilder(session).build(loaded)

        assert context.failure_signature is not None
        assert context.failure_signature["signature_key"] == (
            result.signature.signature_key
        )
        assert context.failure_signature["http_status"] == 500

    def test_no_signature_yields_no_context_entry(
        self, session: Session
    ) -> None:
        from app.ai.context import AnalysisContextBuilder
        from app.repositories import analysis as analysis_repo

        failure = seed_failure(session)
        loaded = analysis_repo.get_failure_for_analysis(session, failure.id)
        context = AnalysisContextBuilder(session).build(loaded)

        assert context.failure_signature is None


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


class TestSignatureApi:
    def test_list_returns_signatures_with_derived_counts(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        for index in range(3):
            assign(
                session, seed_failure(session, suite=suite, offset_hours=index)
            )

        body = client.get(f"{API}/failure-signatures").json()

        assert body["pagination"]["total"] == 1
        row = body["data"][0]
        assert row["counts"]["occurrence_count"] == 3
        assert row["counts"]["affected_test_count"] == 3
        assert row["counts"]["first_seen_at"] is not None
        assert row["http_status"] == 500

    def test_detail_includes_breakdowns_and_the_disclaimer(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        qa = make_environment(session, name="QA")
        result = assign(
            session, seed_failure(session, suite=suite, environment=qa)
        )

        data = client.get(
            f"{API}/failure-signatures/{result.signature.id}"
        ).json()["data"]

        assert data["affected_tests"][0]["occurrence_count"] == 1
        assert data["affected_environments"][0]["environment"]["name"] == "QA"
        assert data["cluster_id"] == str(result.cluster.id)
        assert "not a confirmed common root cause" in data["similarity_note"]
        assert data["environment_indicators"] is None

    def test_failures_behind_a_signature_are_listed(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        results = [
            assign(session, seed_failure(session, suite=suite, offset_hours=i))
            for i in range(2)
        ]

        body = client.get(
            f"{API}/failure-signatures/{results[0].signature.id}/failures"
        ).json()

        assert body["pagination"]["total"] == 2
        assert body["data"][0]["failure_type"] == "UNCLASSIFIED"
        assert body["data"][0]["test_case"] is not None

    def test_filters(self, client: TestClient, session: Session) -> None:
        assign(session, seed_failure(session))
        assign(
            session,
            seed_failure(
                session,
                error_message="ElementNotFoundException: #pay",
                exception_type="ElementNotFoundException",
                stack_trace=None,
                offset_hours=1,
            ),
        )

        by_status = client.get(
            f"{API}/failure-signatures", params={"http_status": 500}
        ).json()
        assert by_status["pagination"]["total"] == 1

        by_exception = client.get(
            f"{API}/failure-signatures",
            params={"exception_type": "ElementNotFoundException"},
        ).json()
        assert by_exception["pagination"]["total"] == 1

    def test_unknown_signature_returns_404(self, client: TestClient) -> None:
        response = client.get(f"{API}/failure-signatures/{uuid.uuid4()}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "FAILURE_SIGNATURE_NOT_FOUND"

    def test_empty_listing_is_not_an_error(self, client: TestClient) -> None:
        body = client.get(
            f"{API}/failure-signatures",
            params={"search": f"none-{uuid.uuid4().hex}"},
        ).json()
        assert body["data"] == []
        assert body["pagination"]["total"] == 0

    def test_list_query_count_does_not_grow_with_rows(
        self, client: TestClient, session: Session
    ) -> None:
        """The N+1 guard on the counts aggregation."""
        from sqlalchemy import event

        def count_queries() -> int:
            statements: list[str] = []

            def record(conn, cursor, statement, *args):  # noqa: ANN001
                statements.append(statement)

            connection = session.connection()
            event.listen(connection.engine, "before_cursor_execute", record)
            try:
                client.get(f"{API}/failure-signatures")
            finally:
                event.remove(connection.engine, "before_cursor_execute", record)
            return len(statements)

        assign(session, seed_failure(session))
        small = count_queries()

        for index in range(6):
            assign(
                session,
                seed_failure(
                    session,
                    error_message=f"Distinct failure variant {index} occurred",
                    stack_trace=None,
                    offset_hours=index + 5,
                ),
            )
        assert count_queries() == small


class TestClusterApi:
    def test_list_returns_clusters_largest_first(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        for index in range(3):
            big = assign(
                session, seed_failure(session, suite=suite, offset_hours=index)
            )
        small = assign(
            session,
            seed_failure(
                session,
                suite=suite,
                error_message="Connection refused to auth-service",
                stack_trace=None,
                offset_hours=20,
            ),
        )

        rows = client.get(f"{API}/failure-clusters").json()["data"]
        ids = [row["id"] for row in rows]
        assert ids.index(str(big.cluster.id)) < ids.index(str(small.cluster.id))

    def test_detail_carries_the_representative_signature(
        self, client: TestClient, session: Session
    ) -> None:
        result = assign(session, seed_failure(session))

        data = client.get(
            f"{API}/failure-clusters/{result.cluster.id}"
        ).json()["data"]

        assert data["representative_signature"]["id"] == str(result.signature.id)
        assert data["similarity_score"] == "1.0000"
        assert data["counts"]["occurrence_count"] == 1
        assert "not a confirmed common root cause" in data["similarity_note"]

    def test_cluster_members_are_listed(
        self, client: TestClient, session: Session
    ) -> None:
        suite = make_suite(session)
        results = [
            assign(session, seed_failure(session, suite=suite, offset_hours=i))
            for i in range(3)
        ]

        body = client.get(
            f"{API}/failure-clusters/{results[0].cluster.id}/failures"
        ).json()
        assert body["pagination"]["total"] == 3

    def test_status_filter(self, client: TestClient, session: Session) -> None:
        from app.db.models import FailureClusterStatus

        result = assign(session, seed_failure(session))
        result.cluster.status = FailureClusterStatus.ARCHIVED
        session.flush()

        active = client.get(
            f"{API}/failure-clusters", params={"status": "ACTIVE"}
        ).json()
        archived = client.get(
            f"{API}/failure-clusters", params={"status": "ARCHIVED"}
        ).json()

        assert active["pagination"]["total"] == 0
        assert archived["pagination"]["total"] == 1

    def test_suite_filter(self, client: TestClient, session: Session) -> None:
        suite_a = make_suite(session)
        suite_b = make_suite(session)
        in_a = assign(session, seed_failure(session, suite=suite_a))
        assign(
            session,
            seed_failure(
                session,
                suite=suite_b,
                error_message="Connection refused to auth-service",
                stack_trace=None,
                offset_hours=5,
            ),
        )

        body = client.get(
            f"{API}/failure-clusters", params={"suite_id": str(suite_a.id)}
        ).json()
        assert [row["id"] for row in body["data"]] == [str(in_a.cluster.id)]

    def test_date_filter(self, client: TestClient, session: Session) -> None:
        result = assign(session, seed_failure(session, offset_hours=0))

        inside = client.get(
            f"{API}/failure-clusters",
            params={"date_from": (BASE - timedelta(days=1)).isoformat()},
        ).json()
        outside = client.get(
            f"{API}/failure-clusters",
            params={"date_from": (BASE + timedelta(days=30)).isoformat()},
        ).json()

        assert str(result.cluster.id) in [row["id"] for row in inside["data"]]
        assert outside["pagination"]["total"] == 0

    def test_unknown_cluster_returns_404(self, client: TestClient) -> None:
        response = client.get(f"{API}/failure-clusters/{uuid.uuid4()}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "FAILURE_CLUSTER_NOT_FOUND"

    def test_malformed_identifier_is_rejected(self, client: TestClient) -> None:
        assert (
            client.get(f"{API}/failure-clusters/not-a-uuid").status_code == 422
        )

    def test_endpoints_are_read_only(self, client: TestClient) -> None:
        spec = client.get("/openapi.json").json()
        for path in (
            f"{API}/failure-signatures",
            f"{API}/failure-signatures/{{signature_id}}",
            f"{API}/failure-clusters",
            f"{API}/failure-clusters/{{cluster_id}}",
        ):
            assert set(spec["paths"][path]) == {"get"}

    def test_responses_expose_no_internal_details(
        self, client: TestClient, session: Session
    ) -> None:
        result = assign(session, seed_failure(session))

        for url in (
            f"{API}/failure-signatures/{result.signature.id}",
            f"{API}/failure-clusters/{result.cluster.id}",
        ):
            body = client.get(url).text.lower()
            for leaked in ("postgresql", "password", "psycopg", "traceback"):
                assert leaked not in body


# ---------------------------------------------------------------------------
# Phase boundary
# ---------------------------------------------------------------------------


class TestPhaseBoundary:
    SOURCES = (
        "app/patterns/normalization.py",
        "app/patterns/signature.py",
        "app/repositories/patterns.py",
        "app/services/patterns.py",
        "app/api/v1/patterns.py",
    )

    @classmethod
    def _executable_lines(cls, relative_path: str) -> str:
        import ast

        from tests.conftest import BACKEND_DIR

        tree = ast.parse((BACKEND_DIR / relative_path).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(
                node,
                (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
            ):
                continue
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
        return ast.unparse(ast.fix_missing_locations(tree))

    def test_clustering_uses_no_llm(self) -> None:
        """docs/16 section 16: deterministic logic stays deterministic."""
        for source in self.SOURCES:
            code = self._executable_lines(source).lower()
            for term in ("anthropic", "openai", "llm", "aiprovider", "prompt"):
                assert term not in code, f"{source}: {term}"

    def test_clustering_uses_no_randomness(self) -> None:
        for source in self.SOURCES:
            code = self._executable_lines(source)
            for term in ("random", "shuffle", "uuid4()"):
                assert term not in code, f"{source}: {term}"

    def test_patterns_layer_creates_no_review_or_jira(self) -> None:
        """Human review is Phase 9; Jira is Phase 10."""
        for source in self.SOURCES:
            code = self._executable_lines(source)
            for term in ("HumanReview", "HumanFeedback", "QuarantineReview",
                         "JiraDraft", "JiraIssue"):
                assert term not in code, f"{source}: {term}"

    def test_patterns_layer_asserts_no_root_cause(self) -> None:
        """The distinction the whole feature rests on."""
        from app.schemas.patterns import SIMILARITY_DISCLAIMER

        assert "not a confirmed common root cause" in SIMILARITY_DISCLAIMER

        for source in self.SOURCES:
            code = self._executable_lines(source).lower()
            for forbidden in ("root_cause =", "confirmed_cause", "caused_by ="):
                assert forbidden not in code, f"{source}: {forbidden}"

    def test_failure_type_is_never_written_by_this_layer(
        self, session: Session
    ) -> None:
        for source in self.SOURCES:
            code = self._executable_lines(source)
            assert "failure_type =" not in code, source
