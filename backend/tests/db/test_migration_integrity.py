"""A migration run over a populated database preserves what is already there.

docs/13_TESTING_AND_ACCEPTANCE.md section 92 lists exactly what any migration
must not disturb:

    existing data, foreign keys, indexes, required fields,
    historical relationships, and the application still starting

and states the rule plainly: migrations must not silently destroy analysis
history.

``tests/db/test_migration.py`` already proves the migration chain builds the
right SCHEMA on an empty database. Nothing proved what happens when it runs
over a database that already holds records, which is the only case that
matters in production and the one where a data migration can do damage. Phase
13 added exactly such a migration - ``e5b7c19f4d02`` rewrites two columns on
every failure - so this fills that gap.

The approach: seed a complete traceability chain, capture it, run the
migration machinery over the populated database, and prove every authoritative
record came back unchanged. The AIAnalysis and HumanReview rows are checked
field by field, because those are the two the documentation singles out as
history that must survive.

Reference: docs/13_TESTING_AND_ACCEPTANCE.md sections 12, 81, 92
           docs/06_DATA_MODEL.md sections 39, 55, 56
"""

from __future__ import annotations

import importlib.util
import pathlib

import pytest
from sqlalchemy import Engine, func, inspect, text
from sqlalchemy.orm import Session

from app.db.models import (
    AIAnalysis,
    AIAnalysisStatus,
    Evidence,
    EvidenceType,
    ExecutionStatus,
    Failure,
    FailureClassification,
    HumanReview,
    HumanReviewDecision,
    JiraDraft,
    JiraDraftStatus,
)

# Aliased to names that do not begin with "Test". pytest collects any
# module-level class whose name starts with that prefix, so importing the ORM
# models under their own names makes it try to collect TestRun and
# TestExecution as test classes and warn that it cannot. The models are
# unchanged; only the local name differs.
from app.db.models import TestExecution as ExecutionModel
from app.db.models import TestRun as RunModel
from tests.db.conftest import (
    make_analysis,
    make_execution,
    make_failure,
    make_run,
    make_suite,
    make_test_case,
)

BACKFILL = (
    pathlib.Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "e5b7c19f4d02_phase_13_backfill_derived_failure_state.py"
)


