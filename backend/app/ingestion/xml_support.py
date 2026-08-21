"""Safe XML parsing for untrusted report uploads.

Uploaded reports are untrusted input (docs/16_CLAUDE_DEVELOPMENT_RULES.md
section 48). Two XML-specific attacks matter here:

* XXE - a DTD declaring an external entity that reads a local file or opens a
  network connection.
* Entity expansion ("billion laughs") - nested internal entities that expand a
  few hundred bytes into gigabytes of memory.

The standard library refuses to resolve *external* entities, but it does
expand *internal* ones. Rather than adding a dependency, this module rejects
any document carrying a DTD at all. JUnit, TestNG and Newman reports never
legitimately need one, so nothing valid is lost and both attack classes are
removed together.

Parsing is otherwise done by the standard library, which never executes
anything from the document.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree

from app.ingestion.base import IngestionError, IngestionErrorCode

#: A DOCTYPE declaration anywhere in the prolog. Case-insensitive because XML
#: keywords are, and tolerant of whitespace between `<!` and `DOCTYPE`.
_DOCTYPE_PATTERN = re.compile(rb"<!\s*DOCTYPE", re.IGNORECASE)


def parse_xml(content: bytes) -> ElementTree.Element:
    """Parse report bytes into an XML element tree.

    Raises IngestionError for a DTD, for malformed XML, or for an empty
    document. Never raises a bare parser exception at the caller.
    """
    if _DOCTYPE_PATTERN.search(content):
        raise IngestionError(
            IngestionErrorCode.CORRUPTED_FILE,
            "The XML declares a document type (DTD), which is not accepted in "
            "uploaded test reports.",
            details={
                "reason": (
                    "DTDs allow external entity and entity-expansion attacks. "
                    "Test report formats do not require one."
                )
            },
        )

    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise IngestionError(
            IngestionErrorCode.INVALID_XML,
            "The file is not well-formed XML.",
            details={"parser_message": str(exc)},
        ) from exc

    if root is None:  # pragma: no cover - fromstring raises instead
        raise IngestionError(
            IngestionErrorCode.INVALID_XML, "The XML document is empty."
        )
    return root


def local_name(tag: str) -> str:
    """Strip an XML namespace from a tag name.

    Some tools emit namespaced JUnit XML. Matching on the local name keeps
    detection and parsing working for both namespaced and plain documents.
    """
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def text_or_none(element: ElementTree.Element | None) -> str | None:
    """Return an element's text, or None when there is nothing meaningful.

    Whitespace-only text becomes None rather than an empty string, so absent
    evidence stays absent instead of becoming a blank artifact.
    """
    if element is None or element.text is None:
        return None
    stripped = element.text.strip()
    return stripped or None


def attr_or_none(element: ElementTree.Element, name: str) -> str | None:
    """Return an attribute value, or None when absent or blank."""
    value = element.get(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def duration_to_ms(value: str | None) -> int | None:
    """Convert a seconds-valued duration attribute to milliseconds.

    JUnit and TestNG both express durations as seconds in a string attribute.
    An unparseable or negative value yields None rather than a wrong number.
    """
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except (TypeError, ValueError):
        return None
    if seconds < 0:
        return None
    return int(round(seconds * 1000))
