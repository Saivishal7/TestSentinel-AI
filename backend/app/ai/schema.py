"""The contract the model must satisfy, and the gate that enforces it.

Raw model text is never application state. It is parsed, checked field by
field against this schema, and either becomes :class:`ModelFindings` or
raises :class:`InvalidModelOutputError` - there is no third outcome and no
repair step (docs/07 sections 43, 67; docs/16 section 18).

WHAT IS REJECTED
----------------
* text that is not JSON, or is JSON but not an object;
* a classification outside the five allowed values - including near-misses
  like ``"BUG"``, ``"FLAKY?"`` or ``"ENVIRONMENT ISSUE"``, which are **not**
  mapped onto a real category (docs/07 section 26);
* a recommendation outside the allowed set;
* missing or empty required fields;
* a cited ``evidence_id`` that was never supplied, or is not a UUID;
* a confidence value of any kind - the model must not send one at all.

That last rule is deliberate. Silently ignoring a model-supplied confidence
would leave the door open to it being wired up later by accident; rejecting
the response makes the boundary in section 27.3 enforceable.

TIERS ARE ASSIGNED BY THE APPLICATION
-------------------------------------
The model cites an evidence id and says why. The tier that drives the
confidence weighting is looked up from what the application actually sent, so
a model cannot raise its own score by claiming an artifact is stronger than
it is.

Reference: docs/07_AI_ARCHITECTURE.md sections 25, 26, 30, 31, 43, 67
           docs/13_TESTING_AND_ACCEPTANCE.md section 25
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.ai.contracts import (
    AnalysisContext,
    ContradictionFinding,
    ModelFindings,
    MissingEvidenceFinding,
    SupportingFinding,
)
from app.ai.errors import InvalidModelOutputError
from app.db.models import FailureClassification, RecommendationType

#: The only classifications that may be persisted (docs/07 section 26).
ALLOWED_CLASSIFICATIONS = frozenset(item.value for item in FailureClassification)

#: The only recommendations that may be persisted (docs/06 section 20.2).
ALLOWED_RECOMMENDATIONS = frozenset(item.value for item in RecommendationType)

#: Field names the model must never send. Confidence is the application's.
FORBIDDEN_FIELDS = (
    "confidence",
    "confidence_score",
    "confidence_level",
    "flakiness_score",
    "flakiness_level",
)

#: Bounds on free text, so a runaway generation cannot bloat a stored row.
MAX_SUMMARY_LENGTH = 2000
MAX_EXPLANATION_LENGTH = 8000
MAX_REASON_LENGTH = 1000
MAX_FINDINGS = 50


#: The JSON shape the prompt asks for, rendered into the instructions so the
#: model sees exactly what validation expects.
OUTPUT_SCHEMA_DESCRIPTION = """{
  "classification": "GENUINE_FUNCTIONAL_DEFECT | FLAKY_UNSTABLE_TEST | ENVIRONMENT_DATA_ISSUE | TEST_SCRIPT_ISSUE | NEEDS_HUMAN_REVIEW",
  "summary": "one or two sentences: what likely happened",
  "explanation": "why this classification, grounded in the supplied evidence",
  "recommended_action": "REVIEW_JIRA_DRAFT | QUARANTINE_REVIEW | INVESTIGATE_ENVIRONMENT | INVESTIGATE_TEST_DATA | REVIEW_TEST_SCRIPT | COLLECT_ADDITIONAL_EVIDENCE | HUMAN_INVESTIGATION",
  "supporting_evidence": [
    {"evidence_id": "<an id from the EVIDENCE section>", "reason": "why it supports the classification"}
  ],
  "missing_evidence": [
    {"kind": "SCREENSHOT | STACK_TRACE | LOGS | HISTORICAL_EXECUTIONS | ENVIRONMENT_METADATA | EXPECTED_RESULT | OTHER",
     "reason": "what it would have told you"}
  ],
  "contradictions": [
    {"description": "which two pieces of evidence point different ways"}
  ],
  "historical_context_summary": "what the history shows, or null if none was supplied"
}"""


def _closed_object(properties: dict) -> dict:
    """An object schema that admits exactly these keys, all required."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


