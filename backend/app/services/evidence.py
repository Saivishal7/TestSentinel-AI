"""Evidence retrieval.

Closes the gap Phase 11 recorded: the UI could count evidence but never read
it. This exposes the stored evidence records themselves — grouped by type
(docs/10_API_SPECIFICATION.md section 18) and individually (section 19).

WHAT THIS DOES NOT DO
---------------------
It does not synthesise content. An evidence row with no stored text and no
file reference is reported as having none, so the UI can say "not captured"
instead of rendering an empty panel that looks like empty output
(docs/11_FRONTEND_UI.md section 50).

ON ARTIFACT FILES
-----------------
`Evidence.file_reference` supports large artifacts held outside the row, but
no parser writes one today: JUnit/TestNG XML and the JSON report formats
carry inline text, not binaries. So `artifact_retrievable` is computed from
what is actually on disk rather than assumed from the column being set, and
retrieval refuses anything that does not resolve inside the storage root.

Reference: docs/10_API_SPECIFICATION.md sections 18, 19
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md section 37
"""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import Evidence
from app.db.models.enums import EvidenceType
from app.repositories import analytics as repo
from app.repositories.failures import get_failure
from app.schemas.analytics import (
    EvidenceGroup,
    EvidenceItem,
    FailureEvidenceResponse,
)

logger = get_logger(__name__)

#: Longest inline body returned in one response. Larger stored content is
#: truncated and flagged, never silently shortened — a trace that ends
#: mid-frame without saying so would be misread as the whole trace.
MAX_INLINE_CHARS = 64_000

#: The order docs/10 section 18 lists, so the most-used evidence comes first.
GROUP_ORDER: tuple[EvidenceType, ...] = (
    EvidenceType.ERROR_MESSAGE,
    EvidenceType.STACK_TRACE,
    EvidenceType.LOG,
    EvidenceType.SCREENSHOT,
    EvidenceType.HTTP_RESPONSE,
    EvidenceType.ASSERTION_RESULT,
    EvidenceType.LOCATOR_ERROR,
    EvidenceType.TIMEOUT,
    EvidenceType.ENVIRONMENT_METADATA,
    EvidenceType.TEST_METADATA,
    EvidenceType.EXECUTION_METADATA,
    EvidenceType.HISTORICAL_RESULT,
    EvidenceType.OTHER,
)

GROUP_LABELS: dict[EvidenceType, str] = {
    EvidenceType.ERROR_MESSAGE: "Error message",
    EvidenceType.STACK_TRACE: "Stack trace",
    EvidenceType.LOG: "Logs",
    EvidenceType.SCREENSHOT: "Screenshot",
    EvidenceType.HTTP_RESPONSE: "HTTP response",
    EvidenceType.ASSERTION_RESULT: "Assertion result",
    EvidenceType.LOCATOR_ERROR: "Locator error",
    EvidenceType.TIMEOUT: "Timeout",
    EvidenceType.ENVIRONMENT_METADATA: "Environment metadata",
    EvidenceType.TEST_METADATA: "Test metadata",
    EvidenceType.EXECUTION_METADATA: "Execution metadata",
    EvidenceType.HISTORICAL_RESULT: "Historical result",
    EvidenceType.OTHER: "Other",
}


def _storage_root() -> Path:
    return Path(get_settings().artifact_storage_dir).resolve()


def artifact_is_retrievable(reference: str | None) -> bool:
    """Whether a referenced artifact really exists and is safely reachable.

    Answered from the filesystem, not from the column: a reference that
    points outside the storage root, or at a file that is not there, is not
    retrievable, and saying otherwise would promise the UI an artifact it
    could never show.
    """
    if not reference:
        return False
    try:
        candidate = (_storage_root() / reference).resolve()
    except (OSError, ValueError):
        return False
    if not candidate.is_relative_to(_storage_root()):
        # A tampered or malformed reference. Refused, and logged without
        # echoing the path back to the caller.
        logger.warning("Evidence artifact reference resolved outside storage root")
        return False
    return candidate.is_file()


class EvidenceService:
    """Reads stored evidence. It never writes, and never interprets."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def for_failure(self, failure_id: uuid.UUID) -> FailureEvidenceResponse:
        """All evidence attached to one failure, grouped by type."""
        failure = get_failure(self._session, failure_id)
        if failure is None:
            raise NotFoundError(
                "The failure does not exist.", code="FAILURE_NOT_FOUND"
            )

        records = repo.evidence_for_failure(self._session, failure_id)
        items_by_type: dict[EvidenceType, list[EvidenceItem]] = {}
        for record in records:
            items_by_type.setdefault(record.evidence_type, []).append(
                _serialize(record)
            )

        # Documented order first, then anything else, so a new evidence type
        # still appears rather than being dropped.
        ordered = [kind for kind in GROUP_ORDER if kind in items_by_type]
        ordered += [kind for kind in items_by_type if kind not in GROUP_ORDER]

        return FailureEvidenceResponse(
            failure_id=failure_id,
            total=len(records),
            groups=[
                EvidenceGroup(
                    evidence_type=kind.value,
                    label=GROUP_LABELS.get(kind, kind.value.replace("_", " ").title()),
                    items=items_by_type[kind],
                )
                for kind in ordered
            ],
        )

    def get(self, evidence_id: uuid.UUID) -> EvidenceItem:
        """One evidence record, with its stored content where there is any."""
        record = repo.get_evidence(self._session, evidence_id)
        if record is None:
            raise NotFoundError(
                "The evidence record does not exist.", code="EVIDENCE_NOT_FOUND"
            )
        return _serialize(record)


def _serialize(record: Evidence) -> EvidenceItem:
    """Turn a stored row into a response item without inventing anything."""
    content = record.content
    truncated = False
    if content is not None and len(content) > MAX_INLINE_CHARS:
        content = content[:MAX_INLINE_CHARS]
        truncated = True

    return EvidenceItem(
        id=record.id,
        evidence_type=record.evidence_type.value,
        source=record.source,
        is_available=record.is_available,
        has_content=bool(record.content),
        content=content,
        content_truncated=truncated,
        content_size_bytes=record.content_size_bytes,
        mime_type=record.mime_type,
        has_file_reference=record.file_reference is not None,
        artifact_retrievable=artifact_is_retrievable(record.file_reference),
        collected_at=record.created_at,
    )


__all__ = [
    "GROUP_LABELS",
    "GROUP_ORDER",
    "MAX_INLINE_CHARS",
    "EvidenceService",
    "artifact_is_retrievable",
]
