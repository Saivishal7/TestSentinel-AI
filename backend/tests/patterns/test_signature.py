"""Deterministic signature extraction, tested without a database.

Two failure modes matter and pull in opposite directions:

* **over-splitting** - the same failure recurring produces a different key
  each time because a timestamp or an id leaked into the pattern, so
  recurrence is never detected;
* **over-merging** - genuinely different failures collapse into one pattern
  because something semantically important was masked away.

Every test here pins one side or the other.

Reference: docs/05_SYSTEM_ARCHITECTURE.md section 19
           docs/06_DATA_MODEL.md section 13
           docs/13_TESTING_AND_ACCEPTANCE.md section 40
"""

from __future__ import annotations

import pytest

from app.patterns.normalization import (
    MAX_PATTERN_LENGTH,
    normalize_pattern,
    normalize_semantic,
)
from app.patterns.signature import (
    SIGNATURE_VERSION,
    STACK_FRAME_DEPTH,
    extract_signature,
)


def key(**kwargs) -> str:
    kwargs.setdefault("exception_type", None)
    kwargs.setdefault("error_message", None)
    return extract_signature(**kwargs).signature_key


class TestDeterminism:
    def test_identical_input_gives_identical_key(self) -> None:
        args = dict(
            exception_type="AssertionError",
            error_message="Expected 200 but got 500",
            stack_trace="at com.example.Checkout.pay(Checkout.java:42)",
        )
        assert key(**args) == key(**args)

    def test_repeated_extraction_is_stable(self) -> None:
        keys = {
            key(exception_type="TimeoutException", error_message="Timed out")
            for _ in range(50)
        }
        assert len(keys) == 1

    def test_key_is_a_sha256_hex_digest(self) -> None:
        value = key(exception_type="X", error_message="y")
        assert len(value) == 64
        assert all(char in "0123456789abcdef" for char in value)

    def test_extraction_is_versioned(self) -> None:
        assert SIGNATURE_VERSION == "1.0"

    def test_result_is_immutable(self) -> None:
        fields = extract_signature(exception_type="X", error_message="y")
        with pytest.raises((AttributeError, TypeError)):
            fields.signature_key = "tampered"  # type: ignore[misc]


