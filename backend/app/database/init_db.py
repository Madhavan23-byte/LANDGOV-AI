"""
LandGov AI — Database Initialisation Utilities.

Provides helpers for verifying database connectivity. Domain table seeding
and creation will be implemented in Phase 2.

References:
    - Phase 0: docs/phase-0/database_design.md
"""

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


async def check_database_connection(session: AsyncSession) -> bool:
    """Execute a simple connectivity check against the database.

    Args:
        session: An active async database session.

    Returns:
        True if the database responds to a SELECT 1 query.

    Raises:
        Exception: If the database is unreachable.
    """
    result = await session.execute(text("SELECT 1"))
    value = result.scalar_one()
    return value == 1
