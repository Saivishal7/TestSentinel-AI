"""Storage for uploaded source artifacts.

The uploaded report is kept so a run always remains traceable to the exact
bytes it came from (docs/09_INGESTION_AND_PARSING.md sections 36, 50).

Path safety is structural rather than defensive: the stored filename is a
generated UUID plus a whitelisted extension, and the caller's filename is
never used to build a path. There is therefore no string for an attacker to
put ``../`` into (docs/14_DEPLOYMENT_AND_CONFIGURATION.md section 37).

Files are written and read as bytes. Nothing here executes an artifact.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import get_logger
from app.ingestion.base import IngestionError, IngestionErrorCode

logger = get_logger(__name__)

#: Subdirectory for ingested report files.
_TEST_RESULTS_DIR = "test-results"

#: Extensions permitted on a stored artifact. Anything else is stored with no
#: extension at all rather than with a caller-supplied one.
_ALLOWED_EXTENSIONS = {".xml", ".json"}


def _storage_root() -> Path:
    return Path(get_settings().artifact_storage_dir).resolve()


def safe_extension(file_name: str | None) -> str:
    """Return a whitelisted extension for a caller-supplied filename.

    Never returns anything not on the allow-list, so a name like
    ``report.xml.exe`` or ``../../x.sh`` cannot influence what is written.
    """
    if not file_name:
        return ""
    suffix = Path(file_name).suffix.lower()
    return suffix if suffix in _ALLOWED_EXTENSIONS else ""


def store_source_file(content: bytes, *, original_file_name: str | None) -> str:
    """Persist the uploaded report and return its storage reference.

    The reference is relative to the configured storage root, so moving the
    root does not invalidate stored rows. It is an internal value and is not
    exposed through the API.
    """
    artifact_id = uuid.uuid4().hex
    relative = Path(_TEST_RESULTS_DIR) / f"{artifact_id}{safe_extension(original_file_name)}"
    destination = _storage_root() / relative

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    except OSError as exc:
        logger.error("Failed to store uploaded artifact: %s", exc)
        raise IngestionError(
            IngestionErrorCode.STORAGE_ERROR,
            "The uploaded file could not be stored.",
        ) from exc

    # Confirm the write landed inside the storage root. Belt-and-braces given
    # the generated name, but cheap and it makes the guarantee explicit.
    resolved = destination.resolve()
    if not resolved.is_relative_to(_storage_root()):  # pragma: no cover - unreachable
        raise IngestionError(
            IngestionErrorCode.STORAGE_ERROR,
            "The uploaded file could not be stored safely.",
        )

    return relative.as_posix()


def read_source_file(reference: str) -> bytes:
    """Read a stored artifact by its reference.

    The reference is validated to stay inside the storage root, so a value
    tampered with in the database cannot be used to read an arbitrary file.
    """
    candidate = (_storage_root() / reference).resolve()
    if not candidate.is_relative_to(_storage_root()):
        raise IngestionError(
            IngestionErrorCode.STORAGE_ERROR,
            "The artifact reference is outside the storage root.",
        )
    try:
        return candidate.read_bytes()
    except OSError as exc:
        raise IngestionError(
            IngestionErrorCode.STORAGE_ERROR, "The stored artifact could not be read."
        ) from exc
