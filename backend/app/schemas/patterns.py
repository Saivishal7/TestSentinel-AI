"""API schemas for failure signatures and clusters.

One rule shapes every field here: **similarity is not root cause**. A shared
signature says two failures normalize to the same pattern, and a cluster says
its members do. Neither says why (docs/06 sections 13.3, 14.3;
docs/13 section 41).

The wording follows docs/11_FRONTEND_UI.md section 34 - "potential common
failure pattern", never "confirmed root cause" - so a UI rendering these
fields verbatim cannot overstate them.

Counts are derived from persisted failures, never estimated.

Reference: docs/06_DATA_MODEL.md sections 13, 14
           docs/10_API_SPECIFICATION.md sections 32, 33
           docs/11_FRONTEND_UI.md sections 33, 34
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import Field

from app.db.models.enums import FailureClusterStatus, FailureType
from app.schemas.common import ApiModel
from app.schemas.resources import (
    EnvironmentSummary,
    TestCaseSummary,
    TestRunSummary,
)

#: Stated on every signature and cluster response so a consumer rendering the
#: payload cannot present grouping as a causal claim.
SIMILARITY_DISCLAIMER = (
    "Failures grouped here share a normalized failure pattern. This indicates "
    "a potential common failure mode, not a confirmed common root cause."
)


class PatternCountsResponse(ApiModel):
    """Occurrence figures, aggregated from persisted failures."""

    occurrence_count: int = Field(
        ge=0, description="Failures carrying this pattern."
    )
    affected_test_count: int = Field(ge=0, description="Distinct test cases.")
    affected_suite_count: int = Field(ge=0, description="Distinct suites.")
    affected_environment_count: int = Field(
        ge=0,
        description=(
            "Distinct environments the pattern occurred in. Correlation only."
        ),
    )
    first_seen_at: datetime | None = Field(
        default=None, description="Earliest occurrence; null when none exist."
    )
    last_seen_at: datetime | None = None


class AffectedTestSummary(ApiModel):
    """One test carrying a pattern, with how often."""

    test_case: TestCaseSummary
    occurrence_count: int = Field(ge=1)


class AffectedEnvironmentSummary(ApiModel):
    """One environment a pattern occurred in.

    That a pattern appears in an environment is evidence worth surfacing. It
    is not proof the environment caused it.
    """

    environment: EnvironmentSummary | None = Field(
        default=None,
        description="Null when the executions recorded no environment.",
    )
    occurrence_count: int = Field(ge=1)


class FailureSignatureListItem(ApiModel):
    """A signature in a list view (docs/11_FRONTEND_UI.md section 33)."""

    id: uuid.UUID
    signature_key: str = Field(
        description=(
            "Deterministic identifier for the normalized pattern. Two "
            "failures with the same key normalized identically."
        )
    )
    exception_type: str | None = None
    normalized_error_pattern: str | None = Field(
        default=None,
        description=(
            "The error message with run-specific values masked. Derived - the "
            "original message is preserved on the failure."
        ),
    )
    http_status: int | None = None
    endpoint: str | None = None
    application_component: str | None = None
    counts: PatternCountsResponse
    is_demo_data: bool
    created_at: datetime


class FailureSignatureDetail(FailureSignatureListItem):
    """Full signature view.

    Adds the remaining normalized attributes and the breakdowns the signature
    page shows.
    """

    locator: str | None = None
    assertion_pattern: str | None = None
    timeout_pattern: str | None = None
    environment_indicators: dict | None = Field(
        default=None,
        description=(
            "Null by design: a signature spans environments, so no single "
            "environment belongs on it. See affected_environments."
        ),
    )
    affected_tests: list[AffectedTestSummary] = Field(default_factory=list)
    affected_environments: list[AffectedEnvironmentSummary] = Field(
        default_factory=list
    )
    cluster_id: uuid.UUID | None = Field(
        default=None, description="The cluster this pattern represents."
    )
    similarity_note: str = Field(
        default=SIMILARITY_DISCLAIMER,
        description="Explicit statement that a shared pattern is not a cause.",
    )
    updated_at: datetime


class FailureClusterListItem(ApiModel):
    """A cluster in a list view (docs/11_FRONTEND_UI.md section 34)."""

    id: uuid.UUID
    name: str = Field(
        description=(
            "Descriptive label derived from the representative pattern. Never "
            "a stated cause."
        )
    )
    description: str | None = None
    status: FailureClusterStatus
    representative_signature_id: uuid.UUID | None = None
    similarity_score: Decimal | None = Field(
        default=None,
        description=(
            "Strength of similarity within the cluster, 0-1. Membership is an "
            "exact normalized-pattern match, so this is 1. It measures "
            "similarity, not confidence in any cause."
        ),
    )
    counts: PatternCountsResponse
    is_demo_data: bool
    created_at: datetime


class FailureClusterDetail(FailureClusterListItem):
    """Full cluster view."""

    representative_signature: FailureSignatureListItem | None = None
    affected_tests: list[AffectedTestSummary] = Field(default_factory=list)
    affected_environments: list[AffectedEnvironmentSummary] = Field(
        default_factory=list
    )
    similarity_note: str = Field(default=SIMILARITY_DISCLAIMER)
    updated_at: datetime


class PatternFailureListItem(ApiModel):
    """A failure inside a signature or cluster.

    Enough to recognise and open it. The full record, its evidence and its
    analyses stay at the failure endpoints - this view never duplicates them.
    """

    id: uuid.UUID
    test_execution_id: uuid.UUID
    failure_type: FailureType = Field(
        description=(
            "Persisted classification. UNCLASSIFIED until analysed - "
            "belonging to a cluster never classifies a failure."
        )
    )
    exception_type: str | None = None
    error_message_excerpt: str | None = None
    failure_timestamp: datetime | None = None
    executed_at: datetime
    test_case: TestCaseSummary | None = None
    test_run: TestRunSummary | None = None
    environment: EnvironmentSummary | None = None
    is_demo_data: bool
