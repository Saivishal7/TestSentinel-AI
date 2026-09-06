"""Analytics aggregation queries.

Every dashboard and analytics figure is produced here, by PostgreSQL, as an
aggregate. Nothing in this module loads a table into Python to count it.

THE EFFECTIVE CLASSIFICATION
----------------------------
The single most important query in this file. A failure's classification is
NOT read from ``failures.failure_type``. That column is a denormalised cache
maintained by ``app.services.derived_state`` so the documented list filters
can be answered by an index; the aggregates here go to the records the cache
is derived FROM, so a figure can never inherit a stale cache. The
authoritative value follows the hierarchy in docs/06_DATA_MODEL.md section
56:

    human review (authoritative for the final decision)
        falling back to
    the current AI analysis (authoritative as a record of what the AI concluded)

expressed as:

    COALESCE(latest_review.final_classification, current_analysis.classification)

where "latest review" is the most recent row by (created_at DESC, id DESC) -
the same definition as ``review_repo.latest_review`` - and "current analysis"
is the row with ``is_current``. This mirrors, in SQL, exactly what
``HumanReviewService`` and ``JiraDraftService._effective_classification`` do in
Python. It is one rule with two expressions, not two rules, and a test asserts
the two agree.

DEMO SCOPE
----------
Every query is scoped by ``is_demo_data``. Seeded demonstration records and
real results are never mixed into one figure
(docs/10_API_SPECIFICATION.md section 64).

Reference: docs/10_API_SPECIFICATION.md sections 44, 45, 46, 47, 64, 65
           docs/02_REQUIREMENTS.md FR-035..FR-040
           docs/06_DATA_MODEL.md section 56
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import Select, and_, case, func, literal, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    AIAnalysis,
    Evidence,
    Failure,
    FailureCluster,
    FailureSignature,
    FlakinessResult,
    HumanReview,
    JiraDraft,
    JiraIssue,
    QuarantineReview,
    TestCase,
    TestExecution,
    TestRun,
    TestSuite,
)
from app.db.models.enums import (
    AIAnalysisStatus,
    AnalysisStatus,
    ExecutionStatus,
    FailureClassification,
    FlakinessLevel,
    JiraDraftStatus,
    QuarantineReviewStatus,
)

#: Flakiness levels the product treats as needing attention. The same set the
#: quarantine service uses (app/services/quarantine.py), not a new threshold.
ATTENTION_FLAKINESS_LEVELS = (FlakinessLevel.HIGH, FlakinessLevel.CRITICAL)

#: Execution outcomes that count as a valid observation for rate arithmetic.
#: PASS and FAIL only, matching docs/08_FLAKINESS_ENGINE.md section 6 - a
#: SKIPPED test was not observed and must not dilute a pass rate.
VALID_OUTCOMES = (ExecutionStatus.PASS, ExecutionStatus.FAIL)


# --------------------------------------------------------------------- #
# Effective classification                                              #
# --------------------------------------------------------------------- #


def latest_review_subquery():
    """One row per failure: the human review that currently stands.

    DISTINCT ON is PostgreSQL's direct expression of "first row per group",
    and it uses the same ordering as ``review_repo.latest_review`` so the
    aggregate and the per-failure read can never disagree.
    """
    return (
        select(
            HumanReview.failure_id.label("failure_id"),
            HumanReview.final_classification.label("final_classification"),
            HumanReview.decision.label("decision"),
        )
        .distinct(HumanReview.failure_id)
        .order_by(
            HumanReview.failure_id,
            HumanReview.created_at.desc(),
            HumanReview.id.desc(),
        )
        .subquery("standing_review")
    )


def current_analysis_subquery():
    """One row per failure: the AI analysis marked current."""
    return (
        select(
            AIAnalysis.failure_id.label("failure_id"),
            AIAnalysis.classification.label("classification"),
            AIAnalysis.confidence_score.label("confidence_score"),
            AIAnalysis.status.label("status"),
        )
        .where(AIAnalysis.is_current.is_(True))
        .subquery("current_analysis")
    )


@dataclass(frozen=True)
class ClassificationRow:
    """One classification and how many failures currently carry it."""

    classification: FailureClassification | None
    total: int
    #: How many of those were decided by a person rather than the AI.
    human_decided: int


def classification_distribution(
    session: Session,
    *,
    is_demo_data: bool,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    suite_id: uuid.UUID | None = None,
) -> list[ClassificationRow]:
    """Failures grouped by their effective classification.

    Unanalysed failures come back under a ``None`` classification rather than
    being dropped: "how many failures have no classification yet" is one of
    the questions this distribution has to answer honestly.
    """
    review = latest_review_subquery()
    analysis = current_analysis_subquery()

    effective = func.coalesce(review.c.final_classification, analysis.c.classification)

    statement = (
        select(
            effective.label("classification"),
            func.count().label("total"),
            func.count()
            .filter(review.c.final_classification.isnot(None))
            .label("human_decided"),
        )
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .outerjoin(review, review.c.failure_id == Failure.id)
        .outerjoin(analysis, analysis.c.failure_id == Failure.id)
        .where(Failure.is_demo_data.is_(is_demo_data))
        .group_by(effective)
    )
    statement = _apply_failure_window(statement, date_from, date_to)
    if suite_id is not None:
        statement = statement.join(
            TestCase, TestExecution.test_case_id == TestCase.id
        ).where(TestCase.suite_id == suite_id)

    return [
        ClassificationRow(
            classification=row.classification,
            total=row.total,
            human_decided=row.human_decided,
        )
        for row in session.execute(statement).all()
    ]


def _apply_failure_window(
    statement: Select, date_from: datetime | None, date_to: datetime | None
) -> Select:
    """Restrict to failures observed inside a window.

    ``failure_timestamp`` is the canonical time the failure occurred and
    ``created_at`` is when the row was written; the former is preferred and
    the latter is the fallback, matching how the failure list orders and how
    the frontend labels the time.
    """
    observed = func.coalesce(Failure.failure_timestamp, Failure.created_at)
    if date_from is not None:
        statement = statement.where(observed >= date_from)
    if date_to is not None:
        statement = statement.where(observed <= date_to)
    return statement


# --------------------------------------------------------------------- #
# Execution and run totals                                              #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class ExecutionTotals:
    """Outcome counts over test executions."""

    total: int
    passed: int
    failed: int
    skipped: int
    other: int

    @property
    def valid(self) -> int:
        """Executions that count towards a rate (PASS or FAIL only)."""
        return self.passed + self.failed


def execution_totals(
    session: Session,
    *,
    is_demo_data: bool,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    suite_id: uuid.UUID | None = None,
) -> ExecutionTotals:
    """Aggregate execution outcomes in one pass over the table."""
    statement = (
        select(
            func.count().label("total"),
            func.count()
            .filter(TestExecution.status == ExecutionStatus.PASS)
            .label("passed"),
            func.count()
            .filter(TestExecution.status == ExecutionStatus.FAIL)
            .label("failed"),
            func.count()
            .filter(TestExecution.status == ExecutionStatus.SKIPPED)
            .label("skipped"),
            func.count()
            .filter(
                TestExecution.status.notin_(
                    (
                        ExecutionStatus.PASS,
                        ExecutionStatus.FAIL,
                        ExecutionStatus.SKIPPED,
                    )
                )
            )
            .label("other"),
        )
        .select_from(TestExecution)
        .where(TestExecution.is_demo_data.is_(is_demo_data))
    )
    if date_from is not None:
        statement = statement.where(TestExecution.executed_at >= date_from)
    if date_to is not None:
        statement = statement.where(TestExecution.executed_at <= date_to)
    if suite_id is not None:
        statement = statement.join(
            TestCase, TestExecution.test_case_id == TestCase.id
        ).where(TestCase.suite_id == suite_id)

    row = session.execute(statement).one()
    return ExecutionTotals(
        total=row.total,
        passed=row.passed,
        failed=row.failed,
        skipped=row.skipped,
        other=row.other,
    )


def count_rows(
    session: Session, model, *, is_demo_data: bool | None = None, where=None
) -> int:
    """A plain COUNT(*), optionally scoped by demo flag and a condition."""
    statement = select(func.count()).select_from(model)
    if is_demo_data is not None:
        statement = statement.where(model.is_demo_data.is_(is_demo_data))
    if where is not None:
        statement = statement.where(where)
    return int(session.execute(statement).scalar_one())


def count_runs(
    session: Session,
    *,
    is_demo_data: bool,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> int:
    """Test runs in scope."""
    observed = func.coalesce(TestRun.started_at, TestRun.created_at)
    statement = (
        select(func.count())
        .select_from(TestRun)
        .where(TestRun.is_demo_data.is_(is_demo_data))
    )
    if date_from is not None:
        statement = statement.where(observed >= date_from)
    if date_to is not None:
        statement = statement.where(observed <= date_to)
    return int(session.execute(statement).scalar_one())


# --------------------------------------------------------------------- #
# Backlogs — what is waiting on a person                                #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class Backlogs:
    """Work items awaiting human action."""

    failures_awaiting_analysis: int
    analyses_failed: int
    failures_awaiting_review: int
    quarantine_open: int
    jira_drafts_open: int
    jira_drafts_failed_submission: int
    jira_issues_created: int


def analysed_failure_ids():
    """Failures that actually have a completed AI analysis.

    Derived from the AIAnalysis rows, NOT from ``failures.analysis_status``.
    Phase 13 made that denormalised column correct, but it stays a cache: an
    aggregate that reported coverage from a cache would understate it the
    moment a single write path was missed, and coverage is exactly the figure
    that must not quietly read low. A test asserts the two agree.

    The analysis row is the authoritative record of what the AI concluded
    (docs/06_DATA_MODEL.md section 56), and it is the same source the
    classification distribution above already uses.
    """
    return select(AIAnalysis.failure_id).where(
        AIAnalysis.is_current.is_(True),
        AIAnalysis.status == AIAnalysisStatus.COMPLETED,
    )


def failed_analysis_ids():
    """Failures whose current analysis attempt did not produce a result."""
    return select(AIAnalysis.failure_id).where(
        AIAnalysis.is_current.is_(True),
        AIAnalysis.status.in_(
            (AIAnalysisStatus.FAILED, AIAnalysisStatus.INVALID_OUTPUT)
        ),
    )


def backlogs(session: Session, *, is_demo_data: bool) -> Backlogs:
    """Counts of outstanding human work, each from its own authoritative table."""
    reviewed = select(HumanReview.failure_id).where(
        HumanReview.is_demo_data.is_(is_demo_data)
    )
    analysed = analysed_failure_ids()

    return Backlogs(
        failures_awaiting_analysis=count_rows(
            session,
            Failure,
            is_demo_data=is_demo_data,
            where=Failure.id.notin_(analysed),
        ),
        analyses_failed=count_rows(
            session,
            Failure,
            is_demo_data=is_demo_data,
            where=Failure.id.in_(failed_analysis_ids()),
        ),
        # "Requires review" means analysed but with no human decision on
        # record: an unanalysed failure is waiting on the AI, not on a person
        # (docs/02 FR-035 "Tests requiring review").
        failures_awaiting_review=count_rows(
            session,
            Failure,
            is_demo_data=is_demo_data,
            where=and_(Failure.id.in_(analysed), Failure.id.notin_(reviewed)),
        ),
        quarantine_open=count_rows(
            session,
            QuarantineReview,
            is_demo_data=is_demo_data,
            where=QuarantineReview.status == QuarantineReviewStatus.RECOMMENDED,
        ),
        jira_drafts_open=count_rows(
            session,
            JiraDraft,
            is_demo_data=is_demo_data,
            where=JiraDraft.status.in_(
                (
                    JiraDraftStatus.DRAFT,
                    JiraDraftStatus.UNDER_REVIEW,
                    JiraDraftStatus.EDITED,
                    JiraDraftStatus.APPROVED,
                )
            ),
        ),
        jira_drafts_failed_submission=count_rows(
            session,
            JiraDraft,
            is_demo_data=is_demo_data,
            where=JiraDraft.status == JiraDraftStatus.FAILED_SUBMISSION,
        ),
        jira_issues_created=count_rows(
            session, JiraIssue, is_demo_data=is_demo_data
        ),
    )


# --------------------------------------------------------------------- #
# Flakiness — persisted Phase 6 values only                             #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class FlakinessTotals:
    """Counts over persisted flakiness results, by level."""

    assessed_tests: int
    by_level: dict[FlakinessLevel, int]
    attention: int


def flakiness_totals(
    session: Session, *, is_demo_data: bool, suite_id: uuid.UUID | None = None
) -> FlakinessTotals:
    """Group the persisted flakiness results by level.

    These are read, never recomputed: the flakiness engine owns the score and
    the level (docs/08; Phase 6 is authoritative).
    """
    statement = (
        select(FlakinessResult.flakiness_level, func.count().label("total"))
        .select_from(FlakinessResult)
        .where(
            FlakinessResult.is_demo_data.is_(is_demo_data),
            FlakinessResult.is_current.is_(True),
        )
        .group_by(FlakinessResult.flakiness_level)
    )
    if suite_id is not None:
        statement = statement.join(
            TestCase, FlakinessResult.test_case_id == TestCase.id
        ).where(TestCase.suite_id == suite_id)

    by_level: dict[FlakinessLevel, int] = {}
    for row in session.execute(statement).all():
        by_level[row.flakiness_level] = row.total

    return FlakinessTotals(
        assessed_tests=sum(by_level.values()),
        by_level=by_level,
        attention=sum(by_level.get(level, 0) for level in ATTENTION_FLAKINESS_LEVELS),
    )


# --------------------------------------------------------------------- #
# Patterns                                                              #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class PatternTotals:
    signature_count: int
    cluster_count: int
    recurring_signature_count: int


def pattern_totals(session: Session, *, is_demo_data: bool) -> PatternTotals:
    """Signature and cluster counts, plus how many signatures recur.

    "Recurring" means a signature attached to more than one failure — the
    plainest reading of docs/02 FR-029 duplicate-failure awareness, and a
    count rather than a new similarity judgement.

    A signature carries no stored occurrence counter (Phase 8 derives every
    count from the failures at query time), so recurrence is a GROUP BY over
    the failures rather than a column comparison.
    """
    recurring = (
        select(func.count())
        .select_from(
            select(Failure.failure_signature_id)
            .where(
                Failure.failure_signature_id.isnot(None),
                Failure.is_demo_data.is_(is_demo_data),
            )
            .group_by(Failure.failure_signature_id)
            .having(func.count() > 1)
            .subquery("recurring_signatures")
        )
    )

    return PatternTotals(
        signature_count=count_rows(session, FailureSignature, is_demo_data=is_demo_data),
        cluster_count=count_rows(session, FailureCluster, is_demo_data=is_demo_data),
        recurring_signature_count=int(session.execute(recurring).scalar_one()),
    )


# --------------------------------------------------------------------- #
# AI coverage and agreement                                             #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class AnalysisCoverage:
    """How much of the failure population the AI has actually assessed."""

    failures_total: int
    failures_analysed: int
    analyses_completed: int
    reviews_recorded: int
    human_agreed: int
    human_overrode: int


def analysis_coverage(session: Session, *, is_demo_data: bool) -> AnalysisCoverage:
    """Coverage and AI/human agreement, from persisted records only."""
    from app.db.models.enums import HumanReviewDecision

    return AnalysisCoverage(
        failures_total=count_rows(session, Failure, is_demo_data=is_demo_data),
        # Same authoritative source as the backlog: the analysis rows, not
        # the denormalised failures.analysis_status cache.
        failures_analysed=count_rows(
            session,
            Failure,
            is_demo_data=is_demo_data,
            where=Failure.id.in_(analysed_failure_ids()),
        ),
        analyses_completed=count_rows(
            session,
            AIAnalysis,
            is_demo_data=is_demo_data,
            where=and_(
                AIAnalysis.is_current.is_(True),
                AIAnalysis.status == AIAnalysisStatus.COMPLETED,
            ),
        ),
        reviews_recorded=count_rows(session, HumanReview, is_demo_data=is_demo_data),
        # Agreement is read from the decision a person recorded, never
        # inferred by comparing strings.
        human_agreed=count_rows(
            session,
            HumanReview,
            is_demo_data=is_demo_data,
            where=HumanReview.decision == HumanReviewDecision.ACCEPT,
        ),
        human_overrode=count_rows(
            session,
            HumanReview,
            is_demo_data=is_demo_data,
            where=HumanReview.decision == HumanReviewDecision.OVERRIDE,
        ),
    )


# --------------------------------------------------------------------- #
# Trends                                                                #
# --------------------------------------------------------------------- #

Granularity = Literal["day", "week"]


@dataclass(frozen=True)
class TrendPoint:
    """One observed period. Periods with no data are simply absent."""

    period_start: datetime
    executions: int
    passed: int
    failed: int
    skipped: int
    failures: int
    runs: int


def execution_trend(
    session: Session,
    *,
    is_demo_data: bool,
    granularity: Granularity,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    suite_id: uuid.UUID | None = None,
) -> list[TrendPoint]:
    """Executions and failures per period, oldest first.

    Only periods that actually contain executions are returned. A period with
    no test runs is a period nobody ran tests in — emitting a zero for it
    would invent an observation, so the gap is left for the caller to render
    as a gap (Phase 12 brief: do not fabricate missing observations).
    """
    bucket = func.date_trunc(granularity, TestExecution.executed_at).label("period")

    statement = (
        select(
            bucket,
            func.count().label("executions"),
            func.count()
            .filter(TestExecution.status == ExecutionStatus.PASS)
            .label("passed"),
            func.count()
            .filter(TestExecution.status == ExecutionStatus.FAIL)
            .label("failed"),
            func.count()
            .filter(TestExecution.status == ExecutionStatus.SKIPPED)
            .label("skipped"),
            func.count(func.distinct(TestExecution.test_run_id)).label("runs"),
        )
        .select_from(TestExecution)
        .where(TestExecution.is_demo_data.is_(is_demo_data))
        .group_by(bucket)
        .order_by(bucket)
    )
    if date_from is not None:
        statement = statement.where(TestExecution.executed_at >= date_from)
    if date_to is not None:
        statement = statement.where(TestExecution.executed_at <= date_to)
    if suite_id is not None:
        statement = statement.join(
            TestCase, TestExecution.test_case_id == TestCase.id
        ).where(TestCase.suite_id == suite_id)

    rows = session.execute(statement).all()

    # Failures per period, counted separately: a failure record is not an
    # execution, and joining them would multiply the execution counts.
    failure_bucket = func.date_trunc(
        granularity, func.coalesce(Failure.failure_timestamp, Failure.created_at)
    ).label("period")
    failure_statement = (
        select(failure_bucket, func.count().label("failures"))
        .select_from(Failure)
        .where(Failure.is_demo_data.is_(is_demo_data))
        .group_by(failure_bucket)
    )
    failure_statement = _apply_failure_window(failure_statement, date_from, date_to)
    if suite_id is not None:
        failure_statement = (
            failure_statement.join(
                TestExecution, Failure.test_execution_id == TestExecution.id
            )
            .join(TestCase, TestExecution.test_case_id == TestCase.id)
            .where(TestCase.suite_id == suite_id)
        )
    failures_by_period = {
        row.period: row.failures for row in session.execute(failure_statement).all()
    }

    return [
        TrendPoint(
            period_start=row.period,
            executions=row.executions,
            passed=row.passed,
            failed=row.failed,
            skipped=row.skipped,
            failures=failures_by_period.get(row.period, 0),
            runs=row.runs,
        )
        for row in rows
    ]


def classification_trend(
    session: Session,
    *,
    is_demo_data: bool,
    granularity: Granularity,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> list[tuple[datetime, FailureClassification | None, int]]:
    """Effective classification counts per period, oldest first."""
    review = latest_review_subquery()
    analysis = current_analysis_subquery()
    effective = func.coalesce(review.c.final_classification, analysis.c.classification)
    bucket = func.date_trunc(
        granularity, func.coalesce(Failure.failure_timestamp, Failure.created_at)
    ).label("period")

    statement = (
        select(bucket, effective.label("classification"), func.count().label("total"))
        .select_from(Failure)
        .outerjoin(review, review.c.failure_id == Failure.id)
        .outerjoin(analysis, analysis.c.failure_id == Failure.id)
        .where(Failure.is_demo_data.is_(is_demo_data))
        .group_by(bucket, effective)
        .order_by(bucket)
    )
    statement = _apply_failure_window(statement, date_from, date_to)

    return [
        (row.period, row.classification, row.total)
        for row in session.execute(statement).all()
    ]


# --------------------------------------------------------------------- #
# Suites                                                                #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class SuiteRow:
    suite: TestSuite
    test_count: int


def list_suites(
    session: Session, *, is_demo_data: bool, search: str | None = None
) -> list[SuiteRow]:
    """Suites with how many tests belong to each."""
    from app.repositories.base import apply_search

    statement = (
        select(TestSuite, func.count(TestCase.id).label("test_count"))
        .select_from(TestSuite)
        .outerjoin(TestCase, TestCase.suite_id == TestSuite.id)
        .where(TestSuite.is_demo_data.is_(is_demo_data))
        .group_by(TestSuite.id)
        .order_by(TestSuite.name)
    )
    statement = apply_search(statement, search, [TestSuite.name])
    return [
        SuiteRow(suite=row[0], test_count=row.test_count)
        for row in session.execute(statement).all()
    ]


def get_suite(session: Session, suite_id: uuid.UUID) -> TestSuite | None:
    return session.get(TestSuite, suite_id)


def suite_test_count(session: Session, suite_id: uuid.UUID) -> int:
    return count_rows(session, TestCase, where=TestCase.suite_id == suite_id)


def suite_tests_requiring_review(
    session: Session, *, suite_id: uuid.UUID, is_demo_data: bool
) -> int:
    """Distinct tests in the suite with an analysed, unreviewed failure."""
    reviewed = select(HumanReview.failure_id)
    statement = (
        select(func.count(func.distinct(TestExecution.test_case_id)))
        .select_from(Failure)
        .join(TestExecution, Failure.test_execution_id == TestExecution.id)
        .join(TestCase, TestExecution.test_case_id == TestCase.id)
        .where(
            TestCase.suite_id == suite_id,
            Failure.is_demo_data.is_(is_demo_data),
            Failure.id.in_(analysed_failure_ids()),
            Failure.id.notin_(reviewed),
        )
    )
    return int(session.execute(statement).scalar_one())


# --------------------------------------------------------------------- #
# Run comparison                                                        #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class RunOutcome:
    """One run's per-test outcomes, keyed by test case."""

    totals: ExecutionTotals
    outcomes: dict[uuid.UUID, ExecutionStatus]
    signature_ids: set[uuid.UUID]


