"""TestNG XML parser.

Handles ``testng-results.xml``, which TestNG writes in its own schema - not
JUnit's, despite both being XML:

    <testng-results total="" passed="" failed="" skipped="">
      <suite name="" duration-ms="" started-at="" finished-at="">
        <test name="" duration-ms="" started-at="" finished-at="">
          <class name="">
            <test-method status="PASS|FAIL|SKIP" signature="" name=""
                         is-config="true|false" duration-ms=""
                         started-at="" finished-at="" description="">
              <exception class="">
                <message><![CDATA[...]]></message>
                <full-stacktrace><![CDATA[...]]></full-stacktrace>
              </exception>
              <reporter-output><line><![CDATA[...]]></line></reporter-output>
            </test-method>
          </class>
        </test>
      </suite>
    </testng-results>

Configuration methods (``is-config="true"`` - @BeforeMethod and friends) are
not tests, and are skipped so they never enter execution history or distort
later flakiness.

Reference: docs/09_INGESTION_AND_PARSING.md sections 11, 15, 17, 18, 34
"""

from __future__ import annotations

from datetime import datetime
from xml.etree.ElementTree import Element

from app.db.models.enums import EvidenceType, ExecutionStatus
from app.ingestion.base import Parser, SourceFormat
from app.ingestion.normalized import (
    NormalizedEvidence,
    NormalizedExecution,
    NormalizedFailure,
    NormalizedTestRun,
    ParseIssue,
)
from app.ingestion.xml_support import (
    attr_or_none,
    local_name,
    parse_xml,
    text_or_none,
)

#: TestNG's status vocabulary, mapped onto the canonical statuses. Anything
#: outside this table becomes UNKNOWN - never PASS or FAIL
#: (docs/09_INGESTION_AND_PARSING.md section 15).
_STATUS_MAP = {
    "PASS": ExecutionStatus.PASS,
    "FAIL": ExecutionStatus.FAIL,
    "SKIP": ExecutionStatus.SKIPPED,
}


def _parse_testng_timestamp(value: str | None) -> datetime | None:
    """Parse a TestNG ``started-at`` / ``finished-at`` timestamp."""
    if not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    # TestNG has historically emitted this non-ISO shape.
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _duration_ms(value: str | None) -> int | None:
    """TestNG reports durations already in milliseconds."""
    if value is None:
        return None
    try:
        millis = int(float(value.strip()))
    except (TypeError, ValueError):
        return None
    return millis if millis >= 0 else None


