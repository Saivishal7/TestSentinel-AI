"""The draft composer, in isolation.

No database and no HTTP: the composer is a pure function of persisted state,
which is what makes "it never fabricates" a property that can actually be
tested rather than reviewed by eye.

The central rule under test: a field is populated only when a real record
supports it. Where the draft must say something, it says the information was
not captured - it never says what the information would have been.

Reference: docs/12_JIRA INTEGRATION.md sections 13-24, 46
           docs/16_CLAUDE_DEVELOPMENT_RULES.md sections 19, 20, 21
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.db.models import (
    AIAnalysisStatus,
    ConfidenceLevel,
    EvidenceType,
    FailureClassification,
    FlakinessLevel,
    FlakinessTrend,
    HumanReviewDecision,
)
from app.jira.drafting import NOT_CAPTURED, DraftSources, compose_draft

BASE = datetime(2026, 7, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Minimal stand-ins for the persisted rows the composer reads
# ---------------------------------------------------------------------------


@dataclass
class FakeEvidence:
    evidence_type: EvidenceType
    content: str | None = None
    source: str | None = None
    is_available: bool = True
    file_reference: str | None = None
    id: uuid.UUID = field(default_factory=uuid.uuid4)


@dataclass
class FakeFailure:
    raw_error_message: str | None = "AssertionError: boom"
    normalized_error_message: str | None = None
    stack_trace: str | None = None
    exception_type: str | None = "AssertionError"
    failure_timestamp: datetime | None = BASE
    id: uuid.UUID = field(default_factory=uuid.uuid4)


@dataclass
class FakeSuite:
    name: str = "Checkout Suite"


@dataclass
class FakeTestCase:
    name: str = "checkout_with_coupon"
    framework: str = "JUNIT"
    stable_test_identifier: str = "junit::checkout::coupon"
    suite: FakeSuite | None = field(default_factory=FakeSuite)
    id: uuid.UUID = field(default_factory=uuid.uuid4)


@dataclass
class FakeRun:
    name: str | None = "nightly-142"
    external_run_id: str | None = "142"
    source_format: str = "JUNIT_XML"
    started_at: datetime | None = BASE
    id: uuid.UUID = field(default_factory=uuid.uuid4)


@dataclass
class FakeExecution:
    id: uuid.UUID = field(default_factory=uuid.uuid4)


@dataclass
class FakeEnvironment:
    name: str = "QA"
    environment_type: str | None = "QA"
    browser: str | None = "Chrome"
    browser_version: str | None = "120"
    os: str | None = "Windows"
    os_version: str | None = None
    application_version: str | None = None
    build_version: str | None = None


@dataclass
class FakeAnalysis:
    classification: FailureClassification | None = (
        FailureClassification.GENUINE_FUNCTIONAL_DEFECT
    )
    confidence_score: int | None = 88
    confidence_level: ConfidenceLevel | None = ConfidenceLevel.HIGH
    summary: str | None = "Checkout returned HTTP 500 from the payment service."
    explanation: str | None = "The trace shows an application-layer exception."
    missing_evidence: list | None = None
    contradictions: list | None = None
    status: AIAnalysisStatus = AIAnalysisStatus.COMPLETED
    id: uuid.UUID = field(default_factory=uuid.uuid4)


@dataclass
class FakeReview:
    decision: HumanReviewDecision = HumanReviewDecision.ACCEPT
    final_classification: FailureClassification | None = (
        FailureClassification.GENUINE_FUNCTIONAL_DEFECT
    )
    id: uuid.UUID = field(default_factory=uuid.uuid4)


@dataclass
class FakeSignature:
    exception_type: str | None = "AssertionError"
    http_status: int | None = 500
    endpoint: str | None = "/api/orders/{id}/pay"
    application_component: str | None = "PaymentService"


@dataclass
class FakeCluster:
    occurrence_count: int = 4
    affected_test_count: int = 2


@dataclass
class FakeFlakiness:
    flakiness_level: FlakinessLevel = FlakinessLevel.LOW
    flakiness_score: Decimal | None = Decimal("10.00")
    total_valid_executions: int = 20
    passed_executions: int = 18
    failed_executions: int = 2
    trend: FlakinessTrend = FlakinessTrend.STABLE


def sources(**overrides) -> DraftSources:
    defaults = {
        "failure": FakeFailure(),
        "execution": FakeExecution(),
        "test_case": FakeTestCase(),
        "test_run": FakeRun(),
        "environment": FakeEnvironment(),
        "analysis": FakeAnalysis(),
        "recommendation": None,
        "human_review": None,
        "signature": None,
        "cluster": None,
        "flakiness": None,
        "evidence": [],
        "previous_failure_count": 0,
    }
    defaults.update(overrides)
    return DraftSources(**defaults)


# ---------------------------------------------------------------------------
# No fabrication
# ---------------------------------------------------------------------------


class TestNoFabrication:
    def test_reproduction_steps_are_never_synthesised(self) -> None:
        """docs/12 section 18: never invent a sequence of actions."""
        draft = compose_draft(sources())
        assert draft.steps_to_reproduce is None

    def test_description_states_steps_were_not_captured(self) -> None:
        draft = compose_draft(sources())
        assert "Steps to Reproduce:" in draft.description
        assert "Not captured in the source test evidence" in draft.description

    def test_expected_result_absent_without_an_assertion(self) -> None:
        """docs/12 section 19: never invent expected behaviour."""
        draft = compose_draft(
            sources(failure=FakeFailure(raw_error_message="NullPointerException"))
        )
        assert draft.expected_result is None
        assert f"Expected Behavior:\n{NOT_CAPTURED}" in draft.description

    def test_expected_result_is_not_derived_from_the_test_name(self) -> None:
        draft = compose_draft(
            sources(
                test_case=FakeTestCase(name="checkout_should_succeed"),
                failure=FakeFailure(raw_error_message="Timeout after 30s"),
            )
        )
        assert draft.expected_result is None
        assert "should succeed" not in (draft.description or "").lower()

    def test_no_screenshot_reference_when_none_exists(self) -> None:
        """docs/12 section 22: no screenshot is fabricated."""
        draft = compose_draft(sources())
        assert draft.screenshot_references == []

    def test_missing_screenshot_is_declared_as_a_limitation(self) -> None:
        draft = compose_draft(sources())
        assert "No screenshot was captured" in draft.description

    def test_missing_stack_trace_is_declared_as_a_limitation(self) -> None:
        draft = compose_draft(sources())
        assert "No stack trace was captured" in draft.description

    def test_no_logs_reference_when_no_logs_exist(self) -> None:
        draft = compose_draft(sources())
        assert draft.logs_reference is None

    def test_no_historical_claim_without_history(self) -> None:
        """docs/16 section 28: historical results are never invented."""
        draft = compose_draft(sources())
        assert draft.historical_context is None
        assert "Historical Context:" not in draft.description

    def test_no_environment_block_when_environment_is_unknown(self) -> None:
        draft = compose_draft(sources(environment=None))
        assert draft.environment is None
        assert f"Environment:\n{NOT_CAPTURED}" in draft.description

    def test_unavailable_screenshot_row_is_reported_not_omitted(self) -> None:
        """Absence is representable: a row that says "not captured" is kept."""
        draft = compose_draft(
            sources(
                evidence=[
                    FakeEvidence(
                        evidence_type=EvidenceType.SCREENSHOT, is_available=False
                    )
                ]
            )
        )
        assert len(draft.screenshot_references) == 1
        assert draft.screenshot_references[0]["is_available"] is False
        assert "No screenshot was captured" in draft.description

    def test_composer_makes_no_network_or_model_call(self) -> None:
        """The composer is pure; there is no second generation step.

        String literals are stripped as well as docstrings, so the prose
        explaining the boundary cannot be what satisfies the check.
        """
        import ast

        from tests.conftest import BACKEND_DIR

        tree = ast.parse(
            (BACKEND_DIR / "app/jira/drafting.py").read_text(encoding="utf-8")
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                node.value = ""
        code = ast.unparse(tree).lower()
        for term in ("httpx", "requests", "anthropic", "openai", "provider", "session"):
            assert term not in code, term


# ---------------------------------------------------------------------------
# Evidence-grounded fields
# ---------------------------------------------------------------------------


class TestGroundedFields:
    def test_expected_and_actual_come_from_an_assertion(self) -> None:
        draft = compose_draft(
            sources(
                evidence=[
                    FakeEvidence(
                        evidence_type=EvidenceType.ASSERTION_RESULT,
                        content="expected: 'Order Successful' but was: "
                        "'Order Placed Successfully'",
                    )
                ]
            )
        )
        assert draft.expected_result == "Order Successful"
        assert draft.actual_result == "Order Placed Successfully"

    def test_actual_result_falls_back_to_the_real_error(self) -> None:
        draft = compose_draft(
            sources(failure=FakeFailure(raw_error_message="HTTP 500 from /pay"))
        )
        assert draft.actual_result == "HTTP 500 from /pay"

    def test_error_message_is_the_source_text(self) -> None:
        draft = compose_draft(
            sources(failure=FakeFailure(raw_error_message="  boom  "))
        )
        assert draft.error_message == "boom"

    def test_summary_is_derived_from_test_and_error(self) -> None:
        draft = compose_draft(
            sources(
                test_case=FakeTestCase(name="checkout_with_coupon"),
                failure=FakeFailure(raw_error_message="HTTP 500 from /pay"),
            )
        )
        assert draft.summary.startswith("checkout_with_coupon failed")
        assert "HTTP 500 from /pay" in draft.summary

    def test_summary_makes_no_severity_claim(self) -> None:
        """docs/12 section 16: no wording the evidence does not support."""
        draft = compose_draft(sources())
        lowered = draft.summary.lower()
        for word in ("critical", "severe", "urgent", "major outage"):
            assert word not in lowered

    def test_summary_is_bounded(self) -> None:
        from app.jira.drafting import MAX_SUMMARY_CHARS

        draft = compose_draft(
            sources(failure=FakeFailure(raw_error_message="x" * 5000))
        )
        assert len(draft.summary) <= MAX_SUMMARY_CHARS + 60

    def test_environment_lists_only_recorded_facts(self) -> None:
        draft = compose_draft(
            sources(
                environment=FakeEnvironment(
                    browser="Chrome", os_version=None, build_version=None
                )
            )
        )
        assert "Browser: Chrome" in draft.environment
        assert "OS version" not in draft.environment
        assert "Build" not in draft.environment

    def test_log_excerpt_comes_from_log_evidence(self) -> None:
        draft = compose_draft(
            sources(
                evidence=[
                    FakeEvidence(
                        evidence_type=EvidenceType.LOG, content="connection reset"
                    )
                ]
            )
        )
        assert draft.logs_reference == "connection reset"

    def test_stack_trace_is_bounded_and_says_so(self) -> None:
        """docs/12 section 24: the full trace stays in TestSentinel AI."""
        from app.jira.drafting import MAX_STACK_TRACE_CHARS

        draft = compose_draft(
            sources(failure=FakeFailure(stack_trace="frame\n" * 5000))
        )
        assert len(draft.stack_trace) < MAX_STACK_TRACE_CHARS + 100
        assert "truncated" in draft.stack_trace
        assert "retained in TestSentinel AI" in draft.stack_trace

    def test_evidence_references_list_every_row(self) -> None:
        items = [
            FakeEvidence(evidence_type=EvidenceType.ERROR_MESSAGE),
            FakeEvidence(evidence_type=EvidenceType.LOG, content="x"),
        ]
        draft = compose_draft(sources(evidence=items))
        assert len(draft.evidence_references) == 2
        assert {ref["evidence_type"] for ref in draft.evidence_references} == {
            "ERROR_MESSAGE",
            "LOG",
        }

    def test_historical_context_uses_real_counts(self) -> None:
        draft = compose_draft(
            sources(previous_failure_count=7, flakiness=FakeFlakiness())
        )
        assert "7 earlier recorded failure" in draft.historical_context
        assert "20 valid executions" in draft.historical_context
        assert "does not identify a cause" in draft.historical_context


# ---------------------------------------------------------------------------
# AI conclusion is quoted, attributed and unchanged
# ---------------------------------------------------------------------------


class TestAssessmentSection:
    def test_confidence_is_reproduced_exactly(self) -> None:
        draft = compose_draft(
            sources(analysis=FakeAnalysis(confidence_score=73))
        )
        assert "73/100" in draft.description

    def test_confidence_is_labelled_as_evidence_strength(self) -> None:
        """docs/07 section 27.1: confidence is not a probability."""
        draft = compose_draft(sources())
        assert "not a probability" in draft.description

    def test_ai_reasoning_is_attributed(self) -> None:
        draft = compose_draft(sources())
        assert "AI Assessment:" in draft.description
        assert "Checkout returned HTTP 500" in draft.description

    def test_human_decision_appears_alongside_the_ai_conclusion(self) -> None:
        draft = compose_draft(sources(human_review=FakeReview()))
        assert "Human review: ACCEPT" in draft.description

    def test_missing_evidence_is_carried_as_a_limitation(self) -> None:
        draft = compose_draft(
            sources(
                analysis=FakeAnalysis(
                    missing_evidence=[
                        {"kind": "SCREENSHOT", "reason": "not captured"}
                    ]
                )
            )
        )
        assert "Known Limitations" in draft.description
        assert "Missing SCREENSHOT" in draft.description

    def test_contradictions_are_carried(self) -> None:
        draft = compose_draft(
            sources(
                analysis=FakeAnalysis(
                    contradictions=[{"description": "history disagrees"}]
                )
            )
        )
        assert "Conflicting evidence: history disagrees" in draft.description

    def test_no_assessment_section_without_an_analysis(self) -> None:
        draft = compose_draft(sources(analysis=None))
        assert "AI Assessment:" not in draft.description


# ---------------------------------------------------------------------------
# Pattern context
# ---------------------------------------------------------------------------


class TestPatternSection:
    def test_signature_facts_appear(self) -> None:
        draft = compose_draft(sources(signature=FakeSignature()))
        assert "HTTP status: 500" in draft.description
        assert "Component: PaymentService" in draft.description

    def test_cluster_recurrence_appears(self) -> None:
        draft = compose_draft(
            sources(signature=FakeSignature(), cluster=FakeCluster())
        )
        assert "observed 4 time(s) across 2 test(s)" in draft.description

    def test_pattern_is_never_stated_as_a_cause(self) -> None:
        draft = compose_draft(
            sources(signature=FakeSignature(), cluster=FakeCluster())
        )
        assert "not a confirmed common root cause" in draft.description

    def test_no_pattern_section_when_ungrouped(self) -> None:
        draft = compose_draft(sources())
        assert "Failure Pattern:" not in draft.description


# ---------------------------------------------------------------------------
# Structure and traceability
# ---------------------------------------------------------------------------


class TestStructure:
    def test_description_is_sectioned_not_one_blob(self) -> None:
        """docs/12 section 17: organised so a developer can read it."""
        draft = compose_draft(
            sources(previous_failure_count=2, flakiness=FakeFlakiness())
        )
        for heading in (
            "Observed Behavior:",
            "Expected Behavior:",
            "Steps to Reproduce:",
            "Test:",
            "Test Run:",
            "Environment:",
            "AI Assessment:",
            "Traceability:",
        ):
            assert heading in draft.description, heading

    def test_description_carries_the_source_identifiers(self) -> None:
        src = sources()
        draft = compose_draft(src)
        assert str(src.failure.id) in draft.description
        assert str(src.execution.id) in draft.description
        assert str(src.test_run.id) in draft.description

    def test_draft_states_it_is_a_prepared_report(self) -> None:
        draft = compose_draft(sources())
        assert "prepared by TestSentinel AI" in draft.description

    def test_draft_does_not_claim_it_has_been_reviewed(self) -> None:
        """A draft is not reviewed when it is generated.

        Regression: the boilerplate once asserted the draft "has been
        reviewed by a human", which was false for every freshly generated
        draft and would have put a false assurance into the defect report.
        """
        draft = compose_draft(sources(human_review=None))
        assert "has been reviewed" not in draft.description
        assert "requires human review" in draft.description

    def test_error_message_and_trace_reach_the_description(self) -> None:
        """Regression: the description omitted the error text entirely.

        A developer reading the Jira issue must see what went wrong without
        opening TestSentinel AI (docs/12 sections 13, 24).
        """
        draft = compose_draft(
            sources(
                failure=FakeFailure(
                    raw_error_message="Expected 200 but got 500",
                    stack_trace="at com.example.Checkout.pay(Checkout.java:42)",
                    exception_type="AssertionError",
                )
            )
        )
        assert "Error Detail:" in draft.description
        assert "Expected 200 but got 500" in draft.description
        assert "Checkout.java:42" in draft.description
        assert "Exception: AssertionError" in draft.description

    def test_log_excerpt_reaches_the_description(self) -> None:
        draft = compose_draft(
            sources(
                evidence=[
                    FakeEvidence(
                        evidence_type=EvidenceType.LOG,
                        content="connection reset by peer",
                    )
                ]
            )
        )
        assert "connection reset by peer" in draft.description

    def test_no_error_section_without_any_error_data(self) -> None:
        draft = compose_draft(
            sources(
                failure=FakeFailure(
                    raw_error_message=None, stack_trace=None, exception_type=None
                )
            )
        )
        assert "Error Detail:" not in draft.description

    def test_a_limitation_is_not_stated_twice(self) -> None:
        """Regression: a declared missing screenshot was reported twice."""
        draft = compose_draft(
            sources(
                analysis=FakeAnalysis(
                    missing_evidence=[
                        {"kind": "SCREENSHOT", "reason": "None captured."}
                    ]
                )
            )
        )
        assert draft.description.lower().count("screenshot") == 1
        assert "Missing SCREENSHOT" in draft.description

    def test_an_undeclared_limitation_is_still_stated(self) -> None:
        draft = compose_draft(sources(analysis=FakeAnalysis(missing_evidence=[])))
        assert "No screenshot was captured" in draft.description

    def test_snapshot_captures_the_generated_values(self) -> None:
        """docs/12 section 48: human edits stay distinguishable."""
        draft = compose_draft(sources())
        snapshot = draft.as_snapshot()
        assert snapshot["summary"] == draft.summary
        assert snapshot["description"] == draft.description

    def test_composition_is_deterministic(self) -> None:
        src = sources(signature=FakeSignature(), flakiness=FakeFlakiness())
        assert compose_draft(src) == compose_draft(src)

    @pytest.mark.parametrize(
        "failure",
        [
            FakeFailure(raw_error_message=None, exception_type=None),
            FakeFailure(raw_error_message="", exception_type="X"),
        ],
    )
    def test_composes_without_an_error_message(self, failure) -> None:
        """A failure with almost no evidence still yields an honest draft."""
        draft = compose_draft(sources(failure=failure))
        assert draft.summary
        assert draft.description
        assert NOT_CAPTURED in draft.description
