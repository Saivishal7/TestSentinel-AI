"""Every documented filter on GET /failures answers with a real predicate.

docs/10_API_SPECIFICATION.md section 16.1 and docs/11_FRONTEND_UI.md section
18 both enumerate the filter set. Phase 3 implemented the plain predicates and
deferred seven that needed data later phases would create; those phases landed
and the filters were never finished, so a request carrying them was accepted
and the parameter silently ignored - a filter that appears to work and does
not is worse than one that is absent.

The shape of every test here is the same, and it is the only shape that
actually proves a filter: seed rows that should match AND rows that should
not, then assert the response contains exactly the first set. A test that only
checks the matching row would pass against a filter that was dropped entirely.

Reference: docs/10_API_SPECIFICATION.md sections 16.1, 17
           docs/11_FRONTEND_UI.md section 18
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import (
    ExecutionStatus,
    FailureClassification,
    HumanReviewDecision,
)
from tests.api.test_analysis import ScriptedProvider, analyze, model_response
from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
)

API = "/api/v1"
BASE = datetime(2026, 4, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def seed_failure(session: Session, *, test_case=None, suite=None):
    suite = suite or make_suite(session)
    test_case = test_case or make_test_case(session, suite=suite)
    execution = make_execution(
        session,
        run=make_run(session, suite=suite),
        test_case=test_case,
        status=ExecutionStatus.FAIL,
        executed_at=BASE,
    )
    return make_failure(
        session,
        execution=execution,
        raw_error_message="Expected 200 but got 500",
    )


def ids(client: TestClient, **params) -> set[str]:
    """The failure ids a filtered list returns."""
    response = client.get(f"{API}/failures", params={"page_size": 100, **params})
    assert response.status_code == 200, response.text
    return {row["id"] for row in response.json()["data"]}


def make_flakiness(session: Session, test_case, level):
    from app.db.models import FlakinessResult, FlakinessTrend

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


def make_draft(session: Session, failure, status):
    from app.db.models import JiraDraft, JiraDraftStatus

    # The database refuses an APPROVED draft with no approval recorded
    # (ck_jira_drafts_approved_has_timestamp), which is the constraint that
    # stops an approval being asserted without one. Satisfy it honestly.
    approved = status in (
        JiraDraftStatus.APPROVED,
        JiraDraftStatus.SUBMITTING,
        JiraDraftStatus.SUBMITTED,
    )
    draft = JiraDraft(
        failure_id=failure.id,
        status=status,
        approved_by="qa.lead" if approved else None,
        approved_at=datetime.now(UTC) if approved else None,
    )
    session.add(draft)
    session.flush()
    return draft


def review(client: TestClient, failure, decision, classification=None):
    payload = {"decision": decision.value, "reviewer_id": "qa.lead"}
    if classification is not None:
        payload["final_classification"] = classification.value
    response = client.post(f"{API}/failures/{failure.id}/review", json=payload)
    assert response.status_code == 201, response.text


# ---------------------------------------------------------------------------
# Filters answered by the denormalised columns
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestClassificationAndAnalysisStatus:
    def test_classification_selects_only_failures_carrying_it(
        self, client: TestClient, session: Session
    ):
        defect = seed_failure(session)
        script_issue = seed_failure(session)
        never_analysed = seed_failure(session)

        analyze(session, defect.id, ScriptedProvider(text=model_response()))
        analyze(
            session,
            script_issue.id,
            ScriptedProvider(
                text=model_response(classification="TEST_SCRIPT_ISSUE")
            ),
        )

        matched = ids(client, classification="GENUINE_FUNCTIONAL_DEFECT")

        assert str(defect.id) in matched
        assert str(script_issue.id) not in matched
        assert str(never_analysed.id) not in matched

    def test_unclassified_finds_the_ones_awaiting_analysis(
        self, client: TestClient, session: Session
    ):
        analysed = seed_failure(session)
        waiting = seed_failure(session)
        analyze(session, analysed.id, ScriptedProvider(text=model_response()))

        matched = ids(client, classification="UNCLASSIFIED")

        assert str(waiting.id) in matched
        assert str(analysed.id) not in matched

    def test_analysis_status_separates_completed_from_failed(
        self, client: TestClient, session: Session
    ):
        from app.ai.errors import ProviderUnavailableError

        completed = seed_failure(session)
        broken = seed_failure(session)
        untouched = seed_failure(session)

        analyze(session, completed.id, ScriptedProvider(text=model_response()))
        analyze(
            session,
            broken.id,
            ScriptedProvider(error=ProviderUnavailableError("down")),
        )

        assert str(completed.id) in ids(client, analysis_status="COMPLETED")
        assert str(broken.id) not in ids(client, analysis_status="COMPLETED")

        failed = ids(client, analysis_status="FAILED")
        assert str(broken.id) in failed
        assert str(completed.id) not in failed

        not_analysed = ids(client, analysis_status="NOT_ANALYZED")
        assert str(untouched.id) in not_analysed
        assert str(completed.id) not in not_analysed


# ---------------------------------------------------------------------------
# Review status
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestReviewStatusFilter:
    def test_not_reviewed_finds_the_untouched_ones(
        self, client: TestClient, session: Session
    ):
        reviewed = seed_failure(session)
        untouched = seed_failure(session)
        analyze(session, reviewed.id, ScriptedProvider(text=model_response()))
        review(client, reviewed, HumanReviewDecision.ACCEPT)

        matched = ids(client, review_status="NOT_REVIEWED")

        assert str(untouched.id) in matched
        assert str(reviewed.id) not in matched

    def test_each_decision_is_selectable(
        self, client: TestClient, session: Session
    ):
        accepted = seed_failure(session)
        overridden = seed_failure(session)
        for failure in (accepted, overridden):
            analyze(session, failure.id, ScriptedProvider(text=model_response()))
        review(client, accepted, HumanReviewDecision.ACCEPT)
        review(
            client,
            overridden,
            HumanReviewDecision.OVERRIDE,
            FailureClassification.FLAKY_UNSTABLE_TEST,
        )

        assert ids(client, review_status="ACCEPT") >= {str(accepted.id)}
        assert str(overridden.id) not in ids(client, review_status="ACCEPT")
        assert str(overridden.id) in ids(client, review_status="OVERRIDE")

    def test_a_superseded_decision_no_longer_matches(
        self, client: TestClient, session: Session
    ):
        """Reviews supersede, so a failure has exactly one review status.

        Matching on "has ever been accepted" would return the same failure
        under two mutually exclusive filters, which is why this one reads the
        standing review rather than testing for existence.
        """
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        review(client, failure, HumanReviewDecision.ACCEPT)
        review(client, failure, HumanReviewDecision.NEEDS_MORE_INVESTIGATION)

        assert str(failure.id) not in ids(client, review_status="ACCEPT")
        assert str(failure.id) in ids(
            client, review_status="NEEDS_MORE_INVESTIGATION"
        )

    def test_a_failure_appears_once_however_many_reviews_it_has(
        self, client: TestClient, session: Session
    ):
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))
        for _ in range(3):
            review(client, failure, HumanReviewDecision.NEEDS_MORE_INVESTIGATION)

        rows = client.get(
            f"{API}/failures",
            params={"review_status": "NEEDS_MORE_INVESTIGATION", "page_size": 100},
        ).json()

        returned = [row["id"] for row in rows["data"]]
        assert returned.count(str(failure.id)) == 1
        assert rows["pagination"]["total"] == len(returned)


# ---------------------------------------------------------------------------
# Jira status
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestJiraStatusFilter:
    def test_not_drafted_excludes_failures_that_have_a_draft(
        self, client: TestClient, session: Session
    ):
        from app.db.models import JiraDraftStatus

        drafted = seed_failure(session)
        undrafted = seed_failure(session)
        make_draft(session, drafted, JiraDraftStatus.DRAFT)

        matched = ids(client, jira_status="NOT_DRAFTED")

        assert str(undrafted.id) in matched
        assert str(drafted.id) not in matched

    def test_a_draft_state_is_selectable(
        self, client: TestClient, session: Session
    ):
        from app.db.models import JiraDraftStatus

        approved = seed_failure(session)
        rejected = seed_failure(session)
        make_draft(session, approved, JiraDraftStatus.APPROVED)
        make_draft(session, rejected, JiraDraftStatus.REJECTED)

        matched = ids(client, jira_status="APPROVED")

        assert str(approved.id) in matched
        assert str(rejected.id) not in matched

    def test_submitted_is_never_claimed_for_a_draft_that_was_not_submitted(
        self, client: TestClient, session: Session
    ):
        """The filter reports the draft's own state and invents nothing."""
        from app.db.models import JiraDraftStatus

        failed = seed_failure(session)
        make_draft(session, failed, JiraDraftStatus.FAILED_SUBMISSION)

        assert str(failed.id) not in ids(client, jira_status="SUBMITTED")
        assert str(failed.id) in ids(client, jira_status="FAILED_SUBMISSION")

    def test_a_failure_with_several_drafts_is_returned_once(
        self, client: TestClient, session: Session
    ):
        from app.db.models import JiraDraftStatus

        failure = seed_failure(session)
        make_draft(session, failure, JiraDraftStatus.REJECTED)
        make_draft(session, failure, JiraDraftStatus.REJECTED)

        returned = [
            row["id"]
            for row in client.get(
                f"{API}/failures",
                params={"jira_status": "REJECTED", "page_size": 100},
            ).json()["data"]
        ]

        assert returned.count(str(failure.id)) == 1