def run_outcomes(session: Session, run_id: uuid.UUID) -> RunOutcome:
    """Per-test outcomes for one run, for comparison against another.

    Bounded by one run, so materialising its executions is proportionate —
    a run holds one row per test, not the whole history.
    """
    rows = session.execute(
        select(TestExecution.test_case_id, TestExecution.status).where(
            TestExecution.test_run_id == run_id
        )
    ).all()

    outcomes = {row.test_case_id: row.status for row in rows}
    totals = ExecutionTotals(
        total=len(rows),
        passed=sum(1 for row in rows if row.status is ExecutionStatus.PASS),
        failed=sum(1 for row in rows if row.status is ExecutionStatus.FAIL),
        skipped=sum(1 for row in rows if row.status is ExecutionStatus.SKIPPED),
        other=sum(
            1
            for row in rows
            if row.status
            not in (ExecutionStatus.PASS, ExecutionStatus.FAIL, ExecutionStatus.SKIPPED)
        ),
    )

    signature_ids = {
        row[0]
        for row in session.execute(
            select(Failure.failure_signature_id)
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .where(
                TestExecution.test_run_id == run_id,
                Failure.failure_signature_id.isnot(None),
            )
            .distinct()
        ).all()
    }

    return RunOutcome(totals=totals, outcomes=outcomes, signature_ids=signature_ids)


