"""Failure signature and clustering service.

Answers: have we seen this failure pattern before, and which failures belong
with it?

    Failure -> extract signature -> reuse or create FailureSignature
            -> attach to the cluster representing that pattern

THE CLUSTERING RULE, AND WHY IT IS THIS ONE
-------------------------------------------
**One cluster per distinct signature.** A cluster's members are exactly the
failures whose normalized pattern is identical, its representative signature
is that pattern, and its similarity score is 1.0 - membership is an exact
normalized match, not an estimate.

This is a derivation, and it is deliberately the most conservative one
available. No project document defines a similarity algorithm:
docs/06_DATA_MODEL.md section 57 explicitly defers "exact clustering
algorithm" and no other document supplies it. What the documents *do* fix is
the behaviour a cluster must exhibit - a representative signature, occurrence
and affected-test/suite counts, member failures, and the rule that similarity
is never root cause. Grouping by identical signature satisfies all of that
while introducing no invented distance metric and no invented threshold.

Grouping *different* signatures together would require both, and would
materially change which failures a QA engineer is told to investigate as one
issue. That is a product decision, not an implementation detail, so it is
reported rather than guessed (docs/16 sections 5, 68).

WHAT A CLUSTER IS NOT
---------------------
Membership means "these failures normalize to the same pattern". It never
means "these failures have the same root cause"
(docs/06 section 14.3; docs/13 section 41). Nothing in this service writes a
cause, a classification, or a review record.

Reference: docs/02_REQUIREMENTS.md FR-026, FR-027, FR-028, FR-029
           docs/05_SYSTEM_ARCHITECTURE.md sections 19, 20
           docs/06_DATA_MODEL.md sections 13, 14, 50
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import (
    Failure,
    FailureCluster,
    FailureClusterStatus,
    FailureSignature,
)
from app.patterns.signature import SIGNATURE_VERSION, SignatureFields, extract_signature
from app.repositories import patterns as patterns_repo

logger = get_logger(__name__)

#: Similarity within a cluster. Membership is an exact normalized-pattern
#: match, so the score is 1 by construction rather than an estimate. Stored as
#: a Decimal to match the Numeric(5, 4) column.
EXACT_MATCH_SIMILARITY = Decimal("1.0000")

#: Cap on how many failures one backfill pass will process, so re-running the
#: extraction over a large existing database stays bounded.
BACKFILL_BATCH_SIZE = 500


@dataclass(frozen=True, slots=True)
class PatternAssignment:
    """The signature and cluster a failure was attached to."""

    failure_id: uuid.UUID
    signature: FailureSignature
    cluster: FailureCluster
    created_signature: bool
    created_cluster: bool


class FailurePatternService:
    """Extracts signatures and maintains the clusters they represent."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # -- assignment ------------------------------------------------------

    def assign(self, failure: Failure) -> PatternAssignment:
        """Give one failure its signature and cluster.

        Idempotent: re-running over an unchanged failure resolves to the same
        signature key, so it rejoins the same rows rather than creating
        duplicates.

        The failure's own artifacts are read, never written. The raw error and
        stack trace stay exactly as ingested; only the two grouping foreign
        keys are set (docs/06 section 35).
        """
        fields = extract_signature(
            exception_type=failure.exception_type,
            error_message=failure.raw_error_message,
            normalized_error_message=failure.normalized_error_message,
            stack_trace=failure.stack_trace
            or (
                failure.test_execution.stack_trace
                if failure.test_execution
                else None
            ),
        )

        signature, created_signature = self._resolve_signature(
            fields, is_demo_data=failure.is_demo_data
        )
        cluster, created_cluster = self._resolve_cluster(
            signature, fields, is_demo_data=failure.is_demo_data
        )

        failure.failure_signature_id = signature.id
        failure.failure_cluster_id = cluster.id
        self._session.flush()

        self._refresh_cluster_counts(cluster)

        return PatternAssignment(
            failure_id=failure.id,
            signature=signature,
            cluster=cluster,
            created_signature=created_signature,
            created_cluster=created_cluster,
        )

    def assign_for_run(self, run_id: uuid.UUID) -> list[PatternAssignment]:
        """Assign patterns to every failure produced by one run.

        Scoped to the run: ingesting a report never re-examines unrelated
        failures.
        """
        return [
            self.assign(failure)
            for failure in patterns_repo.failures_in_run(self._session, run_id)
        ]

    def backfill(self, *, limit: int | None = None) -> list[PatternAssignment]:
        """Assign patterns to failures that predate this capability.

        Bounded per call. Purely additive: it sets grouping keys on failures
        that have none and touches nothing else.
        """
        failures = patterns_repo.unsignatured_failures(
            self._session, limit=limit or BACKFILL_BATCH_SIZE
        )
        return [self.assign(failure) for failure in failures]

    # -- resolution ------------------------------------------------------

    def _resolve_signature(
        self, fields: SignatureFields, *, is_demo_data: bool
    ) -> tuple[FailureSignature, bool]:
        """Reuse the signature for this pattern, or record it for the first time."""
        existing = patterns_repo.get_signature_by_key(
            self._session, fields.signature_key
        )
        if existing is not None:
            return existing, False

        signature = patterns_repo.insert_signature(
            self._session,
            FailureSignature(
                signature_key=fields.signature_key,
                exception_type=fields.exception_type,
                normalized_error_pattern=fields.normalized_error_pattern,
                http_status=fields.http_status,
                endpoint=fields.endpoint,
                application_component=fields.application_component,
                locator=fields.locator,
                assertion_pattern=fields.assertion_pattern,
                timeout_pattern=fields.timeout_pattern,
                # environment_indicators stays NULL on purpose. A signature
                # spans environments by design, so no single environment
                # belongs on the row; the per-environment breakdown is derived
                # from the member failures instead.
                environment_indicators=None,
                is_demo_data=is_demo_data,
            ),
        )
        logger.info(
            "Recorded new failure signature",
            extra={
                "signature_id": str(signature.id),
                "exception_type": fields.exception_type,
                "http_status": fields.http_status,
                "signature_version": SIGNATURE_VERSION,
            },
        )
        return signature, True

    def _resolve_cluster(
        self,
        signature: FailureSignature,
        fields: SignatureFields,
        *,
        is_demo_data: bool,
    ) -> tuple[FailureCluster, bool]:
        """Find or create the cluster representing this pattern."""
        existing = patterns_repo.get_cluster_for_signature(
            self._session, signature.id
        )
        if existing is not None:
            return existing, False

        cluster = patterns_repo.insert_cluster(
            self._session,
            FailureCluster(
                name=fields.descriptor()[:500],
                description=(
                    "Failures whose normalized error pattern is identical. "
                    "A shared pattern indicates a potential common failure "
                    "mode; it is not a confirmed common root cause."
                ),
                representative_signature_id=signature.id,
                similarity_score=EXACT_MATCH_SIMILARITY,
                status=FailureClusterStatus.ACTIVE,
                is_demo_data=is_demo_data,
            ),
        )
        logger.info(
            "Created failure cluster",
            extra={
                "cluster_id": str(cluster.id),
                "signature_id": str(signature.id),
                # Not "name": that is a reserved LogRecord attribute and the
                # logging module refuses to overwrite it.
                "cluster_name": cluster.name,
            },
        )
        return cluster, True

    def _refresh_cluster_counts(self, cluster: FailureCluster) -> None:
        """Recompute the cluster's stored counters from its members.

        The columns exist because docs/06 section 14.2 lists them as cluster
        attributes. They are a materialised view of the membership, refreshed
        whenever it changes - never an independent source of truth. A test
        asserts they equal a fresh aggregate.
        """
        counts = patterns_repo.cluster_counts(self._session, cluster.id)
        cluster.occurrence_count = counts.occurrence_count
        cluster.affected_test_count = counts.affected_test_count
        cluster.affected_suite_count = counts.affected_suite_count
        self._session.flush()

    # -- reads -----------------------------------------------------------

    def get_signature(self, signature_id: uuid.UUID) -> FailureSignature:
        signature = patterns_repo.get_signature(self._session, signature_id)
        if signature is None:
            raise NotFoundError(
                "The requested failure signature does not exist.",
                code="FAILURE_SIGNATURE_NOT_FOUND",
            )
        return signature

    def get_cluster(self, cluster_id: uuid.UUID) -> FailureCluster:
        cluster = patterns_repo.get_cluster(self._session, cluster_id)
        if cluster is None:
            raise NotFoundError(
                "The requested failure cluster does not exist.",
                code="FAILURE_CLUSTER_NOT_FOUND",
            )
        return cluster

    def list_signatures(self, **filters):
        return patterns_repo.list_signatures(self._session, **filters)

    def list_clusters(self, **filters):
        return patterns_repo.list_clusters(self._session, **filters)

    def signature_counts(self, signature_id: uuid.UUID):
        return patterns_repo.signature_counts(self._session, signature_id)

    def cluster_counts(self, cluster_id: uuid.UUID):
        return patterns_repo.cluster_counts(self._session, cluster_id)

    def list_signature_failures(self, signature_id: uuid.UUID, **page):
        self.get_signature(signature_id)
        return patterns_repo.list_failures_for_signature(
            self._session, signature_id, **page
        )

    def list_cluster_failures(self, cluster_id: uuid.UUID, **page):
        self.get_cluster(cluster_id)
        return patterns_repo.list_failures_for_cluster(
            self._session, cluster_id, **page
        )
