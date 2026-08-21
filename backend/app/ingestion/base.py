"""The parser contract and ingestion error vocabulary.

Adding a format means writing one Parser subclass and registering it. Nothing
downstream changes, because everything downstream consumes NormalizedTestRun
(docs/09_INGESTION_AND_PARSING.md sections 9, 38).

A parser reads and maps. It must never classify a failure, calculate
flakiness, call an LLM, or make any product decision
(docs/09_INGESTION_AND_PARSING.md sections 39, 40, 41).
"""

from __future__ import annotations

import enum
from abc import ABC, abstractmethod

from app.ingestion.normalized import NormalizedTestRun


class SourceFormat(str, enum.Enum):
    """Report formats the system can recognise.

    Recognising a format is not the same as supporting it: UNKNOWN is returned
    when detection cannot positively identify a format, and detection never
    guesses (docs/09_INGESTION_AND_PARSING.md section 8).
    """

    JUNIT_XML = "JUNIT_XML"
    TESTNG_XML = "TESTNG_XML"
    NEWMAN_JSON = "NEWMAN_JSON"
    UNKNOWN = "UNKNOWN"


class IngestionErrorCode(str, enum.Enum):
    """Why an ingestion attempt failed.

    Enumerated in docs/09_INGESTION_AND_PARSING.md section 29.
    """

    EMPTY_FILE = "EMPTY_FILE"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
    INVALID_XML = "INVALID_XML"
    INVALID_JSON = "INVALID_JSON"
    INVALID_ENCODING = "INVALID_ENCODING"
    CORRUPTED_FILE = "CORRUPTED_FILE"
    PARSER_ERROR = "PARSER_ERROR"
    MISSING_REQUIRED_STRUCTURE = "MISSING_REQUIRED_STRUCTURE"
    DUPLICATE_RUN = "DUPLICATE_RUN"
    STORAGE_ERROR = "STORAGE_ERROR"


class IngestionError(Exception):
    """An ingestion attempt that cannot proceed.

    Carries a controlled code so the API can report precisely what was wrong
    with the upload, rather than a generic failure.
    """

    def __init__(
        self,
        code: IngestionErrorCode,
        message: str,
        *,
        details: dict | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class Parser(ABC):
    """Converts one source format into the normalized representation."""

    #: The format this parser handles.
    source_format: SourceFormat
    #: Testing framework the format is associated with. Recorded on the run so
    #: provenance survives normalization.
    framework: str
    #: Bumped when this parser's mapping behaviour changes, so a persisted run
    #: stays interpretable (docs/09_INGESTION_AND_PARSING.md section 37).
    version: str

    @abstractmethod
    def parse(self, content: bytes, *, source_file_name: str | None = None) -> NormalizedTestRun:
        """Parse raw report bytes into a NormalizedTestRun.

        Raises IngestionError when the content cannot be parsed at all.
        Records per-record problems in ``issues`` when the report is only
        partly readable.
        """
        raise NotImplementedError


def decode_text(content: bytes) -> str:
    """Decode report bytes to text without silently corrupting them.

    UTF-8 first (with BOM tolerated), then UTF-16 for reports written by
    Windows tooling. If neither applies the file is rejected rather than
    force-decoded, because a mangled decode would change the meaning of the
    evidence (docs/09_INGESTION_AND_PARSING.md section 49).
    """
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return content.decode(encoding)
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise IngestionError(
        IngestionErrorCode.INVALID_ENCODING,
        "The file could not be decoded as UTF-8 or UTF-16 text.",
    )
