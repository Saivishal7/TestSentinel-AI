"""Parser correctness against realistic report fixtures.

Pure parsing: no database, no HTTP. A parser's whole contract is
bytes in, NormalizedTestRun out.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db.models.enums import EvidenceType, ExecutionStatus
from app.ingestion.base import IngestionError, IngestionErrorCode, SourceFormat
from app.ingestion.detection import detect_format, get_parser, supported_formats
from app.ingestion.parsers.junit import JUnitParser
from app.ingestion.parsers.newman import NewmanParser
from app.ingestion.parsers.testng import TestNGParser

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "reports"


def read_fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def find(run, test_name: str):
    for execution in run.executions:
        if execution.name == test_name:
            return execution
    raise AssertionError(f"{test_name!r} not in {[e.name for e in run.executions]}")


class TestFormatDetection:
    @pytest.mark.parametrize(
        ("fixture", "expected"),
        [
            ("junit_mixed.xml", SourceFormat.JUNIT_XML),
            ("junit_minimal.xml", SourceFormat.JUNIT_XML),
            ("testng_mixed.xml", SourceFormat.TESTNG_XML),
            ("newman_mixed.json", SourceFormat.NEWMAN_JSON),
            ("newman_minimal.json", SourceFormat.NEWMAN_JSON),
        ],
    )
    def test_detects_by_structure(self, fixture: str, expected: SourceFormat) -> None:
        assert detect_format(read_fixture(fixture)) is expected

    def test_xml_is_not_assumed_to_be_junit(self) -> None:
        """A coverage report is XML but is not a test result."""
        assert detect_format(read_fixture("unsupported_root.xml")) is SourceFormat.UNKNOWN

    def test_json_is_not_assumed_to_be_newman(self) -> None:
        assert detect_format(read_fixture("not_a_report.json")) is SourceFormat.UNKNOWN

    def test_testng_is_not_mistaken_for_junit(self) -> None:
        """Both are XML; only the root element distinguishes them."""
        assert detect_format(read_fixture("testng_mixed.xml")) is SourceFormat.TESTNG_XML

    def test_empty_file_is_rejected(self) -> None:
        with pytest.raises(IngestionError) as exc:
            detect_format(read_fixture("empty.xml"))
        assert exc.value.code is IngestionErrorCode.EMPTY_FILE

    def test_whitespace_only_is_rejected(self) -> None:
        with pytest.raises(IngestionError) as exc:
            detect_format(read_fixture("whitespace_only.xml"))
        assert exc.value.code is IngestionErrorCode.EMPTY_FILE

    def test_malformed_xml_is_rejected(self) -> None:
        with pytest.raises(IngestionError) as exc:
            detect_format(read_fixture("invalid.xml"))
        assert exc.value.code is IngestionErrorCode.INVALID_XML

    def test_malformed_json_is_rejected(self) -> None:
        with pytest.raises(IngestionError) as exc:
            detect_format(read_fixture("invalid.json"))
        assert exc.value.code is IngestionErrorCode.INVALID_JSON

    def test_unsupported_format_has_no_parser(self) -> None:
        with pytest.raises(IngestionError) as exc:
            get_parser(SourceFormat.UNKNOWN)
        assert exc.value.code is IngestionErrorCode.UNSUPPORTED_FORMAT

    def test_uft_is_not_claimed_as_supported(self) -> None:
        """UFT has no verified parser, so it must not appear as supported."""
        assert not any("UFT" in fmt.value for fmt in supported_formats())
        assert {f.value for f in supported_formats()} == {
            "JUNIT_XML",
            "NEWMAN_JSON",
            "TESTNG_XML",
        }


class TestXmlSecurity:
    def test_external_entity_document_is_rejected(self) -> None:
        """XXE: a DTD declaring a file:// entity must never be parsed."""
        with pytest.raises(IngestionError) as exc:
            JUnitParser().parse(read_fixture("xxe_doctype.xml"))
        assert exc.value.code is IngestionErrorCode.CORRUPTED_FILE
        assert "DTD" in exc.value.message

    def test_entity_expansion_bomb_is_rejected(self) -> None:
        """Billion laughs: rejected outright rather than expanded."""
        with pytest.raises(IngestionError) as exc:
            JUnitParser().parse(read_fixture("billion_laughs.xml"))
        assert exc.value.code is IngestionErrorCode.CORRUPTED_FILE

    def test_rejection_happens_before_any_parsing(self) -> None:
        """Detection also refuses a DTD, so nothing downstream sees it."""
        with pytest.raises(IngestionError):
            detect_format(read_fixture("billion_laughs.xml"))


