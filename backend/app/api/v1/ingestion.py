"""Test-result ingestion endpoint.

Synchronous: the response describes what was actually persisted, so the API
never claims completion before ingestion has completed
(docs/10_API_SPECIFICATION.md section 12).

The route validates its inputs and delegates. All parsing, normalization and
persistence live in the ingestion service - no parser logic here.

Reference: docs/10_API_SPECIFICATION.md sections 11, 12
           docs/09_INGESTION_AND_PARSING.md sections 5, 6
"""

from __future__ import annotations

from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status

from app.api.v1.deps import DbSession
from app.core.errors import AppError
from app.ingestion.base import IngestionError, IngestionErrorCode
from app.ingestion.detection import SUPPORTED_EXTENSIONS
from app.schemas.common import DataResponse
from app.schemas.ingestion import IngestionSummary
from app.services.ingestion import IngestionService

router = APIRouter(prefix="/test-runs", tags=["ingestion"])

#: Ingestion problems that are the caller's fault (a bad file) rather than a
#: server fault, mapped onto the HTTP status that says so.
_CLIENT_ERROR_CODES = {
    IngestionErrorCode.EMPTY_FILE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    IngestionErrorCode.FILE_TOO_LARGE: status.HTTP_413_CONTENT_TOO_LARGE,
    IngestionErrorCode.UNSUPPORTED_FORMAT: status.HTTP_422_UNPROCESSABLE_CONTENT,
    IngestionErrorCode.INVALID_XML: status.HTTP_422_UNPROCESSABLE_CONTENT,
    IngestionErrorCode.INVALID_JSON: status.HTTP_422_UNPROCESSABLE_CONTENT,
    IngestionErrorCode.INVALID_ENCODING: status.HTTP_422_UNPROCESSABLE_CONTENT,
    IngestionErrorCode.CORRUPTED_FILE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    IngestionErrorCode.MISSING_REQUIRED_STRUCTURE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    IngestionErrorCode.PARSER_ERROR: status.HTTP_422_UNPROCESSABLE_CONTENT,
    # A duplicate is a conflict with existing state, not malformed input.
    IngestionErrorCode.DUPLICATE_RUN: status.HTTP_409_CONFLICT,
}


def sanitize_upload_name(raw_name: str | None) -> str | None:
    """Reduce a client-supplied filename to a bare, displayable name.

    The name is only ever stored as metadata and echoed back - it never builds
    a filesystem path. Directory components are stripped anyway, so a value
    like ``../../etc/passwd`` cannot survive even as a stored string
    (docs/16_CLAUDE_DEVELOPMENT_RULES.md section 48).
    """
    if not raw_name:
        return None
    # Strip both separator styles: the client's OS may differ from the server's.
    name = PureWindowsPath(PurePosixPath(raw_name).name).name
    name = name.strip().replace("\x00", "")
    if not name or name in (".", ".."):
        return None
    return name[:500]


@router.post(
    "/ingest",
    response_model=DataResponse[IngestionSummary],
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a test-result file",
    responses={
        409: {"description": "This run has already been ingested."},
        413: {"description": "The file exceeds the configured size limit."},
        422: {"description": "The file is empty, malformed or unsupported."},
    },
)
async def ingest_test_run(
    session: DbSession,
    file: Annotated[UploadFile, File(description="A supported test-result file.")],
    run_name: Annotated[
        str | None,
        Form(max_length=500, description="Optional label for this run."),
    ] = None,
):
    """Ingest a report and return what was persisted.

    The uploaded file is treated as untrusted data throughout: it is parsed,
    never executed, and its contents are never interpreted as instructions.
    """
    source_file_name = sanitize_upload_name(file.filename)

    if source_file_name and not source_file_name.lower().endswith(
        SUPPORTED_EXTENSIONS
    ):
        # An early, cheap rejection. The authoritative check is content-based
        # format detection inside the service - extension is only a hint
        # (docs/09_INGESTION_AND_PARSING.md section 4).
        raise AppError(
            "The file type is not supported. Upload an XML or JSON test report.",
            code=IngestionErrorCode.UNSUPPORTED_FORMAT.value,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details={"supported_extensions": list(SUPPORTED_EXTENSIONS)},
        )

    content = await file.read()

    try:
        result = IngestionService(session).ingest(
            content,
            source_file_name=source_file_name,
            run_name=run_name.strip() if run_name and run_name.strip() else None,
        )
    except IngestionError as exc:
        raise AppError(
            exc.message,
            code=exc.code.value,
            status_code=_CLIENT_ERROR_CODES.get(
                exc.code, status.HTTP_500_INTERNAL_SERVER_ERROR
            ),
            details=exc.details,
        ) from exc

    session.commit()

    run = result.run
    return {
        "data": IngestionSummary(
            run_id=run.id,
            status=run.ingestion_status,
            run_status=run.status,
            framework=run.framework,
            source_format=run.source_format,
            suite_name=run.suite.name if run.suite else None,
            run_name=run.name,
            total_tests=run.total_tests,
            passed=run.passed_tests,
            failed=run.failed_tests,
            skipped=run.skipped_tests,
            parsed_records=result.parsed_count,
            failed_to_parse_records=result.failed_to_parse_count,
            failures_ready_for_analysis=result.failures_ready_for_analysis,
            issues=result.issues,
        )
    }
