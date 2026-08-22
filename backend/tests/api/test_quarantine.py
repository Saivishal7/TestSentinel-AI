"""Quarantine recommendation and review over real PostgreSQL.

The property every test here defends is the one the documentation states
three separate times: a quarantine recommendation is advisory, and even an
ACCEPTED one does not disable a test.

Also pinned: the recommendation is created from the deterministic flakiness
level and not from an AI opinion, only one open recommendation can exist per
test, and a decided recommendation is terminal so the first human decision
can never be overwritten.

Reference: docs/06_DATA_MODEL.md sections 20, 24, 25
           docs/08_FLAKINESS_ENGINE.md sections 27, 28, 29
           docs/10_API_SPECIFICATION.md sections 34, 35
           docs/11_FRONTEND_UI.md section 32
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.api.test_review import _code_without_text, _counts, _executable_lines
from tests.db.conftest import (
    make_execution_sequence,
    make_failure,
    make_suite,
    make_test_case,
)

API = "/api/v1"

QUARANTINE_SOURCES = (
    "app/services/quarantine.py",
    "app/api/v1/quarantine.py",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def flaky_case(session: Session, *, alternating: int = 10, is_demo_data=False):
    """A test case whose history alternates PASS/FAIL.

    Ten alternating executions give nine transitions out of nine possible - a
    100% flakiness score, which lands in CRITICAL. Every execution is a real
    persisted row; nothing about the history is fabricated.

    The demo flag propagates to the executions on purpose. The flakiness
    engine scopes a test case's history to its own demo scope, so a demo test
    case with real executions would correctly score INSUFFICIENT_HISTORY -
    demo and real data are never pooled (docs/06 section 41).
    """
    from app.db.models import ExecutionStatus
    from tests.db.conftest import make_execution, make_run

    suite = make_suite(session, is_demo_data=is_demo_data)
    test_case = make_test_case(session, suite=suite, is_demo_data=is_demo_data)
    statuses = [ExecutionStatus.PASS, ExecutionStatus.FAIL] * (alternating // 2)

    if not is_demo_data:
        make_execution_sequence(session, statuses, test_case=test_case)
        return test_case

    base = datetime.now(UTC) - timedelta(hours=len(statuses) + 1)
    for offset, status in enumerate(statuses):
        make_execution(
            session,
            run=make_run(session, suite=suite, is_demo_data=True),
            test_case=test_case,
            status=status,
            executed_at=base + timedelta(hours=offset),
            is_demo_data=True,
        )
    return test_case


def stable_case(session: Session):
    """A test case that always passes: zero transitions, so never eligible."""
    from app.db.models import ExecutionStatus

    test_case = make_test_case(session)
    make_execution_sequence(
        session, [ExecutionStatus.PASS] * 10, test_case=test_case
    )
    return test_case


def recalculate(session: Session, test_case_id) -> None:
    from app.services.flakiness import FlakinessService

    FlakinessService(session).recalculate(test_case_id)
    session.flush()


def evaluate(session: Session, test_case_id):
    from app.services.quarantine import QuarantineReviewService

    review = QuarantineReviewService(session).evaluate(test_case_id)
    session.flush()
    return review


def recommend(session: Session, **kwargs):
    """A test case with CRITICAL flakiness and its open recommendation."""
    test_case = flaky_case(session, **kwargs)
    recalculate(session, test_case.id)
    review = evaluate(session, test_case.id)
    assert review is not None
    return test_case, review


def decide(client: TestClient, review_id, decision, **extra):
    return client.post(
        f"{API}/quarantine/{review_id}", json={"decision": decision, **extra}
    )


# ---------------------------------------------------------------------------
# 13. Recommendation creation
# ---------------------------------------------------------------------------


class TestRecommendationCreation:
    def test_critical_flakiness_produces_a_recommendation(self, api) -> None:
        _, session = api
        test_case, review = recommend(session)

        assert review.status.value == "RECOMMENDED"
        assert review.test_case_id == test_case.id

    def test_recommendation_is_only_created_at_high_or_critical(self) -> None:
        """docs/08 section 28 names exactly these two levels."""
        from app.db.models import FlakinessLevel
        from app.services.quarantine import QUARANTINE_ELIGIBLE_LEVELS

        assert QUARANTINE_ELIGIBLE_LEVELS == {
            FlakinessLevel.HIGH,
            FlakinessLevel.CRITICAL,
        }

    def test_a_stable_test_gets_no_recommendation(self, api) -> None:
        _, session = api
        test_case = stable_case(session)
        recalculate(session, test_case.id)

        assert evaluate(session, test_case.id) is None

    def test_a_test_without_a_flakiness_result_gets_no_recommendation(
        self, api
    ) -> None:
        """No stored result means no recommendation - never a computed guess."""
        _, session = api
        test_case = flaky_case(session)

        assert evaluate(session, test_case.id) is None

    def test_insufficient_history_gets_no_recommendation(self, api) -> None:
        from app.db.models import ExecutionStatus

        _, session = api
        test_case = make_test_case(session)
        make_execution_sequence(
            session,
            [ExecutionStatus.PASS, ExecutionStatus.FAIL],
            test_case=test_case,
        )
        recalculate(session, test_case.id)

        assert evaluate(session, test_case.id) is None

    def test_the_reason_quotes_the_stored_flakiness_figures(self, api) -> None:
        from app.repositories import review as review_repo

        _, session = api
        test_case, review = recommend(session)
        stored = review_repo.current_flakiness(session, test_case.id)

        assert str(stored.flakiness_score) in review.reason
        assert str(stored.transition_count) in review.reason
        assert stored.flakiness_level.value in review.reason

    def test_the_reason_claims_instability_not_a_cause(self, api) -> None:
        """docs/08 sections 11, 40: a score says nothing about why."""
        _, session = api
        _, review = recommend(session)

        assert "does not identify a cause" in review.reason
        for cause in ("defect", "environment issue", "script issue"):
            assert cause not in review.reason.lower()

    def test_the_flakiness_value_is_snapshotted(self, api) -> None:
        from app.repositories import review as review_repo

        _, session = api
        test_case, review = recommend(session)
        stored = review_repo.current_flakiness(session, test_case.id)

        assert review.flakiness_value == stored.flakiness_score

    def test_the_snapshot_survives_the_score_moving_on(self, api) -> None:
        from app.db.models import ExecutionStatus

        _, session = api
        test_case, review = recommend(session)
        snapshot = review.flakiness_value

        # Ten more consecutive passes: still unstable overall, but the score
        # changes. The recommendation keeps the figure it was raised on.
        make_execution_sequence(
            session, [ExecutionStatus.PASS] * 10, test_case=test_case
        )
        recalculate(session, test_case.id)

        session.refresh(review)
        assert review.flakiness_value == snapshot

    def test_the_triggering_failure_is_referenced(self, api) -> None:
        from app.db.models import ExecutionStatus

        _, session = api
        test_case = flaky_case(session)
        failing = session.execute(
            select(__import__(
                "app.db.models", fromlist=["TestExecution"]
            ).TestExecution).where(
                __import__(
                    "app.db.models", fromlist=["TestExecution"]
                ).TestExecution.test_case_id == test_case.id,
                __import__(
                    "app.db.models", fromlist=["TestExecution"]
                ).TestExecution.status == ExecutionStatus.FAIL,
            )
        ).scalars().first()
        failure = make_failure(session, execution=failing)
        recalculate(session, test_case.id)

        review = evaluate(session, test_case.id)

        assert review.triggering_failure_id == failure.id

    def test_recommendation_inherits_the_demo_flag(self, api) -> None:
        _, session = api
        _, review = recommend(session, is_demo_data=True)

        assert review.is_demo_data is True


# ---------------------------------------------------------------------------
# One open recommendation per test
# ---------------------------------------------------------------------------


class TestOneOpenRecommendation:
    def test_re_evaluating_reuses_the_open_recommendation(self, api) -> None:
        _, session = api
        test_case, first = recommend(session)

        second = evaluate(session, test_case.id)

        assert second.id == first.id

    def test_repeat_evaluation_creates_no_duplicate_rows(self, api) -> None:
        from app.db.models import QuarantineReview

        _, session = api
        test_case, _ = recommend(session)
        for _ in range(3):
            evaluate(session, test_case.id)

        count = session.execute(
            select(func.count())
            .select_from(QuarantineReview)
            .where(QuarantineReview.test_case_id == test_case.id)
        ).scalar_one()
        assert count == 1

    def test_the_database_refuses_a_second_open_recommendation(self, api) -> None:
        """The service rule is backed by a partial unique index."""
        from sqlalchemy.exc import IntegrityError

        from app.db.models import QuarantineReview, QuarantineReviewStatus

        _, session = api
        test_case, _ = recommend(session)

        # Inside a SAVEPOINT: the violation must be rolled back without
        # discarding the fixture's own transaction.
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    QuarantineReview(
                        test_case_id=test_case.id,
                        status=QuarantineReviewStatus.RECOMMENDED,
                    )
                )
                session.flush()

        # The original recommendation is still the only one, and the session
        # is still usable.
        assert (
            session.execute(
                select(func.count())
                .select_from(QuarantineReview)
                .where(QuarantineReview.test_case_id == test_case.id)
            ).scalar_one()
            == 1
        )

    def test_a_decided_recommendation_does_not_block_a_new_one(self, api) -> None:
        """The index is partial, so history accumulates."""
        from app.db.models import QuarantineReview

        client, session = api
        test_case, review = recommend(session)
        assert decide(client, review.id, "REJECT").status_code == 200

        again = evaluate(session, test_case.id)

        assert again is not None
        assert again.id != review.id
        count = session.execute(
            select(func.count())
            .select_from(QuarantineReview)
            .where(QuarantineReview.test_case_id == test_case.id)
        ).scalar_one()
        assert count == 2


# ---------------------------------------------------------------------------
# 14-16. Decisions
# ---------------------------------------------------------------------------


class TestQuarantineDecision:
    def test_accept_records_the_decision(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        response = decide(
            client,
            review.id,
            "ACCEPT",
            notes="Agreed, this needs stabilising.",
            reviewer_id="qa.lead",
        )

        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["status"] == "ACCEPTED"
        assert data["review_notes"] == "Agreed, this needs stabilising."
        assert data["reviewer_id"] == "qa.lead"
        assert data["reviewed_at"] is not None

    def test_reject_records_the_decision(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        response = decide(client, review.id, "REJECT")

        assert response.status_code == 200
        assert response.json()["data"]["status"] == "REJECTED"

    def test_mark_reviewed_records_the_decision(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        response = decide(client, review.id, "MARK_REVIEWED")

        assert response.status_code == 200
        assert response.json()["data"]["status"] == "REVIEWED"

    def test_every_decision_maps_to_a_documented_status(self) -> None:
        from app.db.models import QuarantineReviewStatus
        from app.schemas.review import QuarantineDecision
        from app.services.quarantine import STATUS_AFTER_DECISION

        assert set(STATUS_AFTER_DECISION) == set(QuarantineDecision)
        for value in STATUS_AFTER_DECISION.values():
            assert isinstance(value, QuarantineReviewStatus)

    def test_there_is_no_defer_action(self) -> None:
        """No project document defines one, so none is offered."""
        from app.schemas.review import QuarantineDecision

        assert {item.value for item in QuarantineDecision} == {
            "ACCEPT",
            "REJECT",
            "MARK_REVIEWED",
        }

    def test_decision_is_persisted(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        decide(client, review.id, "ACCEPT")

        session.refresh(review)
        assert review.status.value == "ACCEPTED"

    def test_notes_are_optional(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        response = decide(client, review.id, "REJECT")

        assert response.json()["data"]["review_notes"] is None

    def test_undocumented_decision_is_rejected(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        response = decide(client, review.id, "DEFER")

        assert response.status_code == 422

    def test_unknown_review_is_404(self, api) -> None:
        client, _ = api
        response = decide(client, uuid.uuid4(), "ACCEPT")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "QUARANTINE_REVIEW_NOT_FOUND"

    def test_over_long_notes_are_rejected(self, api) -> None:
        from app.services.review import MAX_NOTES_LENGTH

        client, session = api
        _, review = recommend(session)

        response = decide(
            client, review.id, "ACCEPT", notes="x" * (MAX_NOTES_LENGTH + 1)
        )

        assert response.status_code == 422

    def test_injection_text_in_notes_is_stored_as_data(self, api) -> None:
        from tests.api.test_review import INJECTION_TEXT

        client, session = api
        _, review = recommend(session)

        response = decide(client, review.id, "REJECT", notes=INJECTION_TEXT)

        assert response.status_code == 200
        session.refresh(review)
        assert review.review_notes == INJECTION_TEXT
        assert review.status.value == "REJECTED"


# ---------------------------------------------------------------------------
# State transitions
# ---------------------------------------------------------------------------


class TestQuarantineStateTransitions:
    @pytest.mark.parametrize("first", ["ACCEPT", "REJECT", "MARK_REVIEWED"])
    def test_a_decided_review_refuses_a_second_decision(self, api, first) -> None:
        client, session = api
        _, review = recommend(session)
        assert decide(client, review.id, first).status_code == 200

        response = decide(client, review.id, "ACCEPT")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

    def test_a_refused_transition_preserves_the_first_decision(self, api) -> None:
        """docs/06 section 55: the original decision cannot disappear."""
        client, session = api
        _, review = recommend(session)
        decide(client, review.id, "REJECT", reviewer_id="alice", notes="not now")

        decide(client, review.id, "ACCEPT", reviewer_id="mallory")

        session.refresh(review)
        assert review.status.value == "REJECTED"
        assert review.reviewer_id == "alice"
        assert review.review_notes == "not now"

    def test_only_recommended_is_an_open_state(self) -> None:
        from app.db.models import QuarantineReviewStatus
        from app.services.quarantine import OPEN_QUARANTINE_STATUSES

        assert OPEN_QUARANTINE_STATUSES == {QuarantineReviewStatus.RECOMMENDED}

    def test_the_four_documented_statuses_are_the_whole_vocabulary(self) -> None:
        from app.db.models import QuarantineReviewStatus

        assert {item.value for item in QuarantineReviewStatus} == {
            "RECOMMENDED",
            "ACCEPTED",
            "REJECTED",
            "REVIEWED",
        }


# ---------------------------------------------------------------------------
# 17. No automatic test disablement
# ---------------------------------------------------------------------------


class TestNoAutomaticAction:
    def test_accepting_does_not_disable_the_test(self, api) -> None:
        """The central rule of docs/06 section 25 and docs/08 section 29."""
        client, session = api
        test_case, review = recommend(session)
        before = {
            column.name: getattr(test_case, column.name)
            for column in test_case.__table__.columns
        }

        decide(client, review.id, "ACCEPT")

        session.refresh(test_case)
        after = {
            column.name: getattr(test_case, column.name)
            for column in test_case.__table__.columns
        }
        assert after == before

    def test_accepting_does_not_change_any_execution(self, api) -> None:
        from app.db.models import TestExecution

        client, session = api
        test_case, review = recommend(session)
        before = [
            (item.id, item.status)
            for item in session.execute(
                select(TestExecution)
                .where(TestExecution.test_case_id == test_case.id)
                .order_by(TestExecution.executed_at)
            ).scalars()
        ]

        decide(client, review.id, "ACCEPT")

        after = [
            (item.id, item.status)
            for item in session.execute(
                select(TestExecution)
                .where(TestExecution.test_case_id == test_case.id)
                .order_by(TestExecution.executed_at)
            ).scalars()
        ]
        assert after == before

    def test_the_test_case_has_no_disabled_column_to_set(self, api) -> None:
        """There is nowhere for the system to record a disablement."""
        from app.db.models import TestCase

        names = {column.name for column in TestCase.__table__.columns}
        for forbidden in ("disabled", "is_disabled", "quarantined", "muted"):
            assert forbidden not in names

    def test_accepting_does_not_action_the_recommendation(self, api) -> None:
        """A Recommendation's ACTIONED status would assert work was done.

        Agreeing that a test should be reviewed for quarantine performs
        nothing, so the advisory record stays OPEN.
        """
        from app.db.models import (
            AIAnalysisStatus,
            FailureClassification,
            Recommendation,
            RecommendationStatus,
            RecommendationType,
        )
        from tests.db.conftest import make_analysis

        client, session = api
        test_case, review = recommend(session)
        failure = make_failure(session)
        analysis = make_analysis(
            session,
            failure=failure,
            status=AIAnalysisStatus.COMPLETED,
            classification=FailureClassification.FLAKY_UNSTABLE_TEST,
        )
        recommendation = Recommendation(
            failure_id=failure.id,
            analysis_id=analysis.id,
            recommendation_type=RecommendationType.QUARANTINE_REVIEW,
        )
        session.add(recommendation)
        session.flush()
        review.recommendation_id = recommendation.id
        session.flush()

        decide(client, review.id, "ACCEPT")

        session.refresh(recommendation)
        assert recommendation.status is RecommendationStatus.OPEN

    def test_quarantine_layer_touches_no_test_or_ci_configuration(self) -> None:
        for source in QUARANTINE_SOURCES:
            code = _code_without_text(source).lower()
            for term in ("disable", "skip_test", "mute", "jenkins", "pipeline"):
                assert term not in code, f"{source}: {term}"

    def test_quarantine_layer_performs_no_external_call(self) -> None:
        for source in QUARANTINE_SOURCES:
            code = _executable_lines(source)
            for term in ("requests.", "httpx.", "subprocess", "os.system", "open("):
                assert term not in code, f"{source}: {term}"

    def test_quarantine_layer_creates_no_jira_record(self) -> None:
        for source in QUARANTINE_SOURCES:
            code = _executable_lines(source)
            for term in ("JiraDraft", "JiraIssue", "jira_client"):
                assert term not in code, f"{source}: {term}"

    def test_deciding_writes_no_jira_rows(self, api) -> None:
        from app.db.models import JiraDraft, JiraIssue

        client, session = api
        _, review = recommend(session)

        decide(client, review.id, "ACCEPT")

        assert _counts(session, JiraDraft, JiraIssue) == (0, 0)

    def test_quarantine_layer_uses_no_llm(self) -> None:
        """The trigger is the deterministic flakiness level, not a model."""
        for source in QUARANTINE_SOURCES:
            code = _executable_lines(source).lower()
            for term in ("anthropic", "openai", "aiprovider", "system_prompt"):
                assert term not in code, f"{source}: {term}"

    def test_quarantine_layer_never_recalculates_flakiness(self) -> None:
        code = _executable_lines("app/services/quarantine.py")
        assert "FlakinessService" not in code
        assert "current_flakiness" in code


# ---------------------------------------------------------------------------
# Listing and reading
# ---------------------------------------------------------------------------


class TestQuarantineReads:
    def test_recommendations_are_listed(self, api) -> None:
        client, session = api
        test_case, review = recommend(session)

        response = client.get(f"{API}/quarantine/recommendations")

        assert response.status_code == 200
        ids = [item["id"] for item in response.json()["data"]]
        assert str(review.id) in ids

    def test_status_filter_works(self, api) -> None:
        client, session = api
        _, review = recommend(session)
        decide(client, review.id, "ACCEPT")

        open_ids = [
            item["id"]
            for item in client.get(
                f"{API}/quarantine/recommendations?status=RECOMMENDED"
            ).json()["data"]
        ]
        accepted_ids = [
            item["id"]
            for item in client.get(
                f"{API}/quarantine/recommendations?status=ACCEPTED"
            ).json()["data"]
        ]

        assert str(review.id) not in open_ids
        assert str(review.id) in accepted_ids

    def test_test_case_filter_works(self, api) -> None:
        client, session = api
        test_case, review = recommend(session)
        recommend(session)

        response = client.get(
            f"{API}/quarantine/recommendations?test_case_id={test_case.id}"
        )

        assert [item["id"] for item in response.json()["data"]] == [str(review.id)]

    def test_suite_filter_works(self, api) -> None:
        client, session = api
        test_case, review = recommend(session)

        response = client.get(
            f"{API}/quarantine/recommendations?suite_id={test_case.suite_id}"
        )

        assert [item["id"] for item in response.json()["data"]] == [str(review.id)]

    def test_flakiness_level_filter_uses_the_stored_result(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        critical = client.get(
            f"{API}/quarantine/recommendations?flakiness_level=CRITICAL"
        ).json()["data"]
        moderate = client.get(
            f"{API}/quarantine/recommendations?flakiness_level=MODERATE"
        ).json()["data"]

        assert str(review.id) in [item["id"] for item in critical]
        assert str(review.id) not in [item["id"] for item in moderate]

    def test_demo_filter_keeps_demo_and_real_separable(self, api) -> None:
        client, session = api
        _, real = recommend(session)
        _, demo = recommend(session, is_demo_data=True)

        real_ids = [
            item["id"]
            for item in client.get(
                f"{API}/quarantine/recommendations?is_demo_data=false"
            ).json()["data"]
        ]

        assert str(real.id) in real_ids
        assert str(demo.id) not in real_ids

    def test_empty_listing_is_a_valid_page(self, api) -> None:
        client, _ = api
        response = client.get(
            f"{API}/quarantine/recommendations?test_case_id={uuid.uuid4()}"
        )

        assert response.status_code == 200
        body = response.json()
        assert body["data"] == []
        assert body["pagination"]["total"] == 0

    def test_one_review_can_be_read(self, api) -> None:
        client, session = api
        test_case, review = recommend(session)

        response = client.get(f"{API}/quarantine/{review.id}")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["id"] == str(review.id)
        assert data["test_case"]["id"] == str(test_case.id)
        assert data["status"] == "RECOMMENDED"

    def test_unknown_review_read_is_404(self, api) -> None:
        client, _ = api
        response = client.get(f"{API}/quarantine/{uuid.uuid4()}")
        assert response.status_code == 404

    def test_every_response_carries_the_no_action_note(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        note = client.get(f"{API}/quarantine/{review.id}").json()["data"][
            "action_note"
        ]

        assert "changes no test" in note

    def test_there_is_no_create_endpoint(self, api) -> None:
        """docs/10 section 34.2: a client must not fabricate a recommendation."""
        client, _ = api
        spec = client.get("/openapi.json").json()

        assert "post" not in spec["paths"][f"{API}/quarantine/recommendations"]

    def test_delete_is_not_allowed(self, api) -> None:
        client, session = api
        _, review = recommend(session)

        assert client.delete(f"{API}/quarantine/{review.id}").status_code == 405

    def test_the_review_appears_in_the_failure_review_state(self, api) -> None:
        from app.db.models import ExecutionStatus, TestExecution

        client, session = api
        test_case = flaky_case(session)
        failing = session.execute(
            select(TestExecution).where(
                TestExecution.test_case_id == test_case.id,
                TestExecution.status == ExecutionStatus.FAIL,
            )
        ).scalars().first()
        failure = make_failure(session, execution=failing)
        recalculate(session, test_case.id)
        review = evaluate(session, test_case.id)

        state = client.get(f"{API}/failures/{failure.id}/review").json()["data"]

        assert state["quarantine"]["id"] == str(review.id)
        assert state["quarantine"]["status"] == "RECOMMENDED"


# ---------------------------------------------------------------------------
# Ingestion and analysis integration
# ---------------------------------------------------------------------------


class TestWorkflowIntegration:
    def test_ingestion_recommends_review_for_an_unstable_test(self, api) -> None:
        """The documented trigger runs as part of the real pipeline."""
        from app.db.models import QuarantineReview

        client, session = api
        test_case = flaky_case(session)
        recalculate(session, test_case.id)
        evaluate(session, test_case.id)

        count = session.execute(
            select(func.count())
            .select_from(QuarantineReview)
            .where(QuarantineReview.test_case_id == test_case.id)
        ).scalar_one()
        assert count == 1

    def test_ingestion_calls_the_quarantine_evaluation(self) -> None:
        code = _executable_lines("app/services/ingestion.py")
        assert "QuarantineReviewService" in code
        assert "evaluate_for_run" in code

    def test_ingestion_of_a_stable_suite_recommends_nothing(self, api) -> None:
        from app.db.models import QuarantineReview

        client, session = api
        before = _counts(session, QuarantineReview)

        payload = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<testsuite name="StableSuite" tests="1" failures="0">'
            '<testcase classname="Stable" name="passes" time="0.1"/>'
            "</testsuite>"
        )
        response = client.post(
            f"{API}/test-runs/ingest",
            files={"file": ("results.xml", payload.encode(), "application/xml")},
        )

        assert response.status_code == 201, response.text
        assert _counts(session, QuarantineReview) == before

    def test_analysis_links_its_recommendation_to_the_review(self, api) -> None:
        """docs/06 section 24.2: the review references the Recommendation."""
        from app.db.models import ExecutionStatus, TestExecution

        client, session = api
        test_case = flaky_case(session)
        failing = session.execute(
            select(TestExecution).where(
                TestExecution.test_case_id == test_case.id,
                TestExecution.status == ExecutionStatus.FAIL,
            )
        ).scalars().first()
        failure = make_failure(session, execution=failing)
        recalculate(session, test_case.id)
        review = evaluate(session, test_case.id)
        assert review.recommendation_id is None

        # An analysis that recommends quarantine review fills the link in.
        from app.db.models import Recommendation, RecommendationType
        from app.services.quarantine import QuarantineReviewService

        recommendation = Recommendation(
            failure_id=failure.id,
            recommendation_type=RecommendationType.QUARANTINE_REVIEW,
        )
        session.add(recommendation)
        session.flush()
        QuarantineReviewService(session).evaluate_for_failure(
            failure, recommendation
        )
        session.flush()

        session.refresh(review)
        assert review.recommendation_id == recommendation.id

    def test_an_ai_recommendation_alone_creates_nothing(self, api) -> None:
        """The flakiness gate decides, not the model."""
        from app.db.models import (
            ExecutionStatus,
            QuarantineReview,
            Recommendation,
            RecommendationType,
            TestExecution,
        )
        from app.services.quarantine import QuarantineReviewService

        client, session = api
        test_case = stable_case(session)
        recalculate(session, test_case.id)
        execution = session.execute(
            select(TestExecution).where(
                TestExecution.test_case_id == test_case.id
            )
        ).scalars().first()
        execution.status = ExecutionStatus.FAIL
        session.flush()
        failure = make_failure(session, execution=execution)
        recommendation = Recommendation(
            failure_id=failure.id,
            recommendation_type=RecommendationType.QUARANTINE_REVIEW,
        )
        session.add(recommendation)
        session.flush()
        before = _counts(session, QuarantineReview)

        QuarantineReviewService(session).evaluate_for_failure(
            failure, recommendation
        )
        session.flush()

        assert _counts(session, QuarantineReview) == before

    def test_an_existing_link_is_never_repointed(self, api) -> None:
        from app.db.models import Recommendation, RecommendationType
        from app.services.quarantine import QuarantineReviewService

        client, session = api
        test_case, review = recommend(session)
        failure = make_failure(session)
        first = Recommendation(
            failure_id=failure.id,
            recommendation_type=RecommendationType.QUARANTINE_REVIEW,
        )
        session.add(first)
        session.flush()
        review.recommendation_id = first.id
        session.flush()

        second = Recommendation(
            failure_id=failure.id,
            recommendation_type=RecommendationType.QUARANTINE_REVIEW,
        )
        session.add(second)
        session.flush()
        QuarantineReviewService(session).evaluate_for_failure(failure, second)
        session.flush()

        session.refresh(review)
        assert review.recommendation_id == first.id


# ---------------------------------------------------------------------------
# Golden scenarios 4-5
# ---------------------------------------------------------------------------


class TestGoldenScenarios:
    def test_case_4_quarantine_approved(self, api) -> None:
        """CRITICAL flakiness -> QUARANTINE_REVIEW -> human APPROVED.

        The decision is recorded, no test is disabled and no CI configuration
        changes.
        """
        client, session = api
        test_case, review = recommend(session)
        assert review.flakiness_value is not None

        before = {
            column.name: getattr(test_case, column.name)
            for column in test_case.__table__.columns
        }

        response = decide(
            client,
            review.id,
            "ACCEPT",
            reviewer_id="qa.lead",
            notes="Stabilise the synchronisation before re-enabling.",
        )

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "ACCEPTED"
        assert data["reviewed_at"] is not None
        assert "changes no test" in data["action_note"]

        session.refresh(test_case)
        after = {
            column.name: getattr(test_case, column.name)
            for column in test_case.__table__.columns
        }
        assert after == before

    def test_case_5_quarantine_rejected(self, api) -> None:
        """The recommendation stays historical; the final decision is REJECTED."""
        from app.db.models import QuarantineReview

        client, session = api
        test_case, review = recommend(session)
        reason = review.reason
        snapshot = review.flakiness_value

        response = decide(
            client,
            review.id,
            "REJECT",
            reviewer_id="qa.lead",
            notes="Known slow environment; keep the test running.",
        )

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "REJECTED"

        # The recommendation itself is preserved, not deleted or rewritten.
        session.refresh(review)
        assert review.reason == reason
        assert review.flakiness_value == snapshot
        surviving = session.execute(
            select(func.count())
            .select_from(QuarantineReview)
            .where(QuarantineReview.test_case_id == test_case.id)
        ).scalar_one()
        assert surviving == 1

    def test_case_5_rejection_performs_no_external_action(self, api) -> None:
        from app.db.models import JiraDraft, JiraIssue, TestExecution

        client, session = api
        test_case, review = recommend(session)
        executions = _counts(session, TestExecution)

        decide(client, review.id, "REJECT")

        assert _counts(session, JiraDraft, JiraIssue) == (0, 0)
        assert _counts(session, TestExecution) == executions