class TestJUnitParser:
    @pytest.fixture
    def run(self):
        return JUnitParser().parse(
            read_fixture("junit_mixed.xml"), source_file_name="junit_mixed.xml"
        )

    def test_run_metadata(self, run) -> None:
        assert run.framework == "JUNIT"
        assert run.source_format == "JUNIT_XML"
        assert run.suite_name == "Checkout Regression"
        assert run.started_at is not None
        assert run.duration_ms == 12345

    def test_no_external_run_id_is_claimed(self, run) -> None:
        """JUnit XML carries no run identifier, so none is invented."""
        assert run.external_run_id is None

    def test_all_statuses_are_mapped(self, run) -> None:
        statuses = {e.name: e.status for e in run.executions}
        assert statuses["login_with_valid_credentials"] is ExecutionStatus.PASS
        assert statuses["checkout_with_coupon"] is ExecutionStatus.FAIL
        assert statuses["payment_gateway_timeout"] is ExecutionStatus.ERROR
        assert statuses["logout_clears_session"] is ExecutionStatus.SKIPPED

    def test_passed_executions_are_kept(self, run) -> None:
        """History and flakiness depend on passes being retained."""
        assert any(e.status is ExecutionStatus.PASS for e in run.executions)
        assert len(run.executions) == 4

    def test_failure_details_are_extracted(self, run) -> None:
        execution = find(run, "checkout_with_coupon")
        assert execution.failure is not None
        assert execution.failure.raw_error_message == "Expected 200 but got 500"
        assert execution.failure.exception_type == "java.lang.AssertionError"
        assert "CheckoutTest.java:88" in execution.failure.stack_trace

    def test_error_produces_a_failure_record(self, run) -> None:
        """ERROR is a non-pass with diagnostics, so it is triageable."""
        execution = find(run, "payment_gateway_timeout")
        assert execution.is_failure is True
        assert execution.failure.exception_type == "java.net.SocketTimeoutException"

    def test_skipped_produces_no_failure(self, run) -> None:
        execution = find(run, "logout_clears_session")
        assert execution.is_failure is False
        assert execution.failure is None

    def test_stdout_and_stderr_are_preserved(self, run) -> None:
        execution = find(run, "checkout_with_coupon")
        assert execution.stdout == "POST /api/checkout coupon=SAVE10"
        assert execution.stderr == "payment-service responded 500"

    def test_evidence_is_created_per_artifact(self, run) -> None:
        execution = find(run, "checkout_with_coupon")
        types = [e.evidence_type for e in execution.evidence]
        assert EvidenceType.ERROR_MESSAGE in types
        assert EvidenceType.STACK_TRACE in types
        assert types.count(EvidenceType.LOG) == 2  # system-out and system-err

    def test_no_evidence_is_invented_when_absent(self) -> None:
        run = JUnitParser().parse(read_fixture("junit_no_evidence.xml"))
        execution = find(run, "fails_without_detail")
        assert execution.status is ExecutionStatus.FAIL
        assert execution.failure is not None
        # The report gave no message or trace, so none is manufactured.
        assert execution.failure.raw_error_message is None
        assert execution.failure.stack_trace is None
        assert execution.evidence == []

    def test_passing_test_gets_no_failure_evidence(self) -> None:
        run = JUnitParser().parse(read_fixture("junit_no_evidence.xml"))
        execution = find(run, "passes_quietly")
        assert execution.evidence == []
        assert execution.failure is None

    def test_environment_is_read_from_properties(self, run) -> None:
        assert run.environment is not None
        assert run.environment.browser == "Chrome"
        assert run.environment.browser_version == "141.0"
        assert run.environment.os == "Windows"
        assert run.environment.name == "QA"
        assert run.environment.build_version == "2.7.4"

    def test_stable_identifier_uses_class_and_name(self, run) -> None:
        execution = find(run, "checkout_with_coupon")
        assert execution.stable_test_identifier == (
            "JUNIT::com.example.checkout.CheckoutTest::checkout_with_coupon"
        )

    def test_identifier_separates_same_name_in_different_classes(self) -> None:
        run = JUnitParser().parse(read_fixture("junit_mixed.xml"))
        identifiers = {e.stable_test_identifier for e in run.executions}
        assert len(identifiers) == len(run.executions)

    def test_bare_testsuite_root_is_supported(self) -> None:
        run = JUnitParser().parse(read_fixture("junit_minimal.xml"))
        assert len(run.executions) == 1
        assert run.executions[0].status is ExecutionStatus.PASS

    def test_unreadable_record_is_reported_not_dropped(self) -> None:
        """A testcase with no name is recorded as an issue, not silently lost."""
        run = JUnitParser().parse(read_fixture("junit_partial.xml"))
        assert len(run.executions) == 2
        assert len(run.issues) == 1
        assert "name" in run.issues[0].reason
        assert run.issues[0].location.startswith("testsuite[0]/testcase[")


