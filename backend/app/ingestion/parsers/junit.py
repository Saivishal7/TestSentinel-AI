"""JUnit-compatible XML parser.

Handles the Ant/Maven-Surefire XML schema that most JVM, Python and
JavaScript runners emit, and which is the usual output format for
Selenium suites. The document is either a ``<testsuites>`` wrapper or a bare
``<testsuite>``:

    <testsuites>
      <testsuite name="..." tests="" failures="" errors="" skipped=""
                 time="" timestamp="" hostname="">
        <properties><property name="" value=""/></properties>
        <testcase name="" classname="" time="" file="" line="">
          <failure message="" type="">stack trace text</failure>
          <error   message="" type="">stack trace text</error>
          <skipped message=""/>
          <system-out>...</system-out>
          <system-err>...</system-err>
        </testcase>
      </testsuite>
    </testsuites>

This is the framework's *report* format, not "the Selenium format" - Selenium
itself defines no result schema, so a Selenium suite is ingested through
whichever report its surrounding framework writes
(docs/16_CLAUDE_DEVELOPMENT_RULES.md section 34).

Reference: docs/09_INGESTION_AND_PARSING.md sections 11, 15, 17, 18, 25, 34
"""

from __future__ import annotations

from datetime import datetime
from xml.etree.ElementTree import Element

from app.db.models.enums import EvidenceType, ExecutionStatus
from app.ingestion.base import Parser, SourceFormat
from app.ingestion.normalized import (
    NormalizedEnvironment,
    NormalizedEvidence,
    NormalizedExecution,
    NormalizedFailure,
    NormalizedTestRun,
    ParseIssue,
)
from app.ingestion.xml_support import (
    attr_or_none,
    duration_to_ms,
    local_name,
    parse_xml,
    text_or_none,
)

#: Property names some runners use to describe the environment. Only these
#: known keys are mapped onto environment fields; anything else is kept as
#: opaque configuration metadata rather than guessed at.
_ENVIRONMENT_PROPERTY_KEYS = {
    "browser": "browser",
    "browser.name": "browser",
    "browsername": "browser",
    "browser.version": "browser_version",
    "browserversion": "browser_version",
    "os": "os",
    "os.name": "os",
    "platform": "os",
    "os.version": "os_version",
    "osversion": "os_version",
    "environment": "name",
    "env": "name",
    "environment.type": "environment_type",
    "app.version": "application_version",
    "application.version": "application_version",
    "build": "build_version",
    "build.version": "build_version",
    "build.number": "build_version",
}


