"""Alembic migration environment.

The database URL is taken from the validated application settings rather than
alembic.ini, so migrations always target the same database as the running
application and no credential is written into source control.

No domain models exist yet (Phase 2), so Base.metadata is currently empty and
autogenerate produces no operations. That is expected at this stage.

Reference: docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 14, 15, 65
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Make the `app` package importable when alembic runs from backend/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import get_settings, validate_settings  # noqa: E402
from app.db.session import Base  # noqa: E402

# Importing the models package registers every entity on Base.metadata,
# which is what autogenerate compares the live database against.
import app.db.models  # noqa: E402,F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# A caller that has already supplied a URL (the test suite does) wins. Only
# fall back to the application settings when none was provided, so a
# programmatic `command.upgrade` can never be silently redirected at whatever
# database the ambient configuration happens to name.
_configured_url = config.get_main_option("sqlalchemy.url", None)
if _configured_url:
    _database_url = _configured_url
else:
    _settings = get_settings()
    validate_settings(_settings)
    _database_url = _settings.database_url
    config.set_main_option("sqlalchemy.url", _database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting to the database."""
    context.configure(
        url=_database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and run migrations."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
