"""One integration failing must not take anything else down with it.

docs/13_TESTING_AND_ACCEPTANCE.md section 65 states the property precisely:

    Jira unavailable  -> the user can still view Failure, Evidence,
                         AI Analysis and Historical Data
    AI unavailable    -> the ingested TestRun, TestExecution, Failure,
                         Evidence and Historical Data are not destroyed

and section 63 adds that a failure anywhere must preserve already-valid data.

Every individual unavailable path is tested in its own module. What was not
tested is the ISOLATION itself - that the blast radius of one outage stops at
its own boundary. That is a property of the seams between components, so it
cannot be observed from inside any one of them, and it is exactly the kind of
thing that quietly stops being true.

Reference: docs/13_TESTING_AND_ACCEPTANCE.md sections 63, 64, 65, 71
           docs/05_SYSTEM_ARCHITECTURE.md section 22
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai.errors import ProviderTimeoutError, ProviderUnavailableError
from tests.api.test_analysis import ScriptedProvider, analyze, model_response
from tests.api.test_end_to_end import failure_named, upload

API = "/api/v1"


def readable(client: TestClient, failure_id: str) -> dict[str, int]:
    """Status of every read a triager needs while an integration is down."""
    test_case_id = client.get(f"{API}/failures/{failure_id}").json()["data"][
        "test_case"
    ]["id"]
    return {
        "failure": client.get(f"{API}/failures/{failure_id}").status_code,
        "failure list": client.get(f"{API}/failures").status_code,
        "evidence": client.get(f"{API}/failures/{failure_id}/evidence").status_code,
        "history": client.get(f"{API}/failures/{failure_id}/history").status_code,
        "analyses": client.get(f"{API}/failures/{failure_id}/analyses").status_code,
        "review state": client.get(f"{API}/failures/{failure_id}/review").status_code,
        "test case": client.get(f"{API}/test-cases/{test_case_id}").status_code,
        "flakiness": client.get(
            f"{API}/test-cases/{test_case_id}/flakiness"
        ).status_code,
        "runs": client.get(f"{API}/test-runs").status_code,
        "dashboard": client.get(f"{API}/dashboard").status_code,
    }


@pytest.mark.db
class TestAiOutageIsContained:
    def test_a_failed_analysis_destroys_nothing_that_was_ingested(
        self, client: TestClient, session: Session
    ):
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        before = client.get(f"{API}/failures/{failure_id}").json()["data"]
        runs_before = client.get(f"{API}/test-runs").json()["pagination"]["total"]
        evidence_before = client.get(
            f"{API}/failures/{failure_id}/evidence"
        ).json()["data"]

        analyze(
            session,
            failure_id,
            ScriptedProvider(error=ProviderUnavailableError("provider is down")),
        )

        after = client.get(f"{API}/failures/{failure_id}").json()["data"]
        assert after["raw_error_message"] == before["raw_error_message"]
        assert after["stack_trace"] == before["stack_trace"]
        assert after["exception_type"] == before["exception_type"]
        assert after["test_case"]["id"] == before["test_case"]["id"]
        assert client.get(f"{API}/test-runs").json()["pagination"]["total"] == (
            runs_before
        )
        assert (
            client.get(f"{API}/failures/{failure_id}/evidence").json()["data"]
            == evidence_before
        )

    def test_everything_else_stays_readable_after_an_ai_outage(
        self, client: TestClient, session: Session
    ):
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")

        analyze(
            session,
            failure_id,
            ScriptedProvider(error=ProviderTimeoutError("took too long")),
        )

        assert set(readable(client, failure_id).values()) == {200}

    def test_the_outage_is_recorded_rather_than_hidden(
        self, client: TestClient, session: Session
    ):
        """A failed attempt is a fact about the failure, not a missing one."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")

        analyze(
            session,
            failure_id,
            ScriptedProvider(error=ProviderUnavailableError("down")),
        )

        detail = client.get(f"{API}/failures/{failure_id}").json()["data"]
        assert detail["analysis_status"] == "FAILED"
        # And no classification was invented to fill the gap.
        assert detail["failure_type"] == "UNCLASSIFIED"

    def test_an_outage_does_not_block_a_later_successful_analysis(
        self, client: TestClient, session: Session
    ):
        """The retry path, end to end."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyze(
            session, failure_id, ScriptedProvider(error=ProviderUnavailableError("x"))
        )

        analyze(session, failure_id, ScriptedProvider(text=model_response()))

        detail = client.get(f"{API}/failures/{failure_id}").json()["data"]
        assert detail["analysis_status"] == "COMPLETED"
        assert detail["failure_type"] == "GENUINE_FUNCTIONAL_DEFECT"
        # The failed attempt is still on record beside the successful one.
        versions = client.get(f"{API}/failures/{failure_id}/analyses").json()["data"]
        assert len(versions) == 2
        assert {v["status"] for v in versions} == {"FAILED", "COMPLETED"}

    def test_an_unconfigured_provider_leaves_the_failure_untouched(
        self, client: TestClient
    ):
        """No provider at all, over HTTP - the documented unavailable path."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        before = client.get(f"{API}/failures/{failure_id}").json()["data"]

        response = client.post(f"{API}/failures/{failure_id}/analyze")

        assert response.status_code >= 400
        assert client.get(f"{API}/failures/{failure_id}").json()["data"] == before


