"""PostgreSQL connection and session management.

The engine is created lazily and does not connect on import, so the
application can start and honestly report an unavailable database rather than
crashing or pretending to be healthy.

No entity models and no tables are defined yet — those belong to Phase 2.

Reference: docs/06_DATA_MODEL.md section 53
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 12, 13, 45, 61
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class Base(DeclarativeBase):
    """Declarative base for future ORM models.

    Intentionally empty: no domain entities exist yet (Phase 2). Alembic
    autogenerate targets this metadata once models are added.
    """


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Return the process-wide engine, creating it on first use."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.database_url,
            # Verify a pooled connection before handing it out, so a database
            # restart surfaces as a clean reconnect rather than a stale socket.
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            future=True,
            # Bound the connection attempt. Without this, an unreachable host
            # can block a request indefinitely instead of producing an
            # explicit failure state.
            connect_args={
                "connect_timeout": settings.database_connect_timeout_seconds
            },
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(), autoflush=False, expire_on_commit=False, future=True
        )
    return _session_factory


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a request-scoped session.

    A session is created per request and always closed. On any exception the
    transaction is explicitly rolled back first, so a failed request can never
    return a poisoned connection to the pool and break a later one
    (docs/10_API_SPECIFICATION.md section 66).
    """
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_connection() -> tuple[bool, str | None]:
    """Attempt a trivial round-trip against PostgreSQL.

    Returns (reachable, error_summary). The error summary is a short type-level
    description suitable for a readiness payload; the full error is logged.
    """
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:  # noqa: BLE001 - readiness must report, not raise
        logger.error("Database connectivity check failed: %s", exc)
        return False, type(exc).__name__


def dispose_engine() -> None:
    """Release pooled connections during shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
