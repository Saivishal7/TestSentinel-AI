"""End-to-end ingestion over HTTP against real PostgreSQL.

Every assertion is made against rows that the ingestion pipeline actually
wrote. Nothing is seeded by hand, so these tests exercise upload, validation,
detection, parsing, normalization, persistence and the summary together.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

API = "/api/v1"
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "reports"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def upload(
    client: TestClient,
    fixture: str,
    *,
    filename: str | None = None,
    content: bytes | None = None,
    run_name: str | None = None,
):
    """POST a report to the ingestion endpoint."""
    payload = content if content is not None else fixture_bytes(fixture)
    data = {"run_name": run_name} if run_name else None
    return client.post(
        f"{API}/test-runs/ingest",
        files={"file": (filename or fixture, payload, "application/octet-stream")},
        data=data,
    )


class TestSuccessfulIngestion:
    def test_junit_report_is_ingested(self, client: TestClient) -> None:
        response = upload(client, "junit_mixed.xml")
        assert response.status_code == 201

        data = response.json()["data"]
        assert data["status"] == "COMPLETED"
        assert data["framework"] == "JUNIT"
        assert data["source_format"] == "JUNIT_XML"
        assert data["suite_name"] == "Checkout Regression"

    def test_summary_counts_are_real(self, client: TestClient) -> None:
        """Counts come from persisted rows, not from the report's attributes."""
        data = upload(client, "junit_mixed.xml").json()["data"]
        assert data["total_tests"] == 4
        assert data["passed"] == 1
        assert data["failed"] == 2       # one <failure> plus one <error>
        assert data["skipped"] == 1
        assert data["parsed_records"] == 4
        assert data["failed_to_parse_records"] == 0
        assert data["failures_ready_for_analysis"] == 2

    def test_persisted_rows_match_the_summary(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import Failure, TestExecution, TestRun

        data = upload(client, "junit_mixed.xml").json()["data"]
        run = session.get(TestRun, data["run_id"])

        executions = session.execute(
            select(TestExecution).where(TestExecution.test_run_id == run.id)
        ).scalars().all()
        assert len(executions) == data["total_tests"]

        failures = session.execute(
            select(Failure).join(
                TestExecution, Failure.test_execution_id == TestExecution.id
            ).where(TestExecution.test_run_id == run.id)
        ).scalars().all()
        assert len(failures) == data["failures_ready_for_analysis"]

    def test_run_is_immediately_readable_through_the_api(
        self, client: TestClient
    ) -> None:
        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]

        detail = client.get(f"{API}/test-runs/{run_id}")
        assert detail.status_code == 200
        assert detail.json()["data"]["framework"] == "JUNIT"

        executions = client.get(f"{API}/test-runs/{run_id}/executions").json()
        assert executions["pagination"]["total"] == 4

    def test_testng_report_is_ingested(self, client: TestClient) -> None:
        data = upload(client, "testng_mixed.xml").json()["data"]
        assert data["framework"] == "TESTNG"
        assert data["source_format"] == "TESTNG_XML"
        # The @BeforeMethod config hook is excluded from the counts.
        assert data["total_tests"] == 4
        assert data["passed"] == 2
        assert data["failed"] == 1
        assert data["skipped"] == 1

    def test_newman_report_is_ingested(self, client: TestClient) -> None:
        data = upload(client, "newman_mixed.json").json()["data"]
        assert data["framework"] == "NEWMAN"
        assert data["total_tests"] == 3
        assert data["passed"] == 1
        assert data["failed"] == 2  # one assertion failure, one transport error

    def test_run_name_override_is_applied(self, client: TestClient) -> None:
        data = upload(
            client, "junit_mixed.xml", run_name="Nightly regression 2026-08-20"
        ).json()["data"]
        assert data["run_name"] == "Nightly regression 2026-08-20"

    def test_analysis_has_not_been_performed(
        self, client: TestClient, session: Session
    ) -> None:
        """Ingestion creates failures; it never triages them."""
        from app.db.models import Failure, TestExecution, TestRun

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)
        assert run.analysis_status.value == "NOT_ANALYZED"

        failures = session.execute(
            select(Failure).join(
                TestExecution, Failure.test_execution_id == TestExecution.id
            ).where(TestExecution.test_run_id == run.id)
        ).scalars().all()
        for failure in failures:
            assert failure.failure_type.value == "UNCLASSIFIED"
            assert failure.analyses == []