# ---------------------------------------------------------------------------
# Confidence range
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestConfidenceFilter:
    def test_a_range_selects_by_the_current_analysis_confidence(
        self, client: TestClient, session: Session
    ):
        low = seed_failure(session)
        high = seed_failure(session)
        make_analysis(session, failure=low, confidence_score=20, is_current=True)
        make_analysis(session, failure=high, confidence_score=90, is_current=True)

        assert ids(client, confidence_min=80) >= {str(high.id)}
        assert str(low.id) not in ids(client, confidence_min=80)
        assert str(high.id) not in ids(client, confidence_max=50)
        assert str(low.id) in ids(client, confidence_max=50)

    def test_the_bounds_are_inclusive(self, client: TestClient, session: Session):
        exact = seed_failure(session)
        make_analysis(session, failure=exact, confidence_score=60, is_current=True)

        assert str(exact.id) in ids(client, confidence_min=60, confidence_max=60)

    def test_a_failure_with_no_confidence_is_excluded_not_treated_as_zero(
        self, client: TestClient, session: Session
    ):
        """A missing measurement is not a measurement of zero."""
        unanalysed = seed_failure(session)

        assert str(unanalysed.id) not in ids(client, confidence_min=0)
        # And it is still reachable without the filter.
        assert str(unanalysed.id) in ids(client)

    def test_a_superseded_analysis_does_not_decide_the_match(
        self, client: TestClient, session: Session
    ):
        failure = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            analysis_version=1,
            confidence_score=95,
            is_current=False,
        )
        make_analysis(
            session,
            failure=failure,
            analysis_version=2,
            confidence_score=20,
            is_current=True,
        )

        assert str(failure.id) not in ids(client, confidence_min=80)
        assert str(failure.id) in ids(client, confidence_max=30)

    def test_an_out_of_range_bound_is_rejected(self, client: TestClient):
        assert client.get(f"{API}/failures", params={"confidence_min": 101}).status_code == 422
        assert client.get(f"{API}/failures", params={"confidence_max": -1}).status_code == 422