class TestNGParser(Parser):
    """Parses testng-results.xml."""

    source_format = SourceFormat.TESTNG_XML
    framework = "TESTNG"
    version = "1.0"

    def parse(
        self, content: bytes, *, source_file_name: str | None = None
    ) -> NormalizedTestRun:
        root = parse_xml(content)

        run = NormalizedTestRun(
            framework=self.framework,
            source_format=self.source_format.value,
            parser_version=self.version,
            name=source_file_name,
        )

        suites = [e for e in root.iter() if local_name(e.tag) == "suite"]
        for suite_index, suite in enumerate(suites):
            if run.suite_name is None:
                run.suite_name = attr_or_none(suite, "name")
            if run.started_at is None:
                run.started_at = _parse_testng_timestamp(
                    attr_or_none(suite, "started-at")
                )
            if run.completed_at is None:
                run.completed_at = _parse_testng_timestamp(
                    attr_or_none(suite, "finished-at")
                )
            if run.duration_ms is None:
                run.duration_ms = _duration_ms(attr_or_none(suite, "duration-ms"))

            for class_element in suite.iter():
                if local_name(class_element.tag) != "class":
                    continue
                class_name = attr_or_none(class_element, "name")

                for method_index, method in enumerate(class_element):
                    if local_name(method.tag) != "test-method":
                        continue
                    location = (
                        f"suite[{suite_index}]/class[{class_name}]"
                        f"/test-method[{method_index}]"
                    )
                    try:
                        execution = self._parse_method(method, class_name)
                    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
                        run.issues.append(
                            ParseIssue(location=location, reason=str(exc))
                        )
                        continue
                    if execution is not None:
                        run.executions.append(execution)

        return run

    # -- internals -------------------------------------------------------

    def _stable_identifier(self, class_name: str | None, name: str) -> str:
        return f"{self.framework}::{class_name or ''}::{name}"

    def _parse_method(
        self, method: Element, class_name: str | None
    ) -> NormalizedExecution | None:
        # Configuration methods are lifecycle hooks, not tests.
        if (attr_or_none(method, "is-config") or "").lower() == "true":
            return None

        name = attr_or_none(method, "name")
        if name is None:
            raise ValueError("test-method has no name attribute")

        raw_status = (attr_or_none(method, "status") or "").upper()
        status = _STATUS_MAP.get(raw_status, ExecutionStatus.UNKNOWN)

        started_at = _parse_testng_timestamp(attr_or_none(method, "started-at"))
        execution = NormalizedExecution(
            stable_test_identifier=self._stable_identifier(class_name, name),
            name=name,
            status=status,
            test_class=class_name,
            test_method=name,
            started_at=started_at,
            completed_at=_parse_testng_timestamp(attr_or_none(method, "finished-at")),
            duration_ms=_duration_ms(attr_or_none(method, "duration-ms")),
            execution_metadata=self._method_metadata(method, raw_status),
        )

        exception = self._find_child(method, "exception")
        if exception is not None:
            message = text_or_none(self._find_child(exception, "message"))
            stack_trace = text_or_none(
                self._find_child(exception, "full-stacktrace")
            )
            execution.error_message = message
            execution.stack_trace = stack_trace
            # An exception on a skipped method is context, not a failure:
            # TestNG records the upstream cause of the skip there.
            if status in (ExecutionStatus.FAIL, ExecutionStatus.ERROR):
                execution.failure = NormalizedFailure(
                    raw_error_message=message,
                    exception_type=attr_or_none(exception, "class"),
                    stack_trace=stack_trace,
                    failure_timestamp=started_at,
                )

        reporter_lines = self._reporter_output(method)
        execution.evidence = self._collect_evidence(
            message=execution.error_message,
            stack_trace=execution.stack_trace,
            reporter_output=reporter_lines,
        )
        if reporter_lines:
            execution.stdout = reporter_lines
        return execution

    def _find_child(self, parent: Element, tag: str) -> Element | None:
        for child in parent:
            if local_name(child.tag) == tag:
                return child
        return None

    def _reporter_output(self, method: Element) -> str | None:
        block = self._find_child(method, "reporter-output")
        if block is None:
            return None
        lines = [
            text for line in block
            if local_name(line.tag) == "line" and (text := text_or_none(line))
        ]
        return "\n".join(lines) if lines else None

    def _method_metadata(
        self, method: Element, raw_status: str
    ) -> dict[str, str] | None:
        metadata: dict[str, str] = {}
        for attribute in ("signature", "description", "data-provider"):
            value = attr_or_none(method, attribute)
            if value:
                metadata[attribute] = value
        # Keep the source status verbatim, so an unrecognised value stays
        # inspectable rather than being lost behind UNKNOWN.
        if raw_status and raw_status not in _STATUS_MAP:
            metadata["source_status"] = raw_status
        return metadata or None

    def _collect_evidence(
        self,
        *,
        message: str | None,
        stack_trace: str | None,
        reporter_output: str | None,
    ) -> list[NormalizedEvidence]:
        evidence: list[NormalizedEvidence] = []
        if message:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.ERROR_MESSAGE,
                    source="test-method/exception/message",
                    content=message,
                )
            )
        if stack_trace:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.STACK_TRACE,
                    source="test-method/exception/full-stacktrace",
                    content=stack_trace,
                )
            )
        if reporter_output:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.LOG,
                    source="test-method/reporter-output",
                    content=reporter_output,
                )
            )
        return evidence
