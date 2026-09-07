"""The whole product, once, on one real report.

Every other test module verifies one phase in depth. This one verifies that
the phases are actually connected: it uploads a real fixture file and follows
a single failure the entire documented length of the chain -

    upload -> parse -> normalize -> persist -> history -> flakiness ->
    signature -> cluster -> AI analysis -> confidence -> recommendation ->
    human review -> quarantine -> Jira draft -> analytics

- asserting at each step that the record the previous step produced is the one
this step reads. Unit tests pass happily while the seams between them are
broken; this is the test that does not.

The two external systems are treated exactly as documented. The AI provider is
a scripted double at the existing provider boundary, because the pipeline
under test is the application's, not a vendor's. Jira is genuinely not
configured here, so this asserts the documented unavailable-configuration
behaviour rather than pretending an issue was created.

Reference: docs/04_USER_WORKFLOWS.md sections 9, 11, 17
           docs/15_IMPLEMENTATION_PLAN.md section 22
           docs/13_TESTING_AND_ACCEPTANCE.md sections 42, 53, 60
"""

from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.test_analysis import ScriptedProvider, model_response

API = "/api/v1"
REPORTS = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "reports"


def upload(client: TestClient, name: str):
    content = (REPORTS / name).read_bytes()
    return client.post(
        f"{API}/test-runs/ingest",
        files={"file": (name, content, "application/octet-stream")},
    )


def failure_named(client: TestClient, test_name: str) -> str:
    """The id of the failure for one named test.

    Selected by name rather than by list position. Failures written by one
    ingestion share a created_at, so list order falls to the random-UUID
    tie-breaker and any positional pick silently varies between runs.
    """
    rows = client.get(f"{API}/failures", params={"page_size": 100}).json()["data"]
    matches = [r for r in rows if r["test_case"]["name"] == test_name]
    assert matches, f"no failure recorded for {test_name}"
    return matches[0]["id"]


def analyse(session: Session, failure_id, classification="GENUINE_FUNCTIONAL_DEFECT"):
    """Run the real analysis service against a scripted provider."""
    from app.services.analysis import AIAnalysisService

    return AIAnalysisService(
        session,
        provider=ScriptedProvider(
            text=model_response(classification=classification)
        ),
    ).analyze(failure_id)


