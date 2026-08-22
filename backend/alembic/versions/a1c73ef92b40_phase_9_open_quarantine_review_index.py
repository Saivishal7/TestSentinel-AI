"""Phase 9 open quarantine review index

One partial unique index, no schema change and no data change.

``quarantine_reviews`` may hold at most one RECOMMENDED row per test case.
Flakiness is recalculated on every ingested run, so without this constraint a
persistently unstable test would accumulate one open recommendation per run.
The service already refuses to create a duplicate; this makes the rule an
integrity guarantee rather than only a code path, in the same way
``uq_ai_analyses_one_current_per_failure`` guards the current analysis.

It is partial on purpose: decided reviews - ACCEPTED, REJECTED, REVIEWED - are
unconstrained, so the full history of what was recommended for a test and how
each recommendation was answered remains intact.

Revision ID: a1c73ef92b40
Revises: 77602fa50a9a
Create Date: 2026-08-22

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1c73ef92b40"
down_revision: Union[str, Sequence[str], None] = "77602fa50a9a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Allow at most one undecided quarantine review per test case."""
    op.create_index(
        "uq_quarantine_reviews_one_open_per_test_case",
        "quarantine_reviews",
        ["test_case_id"],
        unique=True,
        postgresql_where=sa.text("status = 'RECOMMENDED'"),
    )


def downgrade() -> None:
    """Drop the constraint. No row is added, altered or removed."""
    op.drop_index(
        "uq_quarantine_reviews_one_open_per_test_case",
        table_name="quarantine_reviews",
        postgresql_where=sa.text("status = 'RECOMMENDED'"),
    )
