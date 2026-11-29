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

from app.core.security import hash_password
from app.models.document import DocumentSource
from app.models.user import User

logger = logging.getLogger(__name__)

# Default institutional users representing each core role
DEFAULT_USERS: List[dict] = [
    {
        "username": "admin",
        "email": "admin@landgov.internal",
        "plain_password": "Admin@LandGov2026!",
        "full_name": "LandGov System Administrator",
        "role": "ADMIN",
        "department": "Land Governance & Administration",
    },
    {
        "username": "revenue_officer",
        "email": "officer@landgov.internal",
        "plain_password": "Officer@LandGov2026!",
        "full_name": "Senior Revenue Officer Tahsildar",
        "role": "REVENUE_OFFICER",
        "department": "Taluk Revenue Administration",
    },
    {
        "username": "reviewer",
        "email": "reviewer@landgov.internal",
        "plain_password": "Reviewer@LandGov2026!",
        "full_name": "Verification Officer Raman",
        "role": "REVIEWER",
        "department": "Revenue Verification Wing",
    },
    {
        "username": "auditor",
        "email": "auditor@landgov.internal",
        "plain_password": "Auditor@LandGov2026!",
        "full_name": "Statutory Auditor Sharma",
        "role": "AUDITOR",
        "department": "Comptroller & Auditor General",
    },
]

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

    # 2. Seed default institutional accounts
    for u_spec in DEFAULT_USERS:
        stmt = select(User).where(User.username == u_spec["username"])
        existing_u = (await session.execute(stmt)).scalars().first()
        if not existing_u:
            hashed_pw = hash_password(u_spec["plain_password"])
            user_obj = User(
                username=u_spec["username"],
                email=u_spec["email"],
                hashed_password=hashed_pw,
                full_name=u_spec["full_name"],
                role=u_spec["role"],
                department=u_spec["department"],
                is_active=True,
            )
            session.add(user_obj)
            logger.info("Seeded institutional user: %s (role: %s)", u_spec["username"], u_spec["role"])
        elif existing_u.hashed_password in ("placeholder_hash_pending_auth", "bcrypt_placeholder_admin"):
            existing_u.hashed_password = hash_password(u_spec["plain_password"])
            logger.info("Updated password hash for institutional user: %s", u_spec["username"])

    await session.flush()