#: The same contract as OUTPUT_SCHEMA_DESCRIPTION, as JSON Schema, for
#: providers that can constrain generation to a schema.
#:
#: Built from the same enums the validator checks, so the two cannot drift.
#: ``additionalProperties: false`` everywhere means a model constrained by
#: this schema cannot even emit a confidence field - the application derives
#: confidence (docs/07 section 27.3).
#:
#: This is a generation constraint, not a substitute for validation.
#: Evidence ids are plain strings here on purpose: whether a cited id was
#: actually supplied to this analysis can only be checked by the
#: application, and parse_model_output still does so for every response.
OUTPUT_JSON_SCHEMA: dict = _closed_object(
    {
        "classification": {
            "type": "string",
            "enum": sorted(ALLOWED_CLASSIFICATIONS),
        },
        "summary": {"type": "string"},
        "explanation": {"type": "string"},
        "recommended_action": {
            "type": "string",
            "enum": sorted(ALLOWED_RECOMMENDATIONS),
        },
        "supporting_evidence": {
            "type": "array",
            "items": _closed_object(
                {"evidence_id": {"type": "string"}, "reason": {"type": "string"}}
            ),
        },
        "missing_evidence": {
            "type": "array",
            "items": _closed_object(
                {"kind": {"type": "string"}, "reason": {"type": "string"}}
            ),
        },
        "contradictions": {
            "type": "array",
            "items": _closed_object({"description": {"type": "string"}}),
        },
        "historical_context_summary": {
            "anyOf": [{"type": "string"}, {"type": "null"}]
        },
    }
)


def _require_text(payload: dict, key: str, limit: int) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise InvalidModelOutputError(
            f"The model response is missing the required field {key!r}.",
            detail=f"got: {type(value).__name__}",
        )
    text = value.strip()
    if len(text) > limit:
        raise InvalidModelOutputError(
            f"The model response field {key!r} exceeds {limit} characters.",
            detail=f"length: {len(text)}",
        )
    return text


def _require_list(payload: dict, key: str) -> list[Any]:
    """An absent list means none were declared; a non-list is malformed."""
    value = payload.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise InvalidModelOutputError(
            f"The model response field {key!r} must be a list.",
            detail=f"got: {type(value).__name__}",
        )
    if len(value) > MAX_FINDINGS:
        raise InvalidModelOutputError(
            f"The model response field {key!r} contains more than "
            f"{MAX_FINDINGS} entries.",
            detail=f"count: {len(value)}",
        )
    return value


def parse_model_output(text: str, context: AnalysisContext) -> ModelFindings:
    """Turn raw provider text into validated findings, or refuse.

    ``context`` is required because validation is not purely structural: a
    cited evidence id is only valid if that artifact was actually supplied to
    this analysis.
    """
    payload = _load_json_object(text)
    _reject_forbidden_fields(payload)

    classification = _parse_classification(payload)
    recommendation = _parse_recommendation(payload)

    summary = _require_text(payload, "summary", MAX_SUMMARY_LENGTH)
    explanation = _require_text(payload, "explanation", MAX_EXPLANATION_LENGTH)

    supporting = _parse_supporting_evidence(payload, context)
    missing = _parse_missing_evidence(payload)
    contradictions = _parse_contradictions(payload)

    historical_summary = payload.get("historical_context_summary")
    if historical_summary is not None and not isinstance(historical_summary, str):
        raise InvalidModelOutputError(
            "The model response field 'historical_context_summary' must be "
            "a string or null."
        )

    return ModelFindings(
        classification=classification,
        summary=summary,
        explanation=explanation,
        recommended_action=recommendation,
        supporting_evidence=supporting,
        missing_evidence=missing,
        contradictions=contradictions,
        historical_context_summary=(
            historical_summary.strip() if historical_summary else None
        ),
    )


def _load_json_object(text: str) -> dict:
    """Parse the response body as a JSON object.

    A fenced ```json block is tolerated because providers commonly wrap
    structured output in one; nothing else is repaired.
    """
    if not isinstance(text, str) or not text.strip():
        raise InvalidModelOutputError("The model returned an empty response.")

    candidate = text.strip()
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        candidate = "\n".join(lines).strip()

    try:
        payload = json.loads(candidate)
    except (json.JSONDecodeError, ValueError) as exc:
        raise InvalidModelOutputError(
            "The model response was not valid JSON.", detail=str(exc)
        ) from exc

    if not isinstance(payload, dict):
        raise InvalidModelOutputError(
            "The model response must be a JSON object.",
            detail=f"got: {type(payload).__name__}",
        )
    return payload


def _reject_forbidden_fields(payload: dict) -> None:
    """Refuse a response that tries to supply application-owned values."""
    present = [name for name in FORBIDDEN_FIELDS if name in payload]
    if present:
        raise InvalidModelOutputError(
            "The model response contains values the application derives and "
            "the model must not supply.",
            detail=f"forbidden fields: {', '.join(present)}",
        )