@pytest.mark.db
class TestTheWholeChain:
    def test_a_report_travels_from_upload_to_analytics(
        self, client: TestClient, session: Session
    ) -> None:
        # -- 1. Upload, parse, normalize, persist ------------------------
        response = upload(client, "junit_mixed.xml")
        assert response.status_code == 201, response.text
        ingestion = response.json()["data"]
        run_id = ingestion["run_id"]
        assert ingestion["parsed_records"] > 0

        run = client.get(f"{API}/test-runs/{run_id}").json()["data"]
        assert run["framework"] == "JUNIT"
        # Nothing has been analysed, and the run says so rather than implying
        # triage already happened.
        assert run["analysis_status"] == "NOT_ANALYZED"

        # -- 2. Executions belong to the run ------------------------------
        executions = client.get(
            f"{API}/test-runs/{run_id}/executions", params={"page_size": 100}
        ).json()["data"]
        assert executions
        assert {e["test_run_id"] for e in executions} == {run_id}

        # -- 3. Failures belong to failed executions ----------------------
        failures = client.get(
            f"{API}/failures", params={"test_run_id": run_id, "page_size": 100}
        ).json()["data"]
        assert failures, "the fixture contains failing tests"

        # Chosen by name, never by position. Every failure from one ingestion
        # shares a created_at - it is the transaction timestamp - so the list
        # order falls to the random-UUID tie-breaker. Taking failures[0] made
        # this walk follow a different record on different runs, and the
        # fixture's two failures are deliberately not equivalent: one is a
        # FAIL and one is an ERROR, which the flakiness engine treats
        # differently by design.
        by_test = {row["test_case"]["name"]: row for row in failures}
        assert {"checkout_with_coupon", "payment_gateway_timeout"} <= set(by_test)
        failure = by_test["checkout_with_coupon"]
        failure_id = failure["id"]
        assert failure["failure_type"] == "UNCLASSIFIED"
        assert failure["analysis_status"] == "NOT_ANALYZED"

        detail = client.get(f"{API}/failures/{failure_id}").json()["data"]
        assert detail["raw_error_message"]
        test_case_id = detail["test_case"]["id"]

        # -- 4. Evidence is attached to the failure -----------------------
        evidence = client.get(f"{API}/failures/{failure_id}/evidence").json()["data"]
        assert evidence["groups"], "the report carried error text as evidence"

        # -- 5. History reads persisted executions ------------------------
        history = client.get(f"{API}/failures/{failure_id}/history").json()["data"]
        assert history["test_case"]["id"] == test_case_id

        # -- 6. Flakiness was recomputed by ingestion ---------------------
        flakiness = client.get(
            f"{API}/test-cases/{test_case_id}/flakiness"
        ).json()["data"]
        assert flakiness["test_case"]["id"] == test_case_id
        # One run gives too little history to call a test unstable, and the
        # engine says so with a documented level rather than guessing a score.
        assert flakiness["flakiness_level"] == "INSUFFICIENT_HISTORY"
        # A FAIL is a valid execution and is counted.
        assert flakiness["total_valid_executions"] == 1
        assert flakiness["failed_executions"] == 1

        # The same endpoint, for the run's other failure, must answer
        # differently: that one is an ERROR, and docs/08 section 12 excludes
        # ERROR from the valid-execution set entirely. A test that errored
        # did not demonstrate stability or instability, so counting it would
        # put a number on something never measured.
        error_failure = by_test["payment_gateway_timeout"]
        error_detail = client.get(
            f"{API}/failures/{error_failure['id']}"
        ).json()["data"]
        error_flakiness = client.get(
            f"{API}/test-cases/{error_detail['test_case']['id']}/flakiness"
        ).json()["data"]
        assert error_flakiness["total_valid_executions"] == 0
        assert error_flakiness["flakiness_level"] == "INSUFFICIENT_HISTORY"
        assert error_flakiness["flakiness_score"] is None

        # -- 7. A signature was assigned ----------------------------------
        assert detail["failure_signature_id"] is not None
        signature_id = detail["failure_signature_id"]
        grouped = client.get(
            f"{API}/failure-signatures/{signature_id}/failures",
            params={"page_size": 100},
        ).json()["data"]
        assert failure_id in {row["id"] for row in grouped}
        # And the documented filter reaches the same group.
        by_filter = client.get(
            f"{API}/failures",
            params={"failure_signature_id": signature_id, "page_size": 100},
        ).json()["data"]
        assert failure_id in {row["id"] for row in by_filter}

        # -- 8. AI analysis, confidence, recommendation -------------------
        outcome = analyse(session, failure_id)
        assert outcome.succeeded

        analysis = client.get(
            f"{API}/analysis/{outcome.analysis.id}"
        ).json()["data"]
        assert analysis["failure_id"] == failure_id
        assert analysis["classification"] == "GENUINE_FUNCTIONAL_DEFECT"
        # Confidence is derived, banded and attributed to a rubric version -
        # never a number the model supplied.
        assert 0 <= analysis["confidence_score"] <= 100
        assert analysis["confidence_level"] in {"LOW", "MEDIUM", "HIGH"}
        assert analysis["confidence_rubric_version"]
        assert analysis["recommendations"], "an analysis yields a recommendation"

        # -- 9. The analysis reached the failure's derived state ----------
        after_analysis = client.get(f"{API}/failures/{failure_id}").json()["data"]
        assert after_analysis["failure_type"] == "GENUINE_FUNCTIONAL_DEFECT"
        assert after_analysis["analysis_status"] == "COMPLETED"
        assert (
            after_analysis["raw_error_message"] == detail["raw_error_message"]
        ), "analysis must not rewrite the source error"

        # And the run rolled up.
        assert client.get(f"{API}/test-runs/{run_id}").json()["data"][
            "analysis_status"
        ] in {"COMPLETED", "PARTIALLY_COMPLETED"}

        # -- 10. Human review is authoritative over the AI -----------------
        review = client.post(
            f"{API}/failures/{failure_id}/review",
            json={
                "decision": "OVERRIDE",
                "final_classification": "TEST_SCRIPT_ISSUE",
                "notes": "The selector changed; the application is fine.",
                "reviewer_id": "qa.lead",
            },
        )
        assert review.status_code == 201, review.text

        state = client.get(f"{API}/failures/{failure_id}/review").json()["data"]
        assert state["human"]["final_classification"] == "TEST_SCRIPT_ISSUE"
        # The AI conclusion is preserved beside it, not overwritten.
        assert state["ai"]["classification"] == "GENUINE_FUNCTIONAL_DEFECT"

        after_review = client.get(f"{API}/failures/{failure_id}").json()["data"]
        assert after_review["failure_type"] == "TEST_SCRIPT_ISSUE"
        assert after_review["failure_status"] == "OVERRIDDEN"
        # The human decision did not rewrite AI progress.
        assert after_review["analysis_status"] == "COMPLETED"

        # -- 11. The documented filters find it under its new state --------
        assert failure_id in {
            row["id"]
            for row in client.get(
                f"{API}/failures",
                params={"classification": "TEST_SCRIPT_ISSUE", "page_size": 100},
            ).json()["data"]
        }
        assert failure_id in {
            row["id"]
            for row in client.get(
                f"{API}/failures",
                params={"review_status": "OVERRIDE", "page_size": 100},
            ).json()["data"]
        }
        assert failure_id in {
            row["id"]
            for row in client.get(
                f"{API}/failures",
                params={"jira_status": "NOT_DRAFTED", "page_size": 100},
            ).json()["data"]
        }

        # -- 12. Analytics counts the same records -------------------------
        dashboard = client.get(f"{API}/dashboard").json()["data"]
        counts = {
            row["classification"]: row["total"]
            for row in dashboard["classifications"]["counts"]
        }
        # The aggregate derives the classification independently, in SQL, from
        # the review and analysis rows. It must land on the human's answer.
        assert counts.get("TEST_SCRIPT_ISSUE", 0) >= 1
        assert dashboard["classifications"]["source_note"]

        search = client.get(
            f"{API}/search", params={"q": detail["exception_type"] or "Error"}
        )
        assert search.status_code == 200

    def test_jira_drafting_stops_honestly_when_jira_is_not_configured(
        self, client: TestClient, session: Session
    ) -> None:
        """No fabricated success where an external system is unavailable.

        A draft is a local record and is allowed to exist without Jira. What
        must not happen is a submission reporting a created issue when no Jira
        response confirmed one.
        """
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")
        analyse(session, failure_id)

        draft = client.post(f"{API}/failures/{failure_id}/jira-draft")
        assert draft.status_code in (200, 201), draft.text
        draft_id = draft.json()["data"]["id"]

        approved = client.post(
            f"{API}/jira-drafts/{draft_id}/approve",
            json={"approved_by": "qa.lead"},
        )
        assert approved.status_code == 200, approved.text

        submitted = client.post(f"{API}/jira-drafts/{draft_id}/submit")

        # Jira is not configured in the test environment. The submission must
        # refuse, and must not leave a record claiming an issue exists.
        assert submitted.status_code >= 400
        body = submitted.json()
        assert "error" in body

        after = client.get(f"{API}/jira-drafts/{draft_id}").json()["data"]
        assert after["status"] != "SUBMITTED"
        assert after.get("jira_issue") in (None, {})

        # And nothing on the failure claims a defect was raised.
        assert failure_id not in {
            row["id"]
            for row in client.get(
                f"{API}/failures",
                params={"jira_status": "SUBMITTED", "page_size": 100},
            ).json()["data"]
        }

    def test_analysis_stops_honestly_when_no_provider_is_configured(
        self, client: TestClient
    ) -> None:
        """The documented unavailable-configuration path, over HTTP.

        The API route resolves a real provider from configuration, and there
        is none here. It must say so rather than return an empty analysis.
        """
        upload(client, "junit_mixed.xml")
        failure_id = failure_named(client, "checkout_with_coupon")

        response = client.post(f"{API}/failures/{failure_id}/analyze")

        assert response.status_code >= 400
        assert "error" in response.json()

        # The failure is untouched: no analysis, no invented classification.
        failure = client.get(f"{API}/failures/{failure_id}").json()["data"]
        assert failure["failure_type"] == "UNCLASSIFIED"
        assert failure["analysis_status"] == "NOT_ANALYZED"
