"""Aggregates the version 1 API routes under the /api/v1 prefix.

Adding a resource area is one import plus one ``include_router`` line here.
The areas below are documented in docs/10_API_SPECIFICATION.md and each is
implemented by the phase that creates its data - they are listed rather than
scaffolded, because an empty router that answers requests with nothing would
misrepresent what the product can do:

    evidence            sections 18, 19  not yet (Phase 5 returns evidence
                                         identifiers on historical failures;
                                         the fetch endpoints are unbuilt)
    dashboard           section 44       Phase 12 (analytics)
    suites              section 45       Phase 12 (suite health)
    search              section 47       Phase 12 (unified search)

Health lives at the root path, not under /api/v1
(docs/10_API_SPECIFICATION.md section 51).

Reference: docs/10_API_SPECIFICATION.md sections 3, 4
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    analysis,
    analytics,
    failures,
    flakiness,
    ingestion,
    integrations,
    jira,
    patterns,
    quarantine,
    review,
    test_cases,
    test_runs,
)

api_router = APIRouter()
# Literal paths are registered before the router that owns the same prefix
# with a path parameter, because FastAPI matches in registration order:
# /test-runs/ingest and /test-runs/compare would otherwise both be read as a
# {run_id} and rejected as malformed UUIDs.
api_router.include_router(ingestion.router)
api_router.include_router(analytics.router)
api_router.include_router(test_runs.router)
api_router.include_router(test_cases.router)
api_router.include_router(failures.router)
api_router.include_router(flakiness.router)
api_router.include_router(analysis.router)
api_router.include_router(patterns.router)
api_router.include_router(review.router)
api_router.include_router(quarantine.router)
api_router.include_router(jira.router)
api_router.include_router(integrations.router)