# ---------------------------------------------------------------------------
# Flakiness, signature and cluster
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestGroupingFilters:
    def test_flakiness_level_reads_the_persisted_result(
        self, client: TestClient, session: Session
    ):
        from app.db.models import FlakinessLevel

        suite = make_suite(session)
        critical_case = make_test_case(session, suite=suite)
        stable_case = make_test_case(session, suite=suite)
        critical = seed_failure(session, test_case=critical_case, suite=suite)
        stable = seed_failure(session, test_case=stable_case, suite=suite)
        make_flakiness(session, critical_case, FlakinessLevel.CRITICAL)
        make_flakiness(session, stable_case, FlakinessLevel.STABLE)

        matched = ids(client, flakiness_level="CRITICAL")

        assert str(critical.id) in matched
        assert str(stable.id) not in matched

    def test_a_test_case_never_assessed_matches_no_level(
        self, client: TestClient, session: Session
    ):
        unassessed = seed_failure(session)

        assert str(unassessed.id) not in ids(client, flakiness_level="STABLE")
        assert str(unassessed.id) not in ids(
            client, flakiness_level="INSUFFICIENT_HISTORY"
        )

    def test_failure_signature_id_selects_its_group(
        self, client: TestClient, session: Session
    ):
        from app.db.models import FailureSignature

        signature = FailureSignature(
            signature_key=f"TIMEOUT::{datetime.now(UTC).timestamp()}",
            exception_type="TimeoutError",
        )
        session.add(signature)
        session.flush()

        member = seed_failure(session)
        member.failure_signature_id = signature.id
        other = seed_failure(session)
        session.flush()

        matched = ids(client, failure_signature_id=str(signature.id))

        assert matched >= {str(member.id)}
        assert str(other.id) not in matched

    def test_cluster_id_selects_its_group(
        self, client: TestClient, session: Session
    ):
        from app.db.models import FailureCluster

        cluster = FailureCluster(name="Checkout timeouts")
        session.add(cluster)
        session.flush()

        member = seed_failure(session)
        member.failure_cluster_id = cluster.id
        other = seed_failure(session)
        session.flush()

        matched = ids(client, cluster_id=str(cluster.id))

        assert matched >= {str(member.id)}
        assert str(other.id) not in matched


