"""Format detection and parser selection.

Detection reads the document's actual structure. The filename extension is a
hint at most: ``.xml`` is not necessarily JUnit and ``.json`` is not
necessarily Newman, and a Selenium suite has no format of its own at all
(docs/09_INGESTION_AND_PARSING.md sections 3, 8;
 docs/16_CLAUDE_DEVELOPMENT_RULES.md sections 33, 34).

When the structure does not positively identify a supported format the result
is UNKNOWN. Detection never falls back to a "most likely" parser, because
parsing a report with the wrong parser would silently produce wrong test
history.
"""

from __future__ import annotations

import json

from app.ingestion.base import (
    IngestionError,
    IngestionErrorCode,
    Parser,
    SourceFormat,
    decode_text,
)
from app.ingestion.parsers.junit import JUnitParser
from app.ingestion.parsers.newman import NewmanParser
from app.ingestion.parsers.testng import TestNGParser
from app.ingestion.xml_support import local_name, parse_xml

#: Every implemented parser, keyed by the format it handles.
#:
#: UFT is intentionally absent. docs/01_PROBLEM_STATEMENT.md lists UFT as an
#: in-scope source, but no real UFT/ALM export exists to verify a parser
#: against, and docs/09_INGESTION_AND_PARSING.md section 24 forbids reporting
#: successful ingestion for a format that is not genuinely supported. A UFT
#: parser is added here once a real sample is available.
_PARSERS: dict[SourceFormat, Parser] = {
    SourceFormat.JUNIT_XML: JUnitParser(),
    SourceFormat.TESTNG_XML: TestNGParser(),
    SourceFormat.NEWMAN_JSON: NewmanParser(),
}

#: File extensions the upload endpoint accepts. Extension alone never
#: determines the parser (docs/09_INGESTION_AND_PARSING.md section 4).
SUPPORTED_EXTENSIONS = (".xml", ".json")


def supported_formats() -> list[SourceFormat]:
    """Formats that have a working, verified parser."""
    return sorted(_PARSERS, key=lambda fmt: fmt.value)


def detect_format(content: bytes) -> SourceFormat:
    """Identify the report format from its content.

    Returns UNKNOWN rather than guessing.
    """
    stripped = content.lstrip()
    if not stripped:
        raise IngestionError(
            IngestionErrorCode.EMPTY_FILE, "The uploaded file is empty."
        )

    if stripped[:1] in (b"<", b"\xef") or stripped[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return _detect_xml(content)
    if stripped[:1] in (b"{", b"["):
        return _detect_json(content)

    # Fall back to trying both, since a BOM or leading whitespace can hide the
    # first meaningful character.
    try:
        return _detect_xml(content)
    except IngestionError:
        return _detect_json(content)


def _detect_xml(content: bytes) -> SourceFormat:
    """Distinguish JUnit from TestNG by root element."""
    root = parse_xml(content)
    root_name = local_name(root.tag)

    if root_name == "testng-results":
        return SourceFormat.TESTNG_XML
    if root_name in ("testsuites", "testsuite"):
        return SourceFormat.JUNIT_XML
    return SourceFormat.UNKNOWN


def _detect_json(content: bytes) -> SourceFormat:
    """Identify Newman by its documented top-level structure."""
    try:
        document = json.loads(decode_text(content))
    except json.JSONDecodeError as exc:
        raise IngestionError(
            IngestionErrorCode.INVALID_JSON,
            "The file is not valid JSON.",
            details={"parser_message": str(exc)},
        ) from exc

    if not isinstance(document, dict):
        return SourceFormat.UNKNOWN

    run_block = document.get("run")
    # Newman is identified by a `run` object holding `executions`. Requiring
    # both avoids matching unrelated JSON that happens to have a `run` key.
    if isinstance(run_block, dict) and isinstance(run_block.get("executions"), list):
        return SourceFormat.NEWMAN_JSON
    return SourceFormat.UNKNOWN


def get_parser(source_format: SourceFormat) -> Parser:
    """Return the parser for a detected format.

    Raises IngestionError for a format with no implemented parser, so an
    unsupported upload is reported as unsupported rather than half-processed.
    """
    parser = _PARSERS.get(source_format)
    if parser is None:
        raise IngestionError(
            IngestionErrorCode.UNSUPPORTED_FORMAT,
            "The uploaded file format is not supported.",
            details={
                "detected_format": source_format.value,
                "supported_formats": [fmt.value for fmt in supported_formats()],
            },
        )
    return parser