def _parse_classification(payload: dict) -> FailureClassification:
    value = payload.get("classification")
    if not isinstance(value, str):
        raise InvalidModelOutputError(
            "The model response is missing a classification."
        )
    # No normalisation, no fuzzy matching: an unrecognised value is invalid
    # output, never quietly mapped onto a real category.
    if value not in ALLOWED_CLASSIFICATIONS:
        raise InvalidModelOutputError(
            f"The model returned an unsupported classification: {value!r}.",
            detail=f"allowed: {', '.join(sorted(ALLOWED_CLASSIFICATIONS))}",
        )
    return FailureClassification(value)


def _parse_recommendation(payload: dict) -> RecommendationType:
    value = payload.get("recommended_action")
    if not isinstance(value, str):
        raise InvalidModelOutputError(
            "The model response is missing a recommended action."
        )
    if value not in ALLOWED_RECOMMENDATIONS:
        raise InvalidModelOutputError(
            f"The model returned an unsupported recommended action: {value!r}.",
            detail=f"allowed: {', '.join(sorted(ALLOWED_RECOMMENDATIONS))}",
        )
    return RecommendationType(value)


def _parse_supporting_evidence(
    payload: dict, context: AnalysisContext
) -> list[SupportingFinding]:
    """Validate citations against the artifacts actually supplied.

    This is the anti-fabrication gate: an id the application never sent
    cannot be cited, so the model cannot invent an artifact and have it
    counted toward confidence (docs/07 section 30).
    """
    findings: list[SupportingFinding] = []
    supplied = context.evidence_ids()

    for index, entry in enumerate(_require_list(payload, "supporting_evidence")):
        if not isinstance(entry, dict):
            raise InvalidModelOutputError(
                f"supporting_evidence[{index}] must be an object."
            )

        raw_id = entry.get("evidence_id")
        if not isinstance(raw_id, str):
            raise InvalidModelOutputError(
                f"supporting_evidence[{index}] is missing 'evidence_id'."
            )
        try:
            evidence_id = uuid.UUID(raw_id)
        except (ValueError, AttributeError) as exc:
            raise InvalidModelOutputError(
                f"supporting_evidence[{index}] cites a malformed evidence id.",
                detail=raw_id[:100],
            ) from exc

        if evidence_id not in supplied:
            raise InvalidModelOutputError(
                f"supporting_evidence[{index}] cites evidence that was not "
                "supplied to this analysis.",
                detail=str(evidence_id),
            )

        reason = entry.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise InvalidModelOutputError(
                f"supporting_evidence[{index}] is missing 'reason'."
            )

        # The tier comes from the application's own record of what it sent.
        tier = context.tier_for(evidence_id)
        if tier is None:  # pragma: no cover - guarded by the membership check
            raise InvalidModelOutputError(
                f"supporting_evidence[{index}] cites unknown evidence.",
                detail=str(evidence_id),
            )

        item_type = next(
            (
                item.evidence_type
                for item in context.evidence
                if item.evidence_id == evidence_id
            ),
            "OTHER",
        )
        findings.append(
            SupportingFinding(
                evidence_id=evidence_id,
                tier=tier,
                evidence_type=item_type,
                reason=reason.strip()[:MAX_REASON_LENGTH],
            )
        )

    return findings


def _parse_missing_evidence(payload: dict) -> list[MissingEvidenceFinding]:
    findings: list[MissingEvidenceFinding] = []
    for index, entry in enumerate(_require_list(payload, "missing_evidence")):
        if not isinstance(entry, dict):
            raise InvalidModelOutputError(
                f"missing_evidence[{index}] must be an object."
            )
        kind = entry.get("kind")
        if not isinstance(kind, str) or not kind.strip():
            raise InvalidModelOutputError(
                f"missing_evidence[{index}] is missing 'kind'."
            )
        reason = entry.get("reason")
        findings.append(
            MissingEvidenceFinding(
                kind=kind.strip()[:100],
                reason=(
                    reason.strip()[:MAX_REASON_LENGTH]
                    if isinstance(reason, str) and reason.strip()
                    else "Not stated."
                ),
            )
        )
    return findings


def _parse_contradictions(payload: dict) -> list[ContradictionFinding]:
    findings: list[ContradictionFinding] = []
    for index, entry in enumerate(_require_list(payload, "contradictions")):
        if isinstance(entry, str) and entry.strip():
            findings.append(
                ContradictionFinding(description=entry.strip()[:MAX_REASON_LENGTH])
            )
            continue
        if not isinstance(entry, dict):
            raise InvalidModelOutputError(
                f"contradictions[{index}] must be an object or a string."
            )
        description = entry.get("description")
        if not isinstance(description, str) or not description.strip():
            raise InvalidModelOutputError(
                f"contradictions[{index}] is missing 'description'."
            )
        findings.append(
            ContradictionFinding(
                description=description.strip()[:MAX_REASON_LENGTH]
            )
        )
    return findings
