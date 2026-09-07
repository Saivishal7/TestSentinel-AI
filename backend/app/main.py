"""FastAPI application factory and entry point.

Startup order (docs/14_DEPLOYMENT_AND_CONFIGURATION.md section 27):

    load configuration -> validate configuration -> initialise logging
    -> register handlers -> register routes -> start

A missing required setting stops startup with an actionable message. An
unreachable database does NOT stop startup: the process runs and the readiness
endpoint reports the real state, rather than the app claiming to be healthy.

Reference: docs/05_SYSTEM_ARCHITECTURE.md section 26
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 23, 27, 33, 62
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import ConfigurationError, Settings, get_settings, validate_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.request_guard import RejectNulBytesMiddleware

logger = get_logger(__name__)


def _log_startup_status(settings: Settings) -> None:
    """Record what is and is not configured, without revealing secrets."""
    logger.info(
        "TestSentinel AI configuration loaded",
        extra={
            "app_env": settings.app_env,
            "debug": settings.debug,
            "demo_mode": settings.demo_mode,
            "database": "CONFIGURED",
            "ai_provider": "CONFIGURED" if settings.ai_configured else "NOT_CONFIGURED",
            "jira": "CONFIGURED" if settings.jira_configured else "NOT_CONFIGURED",
            "cors_allowed_origins": settings.cors_origins,
        },
    )
    if not settings.ai_configured:
        logger.info("AI analysis is unavailable: AI provider is not configured.")
    if not settings.jira_configured:
        logger.info("Jira actions are unavailable: Jira is not configured.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    _log_startup_status(settings)
    # The database is probed by /health/ready rather than at startup, so a
    # temporarily unavailable database does not prevent the process from
    # starting and reporting its real state.
    yield
    from app.db.session import dispose_engine

    dispose_engine()
    logger.info("TestSentinel AI shut down; database connections released.")


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    try:
        settings = get_settings()
        validate_settings(settings)
    except ConfigurationError as exc:
        # Configure minimal logging first so the reason is visible even when
        # the failure happens before logging setup.
        configure_logging(level="INFO")
        logger.critical("Startup aborted.\n%s", exc)
        raise

    configure_logging(level=settings.log_level, secret_values=settings.secret_values())

    app = FastAPI(
        title=settings.app_name,
        description=(
            "AI-powered test failure triage and quality intelligence platform. "
            "Every classification is advisory until a human records a "
            "decision, and no external action is reported as taken without "
            "a confirmed response from the system that performed it."
        ),
        version="0.1.0",
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Input no endpoint can accept, refused once at the edge rather than
    # reaching the database and being reported as an outage.
    app.add_middleware(RejectNulBytesMiddleware)

    register_exception_handlers(app, debug=settings.debug)

    app.include_router(health_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    return app


try:
    app = create_app()
except ConfigurationError as exc:
    # Running via `uvicorn app.main:app` should print the actionable message
    # and exit, not dump an import traceback.
    print(f"\n{exc}\n", file=sys.stderr)
    raise SystemExit(1) from exc
