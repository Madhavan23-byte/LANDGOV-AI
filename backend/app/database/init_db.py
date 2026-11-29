"""
LandGov AI — Database Initialisation and Seeding Utilities.

Provides helpers for verifying database connectivity and seeding initial
institutional document sources and default administrative accounts.

References:
    - Phase 0: docs/phase-0/data_source_registry.md
    - Phase 0: docs/phase-0/database_design.md
"""

import logging
from typing import List

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import DocumentSource
from app.models.user import User

logger = logging.getLogger(__name__)

# Default institutional document sources from Phase 0 Data Source Registry
DEFAULT_SOURCES: List[dict] = [
    {
        "source_name": "The Gazette of India (eGazette)",
        "source_type": "OFFICIAL_GAZETTE",
        "organization_name": "Directorate of Printing, MoHUA",
        "portal_url": "https://egazette.gov.in",
        "license_type": "PUBLIC_DOMAIN_STATUTORY",
    },
    {
        "source_name": "Open Government Data (OGD) Platform India",
        "source_type": "OGD_PORTAL",
        "organization_name": "National Informatics Centre (NIC) / MeitY",
        "portal_url": "https://data.gov.in",
        "license_type": "GODL_INDIA",
    },
    {
        "source_name": "Department of Land Resources (DoLR)",
        "source_type": "OFFICIAL_GAZETTE",
        "organization_name": "Ministry of Rural Development, GoI",
        "portal_url": "https://dolr.gov.in",
        "license_type": "PUBLIC_INFORMATION",
    },
]


async def check_database_connection(session: AsyncSession) -> bool:
    """Execute a simple connectivity check against the database."""
    result = await session.execute(text("SELECT 1"))
    value = result.scalar_one()
    return value == 1


async def seed_initial_data(session: AsyncSession) -> None:
    """Seed initial default document sources and system admin user."""
    # 1. Seed document sources
    for src in DEFAULT_SOURCES:
        stmt = select(DocumentSource).where(
            DocumentSource.source_name == src["source_name"]
        )
        existing = (await session.execute(stmt)).scalars().first()
        if not existing:
            source = DocumentSource(**src)
            session.add(source)
            logger.info("Seeded document source: %s", src["source_name"])

    # 2. Seed initial admin user if no users exist
    user_stmt = select(User).limit(1)
    has_user = (await session.execute(user_stmt)).scalars().first()
    if not has_user:
        admin_user = User(
            username="admin",
            email="admin@landgov.internal",
            hashed_password="placeholder_hash_pending_auth",
            full_name="LandGov System Administrator",
            role="ADMIN",
            department="Land Governance & Administration",
        )
        session.add(admin_user)
        logger.info("Seeded initial system admin user: admin")

    await session.flush()