def _parse_timestamp(value: str | None) -> datetime | None:
    """Parse a JUnit ``timestamp`` attribute (ISO 8601)."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        # A timestamp we cannot read is left absent rather than invented.
        return None


class JUnitParser(Parser):
    """Parses JUnit-compatible XML."""

    source_format = SourceFormat.JUNIT_XML
    framework = "JUNIT"
    version = "1.0"

    def parse(
        self, content: bytes, *, source_file_name: str | None = None
    ) -> NormalizedTestRun:
        root = parse_xml(content)
        suites = self._collect_suites(root)

        run = NormalizedTestRun(
            framework=self.framework,
            source_format=self.source_format.value,
            parser_version=self.version,
            name=source_file_name,
        )

        # A report may hold several <testsuite> elements. The run takes its
        # name and timing from the first that supplies them; every suite's
        # cases are ingested.
        environment = NormalizedEnvironment()
        properties: dict[str, str] = {}

        for suite_index, suite in enumerate(suites):
            if run.suite_name is None:
                run.suite_name = attr_or_none(suite, "name")
            if run.started_at is None:
                run.started_at = _parse_timestamp(attr_or_none(suite, "timestamp"))
            if run.duration_ms is None:
                run.duration_ms = duration_to_ms(attr_or_none(suite, "time"))

            properties.update(self._collect_properties(suite))
            self._apply_properties(environment, properties)

            for case_index, case in enumerate(suite):
                if local_name(case.tag) != "testcase":
                    continue
                location = f"testsuite[{suite_index}]/testcase[{case_index}]"
                try:
                    execution = self._parse_case(
                        case, suite, run.suite_name, len(run.executions)
                    )
                except Exception as exc:  # noqa: BLE001 - recorded, not hidden
                    run.issues.append(ParseIssue(location=location, reason=str(exc)))
                    continue
                if execution is not None:
                    run.executions.append(execution)

        if properties:
            environment.configuration_metadata = properties
        if not environment.is_empty():
            run.environment = environment

        return run

    # -- internals -------------------------------------------------------

    def _collect_suites(self, root: Element) -> list[Element]:
        """Return every <testsuite>, whether wrapped or standalone."""
        name = local_name(root.tag)
        if name == "testsuite":
            return [root]
        # <testsuites> may nest suites more than one level deep.
        return [
            element
            for element in root.iter()
            if local_name(element.tag) == "testsuite"
        ]

    def _collect_properties(self, suite: Element) -> dict[str, str]:
        properties: dict[str, str] = {}
        for element in suite:
            if local_name(element.tag) != "properties":
                continue
            for prop in element:
                if local_name(prop.tag) != "property":
                    continue
                key = attr_or_none(prop, "name")
                value = attr_or_none(prop, "value")
                if key and value:
                    properties[key] = value
        return properties

    def _apply_properties(
        self, environment: NormalizedEnvironment, properties: dict[str, str]
    ) -> None:
        """Map only recognised property names onto environment fields."""
        for key, value in properties.items():
            field_name = _ENVIRONMENT_PROPERTY_KEYS.get(key.strip().lower())
            if field_name and getattr(environment, field_name) is None:
                setattr(environment, field_name, value)

    def _stable_identifier(
        self, suite_name: str | None, classname: str | None, name: str
    ) -> str:
        """Build the identity that ties this test to its history.

        Uses the strongest information the format offers: framework, then
        class (the fully-qualified test location), then the test name. Suite
        name is the fallback when no classname is present, so two identically
        named tests in different suites stay distinct
        (docs/09_INGESTION_AND_PARSING.md section 13).
        """
        scope = classname or suite_name or ""
        return f"{self.framework}::{scope}::{name}"

    def _parse_case(
        self,
        case: Element,
        suite: Element,
        suite_name: str | None,
        sequence_index: int,
    ) -> NormalizedExecution | None:
        name = attr_or_none(case, "name")
        if name is None:
            raise ValueError("testcase has no name attribute")

        classname = attr_or_none(case, "classname")
        status = ExecutionStatus.PASS
        failure_element: Element | None = None
        skip_message: str | None = None

        for child in case:
            child_name = local_name(child.tag)
            if child_name == "failure":
                status = ExecutionStatus.FAIL
                failure_element = child
            elif child_name == "error":
                status = ExecutionStatus.ERROR
                failure_element = child
            elif child_name == "skipped":
                status = ExecutionStatus.SKIPPED
                skip_message = attr_or_none(child, "message")

        stdout = self._child_text(case, "system-out")
        stderr = self._child_text(case, "system-err")

        execution = NormalizedExecution(
            stable_test_identifier=self._stable_identifier(suite_name, classname, name),
            name=name,
            status=status,
            test_class=classname,
            test_method=name,
            test_path=attr_or_none(case, "file"),
            started_at=_parse_timestamp(attr_or_none(suite, "timestamp")),
            duration_ms=duration_to_ms(attr_or_none(case, "time")),
            stdout=stdout,
            stderr=stderr,
            execution_metadata=self._case_metadata(case, skip_message),
        )

        if failure_element is not None:
            message = attr_or_none(failure_element, "message")
            details = text_or_none(failure_element)
            execution.error_message = message
            execution.stack_trace = details
            execution.failure = NormalizedFailure(
                raw_error_message=message,
                exception_type=attr_or_none(failure_element, "type"),
                stack_trace=details,
            )

        execution.evidence = self._collect_evidence(
            message=execution.error_message,
            stack_trace=execution.stack_trace,
            stdout=stdout,
            stderr=stderr,
        )
        return execution

    def _child_text(self, case: Element, tag: str) -> str | None:
        for child in case:
            if local_name(child.tag) == tag:
                return text_or_none(child)
        return None

    def _case_metadata(
        self, case: Element, skip_message: str | None
    ) -> dict[str, str] | None:
        metadata: dict[str, str] = {}
        for attribute in ("line", "group", "assertions"):
            value = attr_or_none(case, attribute)
            if value:
                metadata[attribute] = value
        if skip_message:
            metadata["skip_message"] = skip_message
        return metadata or None

    def _collect_evidence(
        self,
        *,
        message: str | None,
        stack_trace: str | None,
        stdout: str | None,
        stderr: str | None,
    ) -> list[NormalizedEvidence]:
        """One evidence record per artifact that actually exists."""
        evidence: list[NormalizedEvidence] = []
        if message:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.ERROR_MESSAGE,
                    source="testcase/failure/@message",
                    content=message,
                )
            )
        if stack_trace:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.STACK_TRACE,
                    source="testcase/failure/text()",
                    content=stack_trace,
                )
            )
        if stdout:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.LOG,
                    source="testcase/system-out",
                    content=stdout,
                )
            )
        if stderr:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.LOG,
                    source="testcase/system-err",
                    content=stderr,
                )
            )
        return evidence