@pytest.mark.db
class TestJiraOutageIsContained:
    def test_the_investigation_stays_fully_readable_when_jira_is_absent(
        self, client: TestClient, session: Session
    ):
        """Jira is not configured here, which is the outage under test."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyze(session, failure_id, ScriptedProvider(text=model_response()))

        assert set(readable(client, failure_id).values()) == {200}

    def test_a_human_review_can_still_be_recorded_without_jira(
        self, client: TestClient, session: Session
    ):
        """The authoritative decision must not depend on an external system."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyze(session, failure_id, ScriptedProvider(text=model_response()))

        response = client.post(
            f"{API}/failures/{failure_id}/review",
            json={
                "decision": "OVERRIDE",
                "final_classification": "TEST_SCRIPT_ISSUE",
                "reviewer_id": "qa.lead",
            },
        )

        assert response.status_code == 201, response.text
        assert (
            client.get(f"{API}/failures/{failure_id}").json()["data"]["failure_type"]
            == "TEST_SCRIPT_ISSUE"
        )

    def test_a_failed_submission_leaves_the_analysis_and_review_intact(
        self, client: TestClient, session: Session
    ):
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        outcome = analyze(session, failure_id, ScriptedProvider(text=model_response()))
        client.post(
            f"{API}/failures/{failure_id}/review",
            json={"decision": "ACCEPT", "reviewer_id": "qa.lead"},
        )
        analysis_before = client.get(
            f"{API}/analysis/{outcome.analysis.id}"
        ).json()["data"]
        review_before = client.get(f"{API}/failures/{failure_id}/review").json()["data"]

        draft = client.post(f"{API}/failures/{failure_id}/jira-draft")
        assert draft.status_code in (200, 201), draft.text
        draft_id = draft.json()["data"]["id"]
        client.post(
            f"{API}/jira-drafts/{draft_id}/approve", json={"approved_by": "qa.lead"}
        )
        submitted = client.post(f"{API}/jira-drafts/{draft_id}/submit")

        assert submitted.status_code >= 400
        assert (
            client.get(f"{API}/analysis/{outcome.analysis.id}").json()["data"]
            == analysis_before
        )
        assert (
            client.get(f"{API}/failures/{failure_id}/review").json()["data"]
            == review_before
        )

    def test_the_dashboard_never_counts_an_unconfirmed_issue(
        self, client: TestClient, session: Session
    ):
        """A failed submission must not become a created-issue statistic."""
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyze(session, failure_id, ScriptedProvider(text=model_response()))
        draft = client.post(f"{API}/failures/{failure_id}/jira-draft")
        draft_id = draft.json()["data"]["id"]
        client.post(
            f"{API}/jira-drafts/{draft_id}/approve", json={"approved_by": "qa.lead"}
        )
        client.post(f"{API}/jira-drafts/{draft_id}/submit")

        backlog = client.get(f"{API}/dashboard").json()["data"]["backlog"]
        assert backlog["jira_issues_created"] == 0


@pytest.mark.db
class TestPartialIngestionIsContained:
    def test_a_partly_unreadable_report_still_yields_its_valid_records(
        self, client: TestClient
    ):
        """Section 63: a failure must preserve the data that was valid."""
        response = upload(client, "junit_partial.xml")
        assert response.status_code == 201

        data = response.json()["data"]
        assert data["status"] == "PARTIALLY_COMPLETED"
        assert data["parsed_records"] > 0

        run_id = data["run_id"]
        executions = client.get(
            f"{API}/test-runs/{run_id}/executions", params={"page_size": 100}
        ).json()
        assert executions["pagination"]["total"] == data["parsed_records"]

    def test_a_rejected_report_leaves_no_partial_run_behind(
        self, client: TestClient
    ):
        """Validation precedes persistence, so nothing half-written survives."""
        before = client.get(f"{API}/test-runs").json()["pagination"]["total"]

        assert upload(client, "invalid.xml").status_code >= 400

        assert client.get(f"{API}/test-runs").json()["pagination"]["total"] == before
