"""Newman (Postman) JSON parser.

Handles the output of ``newman run <collection> --reporters json``:

    {
      "collection": {"info": {"name": "...", "_postman_id": "..."}},
      "run": {
        "stats":      {"requests": {...}, "assertions": {"total":, "failed":}},
        "timings":    {"started": <epoch ms>, "completed": <epoch ms>},
        "executions": [
          {
            "id": "...",
            "item":     {"id": "...", "name": "Get user"},
            "request":  {"method": "GET", "url": {...}},
            "response": {"code": 200, "status": "OK", "responseTime": 42},
            "assertions": [
              {"assertion": "Status is 200",
               "error": {"name": "AssertionError", "message": "...",
                         "stack": "..."}}
            ]
          }
        ],
        "failures": [...]
      }
    }

An API test's outcome lives in its assertions: a request that returned a
response but failed an assertion is a FAIL. A request that never completed
(connection refused, DNS failure, timeout) has no response and an error on the
execution itself - that is an ERROR, which is a materially different thing and
is mapped as such rather than being flattened into FAIL.

Reference: docs/09_INGESTION_AND_PARSING.md sections 11, 15, 23, 26
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from app.db.models.enums import EvidenceType, ExecutionStatus
from app.ingestion.base import (
    IngestionError,
    IngestionErrorCode,
    Parser,
    SourceFormat,
    decode_text,
)
from app.ingestion.normalized import (
    NormalizedEvidence,
    NormalizedExecution,
    NormalizedFailure,
    NormalizedTestRun,
    ParseIssue,
)


def _epoch_ms_to_datetime(value: Any) -> datetime | None:
    """Convert Newman's epoch-milliseconds timing to a datetime."""
    if not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _url_to_text(url: Any) -> str | None:
    """Render Newman's URL, which may be a string or a structured object."""
    if isinstance(url, str):
        return url or None
    if not isinstance(url, dict):
        return None
    raw = url.get("raw")
    if isinstance(raw, str) and raw:
        return raw
    host = url.get("host")
    path = url.get("path")
    host_text = ".".join(host) if isinstance(host, list) else (host or "")
    path_text = "/".join(str(p) for p in path) if isinstance(path, list) else (path or "")
    combined = f"{host_text}/{path_text}".strip("/")
    return combined or None


