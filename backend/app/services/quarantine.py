"""Quarantine recommendation and review.

The documented workflow, and the only one implemented here
(docs/08_FLAKINESS_ENGINE.md section 28)::

    High flakiness  ->  Quarantine recommendation  ->  Human review
                                                            |
                                                    Accept / Reject

THE RECOMMENDATION IS NOT AN ACTION
-----------------------------------
Nothing in this module disables, skips, mutes, deletes or modifies a test. It
does not touch CI configuration, a test framework, or any test code. Even an
ACCEPTED quarantine review means only that a human agreed the test should be
reviewed for quarantine - the data model keeps "quarantine recommended",
"quarantine accepted" and "test actually disabled" as three distinct facts,
and TestSentinel AI only ever records the first two
(docs/06_DATA_MODEL.md section 25; docs/08 section 29; docs/16 section 7).

For the same reason the linked ``Recommendation`` row is left alone when a
decision is recorded. Its status means "the recommended action was carried
out", and accepting a quarantine review does not carry anything out. Marking
it ACTIONED would assert an external change that never happened.

ELIGIBILITY
-----------
A recommendation is created when the test case's stored current flakiness
level is HIGH or CRITICAL - the documented threshold, read from the flakiness
engine's own result rather than recomputed. Both levels already require the
configured minimum valid history, so "sufficient historical evidence exists"
is satisfied by construction and no extra threshold is invented.

ONE OPEN REVIEW PER TEST
------------------------
Repeated ingestion recalculates flakiness on every run. Without a guard, a
persistently unstable test would accumulate one recommendation per run. An
existing RECOMMENDED review is therefore reused and enriched rather than
duplicated, backed by a partial unique index so the rule holds even if two
callers race.

Reference: docs/06_DATA_MODEL.md sections 20, 24, 25
           docs/08_FLAKINESS_ENGINE.md sections 27, 28, 29, 47
           docs/10_API_SPECIFICATION.md sections 34, 35
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.db.models import (
    Failure,
    FlakinessLevel,
    QuarantineReview,
    QuarantineReviewStatus,
    Recommendation,
    TestCase,
)
from app.repositories import review as review_repo
from app.schemas.common import Page
from app.schemas.review import QuarantineDecision
from app.services.review import (
    MAX_NOTES_LENGTH,
    validated_review_text,
    validated_reviewer_id,
)

logger = get_logger(__name__)

#: Flakiness levels that make a test eligible for quarantine review.
#: Enumerated in docs/08_FLAKINESS_ENGINE.md section 28.
QUARANTINE_ELIGIBLE_LEVELS = frozenset(
    {FlakinessLevel.HIGH, FlakinessLevel.CRITICAL}
)

#: The only status from which a quarantine review can be decided. Once
#: decided it is terminal, so the first human decision can never be
#: overwritten by a second (docs/06_DATA_MODEL.md section 55).
OPEN_QUARANTINE_STATUSES = frozenset({QuarantineReviewStatus.RECOMMENDED})


#: Decision to resulting status. ACCEPTED and REJECTED are the two outcomes
#: docs/08 section 28 names; REVIEWED records that a human looked without
#: ruling either way (docs/06 section 24.2).
STATUS_AFTER_DECISION: dict[QuarantineDecision, QuarantineReviewStatus] = {
    QuarantineDecision.ACCEPT: QuarantineReviewStatus.ACCEPTED,
    QuarantineDecision.REJECT: QuarantineReviewStatus.REJECTED,
    QuarantineDecision.MARK_REVIEWED: QuarantineReviewStatus.REVIEWED,
}


class QuarantineReviewService:
    """Creates quarantine recommendations and records decisions about them."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # -- reads -----------------------------------------------------------

    def get(self, review_id: uuid.UUID) -> QuarantineReview:
        review = review_repo.get_quarantine_review(self._session, review_id)
        if review is None:
            raise NotFoundError(
                "The requested quarantine review does not exist.",
                code="QUARANTINE_REVIEW_NOT_FOUND",
            )
        return review

    def list_recommendations(self, **filters) -> Page:
        return review_repo.list_quarantine_reviews(self._session, **filters)

    # -- recommendation --------------------------------------------------

    def evaluate(
        self,
        test_case_id: uuid.UUID,
        *,
        triggering_failure: Failure | None = None,
        recommendation: Recommendation | None = None,
    ) -> QuarantineReview | None:
        """Recommend quarantine review if the documented threshold is met.

        Returns the review - existing or newly created - or ``None`` when the
        test is not eligible. Never raises for an ineligible test: not
        recommending anything is the normal outcome.
        """
        test_case = review_repo.get_test_case(self._session, test_case_id)
        if test_case is None:
            return None

        # Read the stored result; never recalculate. The flakiness engine is
        # the numerical source of truth, and a recommendation must quote the
        # same number the flakiness views show
        # (docs/08_FLAKINESS_ENGINE.md sections 47, 49).
        flakiness = review_repo.current_flakiness(self._session, test_case_id)
        if flakiness is None or flakiness.flakiness_level not in (
            QUARANTINE_ELIGIBLE_LEVELS
        ):
            return None

        existing = review_repo.open_quarantine_review(self._session, test_case_id)
        if existing is not None:
            return self._enrich(existing, triggering_failure, recommendation)

        if triggering_failure is None:
            triggering_failure = review_repo.latest_failure_for_test_case(
                self._session, test_case_id
            )
        if recommendation is None:
            recommendation = review_repo.latest_quarantine_recommendation(
                self._session, test_case_id
            )

        review = review_repo.insert_quarantine_review(
            self._session,
            QuarantineReview(
                test_case_id=test_case_id,
                triggering_failure_id=(
                    triggering_failure.id if triggering_failure else None
                ),
                recommendation_id=(
                    recommendation.id if recommendation else None
                ),
                status=QuarantineReviewStatus.RECOMMENDED,
                reason=_reason_for(flakiness),
                # Snapshot, so the review stays interpretable after the score
                # moves on.
                flakiness_value=flakiness.flakiness_score,
                is_demo_data=test_case.is_demo_data,
            ),
        )

        logger.info(
            "Quarantine review recommended",
            extra={
                "test_case_id": str(test_case_id),
                "quarantine_review_id": str(review.id),
                "flakiness_level": flakiness.flakiness_level.value,
                "flakiness_score": str(flakiness.flakiness_score),
                "linked_recommendation": recommendation is not None,
            },
        )
        return review

    def evaluate_for_run(self, run_id: uuid.UUID) -> list[QuarantineReview]:
        """Evaluate every test case that executed in one run.

        Scoped to the run, matching how flakiness itself is recalculated.
        """
        from app.repositories import flakiness as flakiness_repo

        reviews = []
        for test_case_id in flakiness_repo.test_case_ids_in_run(
            self._session, run_id
        ):
            review = self.evaluate(test_case_id)
            if review is not None:
                reviews.append(review)
        return reviews

    def evaluate_for_failure(
        self, failure: Failure, recommendation: Recommendation
    ) -> QuarantineReview | None:
        """Evaluate after an analysis recommended quarantine review.

        The flakiness gate still applies: an AI recommendation alone does not
        create a quarantine review, because the documented trigger is the
        deterministic flakiness level, not a model's opinion
        (docs/08 section 28; docs/16 section 16). What this call adds is the
        link back to the ``Recommendation`` the reviewer will see.
        """
        test_case = failure.test_execution.test_case
        return self.evaluate(
            test_case.id,
            triggering_failure=failure,
            recommendation=recommendation,
        )

    # -- decision --------------------------------------------------------

    def decide(
        self,
        review_id: uuid.UUID,
        *,
        decision: QuarantineDecision,
        notes: str | None = None,
        reviewer_id: str | None = None,
    ) -> QuarantineReview:
        """Record the human decision about a quarantine recommendation.

        Validates the current state, validates the requested one, and refuses
        anything else. A review that has already been decided is terminal:
        the transition is rejected rather than applied, which is what keeps
        the original decision from disappearing.

        No test is disabled, skipped or modified by this call.
        """
        review = self.get(review_id)
        notes = validated_review_text(notes, field="notes")
        reviewer_id = validated_reviewer_id(reviewer_id)

        if review.status not in OPEN_QUARANTINE_STATUSES:
            raise ConflictError(
                "This quarantine recommendation has already been decided.",
                code="INVALID_STATE_TRANSITION",
                details={
                    "current_status": review.status.value,
                    "requested_decision": decision.value,
                },
            )

        review.status = STATUS_AFTER_DECISION[decision]
        review.reviewer_id = reviewer_id
        review.review_notes = notes
        review.reviewed_at = datetime.now(UTC)
        self._session.flush()

        logger.info(
            "Quarantine review decided",
            extra={
                "quarantine_review_id": str(review.id),
                "test_case_id": str(review.test_case_id),
                "quarantine_decision": decision.value,
                "quarantine_status": review.status.value,
                # Stated explicitly in the audit trail: the decision was
                # recorded and nothing external was performed.
                "test_disabled": False,
            },
        )
        return review

    # -- helpers ---------------------------------------------------------

    def _enrich(
        self,
        review: QuarantineReview,
        triggering_failure: Failure | None,
        recommendation: Recommendation | None,
    ) -> QuarantineReview:
        """Fill in links that were unknown when the review was created.

        Only ever fills a blank. An existing reference is never repointed,
        and neither the reason nor the flakiness snapshot is rewritten - they
        describe the moment the recommendation was made.
        """
        changed = False
        if review.triggering_failure_id is None and triggering_failure is not None:
            review.triggering_failure_id = triggering_failure.id
            changed = True
        if review.recommendation_id is None and recommendation is not None:
            review.recommendation_id = recommendation.id
            changed = True
        if changed:
            self._session.flush()
        return review


def _reason_for(flakiness) -> str:
    """Describe why quarantine review was recommended, using real numbers.

    Every value quoted comes from the stored flakiness result. Nothing is
    estimated, and the wording claims instability - not a cause: a HIGH score
    says the test alternates between passing and failing, and says nothing
    about why (docs/08_FLAKINESS_ENGINE.md sections 11, 40).
    """
    return (
        f"Flakiness level {flakiness.flakiness_level.value} "
        f"(score {flakiness.flakiness_score}): "
        f"{flakiness.transition_count} PASS/FAIL transitions across "
        f"{flakiness.possible_transitions} possible, over "
        f"{flakiness.total_valid_executions} valid executions. "
        "This measures instability only and does not identify a cause."
    )


__all__ = [
    "MAX_NOTES_LENGTH",
    "OPEN_QUARANTINE_STATUSES",
    "QUARANTINE_ELIGIBLE_LEVELS",
    "QuarantineDecision",
    "QuarantineReviewService",
    "STATUS_AFTER_DECISION",
]