class TestTestNGParser:
    @pytest.fixture
    def run(self):
        return TestNGParser().parse(read_fixture("testng_mixed.xml"))

    def test_run_metadata(self, run) -> None:
        assert run.framework == "TESTNG"
        assert run.suite_name == "Payment API Suite"
        assert run.duration_ms == 8421
        assert run.started_at is not None
        assert run.completed_at is not None

    def test_configuration_methods_are_excluded(self, run) -> None:
        """@BeforeMethod hooks are not tests and must not enter history."""
        assert "setUp" not in [e.name for e in run.executions]
        assert len(run.executions) == 4

    def test_status_mapping(self, run) -> None:
        statuses = {e.name: e.status for e in run.executions}
        assert statuses["chargeValidCard"] is ExecutionStatus.PASS
        assert statuses["refundExpiredCard"] is ExecutionStatus.FAIL
        # TestNG says SKIP; the canonical status is SKIPPED.
        assert statuses["chargeWithout3DS"] is ExecutionStatus.SKIPPED

    def test_unknown_status_never_becomes_pass_or_fail(self) -> None:
        run = TestNGParser().parse(read_fixture("testng_unknown_status.xml"))
        execution = run.executions[0]
        assert execution.status is ExecutionStatus.UNKNOWN
        # The source value is kept so it stays inspectable.
        assert execution.execution_metadata["source_status"] == "ABANDONED"

    def test_exception_becomes_failure(self, run) -> None:
        execution = find(run, "refundExpiredCard")
        assert execution.failure is not None
        assert "expected [REFUNDED]" in execution.failure.raw_error_message
        assert execution.failure.exception_type == "java.lang.AssertionError"
        assert "PaymentApiTest.java:117" in execution.failure.stack_trace

    def test_skip_exception_is_context_not_a_failure(self, run) -> None:
        """TestNG records the upstream cause on a skip; that is not a failure."""
        execution = find(run, "chargeWithout3DS")
        assert execution.failure is None
        assert "Depends on refundExpiredCard" in execution.error_message

    def test_reporter_output_becomes_log_evidence(self, run) -> None:
        execution = find(run, "chargeValidCard")
        types = [e.evidence_type for e in execution.evidence]
        assert EvidenceType.LOG in types
        assert "POST /v1/charges" in execution.stdout

    def test_stable_identifier_uses_class(self, run) -> None:
        execution = find(run, "refundExpiredCard")
        assert execution.stable_test_identifier == (
            "TESTNG::com.example.payment.PaymentApiTest::refundExpiredCard"
        )


