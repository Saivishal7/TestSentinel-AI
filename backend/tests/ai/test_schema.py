"""Strict validation of model output, and the anti-fabrication gate.

This is the boundary where untrusted model text either becomes application
state or is refused. Every test here is about refusing correctly: a
near-miss classification must not be mapped onto a real one, and a cited
artifact that does not exist must not be counted toward confidence.

Reference: docs/07_AI_ARCHITECTURE.md sections 25, 26, 30, 43, 67
           docs/13_TESTING_AND_ACCEPTANCE.md section 25
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import pytest

from app.ai.confidence import EvidenceTier
from app.ai.contracts import AnalysisContext, EvidenceItem
from app.ai.errors import InvalidModelOutputError
from app.ai.schema import parse_model_output
from app.db.models import FailureClassification, RecommendationType

EVIDENCE_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")


def make_context(evidence: list[EvidenceItem] | None = None) -> AnalysisContext:
    if evidence is None:
        evidence = [
            EvidenceItem(
                evidence_id=EVIDENCE_ID,
                evidence_type="STACK_TRACE",
                tier=EvidenceTier.DIRECT,
                content="java.lang.AssertionError",
            )
        ]
    return AnalysisContext(
        failure_id=uuid.uuid4(),
        test_case_name="checkout_test",
        test_case_id=uuid.uuid4(),
        suite_name="Checkout",
        framework="JUNIT",
        source_format="JUNIT_XML",
        run_name="run-1",
        run_id=uuid.uuid4(),
        executed_at=datetime(2026, 5, 1, tzinfo=UTC),
        execution_status="FAIL",
        duration_ms=1200,
        raw_error_message="Expected 200 but got 500",
        normalized_error_message=None,
        exception_type="java.lang.AssertionError",
        stack_trace="at com.example.Checkout",
        environment=None,
        evidence=evidence,
    )


def valid_payload(**overrides) -> str:
    payload = {
        "classification": "GENUINE_FUNCTIONAL_DEFECT",
        "summary": "Checkout returned an application error.",
        "explanation": "The endpoint returned HTTP 500 with an application trace.",
        "recommended_action": "REVIEW_JIRA_DRAFT",
        "supporting_evidence": [
            {"evidence_id": str(EVIDENCE_ID), "reason": "Application stack trace."}
        ],
        "missing_evidence": [],
        "contradictions": [],
        "historical_context_summary": "Historically stable.",
    }
    payload.update(overrides)
    return json.dumps(payload)


class TestValidOutput:
    def test_parses_a_well_formed_response(self) -> None:
        findings = parse_model_output(valid_payload(), make_context())

        assert (
            findings.classification
            is FailureClassification.GENUINE_FUNCTIONAL_DEFECT
        )
        assert findings.recommended_action is RecommendationType.REVIEW_JIRA_DRAFT
        assert len(findings.supporting_evidence) == 1
        assert findings.supporting_evidence[0].evidence_id == EVIDENCE_ID

    def test_tolerates_a_fenced_code_block(self) -> None:
        """Providers commonly wrap structured output in ```json fences."""
        fenced = f"```json\n{valid_payload()}\n```"
        findings = parse_model_output(fenced, make_context())
        assert findings.classification is not None

    def test_absent_optional_lists_default_to_empty(self) -> None:
        payload = json.loads(valid_payload())
        del payload["missing_evidence"]
        del payload["contradictions"]

        findings = parse_model_output(json.dumps(payload), make_context())
        assert findings.missing_evidence == []
        assert findings.contradictions == []

    @pytest.mark.parametrize(
        "classification",
        [
            "GENUINE_FUNCTIONAL_DEFECT",
            "FLAKY_UNSTABLE_TEST",
            "ENVIRONMENT_DATA_ISSUE",
            "TEST_SCRIPT_ISSUE",
            "NEEDS_HUMAN_REVIEW",
        ],
    )
    def test_all_five_documented_classifications_are_accepted(
        self, classification
    ) -> None:
        payload = valid_payload(
            classification=classification, recommended_action="HUMAN_INVESTIGATION"
        )
        findings = parse_model_output(payload, make_context())
        assert findings.classification.value == classification

    def test_contradictions_accept_plain_strings(self) -> None:
        payload = valid_payload(contradictions=["App error and outage overlap."])
        findings = parse_model_output(payload, make_context())
        assert len(findings.contradictions) == 1


class TestInvalidClassification:
    @pytest.mark.parametrize(
        "value",
        ["BUG", "FLAKY?", "ENVIRONMENT ISSUE", "TEST BUG", "flaky_unstable_test", ""],
    )
    def test_unsupported_values_are_rejected_not_mapped(self, value) -> None:
        """docs/07 section 26: never silently map a near-miss onto a category.

        Lowercase is rejected too - accepting it would be the first step
        toward fuzzy matching.
        """
        with pytest.raises(InvalidModelOutputError):
            parse_model_output(valid_payload(classification=value), make_context())

    def test_missing_classification_is_rejected(self) -> None:
        payload = json.loads(valid_payload())
        del payload["classification"]
        with pytest.raises(InvalidModelOutputError, match="classification"):
            parse_model_output(json.dumps(payload), make_context())

    def test_non_string_classification_is_rejected(self) -> None:
        with pytest.raises(InvalidModelOutputError):
            parse_model_output(valid_payload(classification=7), make_context())


class TestInvalidRecommendation:
    @pytest.mark.parametrize("value", ["FIX_IT", "CREATE_JIRA", "", 3])
    def test_unsupported_recommendations_are_rejected(self, value) -> None:
        with pytest.raises(InvalidModelOutputError):
            parse_model_output(
                valid_payload(recommended_action=value), make_context()
            )


class TestMalformedResponses:
    @pytest.mark.parametrize(
        "text",
        [
            "",
            "   ",
            "not json at all",
            "{unclosed",
            "[1, 2, 3]",
            '"a bare string"',
            "42",
        ],
    )
    def test_non_object_responses_are_rejected(self, text) -> None:
        with pytest.raises(InvalidModelOutputError):
            parse_model_output(text, make_context())

    @pytest.mark.parametrize("field", ["summary", "explanation"])
    def test_missing_required_text_is_rejected(self, field) -> None:
        payload = json.loads(valid_payload())
        del payload[field]
        with pytest.raises(InvalidModelOutputError, match=field):
            parse_model_output(json.dumps(payload), make_context())

    @pytest.mark.parametrize("field", ["summary", "explanation"])
    def test_empty_required_text_is_rejected(self, field) -> None:
        with pytest.raises(InvalidModelOutputError):
            parse_model_output(valid_payload(**{field: "   "}), make_context())

    def test_oversized_text_is_rejected(self) -> None:
        with pytest.raises(InvalidModelOutputError, match="exceeds"):
            parse_model_output(valid_payload(summary="x" * 5000), make_context())

    def test_non_list_findings_are_rejected(self) -> None:
        with pytest.raises(InvalidModelOutputError, match="must be a list"):
            parse_model_output(
                valid_payload(supporting_evidence={"a": 1}), make_context()
            )

    def test_absurd_finding_counts_are_rejected(self) -> None:
        entries = [{"kind": "LOGS", "reason": "x"}] * 200
        with pytest.raises(InvalidModelOutputError, match="more than"):
            parse_model_output(
                valid_payload(missing_evidence=entries), make_context()
            )


class TestForbiddenFields:
    """The model must not supply application-owned values at all."""

    @pytest.mark.parametrize(
        "field", ["confidence", "confidence_score", "confidence_level"]
    )
    def test_model_supplied_confidence_is_rejected(self, field) -> None:
        """docs/07 section 27.3.

        Rejected rather than ignored: silently dropping it would leave the
        door open to it being wired up later by accident.
        """
        with pytest.raises(InvalidModelOutputError, match="derives"):
            parse_model_output(valid_payload(**{field: 91}), make_context())

    @pytest.mark.parametrize("field", ["flakiness_score", "flakiness_level"])
    def test_model_supplied_flakiness_is_rejected(self, field) -> None:
        """docs/08 section 48: the model must not restate the metrics."""
        with pytest.raises(InvalidModelOutputError, match="derives"):
            parse_model_output(valid_payload(**{field: 61}), make_context())


class TestEvidenceGrounding:
    def test_citing_unsupplied_evidence_is_rejected(self) -> None:
        """The anti-fabrication gate (docs/07 section 30).

        A model cannot invent an artifact and have it counted toward its own
        confidence.
        """
        payload = valid_payload(
            supporting_evidence=[
                {"evidence_id": str(OTHER_ID), "reason": "Invented."}
            ]
        )
        with pytest.raises(InvalidModelOutputError, match="not supplied"):
            parse_model_output(payload, make_context())

    def test_malformed_evidence_id_is_rejected(self) -> None:
        payload = valid_payload(
            supporting_evidence=[
                {"evidence_id": "evidence-1", "reason": "Made up."}
            ]
        )
        with pytest.raises(InvalidModelOutputError, match="malformed"):
            parse_model_output(payload, make_context())

    def test_missing_evidence_id_is_rejected(self) -> None:
        payload = valid_payload(supporting_evidence=[{"reason": "No id."}])
        with pytest.raises(InvalidModelOutputError, match="evidence_id"):
            parse_model_output(payload, make_context())

    def test_missing_reason_is_rejected(self) -> None:
        payload = valid_payload(
            supporting_evidence=[{"evidence_id": str(EVIDENCE_ID)}]
        )
        with pytest.raises(InvalidModelOutputError, match="reason"):
            parse_model_output(payload, make_context())

    def test_tier_comes_from_the_application_not_the_model(self) -> None:
        """A model cannot inflate its own confidence by claiming a tier.

        The response asks for DIRECT; the application supplied the artifact
        as HISTORICAL, and that is what the finding carries.
        """
        context = make_context(
            [
                EvidenceItem(
                    evidence_id=EVIDENCE_ID,
                    evidence_type="HISTORICAL_RESULT",
                    tier=EvidenceTier.HISTORICAL,
                )
            ]
        )
        payload = valid_payload(
            supporting_evidence=[
                {
                    "evidence_id": str(EVIDENCE_ID),
                    "reason": "History.",
                    "tier": "DIRECT",
                }
            ]
        )
        findings = parse_model_output(payload, context)
        assert findings.supporting_evidence[0].tier is EvidenceTier.HISTORICAL

    def test_no_evidence_supplied_means_none_can_be_cited(self) -> None:
        context = make_context([])
        payload = valid_payload(
            supporting_evidence=[
                {"evidence_id": str(EVIDENCE_ID), "reason": "Nothing exists."}
            ]
        )
        with pytest.raises(InvalidModelOutputError):
            parse_model_output(payload, context)

    def test_empty_supporting_evidence_is_allowed(self) -> None:
        """A model that declares nothing is honest, not invalid.

        It simply earns the base score.
        """
        payload = valid_payload(
            classification="NEEDS_HUMAN_REVIEW",
            recommended_action="COLLECT_ADDITIONAL_EVIDENCE",
            supporting_evidence=[],
        )
        findings = parse_model_output(payload, make_context())
        assert findings.supporting_evidence == []
