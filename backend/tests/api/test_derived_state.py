"""Denormalised failure state, and the documented filters that read it.

Two columns on "failures" are caches of facts that live in other tables:

    failure_type      the classification the system currently stands behind
    analysis_status   how far AI analysis has got with this failure

docs/06_DATA_MODEL.md section 9.2 makes the first normative, and
docs/10_API_SPECIFICATION.md section 16.1 with docs/11_FRONTEND_UI.md section
18 make both of them documented filters. Up to Phase 12 nothing wrote either,
so both filters silently matched nothing but the default.

These tests pin down the properties that make the cache trustworthy:

* it is written on every path that can change what it caches;
* it follows the same authority hierarchy as every other expression of the
  rule - human decision first, then the current AI analysis;
* it never claims a classification the records do not support;
* recomputing is idempotent, so a repeated or replayed write is harmless;
* the authoritative AIAnalysis and HumanReview rows come out unchanged.

Reference: docs/06_DATA_MODEL.md sections 9.2, 16, 21.2, 55, 56
           docs/10_API_SPECIFICATION.md sections 8.1, 16.1
           docs/11_FRONTEND_UI.md section 18
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.db.models import (
    AIAnalysisStatus,
    AnalysisStatus,
    ExecutionStatus,
    FailureClassification,
    FailureType,
    HumanReviewDecision,
)
from app.services.derived_state import sync_failure_derived_state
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
BASE = datetime(2026, 5, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def seed_failure(session: Session, *, run=None, test_case=None, suite=None):
    """One failed execution and its failure, with a real run to roll up to."""
    suite = suite or make_suite(session)
    test_case = test_case or make_test_case(session, suite=suite)
    run = run if run is not None else make_run(session, suite=suite)
    execution = make_execution(
        session,
        run=run,
        test_case=test_case,
        status=ExecutionStatus.FAIL,
        executed_at=BASE,
    )
    return make_failure(
        session,
        execution=execution,
        raw_error_message="Expected 200 but got 500",
        exception_type="java.lang.AssertionError",
    )


def review(client, failure, decision, classification=None):
    payload = {"decision": decision.value, "reviewer_id": "qa.lead"}
    if classification is not None:
        payload["final_classification"] = classification.value
    response = client.post(f"{API}/failures/{failure.id}/review", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def reread(session: Session, failure):
    session.expire(failure)
    return failure


# ---------------------------------------------------------------------------
# The starting state
# ---------------------------------------------------------------------------


class TestBeforeAnyAnalysis:
    def test_a_new_failure_is_unclassified_and_unanalysed(self, session):
        failure = seed_failure(session)

        assert failure.failure_type is FailureType.UNCLASSIFIED
        assert failure.analysis_status is AnalysisStatus.NOT_ANALYZED

    def test_syncing_an_unanalysed_failure_claims_nothing(self, session):
        failure = seed_failure(session)

        sync_failure_derived_state(session, failure)

        assert failure.failure_type is FailureType.UNCLASSIFIED
        assert failure.analysis_status is AnalysisStatus.NOT_ANALYZED


# ---------------------------------------------------------------------------
# AI analysis outcomes
# ---------------------------------------------------------------------------


class TestAnalysisWritesTheCache:
    def test_a_completed_analysis_sets_both_columns(self, session):
        failure = seed_failure(session)

        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        assert failure.failure_type is FailureType.GENUINE_FUNCTIONAL_DEFECT
        assert failure.analysis_status is AnalysisStatus.COMPLETED

    def test_a_failed_analysis_records_the_failure_not_a_classification(
        self, session
    ):
        from app.ai.errors import ProviderUnavailableError

        failure = seed_failure(session)

        analyze(
            session,
            failure.id,
            ScriptedProvider(error=ProviderUnavailableError("provider is down")),
        )

        # FAILED is what a retry is offered from. UNCLASSIFIED because no
        # classification was produced - inventing one would be a fabrication.
        assert failure.analysis_status is AnalysisStatus.FAILED
        assert failure.failure_type is FailureType.UNCLASSIFIED

    def test_unparseable_model_output_is_an_analysis_failure(self, session):
        failure = seed_failure(session)

        analyze(session, failure.id, ScriptedProvider(text="not json at all"))

        assert failure.analysis_status is AnalysisStatus.FAILED
        assert failure.failure_type is FailureType.UNCLASSIFIED

    def test_reanalysis_moves_the_cache_to_the_new_conclusion(self, session):
        failure = seed_failure(session)

        analyze(session, failure.id, ScriptedProvider(text=model_response()))
        analyze(
            session,
            failure.id,
            ScriptedProvider(
                text=model_response(classification="TEST_SCRIPT_ISSUE")
            ),
        )

        assert failure.failure_type is FailureType.TEST_SCRIPT_ISSUE

    def test_a_cancelled_attempt_leaves_the_failure_unanalysed(self, session):
        """CANCELLED is in the documented enum but no path persists it.

        Asserted directly on the row so the mapping is pinned even though the
        synchronous pipeline cannot currently produce it: if a future phase
        adds cancellation, "cancelled" must not read as "failed".
        """
        failure = seed_failure(session)
        make_analysis(
            session,
            failure=failure,
            status=AIAnalysisStatus.CANCELLED,
            classification=None,
            confidence_score=None,
            is_current=True,
        )

        sync_failure_derived_state(session, failure)

        assert failure.analysis_status is AnalysisStatus.NOT_ANALYZED
        assert failure.failure_type is FailureType.UNCLASSIFIED


# ---------------------------------------------------------------------------
# Human decisions
# ---------------------------------------------------------------------------


class TestHumanReviewWritesTheCache:
    def test_accept_keeps_the_ai_classification(self, session, client):
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        review(client, failure, HumanReviewDecision.ACCEPT)

        assert reread(session, failure).failure_type is (
            FailureType.GENUINE_FUNCTIONAL_DEFECT
        )

    def test_override_replaces_it_with_the_human_decision(self, session, client):
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        review(
            client,
            failure,
            HumanReviewDecision.OVERRIDE,
            FailureClassification.FLAKY_UNSTABLE_TEST,
        )

        assert reread(session, failure).failure_type is (
            FailureType.FLAKY_UNSTABLE_TEST
        )

    @pytest.mark.parametrize(
        "decision",
        [
            HumanReviewDecision.REJECT,
            HumanReviewDecision.NEEDS_MORE_INVESTIGATION,
        ],
    )
    def test_a_decision_carrying_no_classification_leaves_the_ai_one_standing(
        self, session, client, decision
    ):
        """The documented COALESCE rule, exercised from the write path.

        REJECT and NEEDS_MORE_INVESTIGATION deliberately record no
        classification. Blanking the column for them would erase what the AI
        concluded, which is the one thing docs/06 section 22 forbids; the
        review row remains readable as the reason the AI answer is in doubt.
        """
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        review(client, failure, decision)

        assert reread(session, failure).failure_type is (
            FailureType.GENUINE_FUNCTIONAL_DEFECT
        )

    def test_a_second_decision_supersedes_the_first(self, session, client):
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        review(
            client,
            failure,
            HumanReviewDecision.OVERRIDE,
            FailureClassification.FLAKY_UNSTABLE_TEST,
        )
        review(
            client,
            failure,
            HumanReviewDecision.OVERRIDE,
            FailureClassification.ENVIRONMENT_DATA_ISSUE,
        )

        assert reread(session, failure).failure_type is (
            FailureType.ENVIRONMENT_DATA_ISSUE
        )

    def test_a_human_decision_does_not_rewrite_analysis_progress(
        self, session, client
    ):
        """analysis_status describes the AI attempt, not the human decision."""
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        review(client, failure, HumanReviewDecision.ACCEPT)

        assert reread(session, failure).analysis_status is AnalysisStatus.COMPLETED

    def test_a_human_decision_survives_a_later_failed_reanalysis(
        self, session, client
    ):
        from app.ai.errors import ProviderUnavailableError

        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))
        review(
            client,
            failure,
            HumanReviewDecision.OVERRIDE,
            FailureClassification.TEST_SCRIPT_ISSUE,
        )

        analyze(
            session,
            failure.id,
            ScriptedProvider(error=ProviderUnavailableError("down")),
        )

        # The human remains authoritative; only the AI progress moved.
        assert reread(session, failure).failure_type is FailureType.TEST_SCRIPT_ISSUE
        assert failure.analysis_status is AnalysisStatus.FAILED


# ---------------------------------------------------------------------------
# Properties of the cache itself
# ---------------------------------------------------------------------------


class TestCacheProperties:
    def test_recomputing_changes_nothing(self, session, client):
        failure = seed_failure(session)
        analyze(session, failure.id, ScriptedProvider(text=model_response()))
        review(client, failure, HumanReviewDecision.ACCEPT)
        reread(session, failure)
        before = (failure.failure_type, failure.analysis_status)

        for _ in range(3):
            sync_failure_derived_state(session, failure)

        assert (failure.failure_type, failure.analysis_status) == before

    def test_the_sync_does_not_touch_the_authoritative_records(
        self, session, client
    ):
        failure = seed_failure(session)
        outcome = analyze(
            session, failure.id, ScriptedProvider(text=model_response())
        )
        data = review(
            client,
            failure,
            HumanReviewDecision.OVERRIDE,
            FailureClassification.FLAKY_UNSTABLE_TEST,
        )
        analysis_before = (
            outcome.analysis.classification,
            outcome.analysis.status,
            outcome.analysis.confidence_score,
        )

        sync_failure_derived_state(session, failure)
        session.flush()

        assert (
            outcome.analysis.classification,
            outcome.analysis.status,
            outcome.analysis.confidence_score,
        ) == analysis_before
        # And the human decision reads back exactly as recorded.
        state = client.get(f"{API}/failures/{failure.id}/review").json()["data"]
        assert state["human"]["id"] == data["id"]
        assert state["human"]["final_classification"] == "FLAKY_UNSTABLE_TEST"
        assert state["human"]["decision"] == "OVERRIDE"
        # The AI conclusion is still readable beside it, unaltered.
        assert state["ai"]["classification"] == "GENUINE_FUNCTIONAL_DEFECT"

    def test_the_source_columns_are_never_rewritten(self, session):
        failure = seed_failure(session)
        source = (
            failure.raw_error_message,
            failure.stack_trace,
            failure.failure_timestamp,
        )

        analyze(session, failure.id, ScriptedProvider(text=model_response()))

        assert (
            failure.raw_error_message,
            failure.stack_trace,
            failure.failure_timestamp,
        ) == source


# ---------------------------------------------------------------------------
# Run-level roll-up
# ---------------------------------------------------------------------------


class TestRunRollup:
    def test_a_run_whose_failures_are_all_analysed_reads_completed(self, session):
        suite = make_suite(session)
        run = make_run(session, suite=suite)
        first = seed_failure(session, run=run, suite=suite)
        second = seed_failure(session, run=run, suite=suite)

        analyze(session, first.id, ScriptedProvider(text=model_response()))
        analyze(session, second.id, ScriptedProvider(text=model_response()))

        assert run.analysis_status is AnalysisStatus.COMPLETED

    def test_a_partly_analysed_run_says_so(self, session):
        suite = make_suite(session)
        run = make_run(session, suite=suite)
        first = seed_failure(session, run=run, suite=suite)
        seed_failure(session, run=run, suite=suite)

        analyze(session, first.id, ScriptedProvider(text=model_response()))

        # Neither "analysed" nor "unanalysed" - which is exactly why
        # PARTIALLY_COMPLETED exists (docs/06 section 5.3).
        assert run.analysis_status is AnalysisStatus.PARTIALLY_COMPLETED

    def test_an_unanalysed_run_is_not_reported_as_analysed(self, session):
        """Nothing analysed is not the same as analysis having happened."""
        suite = make_suite(session)
        run = make_run(session, suite=suite)
        failure = seed_failure(session, run=run, suite=suite)

        sync_failure_derived_state(session, failure)

        assert run.analysis_status is AnalysisStatus.NOT_ANALYZED

    def test_a_failed_analysis_surfaces_at_run_level(self, session):
        from app.ai.errors import ProviderUnavailableError

        suite = make_suite(session)
        run = make_run(session, suite=suite)
        failure = seed_failure(session, run=run, suite=suite)

        analyze(
            session,
            failure.id,
            ScriptedProvider(error=ProviderUnavailableError("down")),
        )

        assert run.analysis_status is AnalysisStatus.FAILED
