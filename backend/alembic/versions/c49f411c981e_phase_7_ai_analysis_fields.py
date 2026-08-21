"""Phase 7 AI analysis fields

Three additive, nullable columns on ai_analyses. All are DERIVED data; no
source evidence is touched, and no existing column changes.

* confidence_rubric_version - which rubric produced the stored score, so a
  historical value stays interpretable after the methodology changes
  (docs/07_AI_ARCHITECTURE.md section 28.6).
* contradictions - conflicting evidence the model surfaced. Persisted because
  it drives the confidence penalty; without it a stored score could not be
  explained or reproduced (sections 28.3, 28.5, 50).
* context_snapshot - the authoritative application-computed values handed to
  the model, chiefly the flakiness metrics. Kept so it is provable the model
  did not alter them (docs/08_FLAKINESS_ENGINE.md section 48).

Nullable throughout: rows written before Phase 7 have no rubric and no
findings, and inventing values for them would be fabrication.

Revision ID: c49f411c981e
Revises: aecea1392a89
Create Date: 2026-08-22

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c49f411c981e"
down_revision: Union[str, Sequence[str], None] = "aecea1392a89"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the Phase 7 analysis columns."""
    op.add_column(
        "ai_analyses",
        sa.Column("confidence_rubric_version", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "ai_analyses",
        sa.Column(
            "contradictions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.add_column(
        "ai_analyses",
        sa.Column(
            "context_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Remove the Phase 7 analysis columns.

    Drops derived analysis metadata only. Failures, executions and evidence
    are untouched, so no source data is lost by reversing this migration.
    """
    op.drop_column("ai_analyses", "context_snapshot")
    op.drop_column("ai_analyses", "contradictions")
    op.drop_column("ai_analyses", "confidence_rubric_version")
