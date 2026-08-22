"""Composing a defect draft from what the system actually recorded.

WHY THIS IS DETERMINISTIC
-------------------------
docs/12 section 14 allows the AI to author the draft narrative. It is not
used to do so here, and the reason is section 15: a draft must state that
reproduction steps were not captured rather than invent a plausible sequence,
and a second free-form generation step is precisely where such an invention
would enter.

The AI's contribution is already present and already validated - Phase 7
produced ``summary`` and ``explanation`` on the AIAnalysis, checked against
the evidence that existed (docs/07 sections 43, 49). This module quotes those
conclusions, attributes them to the AI, and composes everything else from
persisted rows. Every sentence is therefore traceable to a record, and the
composition is reproducible and testable.

THE FABRICATION RULE, MADE STRUCTURAL
-------------------------------------
Every field is built by a function that reads one source and returns ``None``
when that source is absent. Nothing substitutes a default. Where the draft
must say something, it says the information was not captured - it never says
what the information would have been (docs/12 sections 15, 18, 19, 20).

In particular:

* reproduction steps are never synthesised from a test name;
* an expected result is emitted only when an assertion actually recorded one;
* screenshots are referenced only when a screenshot row exists and is
  available;
* historical and flakiness context appear only when those records exist.

Reference: docs/12_JIRA INTEGRATION.md sections 13-24, 46
           docs/16_CLAUDE_DEVELOPMENT_RULES.md sections 19, 20, 21
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.db.models import Evidence, EvidenceType

#: Wording used wherever the evidence did not capture a field. Stating the
#: absence is required; filling it in is forbidden (docs/12 section 15).
NOT_CAPTURED = "Not available from the captured test evidence."

#: Longest stack trace carried into the draft. The complete trace always
#: remains on the Failure in TestSentinel AI (docs/12 section 24).
MAX_STACK_TRACE_CHARS = 4000

#: Longest single log excerpt carried into the draft (docs/12 section 23).
MAX_LOG_CHARS = 2000

#: How many log evidence items are excerpted.
MAX_LOG_ITEMS = 3

#: Longest generated summary line. Jira summaries are single-line fields.
MAX_SUMMARY_CHARS = 240


@dataclass(frozen=True, slots=True)
class DraftSources:
    """Everything the composer is allowed to read.

    Assembled by the service from persisted rows. The composer performs no
    queries, which is what makes it a pure function of recorded state.
    """

    failure: Any
    execution: Any
    test_case: Any
    test_run: Any
    environment: Any | None
    analysis: Any | None
    recommendation: Any | None
    human_review: Any | None
    signature: Any | None
    cluster: Any | None
    flakiness: Any | None
    evidence: list[Evidence] = field(default_factory=list)
    previous_failure_count: int = 0


@dataclass(frozen=True, slots=True)
class ComposedDraft:
    """The draft field values, before persistence."""

    title: str
    summary: str
    description: str
    environment: str | None
    test_name: str | None
    expected_result: str | None
    actual_result: str | None
    steps_to_reproduce: str | None
    error_message: str | None
    stack_trace: str | None
    logs_reference: str | None
    screenshot_references: list[dict[str, Any]]
    evidence_references: list[dict[str, Any]]
    historical_context: str | None

    def as_snapshot(self) -> dict[str, Any]:
        """The composed values, kept so human edits stay distinguishable.

        docs/12 section 48 requires the final human-approved version to be
        distinguishable from the original generated content.
        """
        return {
            "title": self.title,
            "summary": self.summary,
            "description": self.description,
            "environment": self.environment,
            "expected_result": self.expected_result,
            "actual_result": self.actual_result,
            "steps_to_reproduce": self.steps_to_reproduce,
        }


def compose_draft(sources: DraftSources) -> ComposedDraft:
    """Build the draft. Pure: no database, no clock, no model call."""
    summary = _summary(sources)
    return ComposedDraft(
        title=summary,
        summary=summary,
        description=_description(sources),
        environment=_environment(sources),
        test_name=_test_name(sources),
        expected_result=_expected_result(sources),
        actual_result=_actual_result(sources),
        # Never synthesised. Absent unless a source captured real steps, and
        # no supported report format captures them today.
        steps_to_reproduce=None,
        error_message=_clean(sources.failure.raw_error_message),
        stack_trace=_truncate(
            _clean(sources.failure.stack_trace), MAX_STACK_TRACE_CHARS
        ),
        logs_reference=_log_excerpt(sources),
        screenshot_references=_screenshot_references(sources),
        evidence_references=_evidence_references(sources),
        historical_context=_historical_context(sources),
    )


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def _summary(sources: DraftSources) -> str:
    """A concise, evidence-derived one-liner.

    Built from what the failure actually reported - the test, and the
    normalized error or exception. It never characterises severity or asserts
    a cause the evidence does not carry (docs/12 section 16).
    """
    test_name = _test_name(sources) or "Automated test"
    detail = _first_line(
        sources.failure.normalized_error_message
        or sources.failure.raw_error_message
    )
    if not detail and sources.failure.exception_type:
        detail = sources.failure.exception_type

    text = f"{test_name} failed" if not detail else f"{test_name} failed: {detail}"
    return _truncate(text, MAX_SUMMARY_CHARS) or f"{test_name} failed"


# ---------------------------------------------------------------------------
# Description
# ---------------------------------------------------------------------------


def _description(sources: DraftSources) -> str:
    """The structured description a developer who did not run the test reads.

    Sections follow docs/12 section 17. A section is omitted when it has no
    evidence behind it, except the ones whose absence is itself information -
    reproduction steps and expected result - which say so explicitly.

    The AI assessment is a clearly labelled section so a reader can tell an
    evidence-backed observation from a model's interpretation
    (docs/16 section 21).
    """
    parts: list[str] = []

    # States only what is true at composition time. A draft is not reviewed
    # when it is generated, and claiming otherwise would put a false
    # assurance into the defect report itself.
    parts.append(
        "This defect draft was prepared by TestSentinel AI from a failed "
        "automated test execution. It requires human review and explicit "
        "approval before it is submitted to Jira."
    )

    parts.append(f"Observed Behavior:\n{_actual_result(sources) or NOT_CAPTURED}")

    expected = _expected_result(sources)
    parts.append(f"Expected Behavior:\n{expected or NOT_CAPTURED}")

    parts.append(
        "Steps to Reproduce:\n"
        "Not captured in the source test evidence. The failure was produced "
        "by the automated execution referenced below."
    )

    test_block = _test_block(sources)
    if test_block:
        parts.append(f"Test:\n{test_block}")

    run_block = _run_block(sources)
    if run_block:
        parts.append(f"Test Run:\n{run_block}")

    environment = _environment(sources)
    parts.append(f"Environment:\n{environment or NOT_CAPTURED}")

    # The error text and trace themselves, not just a list of which artifacts
    # exist. Without this the developer reading the Jira issue would have to
    # open TestSentinel AI to see what actually went wrong
    # (docs/12 sections 13, 24).
    error_block = _error_block(sources)
    if error_block:
        parts.append(f"Error Detail:\n{error_block}")

    evidence_block = _evidence_block(sources)
    if evidence_block:
        parts.append(f"Failure Evidence:\n{evidence_block}")

    historical = _historical_context(sources)
    if historical:
        parts.append(f"Historical Context:\n{historical}")

    pattern = _pattern_block(sources)
    if pattern:
        parts.append(f"Failure Pattern:\n{pattern}")

    assessment = _assessment_block(sources)
    if assessment:
        parts.append(f"AI Assessment:\n{assessment}")

    limitations = _limitations_block(sources)
    if limitations:
        parts.append(f"Known Limitations of This Report:\n{limitations}")

    parts.append(
        "Traceability:\n"
        f"TestSentinel AI failure id: {sources.failure.id}\n"
        f"Test execution id: {sources.execution.id}\n"
        f"Test run id: {sources.test_run.id if sources.test_run else 'unknown'}"
    )

    return "\n\n".join(parts)


def _test_block(sources: DraftSources) -> str | None:
    case = sources.test_case
    if case is None:
        return None
    lines = [f"Name: {case.name}", f"Framework: {case.framework}"]
    suite = getattr(case, "suite", None)
    if suite is not None:
        lines.append(f"Suite: {suite.name}")
    if case.stable_test_identifier:
        lines.append(f"Identifier: {case.stable_test_identifier}")
    return "\n".join(lines)


def _run_block(sources: DraftSources) -> str | None:
    run = sources.test_run
    if run is None:
        return None
    lines = []
    if run.name:
        lines.append(f"Run: {run.name}")
    if run.external_run_id:
        lines.append(f"External run id: {run.external_run_id}")
    lines.append(f"Source format: {run.source_format}")
    if sources.failure.failure_timestamp is not None:
        lines.append(f"Failed at: {sources.failure.failure_timestamp.isoformat()}")
    elif run.started_at is not None:
        lines.append(f"Run started at: {run.started_at.isoformat()}")
    return "\n".join(lines) if lines else None


def _error_block(sources: DraftSources) -> str | None:
    """The recorded error text and stack trace.

    Source data, reproduced. The trace is bounded here and the complete one
    always remains on the Failure in TestSentinel AI (docs/12 section 24).
    """
    lines: list[str] = []
    if sources.failure.exception_type:
        lines.append(f"Exception: {sources.failure.exception_type}")
    error = _clean(sources.failure.raw_error_message)
    if error:
        lines.append(f"Message: {error}")
    trace = _truncate(
        _clean(sources.failure.stack_trace), MAX_STACK_TRACE_CHARS
    )
    if trace:
        lines.append(f"Stack trace:\n{trace}")
    logs = _log_excerpt(sources)
    if logs:
        lines.append(f"Log excerpt:\n{logs}")
    return "\n".join(lines) if lines else None


def _evidence_block(sources: DraftSources) -> str | None:
    """What artifacts exist, and which do not.

    Availability is stated for every referenced artifact, so a missing
    screenshot reads as missing rather than simply being absent from the list
    (docs/06 section 11.4).
    """
    if not sources.evidence:
        return None
    lines = []
    for item in sources.evidence:
        state = "available" if item.is_available else "not captured"
        source = f" ({item.source})" if item.source else ""
        lines.append(f"- {item.evidence_type.value}{source}: {state}")
    return "\n".join(lines)


def _pattern_block(sources: DraftSources) -> str | None:
    """Signature and cluster context, stated as similarity, never as cause."""
    signature = sources.signature
    cluster = sources.cluster
    if signature is None and cluster is None:
        return None
    lines = []
    if signature is not None:
        if signature.exception_type:
            lines.append(f"Exception type: {signature.exception_type}")
        if signature.http_status is not None:
            lines.append(f"HTTP status: {signature.http_status}")
        if signature.endpoint:
            lines.append(f"Endpoint: {signature.endpoint}")
        if signature.application_component:
            lines.append(f"Component: {signature.application_component}")
    if cluster is not None and cluster.occurrence_count:
        lines.append(
            f"This failure pattern has been observed {cluster.occurrence_count} "
            f"time(s) across {cluster.affected_test_count} test(s)."
        )
    if not lines:
        return None
    lines.append(
        "Grouping indicates a shared normalized failure pattern, not a "
        "confirmed common root cause."
    )
    return "\n".join(lines)


def _assessment_block(sources: DraftSources) -> str | None:
    """The AI's conclusion, quoted and attributed.

    Confidence is reproduced exactly as Phase 7 derived it. Nothing here
    recomputes or reinterprets it (docs/07 section 27.3).
    """
    analysis = sources.analysis
    if analysis is None:
        return None
    lines = []
    if analysis.classification is not None:
        lines.append(f"Classification: {analysis.classification.value}")
    if analysis.confidence_score is not None:
        level = (
            analysis.confidence_level.value
            if analysis.confidence_level is not None
            else "unknown"
        )
        lines.append(
            f"Confidence: {analysis.confidence_score}/100 ({level}). This "
            "measures the strength and consistency of the supporting "
            "evidence; it is not a probability that the classification is "
            "correct."
        )
    if analysis.summary:
        lines.append(f"Summary: {analysis.summary}")
    if analysis.explanation:
        lines.append(f"Reasoning: {analysis.explanation}")

    review = sources.human_review
    if review is not None:
        decision = review.decision.value
        final = (
            review.final_classification.value
            if review.final_classification is not None
            else "no final classification recorded"
        )
        lines.append(f"Human review: {decision} - {final}")

    return "\n".join(lines) if lines else None


def _limitations_block(sources: DraftSources) -> str | None:
    """What the analysis said it did not have.

    Carried into the draft so the developer reading the issue knows which
    gaps were already identified, instead of assuming the report is complete
    (docs/07 section 31).
    """
    analysis = sources.analysis
    lines: list[str] = []
    declared: set[str] = set()
    if analysis is not None:
        for item in analysis.missing_evidence or []:
            if isinstance(item, dict):
                kind = item.get("kind", "evidence")
                declared.add(str(kind).upper())
                reason = item.get("reason", "")
                lines.append(f"- Missing {kind}: {reason}".rstrip(": ").rstrip())
        for item in analysis.contradictions or []:
            if isinstance(item, dict) and item.get("description"):
                lines.append(f"- Conflicting evidence: {item['description']}")
    # Only where the analysis has not already said so, to avoid telling the
    # reader the same thing twice.
    if (
        "SCREENSHOT" not in declared
        and not _has_available(sources, EvidenceType.SCREENSHOT)
    ):
        lines.append("- No screenshot was captured for this failure.")
    if "STACK_TRACE" not in declared and not sources.failure.stack_trace:
        lines.append("- No stack trace was captured for this failure.")
    return "\n".join(lines) if lines else None


# ---------------------------------------------------------------------------
# Individual fields
# ---------------------------------------------------------------------------


def _test_name(sources: DraftSources) -> str | None:
    return sources.test_case.name if sources.test_case is not None else None


def _environment(sources: DraftSources) -> str | None:
    """Environment facts, only where the source recorded them."""
    env = sources.environment
    if env is None:
        return None
    lines = [f"Name: {env.name}"]
    for label, value in (
        ("Type", env.environment_type),
        ("Browser", env.browser),
        ("Browser version", env.browser_version),
        ("OS", env.os),
        ("OS version", env.os_version),
        ("Application version", env.application_version),
        ("Build", env.build_version),
    ):
        if value:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


#: An assertion phrased as expected-versus-actual. Matched against real
#: assertion text only; nothing is inferred when it does not match.
_EXPECTED_PATTERN = re.compile(
    r"expected[:\s]+(?:\[)?['\"]?(?P<expected>.+?)['\"]?(?:\])?"
    r"(?:\s*(?:,|;|\.|but|actual|found|was)\b|$)",
    re.IGNORECASE | re.DOTALL,
)
_ACTUAL_PATTERN = re.compile(
    r"(?:but\s+(?:was|found|got)|actual|was|found|got)[:\s]+"
    r"(?:\[)?['\"]?(?P<actual>.+?)['\"]?(?:\])?\s*$",
    re.IGNORECASE | re.DOTALL,
)


def _expected_result(sources: DraftSources) -> str | None:
    """The expected value, only when an assertion actually recorded one.

    Read from ASSERTION_RESULT evidence first, then from the raw error text
    when it is phrased as an assertion. Returns ``None`` otherwise - an
    expected result is never inferred from the test's name or purpose
    (docs/12 section 19).
    """
    for text in _assertion_texts(sources):
        match = _EXPECTED_PATTERN.search(text)
        if match:
            value = match.group("expected").strip().strip("'\"")
            if value:
                return _truncate(value, 1000)
    return None


def _actual_result(sources: DraftSources) -> str | None:
    """What was observed, grounded in the recorded error output.

    Prefers the actual value an assertion recorded; otherwise the failure's
    own error message, which is source data (docs/12 section 20).
    """
    for text in _assertion_texts(sources):
        match = _ACTUAL_PATTERN.search(text)
        if match:
            value = match.group("actual").strip().strip("'\"")
            if value:
                return _truncate(value, 1000)
    error = _clean(sources.failure.raw_error_message)
    if error:
        return _truncate(error, 2000)
    if sources.failure.exception_type:
        return f"The test raised {sources.failure.exception_type}."
    return None


def _assertion_texts(sources: DraftSources) -> list[str]:
    """Assertion evidence first, then the raw error message."""
    texts = [
        item.content
        for item in sources.evidence
        if item.evidence_type is EvidenceType.ASSERTION_RESULT
        and item.is_available
        and item.content
    ]
    if sources.failure.raw_error_message:
        texts.append(sources.failure.raw_error_message)
    return texts


def _log_excerpt(sources: DraftSources) -> str | None:
    """A bounded excerpt of captured logs.

    The complete logs stay in TestSentinel AI; only a relevant portion is
    carried into the draft (docs/12 section 23).
    """
    excerpts = []
    for item in sources.evidence:
        if item.evidence_type is not EvidenceType.LOG or not item.is_available:
            continue
        if not item.content:
            continue
        excerpts.append(_truncate(item.content, MAX_LOG_CHARS))
        if len(excerpts) >= MAX_LOG_ITEMS:
            break
    return "\n---\n".join(part for part in excerpts if part) or None


def _screenshot_references(sources: DraftSources) -> list[dict[str, Any]]:
    """References to screenshots that actually exist.

    An unavailable screenshot row is reported with ``is_available: false``
    rather than omitted, so the reader can tell "none was taken" from "none
    is listed". No entry is ever created for a screenshot that was not
    captured (docs/12 section 22).
    """
    return [
        {
            "evidence_id": str(item.id),
            "source": item.source,
            "file_reference": item.file_reference,
            "is_available": item.is_available,
        }
        for item in sources.evidence
        if item.evidence_type is EvidenceType.SCREENSHOT
    ]


def _evidence_references(sources: DraftSources) -> list[dict[str, Any]]:
    """Identifiers of every evidence row behind this draft."""
    return [
        {
            "evidence_id": str(item.id),
            "evidence_type": item.evidence_type.value,
            "source": item.source,
            "is_available": item.is_available,
        }
        for item in sources.evidence
    ]


def _historical_context(sources: DraftSources) -> str | None:
    """Real historical figures, or nothing.

    Every number is read from a persisted record - the flakiness result
    computed by the Phase 6 engine, and a count of previous failures of the
    same test. Nothing is estimated (docs/16 section 28).
    """
    lines: list[str] = []
    if sources.previous_failure_count:
        lines.append(
            f"This test has {sources.previous_failure_count} earlier recorded "
            "failure(s) in TestSentinel AI."
        )
    flakiness = sources.flakiness
    if flakiness is not None:
        lines.append(
            f"Flakiness: {flakiness.flakiness_level.value}"
            + (
                f" (score {flakiness.flakiness_score})"
                if flakiness.flakiness_score is not None
                else ""
            )
            + f", from {flakiness.total_valid_executions} valid executions "
            f"({flakiness.passed_executions} passed, "
            f"{flakiness.failed_executions} failed)."
        )
        lines.append(
            "Flakiness measures pass/fail instability only and does not "
            "identify a cause."
        )
    return "\n".join(lines) if lines else None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _has_available(sources: DraftSources, kind: EvidenceType) -> bool:
    return any(
        item.evidence_type is kind and item.is_available
        for item in sources.evidence
    )


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _first_line(value: str | None) -> str | None:
    cleaned = _clean(value)
    if cleaned is None:
        return None
    return cleaned.splitlines()[0].strip() or None


def _truncate(value: str | None, limit: int) -> str | None:
    """Shorten to a limit, saying so rather than silently cutting."""
    if value is None:
        return None
    if len(value) <= limit:
        return value
    return (
        value[:limit].rstrip()
        + "\n[truncated - full content retained in TestSentinel AI]"
    )


__all__ = [
    "ComposedDraft",
    "DraftSources",
    "MAX_LOG_CHARS",
    "MAX_STACK_TRACE_CHARS",
    "MAX_SUMMARY_CHARS",
    "NOT_CAPTURED",
    "compose_draft",
]