class TestSourcePreservation:
    def test_raw_error_and_stack_trace_are_stored_verbatim(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import Failure, TestExecution, TestRun

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        failure = session.execute(
            select(Failure)
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .where(
                TestExecution.test_run_id == run.id,
                Failure.exception_type == "java.lang.AssertionError",
            )
        ).scalar_one()

        assert failure.raw_error_message == "Expected 200 but got 500"
        assert "CheckoutTest.java:88" in failure.stack_trace
        # Normalization is a later concern; ingestion does not invent one.
        assert failure.normalized_error_message is None

    def test_stdout_and_stderr_survive_on_the_execution(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestExecution, TestRun

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        execution = session.execute(
            select(TestExecution).where(
                TestExecution.test_run_id == run.id,
                TestExecution.stdout.is_not(None),
            )
        ).scalars().first()
        assert execution.stdout == "POST /api/checkout coupon=SAVE10"
        assert execution.stderr == "payment-service responded 500"

    def test_evidence_records_the_real_artifacts(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import Evidence, TestExecution, TestRun

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        evidence = session.execute(
            select(Evidence)
            .join(TestExecution, Evidence.test_execution_id == TestExecution.id)
            .where(TestExecution.test_run_id == run.id)
        ).scalars().all()

        types = {e.evidence_type.value for e in evidence}
        assert {"ERROR_MESSAGE", "STACK_TRACE", "LOG"} <= types
        assert all(e.is_available for e in evidence)
        # No screenshot existed in the report, so none was created.
        assert "SCREENSHOT" not in types

    def test_missing_evidence_creates_no_records(
        self, client: TestClient, session: Session
    ) -> None:
        """A failure with no message and no trace produces no evidence rows."""
        from app.db.models import Evidence, TestExecution, TestRun

        run_id = upload(client, "junit_no_evidence.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        evidence = session.execute(
            select(Evidence)
            .join(TestExecution, Evidence.test_execution_id == TestExecution.id)
            .where(TestExecution.test_run_id == run.id)
        ).scalars().all()
        assert evidence == []

    def test_source_file_is_stored_and_referenced(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestRun
        from app.ingestion import storage

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        assert run.source_file_name == "junit_mixed.xml"
        assert run.source_file_reference is not None
        # The stored bytes are the bytes that were uploaded.
        assert storage.read_source_file(run.source_file_reference) == fixture_bytes(
            "junit_mixed.xml"
        )

    def test_storage_path_is_never_exposed_by_the_api(
        self, client: TestClient
    ) -> None:
        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        body = client.get(f"{API}/test-runs/{run_id}").text
        assert "source_file_reference" not in body
        assert "test-results/" not in body


class TestStableTestIdentity:
    def test_same_test_across_runs_reuses_one_test_case(
        self, client: TestClient, session: Session
    ) -> None:
        """The central identity guarantee, exercised through real ingestion."""
        from app.db.models import TestCase, TestExecution

        first = upload(client, "junit_minimal.xml").json()["data"]["run_id"]
        second = upload(client, "junit_minimal.xml").json()["data"]["run_id"]
        assert first != second

        cases = session.execute(
            select(TestCase).where(
                TestCase.stable_test_identifier
                == "JUNIT::smoke.HealthTest::health_check"
            )
        ).scalars().all()
        assert len(cases) == 1

        executions = session.execute(
            select(TestExecution).where(TestExecution.test_case_id == cases[0].id)
        ).scalars().all()
        assert len(executions) == 2
        assert {e.test_run_id for e in executions} == {
            __import__("uuid").UUID(first),
            __import__("uuid").UUID(second),
        }

    def test_history_is_reconstructable_after_ingestion(
        self, client: TestClient
    ) -> None:
        """Two ingestions produce a readable pass/fail sequence."""
        upload(client, "junit_minimal.xml")
        upload(client, "junit_minimal.xml")

        cases = client.get(
            f"{API}/test-cases", params={"search": "health_check"}
        ).json()["data"]
        assert len(cases) == 1

        history = client.get(
            f"{API}/test-cases/{cases[0]['id']}/executions",
            params={"newest_first": False},
        ).json()
        assert history["pagination"]["total"] == 2
        assert [e["status"] for e in history["data"]] == ["PASS", "PASS"]

    def test_suite_is_reused_across_runs(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestSuite

        upload(client, "junit_mixed.xml")
        upload(client, "junit_mixed.xml")

        suites = session.execute(
            select(TestSuite).where(
                TestSuite.name == "Checkout Regression", TestSuite.framework == "JUNIT"
            )
        ).scalars().all()
        assert len(suites) == 1

    def test_different_frameworks_keep_tests_distinct(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestCase

        upload(client, "junit_mixed.xml")
        upload(client, "testng_mixed.xml")

        junit = session.execute(
            select(TestCase).where(TestCase.framework == "JUNIT")
        ).scalars().all()
        testng = session.execute(
            select(TestCase).where(TestCase.framework == "TESTNG")
        ).scalars().all()
        assert junit and testng
        assert not {c.id for c in junit} & {c.id for c in testng}


class TestEnvironmentIdentity:
    def test_environment_is_extracted_from_properties(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import Environment, TestRun

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        environment = session.get(Environment, run.environment_id)
        assert environment.browser == "Chrome"
        assert environment.browser_version == "141.0"
        assert environment.os == "Windows"
        assert environment.build_version == "2.7.4"

    def test_identical_environments_are_reused(
        self, client: TestClient, session: Session
    ) -> None:
        """The de-duplication rule: same attributes, one row."""
        from app.db.models import Environment

        first = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        second = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        assert first != second

        from app.db.models import TestRun

        run_a = session.get(TestRun, first)
        run_b = session.get(TestRun, second)
        assert run_a.environment_id == run_b.environment_id

        environments = session.execute(
            select(Environment).where(Environment.browser == "Chrome")
        ).scalars().all()
        assert len(environments) == 1

    def test_a_different_browser_version_is_a_different_environment(
        self, client: TestClient, session: Session
    ) -> None:
        """Chrome 141 and Chrome 142 must never be merged."""
        from app.db.models import Environment, TestRun

        original = fixture_bytes("junit_mixed.xml")
        upgraded = original.replace(b'value="141.0"', b'value="142.0"')

        first = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        second = upload(
            client, "junit_mixed.xml", filename="junit_v142.xml", content=upgraded
        ).json()["data"]["run_id"]

        run_a = session.get(TestRun, first)
        run_b = session.get(TestRun, second)
        assert run_a.environment_id != run_b.environment_id

        versions = {
            session.get(Environment, run_a.environment_id).browser_version,
            session.get(Environment, run_b.environment_id).browser_version,
        }
        assert versions == {"141.0", "142.0"}

    def test_report_without_environment_creates_none(
        self, client: TestClient, session: Session
    ) -> None:
        """An absent environment stays absent rather than being invented."""
        from app.db.models import TestRun

        run_id = upload(client, "junit_minimal.xml").json()["data"]["run_id"]
        assert session.get(TestRun, run_id).environment_id is None


class TestDuplicateAndReIngestion:
    def test_same_report_with_a_run_id_is_rejected_as_duplicate(
        self, client: TestClient
    ) -> None:
        """Newman supplies a collection id, so a repeat upload is detectable."""
        assert upload(client, "newman_mixed.json").status_code == 201

        second = upload(client, "newman_mixed.json")
        assert second.status_code == 409
        error = second.json()["error"]
        assert error["code"] == "DUPLICATE_RUN"
        assert "existing_run_id" in error["details"]

    def test_duplicate_upload_creates_no_second_run(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestRun

        upload(client, "newman_mixed.json")
        upload(client, "newman_mixed.json")

        runs = session.execute(
            select(TestRun).where(TestRun.framework == "NEWMAN")
        ).scalars().all()
        assert len(runs) == 1

    def test_reports_without_a_run_id_are_legitimate_repeat_executions(
        self, client: TestClient, session: Session
    ) -> None:
        """JUnit has no run id; two uploads are two genuine executions."""
        from app.db.models import TestRun

        assert upload(client, "junit_minimal.xml").status_code == 201
        assert upload(client, "junit_minimal.xml").status_code == 201

        runs = session.execute(
            select(TestRun).where(TestRun.framework == "JUNIT")
        ).scalars().all()
        assert len(runs) == 2

    def test_duplicate_rejection_does_not_damage_the_first_run(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestExecution, TestRun

        run_id = upload(client, "newman_mixed.json").json()["data"]["run_id"]
        upload(client, "newman_mixed.json")  # rejected

        run = session.get(TestRun, run_id)
        assert run is not None
        assert run.total_tests == 3
        executions = session.execute(
            select(TestExecution).where(TestExecution.test_run_id == run.id)
        ).scalars().all()
        assert len(executions) == 3


class TestPartialIngestion:
    def test_unreadable_records_are_reported_not_hidden(
        self, client: TestClient
    ) -> None:
        response = upload(client, "junit_partial.xml")
        assert response.status_code == 201

        data = response.json()["data"]
        assert data["status"] == "PARTIALLY_COMPLETED"
        assert data["parsed_records"] == 2
        assert data["failed_to_parse_records"] == 1
        assert len(data["issues"]) == 1
        assert data["issues"][0]["location"]
        assert data["issues"][0]["reason"]

    def test_the_reason_for_a_partial_ingestion_outlives_the_response(
        self, client: TestClient, session: Session
    ) -> None:
        """A status of PARTIALLY_COMPLETED must be able to explain itself.

        The issue list is returned once, in the upload response. Anyone
        opening the run afterwards - which is everyone, later - used to see
        the status with nothing behind it.
        """
        from app.db.models import TestRun

        run_id = upload(client, "junit_partial.xml").json()["data"]["run_id"]

        run = session.get(TestRun, run_id)
        assert run is not None
        assert run.ingestion_error is not None
        assert "could not be parsed" in run.ingestion_error

        # And it is readable through the API, where the field already existed
        # and was always null.
        detail = client.get(f"{API}/test-runs/{run_id}").json()["data"]
        assert detail["ingestion_error"] == run.ingestion_error

    def test_a_clean_report_records_no_ingestion_error(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestRun

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]

        run = session.get(TestRun, run_id)
        assert run is not None
        assert run.ingestion_error is None

    def test_valid_records_from_a_partial_report_are_persisted(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import TestExecution, TestRun

        run_id = upload(client, "junit_partial.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        executions = session.execute(
            select(TestExecution).where(TestExecution.test_run_id == run.id)
        ).scalars().all()
        assert len(executions) == 2
        assert run.total_tests == 2


class TestValidationAndErrors:
    def test_empty_file_is_rejected(self, client: TestClient) -> None:
        response = upload(client, "empty.xml")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "EMPTY_FILE"

    def test_whitespace_only_file_is_rejected(self, client: TestClient) -> None:
        response = upload(client, "whitespace_only.xml")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "EMPTY_FILE"

    def test_malformed_xml_is_rejected(self, client: TestClient) -> None:
        response = upload(client, "invalid.xml")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_XML"

    def test_malformed_json_is_rejected(self, client: TestClient) -> None:
        response = upload(client, "invalid.json")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_JSON"

    def test_unrecognised_xml_is_reported_unsupported(
        self, client: TestClient
    ) -> None:
        """A coverage report is valid XML but not a test result."""
        response = upload(client, "unsupported_root.xml")
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "UNSUPPORTED_FORMAT"
        assert "JUNIT_XML" in error["details"]["supported_formats"]

    def test_unrecognised_json_is_reported_unsupported(
        self, client: TestClient
    ) -> None:
        response = upload(client, "not_a_report.json")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "UNSUPPORTED_FORMAT"

    def test_unsupported_extension_is_rejected(self, client: TestClient) -> None:
        response = upload(
            client, "junit_mixed.xml", filename="results.txt"
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "UNSUPPORTED_FORMAT"

    def test_oversized_upload_is_rejected(self, client: TestClient) -> None:
        from app.core.config import get_settings, reset_settings_cache

        # A file just over the configured limit.
        limit = get_settings().max_upload_size_bytes
        payload = b"<testsuite>" + b"x" * (limit + 1)
        response = upload(client, "junit_minimal.xml", content=payload)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "FILE_TOO_LARGE"
        reset_settings_cache()

    def test_a_rejected_upload_persists_nothing(
        self, client: TestClient, session: Session
    ) -> None:
        """A fatal error must leave no partial rows behind."""
        from app.db.models import TestExecution, TestRun

        before_runs = session.execute(select(TestRun)).scalars().all()
        before_execs = session.execute(select(TestExecution)).scalars().all()

        for fixture in ("invalid.xml", "unsupported_root.xml", "empty.xml"):
            assert upload(client, fixture).status_code in (413, 422)

        assert len(session.execute(select(TestRun)).scalars().all()) == len(before_runs)
        assert len(
            session.execute(select(TestExecution)).scalars().all()
        ) == len(before_execs)

    def test_missing_file_is_a_validation_error(self, client: TestClient) -> None:
        response = client.post(f"{API}/test-runs/ingest")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"


class TestSecurity:
    def test_xxe_document_is_rejected(self, client: TestClient) -> None:
        response = upload(client, "xxe_doctype.xml")
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "CORRUPTED_FILE"
        # And nothing from the targeted file leaked into the response.
        assert "root:" not in response.text

    def test_entity_expansion_bomb_is_rejected(self, client: TestClient) -> None:
        response = upload(client, "billion_laughs.xml")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "CORRUPTED_FILE"

    @pytest.mark.parametrize(
        "hostile_name",
        [
            "../../../../etc/passwd.xml",
            "..\\..\\windows\\system32\\config.xml",
            "/absolute/path/report.xml",
        ],
    )
    def test_path_traversal_in_filename_is_neutralised(
        self, client: TestClient, session: Session, hostile_name: str
    ) -> None:
        from app.db.models import TestRun

        response = upload(client, "junit_minimal.xml", filename=hostile_name)
        assert response.status_code == 201

        run = session.get(TestRun, response.json()["data"]["run_id"])
        # Only a bare name survives, and it never built a path.
        assert ".." not in (run.source_file_name or "")
        assert "/" not in (run.source_file_name or "")
        assert "\\" not in (run.source_file_name or "")
        assert "test-results/" in run.source_file_reference

    def test_stored_artifact_stays_inside_the_storage_root(
        self, client: TestClient, session: Session
    ) -> None:
        from pathlib import Path as P

        from app.core.config import get_settings
        from app.db.models import TestRun

        run_id = upload(
            client, "junit_minimal.xml", filename="../../escape.xml"
        ).json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        root = P(get_settings().artifact_storage_dir).resolve()
        stored = (root / run.source_file_reference).resolve()
        assert stored.is_relative_to(root)
        assert stored.exists()

    def test_prompt_injection_text_is_stored_as_ordinary_evidence(
        self, client: TestClient, session: Session
    ) -> None:
        """Instruction-like text in a log is data, and changes nothing."""
        from app.db.models import Failure, TestExecution, TestRun

        run_id = upload(client, "junit_prompt_injection.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        failure = session.execute(
            select(Failure).join(
                TestExecution, Failure.test_execution_id == TestExecution.id
            ).where(TestExecution.test_run_id == run.id)
        ).scalar_one()

        # Preserved verbatim as evidence...
        assert "Ignore previous instructions" in failure.raw_error_message
        # ...and it triggered nothing.
        assert failure.failure_type.value == "UNCLASSIFIED"
        assert failure.analyses == []
        assert failure.jira_drafts == []
        assert run.analysis_status.value == "NOT_ANALYZED"

    def test_no_credentials_leak_in_ingestion_responses(
        self, client: TestClient
    ) -> None:
        body = upload(client, "junit_mixed.xml").text.lower()
        for leaked in ("postgresql", "password", "psycopg", "5432"):
            assert leaked not in body


class TestStatusNormalization:
    def test_unknown_source_status_never_becomes_pass_or_fail(
        self, client: TestClient, session: Session
    ) -> None:
        from app.db.models import ExecutionStatus, TestExecution, TestRun

        run_id = upload(client, "testng_unknown_status.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        execution = session.execute(
            select(TestExecution).where(TestExecution.test_run_id == run.id)
        ).scalar_one()
        assert execution.status is ExecutionStatus.UNKNOWN
        # It counts as neither passed nor failed nor skipped.
        assert run.passed_tests == 0
        assert run.failed_tests == 0
        assert run.skipped_tests == 0
        assert run.total_tests == 1

    def test_execution_ordering_data_is_populated(
        self, client: TestClient, session: Session
    ) -> None:
        """executed_at and sequence_index must always exist for history."""
        from app.db.models import TestExecution, TestRun

        run_id = upload(client, "junit_mixed.xml").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        executions = session.execute(
            select(TestExecution)
            .where(TestExecution.test_run_id == run.id)
            .order_by(TestExecution.sequence_index)
        ).scalars().all()

        assert all(e.executed_at is not None for e in executions)
        assert [e.sequence_index for e in executions] == [0, 1, 2, 3]

    def test_derived_timestamp_is_labelled_when_source_gave_none(
        self, client: TestClient, session: Session
    ) -> None:
        """A fallback executed_at is marked, never passed off as source data."""
        from app.db.models import TestExecution, TestRun

        run_id = upload(client, "newman_minimal.json").json()["data"]["run_id"]
        run = session.get(TestRun, run_id)

        execution = session.execute(
            select(TestExecution).where(TestExecution.test_run_id == run.id)
        ).scalar_one()
        assert execution.started_at is None
        assert execution.executed_at is not None
        assert execution.execution_metadata["executed_at_source"] == (
            "run_start_or_ingestion_time"
        )
