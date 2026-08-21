"""The deterministic flakiness engine.

Answers one question: does this test alternate between passing and failing?

Nothing in this package touches a database, a network, or a model. Given the
same PASS/FAIL sequence it always returns the same numbers, which is what
makes the metric auditable and what keeps the LLM out of the role of
authoritative calculator (docs/08_FLAKINESS_ENGINE.md sections 47, 49).

The engine decides *whether* unstable behaviour exists. It never decides *why*
- that is the AI's job in Phase 7, and a high score is deliberately not
evidence of a test-script problem (docs/08_FLAKINESS_ENGINE.md sections 11,
40, 64).

Reference: docs/08_FLAKINESS_ENGINE.md sections 6, 7, 10, 14, 15, 19, 35, 37
"""

from app.flakiness.calculator import (
    CALCULATION_VERSION,
    FlakinessAssessment,
    LevelThresholds,
    calculate,
    calculate_from_statuses,
    classify_level,
    count_transitions,
    percentage,
    valid_statuses_only,
)

__all__ = [
    "CALCULATION_VERSION",
    "FlakinessAssessment",
    "LevelThresholds",
    "calculate",
    "calculate_from_statuses",
    "classify_level",
    "count_transitions",
    "percentage",
    "valid_statuses_only",
]
