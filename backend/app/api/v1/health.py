"""Health and readiness endpoints.

Two distinct questions (docs/14_DEPLOYMENT_AND_CONFIGURATION.md section 30):

  liveness  — is the application process running?
  readiness — is it able to serve the functionality it depends on?

The readiness payload reports the ACTUAL state of each dependency. It never
reports an integration as connected without verification: AI and Jira are
reported as CONFIGURED / NOT_CONFIGURED because no call is made to them, while
the database is genuinely probed.

Reference: docs/10_API_SPECIFICATION.md section 51
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 28, 29, 30, 75
           docs/06_DATA_MODEL.md section 31 (never claim CONNECTED unverified)
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.db.session import check_database_connection

router = APIRouter(tags=["health"])

DependencyStatus = Literal[
    "CONNECTED",      # verified by an actual round-trip
    "UNAVAILABLE",    # required, verified, and failing
    "CONFIGURED",     # settings present; NOT verified by a call
    "NOT_CONFIGURED",  # settings absent
]


class DependencyReport(BaseModel):
    status: DependencyStatus
    required: bool = Field(description="Whether readiness depends on this.")
    verified: bool = Field(
        description="True only when the status was confirmed by a real check."
    )
    detail: str | None = Field(
        default=None, description="Short, non-sensitive explanation."
    )


class HealthResponse(BaseModel):
    status: Literal["healthy"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    app_env: str
    demo_mode: bool
    dependencies: dict[str, DependencyReport]


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness probe",
)
def health() -> HealthResponse:
    """Report that the process is running. Exposes no internal detail."""
    return HealthResponse(status="healthy")


def _build_dependency_reports(settings: Settings) -> dict[str, DependencyReport]:
    db_reachable, db_error = check_database_connection()
    reports: dict[str, DependencyReport] = {
        "database": DependencyReport(
            status="CONNECTED" if db_reachable else "UNAVAILABLE",
            required=True,
            verified=True,
            detail=None
            if db_reachable
            else f"PostgreSQL is not reachable ({db_error}).",
        )
    }

    # AI and Jira are configuration-presence checks only. Readiness must never
    # claim a connection it has not made, so no provider call happens here
    # even though AI analysis is now implemented (docs/16 section 51).
    reports["ai_provider"] = DependencyReport(
        status="CONFIGURED" if settings.ai_configured else "NOT_CONFIGURED",
        required=False,
        verified=False,
        detail=(
            "Configuration presence only. No request is made to the provider, "
            "so this is not a verified connection."
        ),
    )
    reports["jira"] = DependencyReport(
        status="CONFIGURED" if settings.jira_configured else "NOT_CONFIGURED",
        required=False,
        verified=False,
        detail="Configuration presence only; no Jira integration implemented yet.",
    )
    return reports


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe with dependency status",
    responses={503: {"description": "A required dependency is unavailable."}},
)
def readiness(response: Response) -> ReadinessResponse:
    """Report per-dependency status and whether the app can serve requests."""
    settings = get_settings()
    dependencies = _build_dependency_reports(settings)

    ready = all(
        report.status == "CONNECTED"
        for report in dependencies.values()
        if report.required
    )
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        app_env=settings.app_env,
        demo_mode=settings.demo_mode,
        dependencies=dependencies,
    )
