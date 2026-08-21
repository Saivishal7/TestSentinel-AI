"""Historical intelligence: deterministic reasoning over persisted executions.

This package contains the parts of historical intelligence that need no
database and no network - the ordering rule, the definition of a valid
execution, and the statistics computed from counts. Keeping them here makes
them unit-testable in isolation and keeps the rule about *what counts* in one
place instead of scattered across queries.

Nothing here calls an LLM, and nothing here computes flakiness. This layer
supplies the historical facts; the flakiness engine (Phase 6) consumes them.

Reference: docs/05_SYSTEM_ARCHITECTURE.md section 12
           docs/08_FLAKINESS_ENGINE.md sections 6, 19, 54, 55
           docs/16_CLAUDE_DEVELOPMENT_RULES.md sections 16, 28
"""

from app.history.ordering import (
    VALID_EXECUTION_STATUSES,
    execution_order_key,
    is_valid_execution_status,
    order_executions_chronologically,
)
from app.history.statistics import (
    ExecutionStatistics,
    percentage,
    statistics_from_status_counts,
)

__all__ = [
    "ExecutionStatistics",
    "VALID_EXECUTION_STATUSES",
    "execution_order_key",
    "is_valid_execution_status",
    "order_executions_chronologically",
    "percentage",
    "statistics_from_status_counts",
]
