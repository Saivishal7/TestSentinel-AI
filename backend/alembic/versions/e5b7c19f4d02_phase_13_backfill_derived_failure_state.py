"""Phase 13 backfill of derived failure state

No schema change. This repairs data.

``failures.failure_type`` and ``failures.analysis_status`` are documented
fields (docs/06_DATA_MODEL.md section 9.2) and documented list filters
(docs/10_API_SPECIFICATION.md section 16.1). Until Phase 13 nothing wrote
them, so every row carried its default no matter what the AI had concluded or
a reviewer had decided. Phase 13 added the write path in
``app.services.derived_state``, but that only maintains rows from the moment
an analysis or review happens - every failure already in the database stayed
wrong.

The visible symptom, and the reason this cannot wait: the dashboard derives
its classification counts in SQL from the analysis and review rows, so it
reported (correctly) that one failure was a Genuine Functional Defect, while
the failure list filtered by that same classification returned nothing. A
count that does not agree with the list it links to is worse than either one
alone.

ONE RULE, EXPRESSED HERE IN SQL
-------------------------------
The classification a failure carries is the human decision where one stands,
otherwise the current AI analysis (docs/06 section 56):

    COALESCE(latest_review.final_classification, current_analysis.classification)

with "latest review" ordered by (created_at DESC, id DESC) - the same
definition used by ``review_repo.latest_review``, by the analytics
``latest_review_subquery`` and by ``derived_state.effective_classification``.

This migration is a point-in-time repair and is deliberately written in plain
SQL rather than by importing the service: a migration must keep producing the
same result years from now, and application code moves. The ongoing authority
remains ``app.services.derived_state``; a test asserts the two agree.

SAFETY
------
* Only the two denormalised columns and the run-level roll-up are written.
  No AIAnalysis, HumanReview, Evidence or source failure text is touched.
* The statements are idempotent - running them twice produces the same rows -
  because each recomputes from the authoritative records rather than
  adjusting what is already there.
* ``downgrade`` deliberately does nothing. Restoring the columns to their
  defaults would reintroduce the defect, and the previous values carried no
  information to preserve.

Revision ID: e5b7c19f4d02
Revises: d22184c40c49
Create Date: 2026-09-06

"""

from typing import Sequence, Union

from alembic import op

revision: str = "e5b7c19f4d02"
down_revision: Union[str, Sequence[str], None] = "d22184c40c49"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


#: The classification standing for a failure.
#:
#: Note what this deliberately does NOT do: it takes the most recent review
#: and reads whatever classification that row carries, including none. It
#: does not go looking for the most recent review that happens to have one.
#: A REJECT records that the reviewer supplied no classification, and
#: skipping past it would resurrect a decision the reviewer has since moved
#: away from.
BACKFILL_FAILURES = """
UPDATE failures AS f
   SET failure_type = COALESCE(
           (SELECT hr.final_classification::text
              FROM human_reviews AS hr
             WHERE hr.failure_id = f.id
             ORDER BY hr.created_at DESC, hr.id DESC
             LIMIT 1),
           (SELECT a.classification::text
              FROM ai_analyses AS a
             WHERE a.failure_id = f.id AND a.is_current IS TRUE
             LIMIT 1),
           'UNCLASSIFIED'
       )::failuretype,
       analysis_status = COALESCE(
           (SELECT CASE a.status::text
                     WHEN 'PENDING'        THEN 'PENDING'
                     WHEN 'RUNNING'        THEN 'IN_PROGRESS'
                     WHEN 'COMPLETED'      THEN 'COMPLETED'
                     WHEN 'FAILED'         THEN 'FAILED'
                     WHEN 'INVALID_OUTPUT' THEN 'FAILED'
                     -- A cancelled attempt leaves no analysis standing, so
                     -- the failure is back to never having been analysed
                     -- rather than having failed.
                     WHEN 'CANCELLED'      THEN 'NOT_ANALYZED'
                     ELSE 'NOT_ANALYZED'
                   END
              FROM ai_analyses AS a
             WHERE a.failure_id = f.id AND a.is_current IS TRUE
             LIMIT 1),
           'NOT_ANALYZED'
       )::analysisstatus
"""

#: The run-level roll-up, from the failure states just written.
#:
#: The aggregate over a run with no failures returns one row whose count is
#: zero, so the CASE yields NULL and the COALESCE settles on NOT_ANALYZED:
#: nothing to analyse is not the same as analysis having happened.
BACKFILL_RUNS = """
UPDATE test_runs AS tr
   SET analysis_status = COALESCE(
           (SELECT CASE
                     WHEN count(*) = 0 THEN NULL
                     WHEN count(*) FILTER (
                            WHERE f.analysis_status = 'COMPLETED'
                          ) = count(*) THEN 'COMPLETED'
                     WHEN count(*) FILTER (
                            WHERE f.analysis_status = 'COMPLETED'
                          ) > 0 THEN 'PARTIALLY_COMPLETED'
                     WHEN count(*) FILTER (
                            WHERE f.analysis_status = 'FAILED'
                          ) > 0 THEN 'FAILED'
                     WHEN count(*) FILTER (
                            WHERE f.analysis_status = 'IN_PROGRESS'
                          ) > 0 THEN 'IN_PROGRESS'
                     WHEN count(*) FILTER (
                            WHERE f.analysis_status = 'PENDING'
                          ) > 0 THEN 'PENDING'
                     ELSE 'NOT_ANALYZED'
                   END
              FROM failures AS f
              JOIN test_executions AS te ON te.id = f.test_execution_id
             WHERE te.test_run_id = tr.id),
           'NOT_ANALYZED'
       )::analysisstatus
"""


def upgrade() -> None:
    """Recompute both denormalised columns for every existing row."""
    op.execute(BACKFILL_FAILURES)
    op.execute(BACKFILL_RUNS)


def downgrade() -> None:
    """Intentionally empty.

    The previous values were defaults that had never been maintained, so
    there is nothing to restore and resetting them would only reintroduce the
    defect this migration exists to fix.
    """
