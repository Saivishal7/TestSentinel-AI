"""Analytics assembly.

Sits above the existing intelligence layers and consumes their authoritative
results. It computes nothing they own:

    flakiness score/level  -> read from FlakinessResult   (Phase 6)
    confidence             -> read from AIAnalysis        (Phase 7)
    signature / cluster    -> read as persisted           (Phase 8)
    final decision         -> read from HumanReview       (Phase 9)
    Jira state             -> read from JiraDraft/Issue   (Phase 10)

The only arithmetic here is counting and rate division, and even that follows
one rule: a rate over a zero denominator is None, never 0. "No executions" and
"nothing passed" are different facts and the API keeps them apart
(docs/10_API_SPECIFICATION.md section 65).

Reference: docs/02_REQUIREMENTS.md FR-035..FR-040
           docs/10_API_SPECIFICATION.md sections 44, 45, 46, 47
           docs/03_FEATURE_SPECIFICATION.md section 17
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationFailedError
from app.db.models.enums import FailureClassification
from app.repositories import analytics as repo
from app.repositories.test_runs import get_test_run
from app.schemas.analytics import (
    AnalysisCoverageSummary,
    AnalyticsScope,
    BacklogSummary,
    ClassificationCount,
    ClassificationDistribution,
    ClassificationTrendPoint,
    DashboardResponse,
    ExecutionSummary,
    FlakinessLevelCount,
    FlakinessSummary,
    PatternSummary,
    RunComparisonResponse,
    RunComparisonSide,
    SearchResponse,
    SearchResult,
    SuiteHealthResponse,
    SuiteListItem,
    TrendPointResponse,
    TrendResponse,
)

#: Rates are reported to two decimal places on a 0-100 scale, the same
#: precision and scale as the flakiness engine's persisted values.
_RATE_QUANTUM = Decimal("0.01")

#: Resources docs/10 section 47 names as searchable.
SEARCHABLE_TYPES = (
    "test_case",
    "test_run",
    "failure",
    "failure_signature",
    "failure_cluster",
    "jira_issue",
)

MAX_SEARCH_TERM = 200
MIN_SEARCH_TERM = 2
DEFAULT_SEARCH_LIMIT = 10
MAX_SEARCH_LIMIT = 50

VALID_GRANULARITIES = ("day", "week")


def percentage(numerator: int, denominator: int) -> Decimal | None:
    """A percentage, or None when the question has no answer.

    Returning 0 for an empty denominator would state that nothing passed out
    of nothing, which is a measurement nobody made.
    """
    if denominator <= 0:
        return None
    return (Decimal(numerator) * 100 / Decimal(denominator)).quantize(
        _RATE_QUANTUM, rounding=ROUND_HALF_UP
    )


class AnalyticsService:
    """Assembles dashboard, trend, suite-health, comparison and search views."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # -- scope ----------------------------------------------------------

    def _scope(
        self,
        *,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        suite_id: uuid.UUID | None = None,
    ) -> AnalyticsScope:
        """The demo/real boundary and any window, stated on every response.

        Demo mode decides which population the figures describe. The two are
        never blended into one number (docs/10 section 64).
        """
        return AnalyticsScope(
            is_demo_data=get_settings().demo_mode,
            date_from=date_from,
            date_to=date_to,
            suite_id=suite_id,
        )

    # -- shared builders -------------------------------------------------

    def _executions(
        self,
        *,
        is_demo_data: bool,
        date_from: datetime | None,
        date_to: datetime | None,
        suite_id: uuid.UUID | None,
    ) -> ExecutionSummary:
        totals = repo.execution_totals(
            self._session,
            is_demo_data=is_demo_data,
            date_from=date_from,
            date_to=date_to,
            suite_id=suite_id,
        )
        return ExecutionSummary(
            total_executions=totals.total,
            passed=totals.passed,
            failed=totals.failed,
            skipped=totals.skipped,
            other=totals.other,
            valid_executions=totals.valid,
            pass_rate=percentage(totals.passed, totals.valid),
            failure_rate=percentage(totals.failed, totals.valid),
        )

    def _classifications(
        self,
        *,
        is_demo_data: bool,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        suite_id: uuid.UUID | None = None,
    ) -> ClassificationDistribution:
        rows = repo.classification_distribution(
            self._session,
            is_demo_data=is_demo_data,
            date_from=date_from,
            date_to=date_to,
            suite_id=suite_id,
        )

        counts = [
            ClassificationCount(
                classification=row.classification,
                total=row.total,
                human_decided=row.human_decided,
            )
            for row in rows
            if row.classification is not None
        ]
        # A stable order so the same distribution always renders the same way.
        order = {value: index for index, value in enumerate(FailureClassification)}
        counts.sort(key=lambda item: order.get(item.classification, 99))

        unclassified = sum(
            row.total for row in rows if row.classification is None
        )
        return ClassificationDistribution(
            total_failures=sum(row.total for row in rows),
            unclassified=unclassified,
            counts=counts,
        )

    def _flakiness(
        self, *, is_demo_data: bool, suite_id: uuid.UUID | None = None
    ) -> FlakinessSummary:
        totals = repo.flakiness_totals(
            self._session, is_demo_data=is_demo_data, suite_id=suite_id
        )
        return FlakinessSummary(
            assessed_tests=totals.assessed_tests,
            attention_tests=totals.attention,
            by_level=[
                FlakinessLevelCount(level=level, total=total)
                for level, total in sorted(
                    totals.by_level.items(), key=lambda item: item[0].value
                )
            ],
        )

    # -- dashboard -------------------------------------------------------

    def dashboard(
        self,
        *,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> DashboardResponse:
        """Everything docs/10 section 44 lists, from persisted records."""
        scope = self._scope(date_from=date_from, date_to=date_to)
        demo = scope.is_demo_data

        coverage = repo.analysis_coverage(self._session, is_demo_data=demo)
        backlog = repo.backlogs(self._session, is_demo_data=demo)
        patterns = repo.pattern_totals(self._session, is_demo_data=demo)
        classifications = self._classifications(
            is_demo_data=demo, date_from=date_from, date_to=date_to
        )

        return DashboardResponse(
            scope=scope,
            generated_at=datetime.now(UTC),
            total_runs=repo.count_runs(
                self._session,
                is_demo_data=demo,
                date_from=date_from,
                date_to=date_to,
            ),
            executions=self._executions(
                is_demo_data=demo,
                date_from=date_from,
                date_to=date_to,
                suite_id=None,
            ),
            total_failures=classifications.total_failures,
            classifications=classifications,
            backlog=BacklogSummary(
                failures_awaiting_analysis=backlog.failures_awaiting_analysis,
                analyses_failed=backlog.analyses_failed,
                failures_awaiting_review=backlog.failures_awaiting_review,
                quarantine_open=backlog.quarantine_open,
                jira_drafts_open=backlog.jira_drafts_open,
                jira_drafts_failed_submission=backlog.jira_drafts_failed_submission,
                jira_issues_created=backlog.jira_issues_created,
            ),
            flakiness=self._flakiness(is_demo_data=demo),
            patterns=PatternSummary(
                signature_count=patterns.signature_count,
                cluster_count=patterns.cluster_count,
                recurring_signature_count=patterns.recurring_signature_count,
            ),
            coverage=AnalysisCoverageSummary(
                failures_total=coverage.failures_total,
                failures_analysed=coverage.failures_analysed,
                analysis_coverage_rate=percentage(
                    coverage.failures_analysed, coverage.failures_total
                ),
                analyses_completed=coverage.analyses_completed,
                reviews_recorded=coverage.reviews_recorded,
                human_agreed=coverage.human_agreed,
                human_overrode=coverage.human_overrode,
                agreement_rate=percentage(
                    coverage.human_agreed, coverage.reviews_recorded
                ),
            ),
        )

    # -- trends ----------------------------------------------------------

    def trends(
        self,
        *,
        granularity: str = "day",
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        suite_id: uuid.UUID | None = None,
    ) -> TrendResponse:
        """Time series over periods that actually contain observations."""
        if granularity not in VALID_GRANULARITIES:
            raise ValidationFailedError(
                "Unsupported granularity.",
                details={
                    "granularity": granularity,
                    "supported": list(VALID_GRANULARITIES),
                },
            )
        if date_from is not None and date_to is not None and date_from > date_to:
            raise ValidationFailedError(
                "date_from must not be after date_to.",
                details={"date_from": str(date_from), "date_to": str(date_to)},
            )

        scope = self._scope(
            date_from=date_from, date_to=date_to, suite_id=suite_id
        )
        demo = scope.is_demo_data

        points = [
            TrendPointResponse(
                period_start=point.period_start,
                runs=point.runs,
                executions=point.executions,
                passed=point.passed,
                failed=point.failed,
                skipped=point.skipped,
                failures=point.failures,
                pass_rate=percentage(point.passed, point.passed + point.failed),
                failure_rate=percentage(point.failed, point.passed + point.failed),
            )
            for point in repo.execution_trend(
                self._session,
                is_demo_data=demo,
                granularity=granularity,  # type: ignore[arg-type]
                date_from=date_from,
                date_to=date_to,
                suite_id=suite_id,
            )
        ]

        grouped: dict[datetime, list[ClassificationCount]] = {}
        for period, classification, total in repo.classification_trend(
            self._session,
            is_demo_data=demo,
            granularity=granularity,  # type: ignore[arg-type]
            date_from=date_from,
            date_to=date_to,
        ):
            if classification is None:
                continue
            grouped.setdefault(period, []).append(
                ClassificationCount(
                    classification=classification, total=total, human_decided=0
                )
            )

        return TrendResponse(
            scope=scope,
            granularity=granularity,
            points=points,
            classification_points=[
                ClassificationTrendPoint(period_start=period, counts=counts)
                for period, counts in sorted(grouped.items())
            ],
        )

    # -- suites ----------------------------------------------------------

    def list_suites(self, *, search: str | None = None) -> list[SuiteListItem]:
        scope = self._scope()
        return [
            SuiteListItem(suite=row.suite, test_count=row.test_count)
            for row in repo.list_suites(
                self._session, is_demo_data=scope.is_demo_data, search=search
            )
        ]

    def suite_health(self, suite_id: uuid.UUID) -> SuiteHealthResponse:
        """Suite health components (docs/10 section 45, docs/02 FR-038).

        No composite score: see ``SuiteHealthResponse``.
        """
        suite = repo.get_suite(self._session, suite_id)
        if suite is None:
            raise NotFoundError(
                "The test suite does not exist.", code="TEST_SUITE_NOT_FOUND"
            )

        scope = self._scope(suite_id=suite_id)
        demo = scope.is_demo_data
        classifications = self._classifications(is_demo_data=demo, suite_id=suite_id)

        trend = [
            TrendPointResponse(
                period_start=point.period_start,
                runs=point.runs,
                executions=point.executions,
                passed=point.passed,
                failed=point.failed,
                skipped=point.skipped,
                failures=point.failures,
                pass_rate=percentage(point.passed, point.passed + point.failed),
                failure_rate=percentage(point.failed, point.passed + point.failed),
            )
            for point in repo.execution_trend(
                self._session,
                is_demo_data=demo,
                granularity="day",
                suite_id=suite_id,
            )
        ]

        return SuiteHealthResponse(
            scope=scope,
            suite=suite,
            generated_at=datetime.now(UTC),
            total_tests=repo.suite_test_count(self._session, suite_id),
            executions=self._executions(
                is_demo_data=demo,
                date_from=None,
                date_to=None,
                suite_id=suite_id,
            ),
            total_failures=classifications.total_failures,
            classifications=classifications,
            flakiness=self._flakiness(is_demo_data=demo, suite_id=suite_id),
            tests_requiring_review=repo.suite_tests_requiring_review(
                self._session, suite_id=suite_id, is_demo_data=demo
            ),
            trend=trend,
        )

    # -- run comparison --------------------------------------------------

    def compare_runs(
        self, run_a_id: uuid.UUID, run_b_id: uuid.UUID
    ) -> RunComparisonResponse:
        """Compare two runs (docs/10 section 46).

        "New" and "resolved" are decided per test case, which is the only
        stable identity across two runs — comparing execution ids would
        compare different rows rather than the same test.
        """
        if run_a_id == run_b_id:
            raise ValidationFailedError(
                "Two different runs are needed for a comparison.",
                details={"run_a": str(run_a_id), "run_b": str(run_b_id)},
            )

        run_a = get_test_run(self._session, run_a_id)
        if run_a is None:
            raise NotFoundError(
                "Test run run_a does not exist.", code="TEST_RUN_NOT_FOUND"
            )
        run_b = get_test_run(self._session, run_b_id)
        if run_b is None:
            raise NotFoundError(
                "Test run run_b does not exist.", code="TEST_RUN_NOT_FOUND"
            )

        from app.db.models.enums import ExecutionStatus

        outcome_a = repo.run_outcomes(self._session, run_a_id)
        outcome_b = repo.run_outcomes(self._session, run_b_id)

        def failed(outcome, test_case_id: uuid.UUID) -> bool:
            return outcome.outcomes.get(test_case_id) is ExecutionStatus.FAIL

        def passed(outcome, test_case_id: uuid.UUID) -> bool:
            return outcome.outcomes.get(test_case_id) is ExecutionStatus.PASS

        new_failures = sorted(
            (
                test_case_id
                for test_case_id in outcome_b.outcomes
                if failed(outcome_b, test_case_id)
                and not failed(outcome_a, test_case_id)
            ),
            key=str,
        )
        resolved = sorted(
            (
                test_case_id
                for test_case_id in outcome_a.outcomes
                if failed(outcome_a, test_case_id) and passed(outcome_b, test_case_id)
            ),
            key=str,
        )
        still_failing = sorted(
            (
                test_case_id
                for test_case_id in outcome_a.outcomes
                if failed(outcome_a, test_case_id) and failed(outcome_b, test_case_id)
            ),
            key=str,
        )

        summary_a = _summarise(outcome_a.totals)
        summary_b = _summarise(outcome_b.totals)

        return RunComparisonResponse(
            run_a=RunComparisonSide(
                run_id=run_a.id,
                name=run_a.name,
                started_at=run_a.started_at,
                executions=summary_a,
            ),
            run_b=RunComparisonSide(
                run_id=run_b.id,
                name=run_b.name,
                started_at=run_b.started_at,
                executions=summary_b,
            ),
            total_test_change=outcome_b.totals.total - outcome_a.totals.total,
            new_failures=new_failures,
            resolved_failures=resolved,
            still_failing=still_failing,
            new_failure_signature_ids=sorted(
                outcome_b.signature_ids - outcome_a.signature_ids, key=str
            ),
            # A change between two rates only exists when both rates do.
            pass_rate_change=_difference(summary_a.pass_rate, summary_b.pass_rate),
            failure_rate_change=_difference(
                summary_a.failure_rate, summary_b.failure_rate
            ),
        )

    # -- search ----------------------------------------------------------

    def search(
        self,
        *,
        term: str,
        types: tuple[str, ...] | None = None,
        limit_per_type: int = DEFAULT_SEARCH_LIMIT,
    ) -> SearchResponse:
        """Search the resources docs/10 section 47 names.

        The term is validated and length-bounded, then passed to parameterised
        ILIKE queries with wildcards escaped. It is never interpolated into
        SQL, and it is never echoed anywhere that would execute it.
        """
        cleaned = (term or "").strip()
        if len(cleaned) < MIN_SEARCH_TERM:
            raise ValidationFailedError(
                f"Enter at least {MIN_SEARCH_TERM} characters to search.",
                details={"min_length": MIN_SEARCH_TERM},
            )
        if len(cleaned) > MAX_SEARCH_TERM:
            raise ValidationFailedError(
                "The search term is too long.",
                details={"max_length": MAX_SEARCH_TERM},
            )

        selected = tuple(types) if types else SEARCHABLE_TYPES
        unsupported = [name for name in selected if name not in SEARCHABLE_TYPES]
        if unsupported:
            raise ValidationFailedError(
                "Unsupported search type.",
                details={
                    "unsupported": unsupported,
                    "supported": list(SEARCHABLE_TYPES),
                },
            )

        bounded = max(1, min(limit_per_type, MAX_SEARCH_LIMIT))
        scope = self._scope()

        hits = repo.search_all(
            self._session,
            term=cleaned,
            is_demo_data=scope.is_demo_data,
            types=selected,
            limit_per_type=bounded,
        )

        return SearchResponse(
            query=cleaned,
            total=len(hits),
            searched_types=list(selected),
            results=[
                SearchResult(
                    resource_type=hit.resource_type,
                    id=hit.id,
                    title=hit.title,
                    subtitle=hit.subtitle,
                    matched_on=hit.matched_on,
                )
                for hit in hits
            ],
        )


def _summarise(totals: repo.ExecutionTotals) -> ExecutionSummary:
    return ExecutionSummary(
        total_executions=totals.total,
        passed=totals.passed,
        failed=totals.failed,
        skipped=totals.skipped,
        other=totals.other,
        valid_executions=totals.valid,
        pass_rate=percentage(totals.passed, totals.valid),
        failure_rate=percentage(totals.failed, totals.valid),
    )


def _difference(before: Decimal | None, after: Decimal | None) -> Decimal | None:
    """The change between two rates, or None when either side has no rate."""
    if before is None or after is None:
        return None
    return after - before


__all__ = [
    "AnalyticsService",
    "DEFAULT_SEARCH_LIMIT",
    "MAX_SEARCH_LIMIT",
    "MAX_SEARCH_TERM",
    "MIN_SEARCH_TERM",
    "SEARCHABLE_TYPES",
    "VALID_GRANULARITIES",
    "percentage",
]