class TestVolatileNormalization:
    """Values that differ between runs of the same failure must not split it."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            (
                "Failed at 2026-01-01T10:00:00Z",
                "Failed at 2026-06-30T23:59:59Z",
            ),
            (
                "Request 3f2504e0-4f89-41d3-9a0c-0305e82c3301 failed",
                "Request 550e8400-e29b-41d4-a716-446655440000 failed",
            ),
            ("Object at 0x7f9a2b3c", "Object at 0x1122aabb"),
            ("Handler@1f2e3d4c failed", "Handler@aabbccdd failed"),
            ("Timed out after 30001ms", "Timed out after 30117ms"),
            ("Timed out after 30 seconds", "Timed out after 45 seconds"),
            ("Connection to 10.0.0.1:5432 refused", "Connection to 10.0.0.9:5433 refused"),
            ("session_id=abc123 expired", "session_id=zzz999 expired"),
            ("thread-17 interrupted", "thread-42 interrupted"),
            (
                "at Checkout.java:42 unexpected state",
                "at Checkout.java:87 unexpected state",
            ),
            ("Payment failed for order 12345", "Payment failed for order 67890"),
            (
                "GET /api/orders?page=2&token=abc failed",
                "GET /api/orders?page=9&token=xyz failed",
            ),
        ],
    )
    def test_volatile_values_do_not_split_a_pattern(self, first, second) -> None:
        assert key(error_message=first) == key(error_message=second)

    def test_digest_style_identifiers_are_masked(self) -> None:
        assert key(error_message="etag 0123456789abcdef0123") == key(
            error_message="etag fedcba98765432100000"
        )

    def test_absent_message_is_distinct_from_empty_pattern(self) -> None:
        """A failure with no message differs from one whose text vanished."""
        assert normalize_pattern(None) is None
        assert normalize_pattern("   ") is None


class TestSemanticPreservation:
    """Information that distinguishes real failures must survive."""

    def test_different_http_status_splits_the_pattern(self) -> None:
        assert key(error_message="Request returned HTTP 500") != key(
            error_message="Request returned HTTP 404"
        )

    def test_different_exception_type_splits_the_pattern(self) -> None:
        assert key(
            exception_type="TimeoutException", error_message="failed"
        ) != key(exception_type="AssertionError", error_message="failed")

    def test_different_assertion_values_split_the_pattern(self) -> None:
        assert key(error_message="Expected 200 but got 500") != key(
            error_message="Expected 200 but got 503"
        )

    def test_different_endpoints_split_the_pattern(self) -> None:
        assert key(error_message="POST /api/orders returned HTTP 500") != key(
            error_message="POST /api/payments returned HTTP 500"
        )

    def test_different_wording_splits_the_pattern(self) -> None:
        assert key(error_message="Element not found") != key(
            error_message="Connection refused"
        )

    def test_documented_contrast_produces_different_signatures(self) -> None:
        """docs/13 section 40: HTTP 500 and ElementNotFound must differ."""
        assert key(
            error_message="PaymentService returned HTTP 500 for /checkout"
        ) != key(
            exception_type="ElementNotFoundException",
            error_message="ElementNotFoundException: #checkout-button",
        )


class TestExtractedFields:
    def test_http_status_is_extracted(self) -> None:
        for message in (
            "Request returned HTTP 500",
            "HTTP/503 Service Unavailable",
            "status code: 404",
            "responded with 502",
        ):
            assert extract_signature(
                exception_type=None, error_message=message
            ).http_status is not None

    def test_implausible_status_is_ignored(self) -> None:
        assert (
            extract_signature(
                exception_type=None, error_message="status code: 999"
            ).http_status
            is None
        )

    def test_endpoint_identifier_segments_are_generalised(self) -> None:
        """The route is the pattern; the record id is not."""
        first = extract_signature(
            exception_type=None,
            error_message="GET /api/orders/12345/items failed",
        )
        second = extract_signature(
            exception_type=None,
            error_message="GET /api/orders/98765/items failed",
        )
        assert first.endpoint == "/api/orders/{id}/items"
        assert first.endpoint == second.endpoint
        assert first.signature_key == second.signature_key

    def test_exception_type_falls_back_to_the_message(self) -> None:
        fields = extract_signature(
            exception_type=None,
            error_message="java.lang.IllegalStateException: bad state",
        )
        assert fields.exception_type == "java.lang.IllegalStateException"

    def test_supplied_exception_type_wins(self) -> None:
        fields = extract_signature(
            exception_type="TimeoutException",
            error_message="java.lang.IllegalStateException: bad state",
        )
        assert fields.exception_type == "TimeoutException"

    def test_assertion_clause_is_captured_with_its_values(self) -> None:
        fields = extract_signature(
            exception_type=None, error_message="Expected 200 but got 500"
        )
        assert fields.assertion_pattern is not None
        assert "200" in fields.assertion_pattern
        assert "500" in fields.assertion_pattern

    def test_timeout_clause_masks_the_duration(self) -> None:
        fields = extract_signature(
            exception_type=None,
            error_message="Timed out after 30001ms waiting for element",
        )
        assert fields.timeout_pattern is not None
        assert "<DURATION>" in fields.timeout_pattern
        assert "30001" not in fields.timeout_pattern

    def test_locator_is_captured(self) -> None:
        for message in (
            'By.cssSelector("#checkout-button") not found',
            "locator=#checkout-button not found",
            "//div[@id='checkout']/button not clickable",
        ):
            fields = extract_signature(
                exception_type=None, error_message=message
            )
            assert fields.locator is not None, message


class TestStackTraces:
    def test_java_frames_are_extracted(self) -> None:
        fields = extract_signature(
            exception_type=None,
            error_message="failed",
            stack_trace=(
                "at com.example.payment.PaymentService.charge"
                "(PaymentService.java:88)\n"
                "at com.example.Checkout.pay(Checkout.java:42)"
            ),
        )
        assert fields.stack_frames[0] == (
            "com.example.payment.PaymentService.charge"
        )
        assert fields.application_component == (
            "com.example.payment.PaymentService"
        )

    def test_python_frames_are_extracted(self) -> None:
        fields = extract_signature(
            exception_type=None,
            error_message="failed",
            stack_trace=(
                '  File "/app/checkout.py", line 42, in pay\n'
                '  File "/app/payment.py", line 7, in charge'
            ),
        )
        assert fields.stack_frames[0] == "checkout.py.pay"

    def test_line_numbers_do_not_split_a_pattern(self) -> None:
        """Line numbers move with unrelated edits above them."""
        first = key(
            error_message="failed",
            stack_trace="at com.example.Checkout.pay(Checkout.java:42)",
        )
        second = key(
            error_message="failed",
            stack_trace="at com.example.Checkout.pay(Checkout.java:87)",
        )
        assert first == second

    def test_different_call_sites_split_the_pattern(self) -> None:
        first = key(
            error_message="failed",
            stack_trace="at com.example.Checkout.pay(Checkout.java:42)",
        )
        second = key(
            error_message="failed",
            stack_trace="at com.example.Refund.issue(Refund.java:42)",
        )
        assert first != second

    def test_frame_depth_is_bounded(self) -> None:
        trace = "\n".join(
            f"at com.example.Class{index}.method(Class{index}.java:1)"
            for index in range(20)
        )
        fields = extract_signature(
            exception_type=None, error_message="failed", stack_trace=trace
        )
        assert len(fields.stack_frames) == STACK_FRAME_DEPTH

    def test_deep_frame_changes_do_not_split_a_pattern(self) -> None:
        """Only the top frames identify where a failure surfaced."""
        head = "\n".join(
            f"at com.example.Top{index}.method(Top{index}.java:1)"
            for index in range(STACK_FRAME_DEPTH)
        )
        first = key(error_message="failed", stack_trace=head + "\nat a.B.c(B.java:1)")
        second = key(error_message="failed", stack_trace=head + "\nat x.Y.z(Y.java:9)")
        assert first == second


class TestMissingArtifacts:
    def test_missing_everything_still_yields_a_signature(self) -> None:
        fields = extract_signature(
            exception_type=None, error_message=None, stack_trace=None
        )
        assert fields.signature_key
        assert fields.is_informative is False

    def test_missing_stack_trace_is_handled(self) -> None:
        fields = extract_signature(
            exception_type="AssertionError",
            error_message="Expected 200 but got 500",
            stack_trace=None,
        )
        assert fields.stack_frames == ()
        assert fields.application_component is None
        assert fields.is_informative is True

    def test_missing_message_is_handled(self) -> None:
        fields = extract_signature(
            exception_type="AssertionError",
            error_message=None,
            stack_trace="at a.B.c(B.java:1)",
        )
        assert fields.normalized_error_pattern is None
        assert fields.is_informative is True

    def test_empty_and_missing_artifacts_share_one_pattern(self) -> None:
        assert key(error_message=None) == key(error_message="   ")

    def test_normalized_message_is_used_when_raw_is_absent(self) -> None:
        fields = extract_signature(
            exception_type=None,
            error_message=None,
            normalized_error_message="Connection refused",
        )
        assert fields.normalized_error_pattern == "Connection refused"


class TestBounds:
    def test_huge_message_is_bounded(self) -> None:
        fields = extract_signature(
            exception_type=None, error_message="boom " * 100_000
        )
        assert len(fields.normalized_error_pattern) <= MAX_PATTERN_LENGTH

    def test_huge_stack_trace_is_bounded(self) -> None:
        trace = "\n".join(
            f"at com.example.C{index}.m(C{index}.java:{index})"
            for index in range(50_000)
        )
        fields = extract_signature(
            exception_type=None, error_message="failed", stack_trace=trace
        )
        assert len(fields.stack_frames) == STACK_FRAME_DEPTH

    def test_huge_input_remains_deterministic(self) -> None:
        message = "boom " * 100_000
        assert key(error_message=message) == key(error_message=message)


class TestDescriptor:
    def test_describes_the_pattern_without_claiming_a_cause(self) -> None:
        fields = extract_signature(
            exception_type=None,
            error_message="POST /api/pay returned HTTP 500 from PaymentService",
        )
        descriptor = fields.descriptor().lower()

        assert "http 500" in descriptor
        for forbidden in ("root cause", "caused by", "because"):
            assert forbidden not in descriptor

    def test_thin_attributes_gain_an_error_excerpt(self) -> None:
        """Two different AssertionError patterns must not share a label."""
        first = extract_signature(
            exception_type="AssertionError", error_message="Expected 200 but got 500"
        )
        second = extract_signature(
            exception_type="AssertionError", error_message="boom"
        )

        assert first.descriptor() != second.descriptor()
        assert "AssertionError" in first.descriptor()

    def test_rich_attributes_stay_concise(self) -> None:
        """When the structured fields already distinguish, no excerpt is added."""
        fields = extract_signature(
            exception_type=None,
            error_message="POST /api/pay returned HTTP 500",
            stack_trace="at com.example.Pay.run(Pay.java:1)",
        )
        assert fields.descriptor().count("|") <= 3

    def test_empty_pattern_gets_a_neutral_label(self) -> None:
        fields = extract_signature(exception_type=None, error_message=None)
        assert fields.descriptor() == "Unclassified failure pattern"


class TestNormalizationHelpers:
    def test_semantic_normalization_keeps_numbers(self) -> None:
        assert normalize_semantic("expected 200 but got 500") == (
            "expected 200 but got 500"
        )

    def test_pattern_normalization_masks_numbers(self) -> None:
        assert normalize_pattern("expected 200 but got 500") == (
            "expected <NUM> but got <NUM>"
        )

    def test_whitespace_is_collapsed(self) -> None:
        assert normalize_pattern("a\n\n  b\tc") == "a b c"

    def test_case_is_preserved(self) -> None:
        """Case-folding would merge identifiers that differ only by case."""
        assert normalize_pattern("NullPointerException") == (
            "NullPointerException"
        )
