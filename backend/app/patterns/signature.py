"""Deterministic failure-signature extraction.

Turns one Failure into the normalized characteristics that identify its
pattern, plus a stable key over them. Same normalized failure in, same key
out - always, with no randomness and no model call.

WHAT THE KEY IS BUILT FROM
--------------------------
The attributes docs/06_DATA_MODEL.md section 13.2 lists, extracted from the
failure's own artifacts:

    exception_type · normalized_error_pattern · http_status · endpoint
    application_component · locator · assertion_pattern · timeout_pattern
    stack_frames

Extraction runs **before** the free-text pattern is number-masked, so a status
code or an assertion's two sides survive in their own field while the same
digits are masked out of the prose. That is what lets "order 12345" and
"order 67890" share a signature while "got 500" and "got 404" do not.

WHAT IS DELIBERATELY EXCLUDED
-----------------------------
* **The test case.** A signature must span tests - the documented view shows
  one signature with 31 occurrences across 14 tests
  (docs/03_FEATURE_SPECIFICATION.md section 13.3). Including the test would
  make that impossible.
* **The environment.** Section 13.2 lists ``environment_indicators`` as a
  descriptive field, not part of identity. The same failure in QA and Staging
  is one recurring pattern; keeping environments out of the key is what makes
  that visible, and the per-environment breakdown stays available as a derived
  aggregate.
* **The framework and source format.** Section 13.2 lists no such field. Two
  frameworks reporting the same normalized failure describe the same pattern.

A signature is a normalized similarity pattern. It is never a confirmed root
cause (section 13.3).

Reference: docs/02_REQUIREMENTS.md FR-026
           docs/05_SYSTEM_ARCHITECTURE.md section 19
           docs/06_DATA_MODEL.md section 13
           docs/13_TESTING_AND_ACCEPTANCE.md section 40
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.patterns.normalization import (
    collapse_whitespace,
    mask_volatile,
    normalize_pattern,
    normalize_semantic,
)

#: Version of this extraction methodology. Stored on the signature so a key
#: produced by an older rule set stays identifiable if the rules change.
SIGNATURE_VERSION = "1.0"

#: Field separator for the hashed key. Same convention as the Phase 4
#: environment key: a byte that cannot appear in normalized text.
_FIELD_SEPARATOR = "\x1f"

#: Stack frames retained. The top frames identify where the failure surfaced;
#: deeper frames are mostly framework plumbing that varies between versions.
STACK_FRAME_DEPTH = 3

# --- extraction patterns ---------------------------------------------------

_HTTP_STATUS_PATTERNS = (
    re.compile(r"\bHTTP[/ ]?(\d{3})\b", re.IGNORECASE),
    re.compile(r"\bstatus(?:[ _]?code)?\s*[:=]?\s*(\d{3})\b", re.IGNORECASE),
    re.compile(r"\bresponded with\s+(\d{3})\b", re.IGNORECASE),
    re.compile(r"\breturned\s+(\d{3})\b", re.IGNORECASE),
)

_ENDPOINT_PATTERN = re.compile(
    r"(?:https?://[^\s/]+)?(/[A-Za-z0-9_\-./{}]*)", re.IGNORECASE
)

#: Path segments that are clearly identifiers rather than route structure.
_ID_SEGMENT = re.compile(r"^(?:\d+|[0-9a-fA-F-]{8,})$")

_LOCATOR_PATTERNS = (
    re.compile(r"\bBy\.\w+\(\s*[\"']([^\"']+)[\"']\s*\)"),
    re.compile(r"\b(?:css|xpath|selector|locator)\s*[=:]\s*[\"']?([^\s\"',)]+)"),
    re.compile(r"(//[A-Za-z0-9_\[\]@='\"./*-]{3,})"),
    re.compile(r"(?:element|locator)[^\n]*?([#.][A-Za-z][\w-]{2,})"),
)

_ASSERTION_PATTERN = re.compile(
    r"(expect(?:ed)?\b.{0,200}?\b(?:but|actual|instead|got)\b.{0,200})",
    re.IGNORECASE | re.DOTALL,
)

_TIMEOUT_MARKERS = re.compile(
    r"\b(?:timed?\s?out|timeout(?:exception)?|deadline exceeded)\b", re.IGNORECASE
)
_TIMEOUT_PHRASE = re.compile(
    r"([^.\n]*\b(?:timed?\s?out|timeout(?:exception)?|deadline exceeded)\b"
    r"[^.\n]*)",
    re.IGNORECASE,
)

#: Stack frame shapes for the languages the supported parsers emit.
_JAVA_FRAME = re.compile(r"^\s*at\s+([\w$.]+)\.([\w$<>]+)\(", re.MULTILINE)
_PYTHON_FRAME = re.compile(
    r'^\s*File\s+"([^"]+)",\s+line\s+\d+,\s+in\s+(\S+)', re.MULTILINE
)
_JS_FRAME = re.compile(r"^\s*at\s+([\w$.<>]+)\s+\(", re.MULTILINE)

_EXCEPTION_IN_MESSAGE = re.compile(
    r"^\s*([A-Za-z_][\w.$]*(?:Exception|Error|Failure|Fault))\b"
)


@dataclass(frozen=True, slots=True)
class SignatureFields:
    """The normalized characteristics that identify a failure pattern.

    Frozen: a signature is a statement about a failure that has already been
    recorded. Every field may be absent - a failure with no message and no
    stack trace still yields a valid, if uninformative, signature.
    """

    signature_key: str
    exception_type: str | None = None
    normalized_error_pattern: str | None = None
    http_status: int | None = None
    endpoint: str | None = None
    application_component: str | None = None
    locator: str | None = None
    assertion_pattern: str | None = None
    timeout_pattern: str | None = None
    stack_frames: tuple[str, ...] = ()

    @property
    def is_informative(self) -> bool:
        """Whether anything beyond an empty pattern was recovered.

        A failure with no artifacts at all produces a signature that groups
        only other equally empty failures. Callers may want to say so rather
        than present it as a meaningful recurring pattern.
        """
        return any(
            (
                self.exception_type,
                self.normalized_error_pattern,
                self.http_status,
                self.endpoint,
                self.application_component,
                self.locator,
                self.assertion_pattern,
                self.timeout_pattern,
                self.stack_frames,
            )
        )

    def descriptor(self) -> str:
        """A short human-readable label for this pattern.

        Used to name a cluster. Descriptive only - it never asserts a cause.

        The error excerpt is appended whenever the structured attributes alone
        would be too thin to tell two patterns apart. Without it, two
        genuinely different AssertionError patterns both end up labelled
        "AssertionError", which is accurate but useless in a cluster list.
        """
        parts: list[str] = []
        if self.exception_type:
            parts.append(self.exception_type.rsplit(".", 1)[-1])
        if self.http_status:
            parts.append(f"HTTP {self.http_status}")
        if self.timeout_pattern:
            parts.append("timeout")
        if self.endpoint:
            parts.append(self.endpoint)
        if self.application_component:
            parts.append(self.application_component.rsplit(".", 1)[-1])

        if len(parts) < 2 and self.normalized_error_pattern:
            parts.append(self.normalized_error_pattern[:80])
        return " | ".join(parts) if parts else "Unclassified failure pattern"


def extract_signature(
    *,
    exception_type: str | None,
    error_message: str | None,
    normalized_error_message: str | None = None,
    stack_trace: str | None = None,
) -> SignatureFields:
    """Derive the signature of one failure from its artifacts.

    Pure: no database, no configuration, no clock. The same inputs always
    produce the same key, which is what makes recurrence detectable at all.
    """
    # Semantic extraction runs against the raw text, before number masking,
    # so meaningful digits are captured into their own fields first.
    source = error_message or normalized_error_message or ""
    masked_source = mask_volatile(source)

    resolved_exception = _resolve_exception_type(exception_type, source)
    http_status = _extract_http_status(source)
    endpoint = _extract_endpoint(masked_source)
    locator = _extract_locator(masked_source)
    assertion = _extract_assertion(source)
    timeout = _extract_timeout(source)
    frames = _extract_stack_frames(stack_trace)
    component = frames[0].rsplit(".", 1)[0] if frames else None

    pattern = normalize_pattern(
        error_message or normalized_error_message
    )

    fields = {
        "exception_type": resolved_exception,
        "normalized_error_pattern": pattern,
        "http_status": http_status,
        "endpoint": endpoint,
        "application_component": component,
        "locator": locator,
        "assertion_pattern": assertion,
        "timeout_pattern": timeout,
        "stack_frames": frames,
    }
    return SignatureFields(signature_key=_build_key(fields), **fields)


def _build_key(fields: dict) -> str:
    """Hash the normalized characteristics into a stable identifier.

    Every component is rendered explicitly, including absent ones, so that a
    missing endpoint and an empty endpoint cannot collide, and so that adding
    a field later changes keys visibly rather than silently.
    """
    parts = [
        SIGNATURE_VERSION,
        fields["exception_type"] or "",
        fields["normalized_error_pattern"] or "",
        str(fields["http_status"]) if fields["http_status"] is not None else "",
        fields["endpoint"] or "",
        fields["application_component"] or "",
        fields["locator"] or "",
        fields["assertion_pattern"] or "",
        fields["timeout_pattern"] or "",
        "\x1e".join(fields["stack_frames"]),
    ]
    joined = _FIELD_SEPARATOR.join(parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _resolve_exception_type(
    exception_type: str | None, message: str
) -> str | None:
    """Prefer what the parser extracted; fall back to a leading type name."""
    if exception_type and exception_type.strip():
        return exception_type.strip()[:500]
    match = _EXCEPTION_IN_MESSAGE.match(message or "")
    return match.group(1)[:500] if match else None


def _extract_http_status(message: str) -> int | None:
    """The HTTP status the message reports, if any.

    Captured into its own field before number masking, so a 500 and a 404
    remain different patterns while incidental digits do not.
    """
    for pattern in _HTTP_STATUS_PATTERNS:
        match = pattern.search(message or "")
        if match:
            status = int(match.group(1))
            if 100 <= status <= 599:
                return status
    return None


def _extract_endpoint(message: str) -> str | None:
    """The request path, with identifier segments generalised.

    ``/orders/12345/items`` and ``/orders/67890/items`` are the same route and
    therefore the same pattern.
    """
    match = _ENDPOINT_PATTERN.search(message or "")
    if not match:
        return None
    path = match.group(1)
    if path in ("/", "") or len(path) < 2:
        return None

    segments = []
    for segment in path.split("/"):
        if not segment:
            continue
        segments.append("{id}" if _ID_SEGMENT.match(segment) else segment)
    normalized = "/" + "/".join(segments)
    return normalized[:1000]


def _extract_locator(message: str) -> str | None:
    """A UI selector named in the message, if one is recognisable."""
    for pattern in _LOCATOR_PATTERNS:
        match = pattern.search(message or "")
        if match:
            locator = collapse_whitespace(match.group(1))
            if locator:
                return locator[:1000]
    return None


def _extract_assertion(message: str) -> str | None:
    """The expected/actual clause, with its values preserved.

    Values are kept because they distinguish genuinely different failures;
    only volatile tokens are masked (see ``normalize_semantic``).
    """
    match = _ASSERTION_PATTERN.search(message or "")
    if not match:
        return None
    return normalize_semantic(match.group(1))


def _extract_timeout(message: str) -> str | None:
    """The timeout clause, with the duration masked.

    The duration is exactly the part that varies between runs of the same
    timeout, so masking it is what lets the pattern recur.
    """
    if not _TIMEOUT_MARKERS.search(message or ""):
        return None
    match = _TIMEOUT_PHRASE.search(message or "")
    if not match:
        return "timeout"
    return normalize_pattern(match.group(1)) or "timeout"


def _extract_stack_frames(stack_trace: str | None) -> tuple[str, ...]:
    """The top frames, as ``qualified.name`` strings without line numbers.

    Line numbers are dropped deliberately: they move whenever unrelated code
    above them changes, and a signature that shifted with them would never
    recur across releases.
    """
    if not stack_trace or not stack_trace.strip():
        return ()

    frames: list[str] = []

    for match in _JAVA_FRAME.finditer(stack_trace):
        frames.append(f"{match.group(1)}.{match.group(2)}")
        if len(frames) >= STACK_FRAME_DEPTH:
            return tuple(frames)

    if not frames:
        for match in _PYTHON_FRAME.finditer(stack_trace):
            module = match.group(1).replace("\\", "/").rsplit("/", 1)[-1]
            frames.append(f"{module}.{match.group(2)}")
            if len(frames) >= STACK_FRAME_DEPTH:
                return tuple(frames)

    if not frames:
        for match in _JS_FRAME.finditer(stack_trace):
            frames.append(match.group(1))
            if len(frames) >= STACK_FRAME_DEPTH:
                return tuple(frames)

    return tuple(frames)
