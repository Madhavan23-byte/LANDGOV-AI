"""
LandGov AI — Alembic Migration Environment (Async Engine).

Configures Alembic to discover SQLAlchemy models via app.database.base.Base
and load the database URL from app.core.config.Settings using the asyncpg driver.

References:
    - Phase 0: docs/phase-0/database_design.md
    - Phase 1: backend/app/core/config.py
"""

import asyncio
from logging.config import fileConfig
import os
from pathlib import Path
import sys

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

# ---------------------------------------------------------------------------
# Ensure the backend package is importable
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.database.base import Base  # noqa: E402
import app.models  # noqa: F401, E402

# ---------------------------------------------------------------------------
# Alembic Config
# ---------------------------------------------------------------------------
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Require explicit ALEMBIC_DATABASE_URL (never silently reuse runtime DATABASE_URL)
settings = get_settings()
alembic_database_url = (
    os.environ.get("ALEMBIC_DATABASE_URL") or settings.ALEMBIC_DATABASE_URL or ""
).strip()
if not alembic_database_url:
    raise RuntimeError(
        "ALEMBIC_DATABASE_URL must be explicitly set for Alembic migrations; "
        "refusing to silently fall back to runtime DATABASE_URL."
    )
config.set_main_option("sqlalchemy.url", alembic_database_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    """Callback executed in a synchronous context with the active connection."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations using the async engine and connection pool."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
