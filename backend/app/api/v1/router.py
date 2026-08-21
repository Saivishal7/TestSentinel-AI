"""Aggregates the version 1 API routes under the /api/v1 prefix.

Adding a resource area is one import plus one ``include_router`` line here.
The areas below are documented in docs/10_API_SPECIFICATION.md and each is
implemented by the phase that creates its data - they are listed rather than
scaffolded, because an empty router that answers requests with nothing would
misrepresent what the product can do:

    evidence            sections 18, 19  not yet (Phase 5 returns evidence
                                         identifiers on historical failures;
                                         the fetch endpoints are unbuilt)
    analysis            sections 20-25   Phase 7  (AI failure analysis)
    flakiness           sections 29-31   Phase 6  (flakiness engine)
    failure-signatures  section 32       Phase 8  (signatures)
    failure-clusters    section 33       Phase 8  (clustering)
    quarantine          sections 34, 35  Phase 9  (human review)
    reviews / feedback  sections 27, 28  Phase 9  (human review)
    jira-drafts         sections 36-43   Phase 10 (Jira integration)
    dashboard           section 44       Phase 12 (analytics)
    suites              section 45       Phase 12 (suite health)
    search              section 47       Phase 12 (unified search)
    integrations        sections 49, 50  Phase 10 (Jira integration)

Health lives at the root path, not under /api/v1
(docs/10_API_SPECIFICATION.md section 51).

Reference: docs/10_API_SPECIFICATION.md sections 3, 4
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import failures, ingestion, test_cases, test_runs

api_router = APIRouter()
# Ingestion is registered before the test-run reads so its literal
# /test-runs/ingest path is matched ahead of /test-runs/{run_id}.
api_router.include_router(ingestion.router)
api_router.include_router(test_runs.router)
api_router.include_router(test_cases.router)
api_router.include_router(failures.router)
