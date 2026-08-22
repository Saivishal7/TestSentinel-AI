"""Text normalization for failure signatures.

Turning a raw error message into a stable *pattern* is the whole problem: two
runs of the same broken thing produce text that differs in timestamps, ids and
durations, and a signature that changed with them would never recur.

THE RULE
--------
Mask what varies between runs of the same failure. Keep what distinguishes
genuinely different failures.

Applied in that order, and only to the free-text pattern:

* volatile tokens - timestamps, UUIDs, hex ids and addresses, IPs and ports,
  durations, session/thread/request ids, absolute paths, query strings, source
  line numbers - are replaced with a fixed placeholder;
* **standalone numeric literals** are then masked too, because a bare number in
  a message is almost always a record id, a count or an offset that differs per
  run ("order 12345"). Numbers that carry meaning - an HTTP status, the two
  sides of an assertion - are extracted into their own signature fields
  *before* this step, so masking here does not lose them.

Nothing here lowercases or stems: the same framework emits consistent wording,
and case-folding would merge identifiers that differ only by case.

The original artifact is never modified. Normalization produces a derived
pattern; the raw message stays on the Failure
(docs/06_DATA_MODEL.md section 35).

Reference: docs/05_SYSTEM_ARCHITECTURE.md section 19
           docs/06_DATA_MODEL.md section 13
           docs/09_INGESTION_AND_PARSING.md section 34
"""

from __future__ import annotations

import re

#: Longest normalized pattern retained. A runaway message must not produce an
#: unbounded signature field; the full text remains on the Failure.
MAX_PATTERN_LENGTH = 1000

#: Ordered volatile-token rules. Order matters: the more specific pattern must
#: run first, or a general rule will consume part of a specific one.
_VOLATILE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    # ISO-8601 timestamps, with or without zone.
    (
        re.compile(
            r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?"
            r"(?:Z|[+-]\d{2}:?\d{2})?"
        ),
        "<TIMESTAMP>",
    ),
    # UUIDs in any case.
    (
        re.compile(
            r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
            r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
        ),
        "<UUID>",
    ),
    # Memory addresses and Java identity hashes.
    (re.compile(r"0x[0-9a-fA-F]+"), "<ADDR>"),
    (re.compile(r"@[0-9a-fA-F]{4,}\b"), "@<HASH>"),
    # Long hex runs: request ids, digests, correlation tokens.
    (re.compile(r"\b[0-9a-fA-F]{16,}\b"), "<HEX>"),
    # IPv4, optionally with a port.
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<IP>"),
    # Durations. Masked before bare numbers so the unit is consumed with the
    # value: "timed out after 30001ms" and "after 30002ms" are one pattern.
    (
        re.compile(
            r"\b\d+(?:\.\d+)?\s?"
            r"(?:ms|milliseconds?|s|secs?|seconds?|m|mins?|minutes?|h|hours?)\b",
            re.IGNORECASE,
        ),
        "<DURATION>",
    ),
    # Correlation-style identifiers announced by their own key.
    (
        re.compile(
            r"\b(?:session|thread|pid|request|correlation|trace|span|job|build)"
            r"[-_ ]?(?:id)?\s*[=:]\s*\S+",
            re.IGNORECASE,
        ),
        "<ID>",
    ),
    (re.compile(r"\bthread-\d+\b", re.IGNORECASE), "<ID>"),
    # Source locations: keep the file, drop the line number, which moves with
    # unrelated edits.
    (
        re.compile(r"([\w./\\-]+\.(?:java|py|js|jsx|ts|tsx|rb|cs|go|kt|php)):\d+"),
        r"\1:<LINE>",
    ),
    # Absolute paths into user or temp space.
    (re.compile(r"[A-Za-z]:\\Users\\[^\s'\")]+"), "<PATH>"),
    (re.compile(r"/(?:tmp|var/folders|home/[^/\s]+)/[^\s'\")]+"), "<PATH>"),
    # Query strings: the path is the pattern, the values are not.
    (re.compile(r"\?[^\s'\")]+"), "?<QUERY>"),
)

#: Bare numeric literals, masked last. Runs only after every rule above, so
#: durations, addresses and versions have already been consumed.
_STANDALONE_NUMBER = re.compile(r"(?<![\w.<])\d+(?:\.\d+)?(?![\w.>])")

_WHITESPACE = re.compile(r"\s+")


def mask_volatile(text: str) -> str:
    """Replace run-specific tokens with fixed placeholders.

    Does not touch bare numbers - see :func:`normalize_pattern`, which applies
    that step after the semantic fields have been extracted.
    """
    for pattern, replacement in _VOLATILE_RULES:
        text = pattern.sub(replacement, text)
    return text


def collapse_whitespace(text: str) -> str:
    """Reduce every run of whitespace to a single space and trim."""
    return _WHITESPACE.sub(" ", text).strip()


def normalize_pattern(text: str | None) -> str | None:
    """Produce the stable free-text pattern for a message.

    Returns ``None`` for absent or empty input rather than an empty string:
    a failure with no message must be distinguishable from one whose message
    normalized to nothing.
    """
    if not text or not text.strip():
        return None

    masked = mask_volatile(text)
    masked = _STANDALONE_NUMBER.sub("<NUM>", masked)
    normalized = collapse_whitespace(masked)
    if not normalized:
        return None
    return normalized[:MAX_PATTERN_LENGTH]


def normalize_semantic(text: str | None) -> str | None:
    """Normalize a field whose numbers carry meaning.

    Volatile tokens are masked, bare numbers are kept. Used for the assertion
    pattern, where "expected 200 but got 500" and "expected 200 but got 404"
    describe different failures and must not collapse together.
    """
    if not text or not text.strip():
        return None
    normalized = collapse_whitespace(mask_volatile(text))
    return normalized[:MAX_PATTERN_LENGTH] or None
