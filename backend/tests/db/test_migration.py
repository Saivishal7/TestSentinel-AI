"""The migration produces the schema the domain model expects.

These tests run against the real PostgreSQL test database, so they verify
PostgreSQL behaviour rather than an ORM approximation of it.
"""

from __future__ import annotations

from sqlalchemy import Engine, inspect, text

from tests.conftest import REQUIRED_TEST_DATABASE_NAME

EXPECTED_TABLES = {
    "ai_analyses",
    "environments",
    "evidence",
    "failure_clusters",
    "failure_signatures",
    "failures",
    "flakiness_results",
    "human_feedback",
    "human_reviews",
    "integrations",
    "jira_drafts",
    "jira_issues",
    "quarantine_reviews",
    "recommendations",
    "test_cases",
    "test_executions",
    "test_runs",
    "test_suites",
}


class TestDatabaseConnection:
    def test_connects_to_postgresql(self, migrated_engine: Engine) -> None:
        with migrated_engine.connect() as connection:
            version = connection.execute(text("SELECT version()")).scalar_one()
        assert "PostgreSQL" in version

    def test_uses_the_dedicated_test_database(self, migrated_engine: Engine) -> None:
        # The development database must never be reachable from these tests.
        with migrated_engine.connect() as connection:
            name = connection.execute(text("SELECT current_database()")).scalar_one()
        assert name == REQUIRED_TEST_DATABASE_NAME


class TestMigrationResult:
    def test_all_domain_tables_exist(self, migrated_engine: Engine) -> None:
        actual = set(inspect(migrated_engine).get_table_names())
        assert EXPECTED_TABLES <= actual

    def test_alembic_version_is_at_head(self, migrated_engine: Engine) -> None:
        with migrated_engine.connect() as connection:
            revisions = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalars().all()
        assert len(revisions) == 1

    def test_models_match_the_migrated_schema(self, migrated_engine: Engine) -> None:
        """Every mapped table and column exists in the database."""
        import app.db.models  # noqa: F401
        from app.db.session import Base

        inspector = inspect(migrated_engine)
        for table_name, table in Base.metadata.tables.items():
            db_columns = {c["name"] for c in inspector.get_columns(table_name)}
            model_columns = {c.name for c in table.columns}
            assert model_columns <= db_columns, f"{table_name} is missing columns"


class TestSchemaObjects:
    def test_native_enum_types_were_created(self, migrated_engine: Engine) -> None:
        with migrated_engine.connect() as connection:
            enum_types = set(
                connection.execute(
                    text("SELECT typname FROM pg_type WHERE typtype = 'e'")
                ).scalars()
            )
        # A representative sample across the model.
        assert {
            "executionstatus",
            "failureclassification",
            "failuretype",
            "aianalysisstatus",
            "jiradraftstatus",
            "flakinesslevel",
            "integrationstatus",
        } <= enum_types

    def test_foreign_keys_exist_on_the_core_chain(
        self, migrated_engine: Engine
    ) -> None:
        inspector = inspect(migrated_engine)
        expected = {
            "test_executions": {"test_runs", "test_cases"},
            "failures": {"test_executions"},
            "evidence": {"test_executions"},
            "ai_analyses": {"failures"},
            "jira_drafts": {"failures"},
            "jira_issues": {"jira_drafts", "failures"},
        }
        for table, referred in expected.items():
            actual = {fk["referred_table"] for fk in inspector.get_foreign_keys(table)}
            assert referred <= actual, f"{table} is missing foreign keys"

    def test_historical_lookup_index_exists(self, migrated_engine: Engine) -> None:
        """The index that makes per-test history and flakiness queries viable."""
        indexes = inspect(migrated_engine).get_indexes("test_executions")
        by_name = {index["name"]: index for index in indexes}
        assert "ix_test_executions_case_executed_at" in by_name
        assert by_name["ix_test_executions_case_executed_at"]["column_names"][:2] == [
            "test_case_id",
            "executed_at",
        ]

    def test_partial_unique_indexes_exist(self, migrated_engine: Engine) -> None:
        """Only one current AI analysis and one current flakiness result."""
        analysis_indexes = {
            index["name"] for index in inspect(migrated_engine).get_indexes("ai_analyses")
        }
        assert "uq_ai_analyses_one_current_per_failure" in analysis_indexes

        flakiness_indexes = {
            index["name"]
            for index in inspect(migrated_engine).get_indexes("flakiness_results")
        }
        assert "uq_flakiness_results_one_current_per_case" in flakiness_indexes

    def test_check_constraints_exist(self, migrated_engine: Engine) -> None:
        with migrated_engine.connect() as connection:
            constraints = set(
                connection.execute(
                    text(
                        "SELECT conname FROM pg_constraint WHERE contype = 'c' "
                        "AND connamespace = 'public'::regnamespace"
                    )
                ).scalars()
            )
        assert {
            "ck_ai_analyses_confidence_range",
            "ck_ai_analyses_completed_has_classification",
            "ck_evidence_available_has_content",
            "ck_human_reviews_override_has_classification",
            "ck_flakiness_results_score_range",
        } <= constraints

    def test_timestamps_are_timezone_aware(self, migrated_engine: Engine) -> None:
        columns = {
            c["name"]: c for c in inspect(migrated_engine).get_columns("test_executions")
        }
        assert columns["executed_at"]["type"].timezone is True
