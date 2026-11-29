"""
LandGov AI — Asynchronous Database Session Management.

Creates and manages the async SQLAlchemy engine and session factory.
Provides a FastAPI dependency (get_db_session) that yields properly
scoped sessions with automatic commit/rollback lifecycle.

References:
    - Phase 0: docs/phase-0/system_architecture.md (Persistence Tier)
    - Phase 0: docs/phase-0/database_design.md (PostgreSQL 16, UUIDv4 PKs)
"""

import logging
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Engine & Session Factory (lazy initialisation)
# ---------------------------------------------------------------------------

_engine = None
_async_session_factory = None


def get_engine():
    """Return the async engine, creating it on first call."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.DATABASE_URL,
            echo=settings.DATABASE_ECHO,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
        )
        logger.info("Async database engine created.")
    return _engine


def get_session_factory():
    """Return the async session factory, creating it on first call."""
    global _async_session_factory
    if _async_session_factory is None:
        _async_session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _async_session_factory


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that provides an async database session.

    Yields an AsyncSession. Commits on clean exit, rolls back on exception,
    and always closes the session.
    """
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def dispose_engine() -> None:
    """Dispose the engine connection pool during shutdown."""
    global _engine, _async_session_factory
    if _engine is not None:
        await _engine.dispose()
        logger.info("Database engine disposed.")
        _engine = None
        _async_session_factory = None
