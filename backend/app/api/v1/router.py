"""Aggregates the version 1 API routes under the /api/v1 prefix.

Feature routers (test runs, failures, analysis, flakiness, Jira, dashboard)
are registered here in their own later phases. The foundation registers none:
health lives at the root path per docs/10_API_SPECIFICATION.md section 51.

Reference: docs/10_API_SPECIFICATION.md section 4
"""

from __future__ import annotations

from fastapi import APIRouter

api_router = APIRouter()
