"""Phase 10 jira draft traceability

Two nullable foreign keys and one index. No column is altered or dropped and
no row is touched.

``jira_drafts`` already recorded the failure, the analysis and the test run.
The documented traceability chain also runs through the advisory
Recommendation and the human decision that authorised the draft::

    TestRun -> TestExecution -> Failure -> Evidence -> AIAnalysis
            -> Recommendation -> HumanReview -> JiraDraft -> JiraIssue

Without these columns a draft could not say which recommendation it answered
or which review authorised it, and a later analysis or review would leave the
question unanswerable (docs/12_JIRA INTEGRATION.md section 30;
docs/06_DATA_MODEL.md sections 29, 39.18).

Both are nullable and both use ON DELETE SET NULL: losing a derived record
must never destroy the draft, and a draft may legitimately exist without a
recommendation.

The index on ``analysis_id`` covers the lookup that answers "has this analysis
already produced a draft?", which the draft endpoints run on every request.

Revision ID: d22184c40c49
Revises: a1c73ef92b40
Create Date: 2026-08-22

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d22184c40c49"
down_revision: Union[str, Sequence[str], None] = "a1c73ef92b40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the recommendation and human-review references."""
    op.add_column(
        "jira_drafts",
        sa.Column("recommendation_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "jira_drafts",
        sa.Column("human_review_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_jira_drafts_recommendation_id",
        "jira_drafts",
        "recommendations",
        ["recommendation_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_jira_drafts_human_review_id",
        "jira_drafts",
        "human_reviews",
        ["human_review_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_jira_drafts_analysis_id", "jira_drafts", ["analysis_id"], unique=False
    )


def downgrade() -> None:
    """Drop them again. No other data is affected."""
    op.drop_index("ix_jira_drafts_analysis_id", table_name="jira_drafts")
    op.drop_constraint(
        "fk_jira_drafts_human_review_id", "jira_drafts", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_jira_drafts_recommendation_id", "jira_drafts", type_="foreignkey"
    )
    op.drop_column("jira_drafts", "human_review_id")
    op.drop_column("jira_drafts", "recommendation_id")