# --------------------------------------------------------------------- #
# Search                                                                #
# --------------------------------------------------------------------- #


@dataclass(frozen=True)
class SearchHit:
    """One matched record, reduced to what a result list needs."""

    resource_type: str
    id: uuid.UUID
    title: str
    subtitle: str | None
    matched_on: str


def search_all(
    session: Session,
    *,
    term: str,
    is_demo_data: bool,
    types: tuple[str, ...],
    limit_per_type: int,
) -> list[SearchHit]:
    """Search the resources docs/10 section 47 names.

    Every branch is a parameterised ILIKE with LIKE wildcards escaped by
    ``like_pattern`` — user input is never concatenated into SQL.
    """
    from app.repositories.base import like_pattern

    pattern = like_pattern(term)
    hits: list[SearchHit] = []

    if "test_case" in types:
        rows = session.execute(
            select(TestCase, TestSuite.name)
            .outerjoin(TestSuite, TestCase.suite_id == TestSuite.id)
            .where(
                TestCase.is_demo_data.is_(is_demo_data),
                or_(
                    TestCase.name.ilike(pattern, escape="\\"),
                    TestCase.stable_test_identifier.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(TestCase.name)
            .limit(limit_per_type)
        ).all()
        hits += [
            SearchHit(
                resource_type="test_case",
                id=row[0].id,
                title=row[0].name,
                subtitle=row[1],
                matched_on="Test name or identifier",
            )
            for row in rows
        ]

    if "test_run" in types:
        rows = session.execute(
            select(TestRun)
            .where(
                TestRun.is_demo_data.is_(is_demo_data),
                or_(
                    TestRun.name.ilike(pattern, escape="\\"),
                    TestRun.external_run_id.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(TestRun.created_at.desc())
            .limit(limit_per_type)
        ).scalars().all()
        hits += [
            SearchHit(
                resource_type="test_run",
                id=run.id,
                title=run.name or run.external_run_id or str(run.id),
                subtitle=run.framework,
                matched_on="Run",
            )
            for run in rows
        ]

    if "failure" in types:
        rows = session.execute(
            select(Failure, TestCase.name)
            .join(TestExecution, Failure.test_execution_id == TestExecution.id)
            .join(TestCase, TestExecution.test_case_id == TestCase.id)
            .where(
                Failure.is_demo_data.is_(is_demo_data),
                or_(
                    Failure.raw_error_message.ilike(pattern, escape="\\"),
                    Failure.exception_type.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Failure.created_at.desc())
            .limit(limit_per_type)
        ).all()
        hits += [
            SearchHit(
                resource_type="failure",
                id=row[0].id,
                title=row[1],
                subtitle=row[0].exception_type or "Failure",
                matched_on="Error message",
            )
            for row in rows
        ]

    if "failure_signature" in types:
        rows = session.execute(
            select(FailureSignature)
            .where(
                FailureSignature.is_demo_data.is_(is_demo_data),
                or_(
                    FailureSignature.normalized_error_pattern.ilike(
                        pattern, escape="\\"
                    ),
                    FailureSignature.exception_type.ilike(pattern, escape="\\"),
                    FailureSignature.endpoint.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(FailureSignature.created_at.desc())
            .limit(limit_per_type)
        ).scalars().all()
        hits += [
            SearchHit(
                resource_type="failure_signature",
                id=signature.id,
                title=signature.normalized_error_pattern or signature.signature_key,
                subtitle=signature.exception_type,
                matched_on="Failure signature",
            )
            for signature in rows
        ]

    if "failure_cluster" in types:
        rows = session.execute(
            select(FailureCluster)
            .where(
                FailureCluster.is_demo_data.is_(is_demo_data),
                or_(
                    FailureCluster.name.ilike(pattern, escape="\\"),
                    FailureCluster.description.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(FailureCluster.occurrence_count.desc())
            .limit(limit_per_type)
        ).scalars().all()
        hits += [
            SearchHit(
                resource_type="failure_cluster",
                id=cluster.id,
                title=cluster.name,
                subtitle=cluster.description,
                matched_on="Cluster",
            )
            for cluster in rows
        ]

    if "jira_issue" in types:
        rows = session.execute(
            select(JiraIssue)
            .where(
                JiraIssue.is_demo_data.is_(is_demo_data),
                JiraIssue.external_issue_key.ilike(pattern, escape="\\"),
            )
            .order_by(JiraIssue.created_at.desc())
            .limit(limit_per_type)
        ).scalars().all()
        hits += [
            SearchHit(
                resource_type="jira_issue",
                id=issue.id,
                title=issue.external_issue_key,
                subtitle=issue.jira_project,
                matched_on="Jira issue key",
            )
            for issue in rows
        ]

    return hits


# --------------------------------------------------------------------- #
# Evidence                                                              #
# --------------------------------------------------------------------- #


def evidence_for_failure(session: Session, failure_id: uuid.UUID) -> list[Evidence]:
    """Every evidence record attached to a failure, in a stable order."""
    return list(
        session.execute(
            select(Evidence)
            .where(Evidence.failure_id == failure_id)
            .order_by(Evidence.evidence_type, Evidence.created_at, Evidence.id)
        )
        .scalars()
        .all()
    )


def get_evidence(session: Session, evidence_id: uuid.UUID) -> Evidence | None:
    return session.get(Evidence, evidence_id)


__all__ = [
    "ATTENTION_FLAKINESS_LEVELS",
    "VALID_OUTCOMES",
    "AnalysisCoverage",
    "Backlogs",
    "ClassificationRow",
    "ExecutionTotals",
    "FlakinessTotals",
    "PatternTotals",
    "RunOutcome",
    "SearchHit",
    "SuiteRow",
    "TrendPoint",
    "analysis_coverage",
    "backlogs",
    "classification_distribution",
    "classification_trend",
    "count_rows",
    "count_runs",
    "current_analysis_subquery",
    "evidence_for_failure",
    "execution_totals",
    "execution_trend",
    "flakiness_totals",
    "get_evidence",
    "get_suite",
    "latest_review_subquery",
    "list_suites",
    "pattern_totals",
    "run_outcomes",
    "search_all",
    "suite_test_count",
    "suite_tests_requiring_review",
]
