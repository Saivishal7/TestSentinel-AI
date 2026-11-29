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
from app.core.logging import get_logger
from app.db.session import check_database_connection

router = APIRouter(tags=["health"])
logger = get_logger(__name__)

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
        detail=_ai_detail(settings, db_reachable),
    )
    reports["jira"] = DependencyReport(
        status="CONFIGURED" if settings.jira_configured else "NOT_CONFIGURED",
        required=False,
        verified=False,
        detail=(
            "Configured, not verified here. Use Test connection on the "
            "Integrations page to contact Jira."
            if settings.jira_configured
            else f"Jira submission is unavailable. {settings.jira_configuration_gap()}"
        ),
    )
    return reports


def _ai_detail(settings: Settings, db_reachable: bool) -> str:
    """Say what is configured and what last happened, naming no secret.

    Readiness never calls the provider, so CONFIGURED cannot mean "works".
    The outcome of the most recent real analysis attempt is the honest
    substitute: a key the provider rejected shows up here as exactly that,
    instead of hiding behind a CONFIGURED badge (docs/14 sections 28, 70).
    """
    gap = settings.ai_configuration_gap()
    if gap is not None:
        return f"AI analysis is unavailable. {gap}"

    text = (
        f"Provider {settings.ai_provider}, model {settings.ai_model}. "
        "Configuration presence only - readiness does not call the provider."
    )
    if not db_reachable:
        return text

    from app.db.session import get_session_factory
    from app.repositories.analysis import latest_attempt

    try:
        with get_session_factory()() as session:
            attempt = latest_attempt(session, provider=settings.ai_provider)
            if attempt is None:
                return f"{text} No analysis has been attempted yet."
            outcome = attempt.status.value
            when = attempt.created_at.isoformat(timespec="seconds")
            if attempt.error_reason:
                code = attempt.error_reason.split(":", 1)[0]
                return f"{text} Last analysis attempt ({when}): {outcome}, {code}."
            return f"{text} Last analysis attempt ({when}): {outcome}."
    except Exception as exc:  # noqa: BLE001 - readiness must report, not raise
        logger.warning(
            "Could not read the latest AI analysis attempt for readiness: %s",
            type(exc).__name__,
        )
        return text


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