class NewmanParser(Parser):
    """Parses Newman JSON reports."""

    source_format = SourceFormat.NEWMAN_JSON
    framework = "NEWMAN"
    version = "1.0"

    def parse(
        self, content: bytes, *, source_file_name: str | None = None
    ) -> NormalizedTestRun:
        try:
            document = json.loads(decode_text(content))
        except json.JSONDecodeError as exc:
            raise IngestionError(
                IngestionErrorCode.INVALID_JSON,
                "The file is not valid JSON.",
                details={"parser_message": str(exc)},
            ) from exc

        if not isinstance(document, dict):
            raise IngestionError(
                IngestionErrorCode.MISSING_REQUIRED_STRUCTURE,
                "A Newman report must be a JSON object.",
            )

        run_block = document.get("run")
        if not isinstance(run_block, dict):
            raise IngestionError(
                IngestionErrorCode.MISSING_REQUIRED_STRUCTURE,
                "The Newman report has no 'run' section.",
            )

        collection = document.get("collection")
        collection_info = (
            collection.get("info") if isinstance(collection, dict) else None
        ) or {}
        collection_name = (
            collection_info.get("name") if isinstance(collection_info, dict) else None
        )

        timings = run_block.get("timings") or {}
        run = NormalizedTestRun(
            framework=self.framework,
            source_format=self.source_format.value,
            parser_version=self.version,
            name=collection_name or source_file_name,
            suite_name=collection_name,
            external_run_id=(
                collection_info.get("_postman_id")
                if isinstance(collection_info, dict)
                else None
            ),
            started_at=_epoch_ms_to_datetime(timings.get("started")),
            completed_at=_epoch_ms_to_datetime(timings.get("completed")),
        )
        if run.started_at and run.completed_at:
            run.duration_ms = int(
                (run.completed_at - run.started_at).total_seconds() * 1000
            )

        executions = run_block.get("executions")
        if not isinstance(executions, list):
            raise IngestionError(
                IngestionErrorCode.MISSING_REQUIRED_STRUCTURE,
                "The Newman report has no 'run.executions' array.",
            )

        for index, entry in enumerate(executions):
            try:
                execution = self._parse_execution(entry, collection_name)
            except Exception as exc:  # noqa: BLE001 - recorded, not hidden
                run.issues.append(
                    ParseIssue(location=f"run.executions[{index}]", reason=str(exc))
                )
                continue
            run.executions.append(execution)

        return run

    # -- internals -------------------------------------------------------

    def _stable_identifier(self, collection_name: str | None, name: str) -> str:
        return f"{self.framework}::{collection_name or ''}::{name}"

    def _parse_execution(
        self, entry: Any, collection_name: str | None
    ) -> NormalizedExecution:
        if not isinstance(entry, dict):
            raise ValueError("execution entry is not an object")

        item = entry.get("item") or {}
        name = item.get("name") if isinstance(item, dict) else None
        if not name:
            raise ValueError("execution has no item.name")

        request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        response = (
            entry.get("response") if isinstance(entry.get("response"), dict) else None
        )
        assertions = entry.get("assertions")
        assertions = assertions if isinstance(assertions, list) else []

        # A request-level error means the call never completed.
        transport_error = entry.get("requestError") or entry.get("error")
        failed_assertions = [
            a for a in assertions if isinstance(a, dict) and a.get("error")
        ]

        if transport_error:
            status = ExecutionStatus.ERROR
        elif failed_assertions:
            status = ExecutionStatus.FAIL
        elif response is None:
            # No response and no explicit error: the outcome is genuinely
            # unclear, so it is not claimed to be a pass.
            status = ExecutionStatus.UNKNOWN
        else:
            status = ExecutionStatus.PASS

        execution = NormalizedExecution(
            stable_test_identifier=self._stable_identifier(collection_name, name),
            name=name,
            status=status,
            test_method=name,
            automation_type="API",
            duration_ms=(
                int(response["responseTime"])
                if response and isinstance(response.get("responseTime"), (int, float))
                else None
            ),
            external_execution_id=entry.get("id") if isinstance(entry.get("id"), str) else None,
            execution_metadata=self._execution_metadata(request, response, assertions),
        )

        message, exception_type, stack = self._describe_problem(
            transport_error, failed_assertions
        )
        execution.error_message = message
        execution.stack_trace = stack

        if execution.is_failure:
            execution.failure = NormalizedFailure(
                raw_error_message=message,
                exception_type=exception_type,
                stack_trace=stack,
            )

        execution.evidence = self._collect_evidence(
            message=message,
            stack=stack,
            request=request,
            response=response,
            failed_assertions=failed_assertions,
        )
        return execution

    def _describe_problem(
        self, transport_error: Any, failed_assertions: list[dict]
    ) -> tuple[str | None, str | None, str | None]:
        """Extract the error message, type and stack, if any exist."""
        if isinstance(transport_error, dict):
            return (
                transport_error.get("message"),
                transport_error.get("name") or transport_error.get("code"),
                transport_error.get("stack"),
            )
        if failed_assertions:
            first = failed_assertions[0].get("error") or {}
            # Name every failed assertion, not just the first, so the message
            # reflects the whole picture.
            names = [
                a.get("assertion")
                for a in failed_assertions
                if isinstance(a.get("assertion"), str)
            ]
            message = first.get("message")
            if len(names) > 1 and message:
                message = f"{message} ({len(names)} assertions failed)"
            return message, first.get("name"), first.get("stack")
        return None, None, None

    def _execution_metadata(
        self, request: dict, response: dict | None, assertions: list
    ) -> dict[str, Any] | None:
        metadata: dict[str, Any] = {}
        if method := request.get("method"):
            metadata["http_method"] = method
        if url := _url_to_text(request.get("url")):
            metadata["endpoint"] = url
        if response:
            if isinstance(response.get("code"), int):
                metadata["http_status"] = response["code"]
            if isinstance(response.get("status"), str):
                metadata["http_status_text"] = response["status"]
        if assertions:
            metadata["assertion_count"] = len(assertions)
            metadata["failed_assertion_count"] = sum(
                1 for a in assertions if isinstance(a, dict) and a.get("error")
            )
        return metadata or None

    def _collect_evidence(
        self,
        *,
        message: str | None,
        stack: str | None,
        request: dict,
        response: dict | None,
        failed_assertions: list[dict],
    ) -> list[NormalizedEvidence]:
        evidence: list[NormalizedEvidence] = []
        if message:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.ERROR_MESSAGE,
                    source="run.executions[].assertions[].error.message",
                    content=message,
                )
            )
        if stack:
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.STACK_TRACE,
                    source="run.executions[].assertions[].error.stack",
                    content=stack,
                )
            )
        if response is not None:
            # The HTTP response is direct evidence for an API failure.
            summary = {
                "code": response.get("code"),
                "status": response.get("status"),
                "responseTime": response.get("responseTime"),
                "method": request.get("method"),
                "url": _url_to_text(request.get("url")),
            }
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.HTTP_RESPONSE,
                    source="run.executions[].response",
                    content=json.dumps(
                        {k: v for k, v in summary.items() if v is not None}
                    ),
                    mime_type="application/json",
                )
            )
        for assertion in failed_assertions:
            name = assertion.get("assertion")
            error = assertion.get("error") or {}
            if not isinstance(name, str):
                continue
            evidence.append(
                NormalizedEvidence(
                    evidence_type=EvidenceType.ASSERTION_RESULT,
                    source="run.executions[].assertions[]",
                    content=name,
                    metadata={
                        key: value
                        for key, value in (
                            ("message", error.get("message")),
                            ("expected", error.get("expected")),
                            ("actual", error.get("actual")),
                        )
                        if value is not None
                    }
                    or None,
                )
            )
        return evidence
