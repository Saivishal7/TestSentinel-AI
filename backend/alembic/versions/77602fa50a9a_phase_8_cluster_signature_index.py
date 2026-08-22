"""Phase 8 cluster signature index

One index, no schema change. ``failure_clusters.representative_signature_id``
is read once per failure that receives a pattern - that is, once per failure in
every ingested run - so it sits on the ingestion hot path rather than only on
reporting queries. It was the sole unindexed foreign key involved.

No column is added, altered or dropped, and no data is touched.

Revision ID: 77602fa50a9a
Revises: c49f411c981e
Create Date: 2026-08-22

"""

from typing import Sequence, Union

from alembic import op

revision: str = "77602fa50a9a"
down_revision: Union[str, Sequence[str], None] = "c49f411c981e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Index the cluster's representative-signature foreign key."""
    op.create_index(
        "ix_failure_clusters_representative_signature_id",
        "failure_clusters",
        ["representative_signature_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop the index. Purely a performance change; no data is affected."""
    op.drop_index(
        "ix_failure_clusters_representative_signature_id",
        table_name="failure_clusters",
    )