# ---------------------------------------------------------------------------
# Combination
# ---------------------------------------------------------------------------


@pytest.mark.db
class TestFiltersCombine:
    def test_filters_narrow_together_rather_than_replacing_each_other(
        self, client: TestClient, session: Session
    ):
        from app.db.models import JiraDraftStatus

        wanted = seed_failure(session)
        wrong_classification = seed_failure(session)
        no_draft = seed_failure(session)

        analyze(session, wanted.id, ScriptedProvider(text=model_response()))
        analyze(
            session,
            wrong_classification.id,
            ScriptedProvider(
                text=model_response(classification="TEST_SCRIPT_ISSUE")
            ),
        )
        analyze(session, no_draft.id, ScriptedProvider(text=model_response()))
        make_draft(session, wanted, JiraDraftStatus.APPROVED)
        make_draft(session, wrong_classification, JiraDraftStatus.APPROVED)

        matched = ids(
            client,
            classification="GENUINE_FUNCTIONAL_DEFECT",
            jira_status="APPROVED",
        )

        assert str(wanted.id) in matched
        assert str(wrong_classification.id) not in matched
        assert str(no_draft.id) not in matched

    def test_an_unknown_filter_value_is_refused_not_ignored(
        self, client: TestClient
    ):
        """A rejected request is honest; a silently ignored one is not."""
        for params in (
            {"review_status": "MAYBE"},
            {"jira_status": "PROBABLY"},
            {"flakiness_level": "VERY"},
            {"classification": "SOMETHING_ELSE"},
        ):
            assert (
                client.get(f"{API}/failures", params=params).status_code == 422
            ), params