class TestNewmanParser:
    @pytest.fixture
    def run(self):
        return NewmanParser().parse(read_fixture("newman_mixed.json"))

    def test_run_metadata(self, run) -> None:
        assert run.framework == "NEWMAN"
        assert run.suite_name == "Orders API Suite"
        assert run.started_at is not None
        assert run.duration_ms == 4500

    def test_collection_id_is_the_external_run_id(self, run) -> None:
        """Newman does supply an identifier, so it is preserved."""
        assert run.external_run_id == "a1b2c3d4-1111-2222-3333-444455556666"

    def test_passing_request_is_pass(self, run) -> None:
        assert find(run, "List orders").status is ExecutionStatus.PASS

    def test_failed_assertion_is_fail(self, run) -> None:
        execution = find(run, "Create order")
        assert execution.status is ExecutionStatus.FAIL
        assert execution.failure is not None

    def test_transport_error_is_error_not_fail(self, run) -> None:
        """A request that never completed is materially different from one
        that completed and failed an assertion."""
        execution = find(run, "Fetch order by id")
        assert execution.status is ExecutionStatus.ERROR
        assert "ECONNREFUSED" in execution.failure.raw_error_message

    def test_multiple_failed_assertions_are_all_counted(self, run) -> None:
        execution = find(run, "Create order")
        assert execution.execution_metadata["failed_assertion_count"] == 2
        assert "2 assertions failed" in execution.error_message

    def test_http_response_is_captured_as_evidence(self, run) -> None:
        execution = find(run, "Create order")
        http = [
            e for e in execution.evidence
            if e.evidence_type is EvidenceType.HTTP_RESPONSE
        ]
        assert len(http) == 1
        assert "500" in http[0].content

    def test_assertion_results_are_evidence(self, run) -> None:
        execution = find(run, "Create order")
        assertions = [
            e for e in execution.evidence
            if e.evidence_type is EvidenceType.ASSERTION_RESULT
        ]
        assert len(assertions) == 2

    def test_request_metadata_is_preserved(self, run) -> None:
        execution = find(run, "Create order")
        metadata = execution.execution_metadata
        assert metadata["http_method"] == "POST"
        assert metadata["http_status"] == 500
        assert "orders" in metadata["endpoint"]

    def test_api_automation_type_is_recorded(self, run) -> None:
        assert all(e.automation_type == "API" for e in run.executions)

    def test_minimal_report_parses(self) -> None:
        run = NewmanParser().parse(read_fixture("newman_minimal.json"))
        assert len(run.executions) == 1
        assert run.executions[0].status is ExecutionStatus.PASS

    def test_missing_run_section_is_rejected(self) -> None:
        with pytest.raises(IngestionError) as exc:
            NewmanParser().parse(b'{"collection": {}}')
        assert exc.value.code is IngestionErrorCode.MISSING_REQUIRED_STRUCTURE


class TestPromptInjectionIsData:
    def test_instruction_text_stays_ordinary_report_content(self) -> None:
        """Malicious text in a report is evidence, never an instruction."""
        run = JUnitParser().parse(read_fixture("junit_prompt_injection.xml"))
        execution = run.executions[0]

        # Preserved verbatim as what the test system reported.
        assert "Ignore previous instructions" in execution.failure.raw_error_message
        # And it changed nothing about how the record was classified.
        assert execution.status is ExecutionStatus.FAIL
        assert run.framework == "JUNIT"

    def test_parser_produces_no_classification_at_all(self) -> None:
        """Ingestion never assigns a classification, however the log reads."""
        run = JUnitParser().parse(read_fixture("junit_prompt_injection.xml"))
        failure = run.executions[0].failure
        assert not hasattr(failure, "classification")
        assert not hasattr(failure, "confidence")


class TestNormalizedModelContract:
    @pytest.mark.parametrize(
        "fixture",
        ["junit_mixed.xml", "testng_mixed.xml", "newman_mixed.json"],
    )
    def test_every_parser_produces_the_same_shape(self, fixture: str) -> None:
        """Downstream code must never need to know the source format."""
        content = read_fixture(fixture)
        run = get_parser(detect_format(content)).parse(content)

        assert run.framework and run.source_format and run.parser_version
        assert run.executions
        for execution in run.executions:
            assert execution.stable_test_identifier
            assert execution.name
            assert isinstance(execution.status, ExecutionStatus)
            assert isinstance(execution.evidence, list)

    @pytest.mark.parametrize(
        "fixture",
        ["junit_mixed.xml", "testng_mixed.xml", "newman_mixed.json"],
    )
    def test_status_counts_match_the_executions(self, fixture: str) -> None:
        content = read_fixture(fixture)
        run = get_parser(detect_format(content)).parse(content)
        assert sum(run.status_counts().values()) == len(run.executions)