def _backfill_sql() -> tuple[str, str]:
    spec = importlib.util.spec_from_file_location("backfill_for_integrity", BACKFILL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.BACKFILL_FAILURES, module.BACKFILL_RUNS


def seed_full_chain(session: Session) -> dict:
    """One record of every kind in the documented traceability chain."""
    suite = make_suite(session)
    test_case = make_test_case(session, suite=suite)
    run = make_run(session, suite=suite)
    execution = make_execution(
        session, run=run, test_case=test_case, status=ExecutionStatus.FAIL
    )
    failure = make_failure(
        session,
        execution=execution,
        raw_error_message="Expected 200 but got 500",
        stack_trace="at com.example.Checkout.pay(Checkout.java:88)",
        exception_type="java.lang.AssertionError",
    )
    evidence = Evidence(
        test_execution_id=execution.id,
        failure_id=failure.id,
        evidence_type=EvidenceType.STACK_TRACE,
        content="at com.example.Checkout.pay(Checkout.java:88)",
        is_available=True,
    )
    session.add(evidence)

    superseded = make_analysis(
        session,
        failure=failure,
        analysis_version=1,
        status=AIAnalysisStatus.COMPLETED,
        classification=FailureClassification.FLAKY_UNSTABLE_TEST,
        confidence_score=41,
        is_current=False,
        summary="First conclusion, later superseded.",
    )
    current = make_analysis(
        session,
        failure=failure,
        analysis_version=2,
        status=AIAnalysisStatus.COMPLETED,
        classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
        confidence_score=72,
        is_current=True,
        summary="The checkout service returned 500.",
    )

    first_review = HumanReview(
        failure_id=failure.id,
        analysis_id=current.id,
        decision=HumanReviewDecision.ACCEPT,
        final_classification=FailureClassification.GENUINE_FUNCTIONAL_DEFECT,
        reviewer_id="qa.lead",
        notes="Agreed with the assessment.",
        created_at=func.clock_timestamp(),
    )
    session.add(first_review)
    session.flush()
    session.refresh(first_review, ["created_at"])

    second_review = HumanReview(
        failure_id=failure.id,
        analysis_id=current.id,
        decision=HumanReviewDecision.OVERRIDE,
        final_classification=FailureClassification.TEST_SCRIPT_ISSUE,
        reviewer_id="qa.lead",
        notes="On reflection the selector is at fault.",
        created_at=func.clock_timestamp(),
    )
    session.add(second_review)
    session.flush()
    session.refresh(second_review, ["created_at"])

    draft = JiraDraft(
        failure_id=failure.id,
        analysis_id=current.id,
        human_review_id=second_review.id,
        status=JiraDraftStatus.DRAFT,
        title="checkout_with_coupon failed",
    )
    session.add(draft)
    session.flush()

    return {
        "run": run,
        "execution": execution,
        "failure": failure,
        "evidence": evidence,
        "superseded": superseded,
        "current": current,
        "first_review": first_review,
        "second_review": second_review,
        "draft": draft,
    }


def snapshot_analysis(analysis: AIAnalysis) -> tuple:
    return (
        analysis.id,
        analysis.failure_id,
        analysis.analysis_version,
        analysis.is_current,
        analysis.status,
        analysis.classification,
        analysis.confidence_score,
        analysis.summary,
    )


def snapshot_review(review: HumanReview) -> tuple:
    return (
        review.id,
        review.failure_id,
        review.analysis_id,
        review.decision,
        review.final_classification,
        review.reviewer_id,
        review.notes,
        review.created_at,
    )


@pytest.mark.db
class TestMigrationOverPopulatedDatabase:
    def test_analysis_history_survives_the_data_migration(self, session: Session):
        """The rule docs/13 section 92 states outright.

        Both analysis versions must come back exactly as written - including
        the superseded one, which is the row a migration is most likely to
        treat as disposable.
        """
        chain = seed_full_chain(session)
        before = {
            "superseded": snapshot_analysis(chain["superseded"]),
            "current": snapshot_analysis(chain["current"]),
        }

        failures_sql, runs_sql = _backfill_sql()
        session.execute(text(failures_sql))
        session.execute(text(runs_sql))
        session.expire_all()

        assert snapshot_analysis(chain["superseded"]) == before["superseded"]
        assert snapshot_analysis(chain["current"]) == before["current"]

    def test_review_history_survives_the_data_migration(self, session: Session):
        """Both decisions, including the one that was superseded."""
        chain = seed_full_chain(session)
        before = {
            "first": snapshot_review(chain["first_review"]),
            "second": snapshot_review(chain["second_review"]),
        }

        failures_sql, runs_sql = _backfill_sql()
        session.execute(text(failures_sql))
        session.execute(text(runs_sql))
        session.expire_all()

        assert snapshot_review(chain["first_review"]) == before["first"]
        assert snapshot_review(chain["second_review"]) == before["second"]

    def test_source_evidence_and_error_text_survive(self, session: Session):
        chain = seed_full_chain(session)
        failure = chain["failure"]
        evidence = chain["evidence"]
        before = (
            failure.raw_error_message,
            failure.stack_trace,
            failure.exception_type,
            failure.failure_timestamp,
            evidence.content,
            evidence.evidence_type,
        )

        failures_sql, runs_sql = _backfill_sql()
        session.execute(text(failures_sql))
        session.execute(text(runs_sql))
        session.expire_all()

        assert (
            failure.raw_error_message,
            failure.stack_trace,
            failure.exception_type,
            failure.failure_timestamp,
            evidence.content,
            evidence.evidence_type,
        ) == before

    def test_the_traceability_chain_still_joins_end_to_end(self, session: Session):
        """Foreign keys and historical relationships, after the migration."""
        chain = seed_full_chain(session)

        failures_sql, runs_sql = _backfill_sql()
        session.execute(text(failures_sql))
        session.execute(text(runs_sql))
        session.expire_all()

        row = session.execute(
            text(
                """
                SELECT r.id, e.id, f.id, a.id, hr.id, jd.id
                  FROM test_runs r
                  JOIN test_executions e ON e.test_run_id = r.id
                  JOIN failures f ON f.test_execution_id = e.id
                  JOIN ai_analyses a ON a.failure_id = f.id AND a.is_current IS TRUE
                  JOIN human_reviews hr ON hr.failure_id = f.id
                  JOIN jira_drafts jd ON jd.human_review_id = hr.id
                 WHERE f.id = :failure_id
                """
            ),
            {"failure_id": chain["failure"].id},
        ).first()

        assert row is not None, "the chain no longer joins after the migration"
        assert row[0] == chain["run"].id
        assert row[3] == chain["current"].id
        assert row[5] == chain["draft"].id

    def test_the_migration_writes_only_the_two_derived_columns(
        self, session: Session
    ):
        """Everything else on the failure and the run is left alone."""
        chain = seed_full_chain(session)
        failure, run = chain["failure"], chain["run"]
        failure_before = {
            column.key: getattr(failure, column.key)
            for column in Failure.__table__.columns
            if column.key not in ("failure_type", "analysis_status")
        }
        run_before = {
            column.key: getattr(run, column.key)
            for column in RunModel.__table__.columns
            if column.key != "analysis_status"
        }

        failures_sql, runs_sql = _backfill_sql()
        session.execute(text(failures_sql))
        session.execute(text(runs_sql))
        session.expire_all()

        for key, value in failure_before.items():
            assert getattr(failure, key) == value, f"failures.{key} changed"
        for key, value in run_before.items():
            assert getattr(run, key) == value, f"test_runs.{key} changed"

    def test_no_row_is_added_or_removed_by_the_migration(self, session: Session):
        seed_full_chain(session)
        tables = [
            RunModel,
            ExecutionModel,
            Failure,
            Evidence,
            AIAnalysis,
            HumanReview,
            JiraDraft,
        ]
        before = {
            model.__name__: session.execute(
                func.count().select().select_from(model.__table__)
            ).scalar_one()
            for model in tables
        }

        failures_sql, runs_sql = _backfill_sql()
        session.execute(text(failures_sql))
        session.execute(text(runs_sql))

        after = {
            model.__name__: session.execute(
                func.count().select().select_from(model.__table__)
            ).scalar_one()
            for model in tables
        }
        assert after == before


@pytest.mark.db
class TestSchemaSurvivesTheMigration:
    """Section 92's structural list, asserted after the chain has run."""

    def test_required_fields_are_still_required(self, migrated_engine: Engine):
        inspector = inspect(migrated_engine)
        required = {
            "failures": ["test_execution_id", "failure_type", "analysis_status"],
            "ai_analyses": ["failure_id", "analysis_version", "status"],
            "human_reviews": ["failure_id", "decision"],
            "test_executions": ["test_run_id", "test_case_id", "status"],
        }
        for table, columns in required.items():
            actual = {c["name"]: c for c in inspector.get_columns(table)}
            for column in columns:
                assert column in actual, f"{table}.{column} is missing"
                assert actual[column]["nullable"] is False, (
                    f"{table}.{column} became nullable"
                )

    def test_the_indexes_the_documented_filters_rely_on_still_exist(
        self, migrated_engine: Engine
    ):
        """A dropped index would not fail a test - it would just be slow.

        These two back the classification and analysis_status filters that
        Phase 13 made real, so they are named explicitly.
        """
        names = {
            index["name"] for index in inspect(migrated_engine).get_indexes("failures")
        }
        assert "ix_failures_failure_type" in names
        assert "ix_failures_analysis_status" in names

    def test_the_application_still_starts_against_the_migrated_schema(
        self, migrated_engine: Engine
    ):
        """Section 92's last item, and the one a schema check cannot answer."""
        from app.main import create_app

        app = create_app()
        assert app is not None

        # Read the paths from the OpenAPI schema rather than app.routes: this
        # FastAPI version wraps an included router in an object that does not
        # expose .path, so walking routes silently sees only the docs routes.
        paths = set(app.openapi()["paths"])
        assert "/health/ready" in paths
        assert "/api/v1/failures" in paths
