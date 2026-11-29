"""
LandGov AI — Database Initialisation and Seeding Utilities.

Provides helpers for verifying database connectivity and seeding initial
institutional document sources and default administrative accounts.

References:
    - Phase 0: docs/phase-0/data_source_registry.md
    - Phase 0: docs/phase-0/database_design.md
"""

import logging
import os
import secrets
from typing import Dict, List

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.document import DocumentSource
from app.models.user import User

logger = logging.getLogger(__name__)

# Default institutional users representing each core role (no hardcoded passwords)
DEFAULT_USERS: List[dict] = [
    {
        "username": "admin",
        "email": "admin@landgov.internal",
        "full_name": "LandGov System Administrator",
        "role": "ADMIN",
        "department": "Land Governance & Administration",
    },
    {
        "username": "revenue_officer",
        "email": "officer@landgov.internal",
        "full_name": "Senior Revenue Officer Tahsildar",
        "role": "REVENUE_OFFICER",
        "department": "Taluk Revenue Administration",
    },
    {
        "username": "reviewer",
        "email": "reviewer@landgov.internal",
        "full_name": "Verification Officer Raman",
        "role": "REVIEWER",
        "department": "Revenue Verification Wing",
    },
    {
        "username": "auditor",
        "email": "auditor@landgov.internal",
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


async def seed_initial_data(session: AsyncSession) -> Dict[str, str]:
    """Seed initial default document sources and institutional accounts.

    Generates cryptographically random initial credentials and enforces mandatory password change.
    Never exposes initial credentials in logs. Returns in-memory mapping of generated credentials.
    """
    generated_credentials: Dict[str, str] = {}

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

    # 2. Seed default institutional accounts with secure random initial credentials
    for u_spec in DEFAULT_USERS:
        stmt = select(User).where(User.username == u_spec["username"])
        existing_u = (await session.execute(stmt)).scalars().first()
        if not existing_u:
            env_var_name = f"INITIAL_{u_spec['role']}_PASSWORD"
            initial_pw = os.getenv(env_var_name) or secrets.token_urlsafe(20)
            hashed_pw = hash_password(initial_pw)
            user_obj = User(
                username=u_spec["username"],
                email=u_spec["email"],
                hashed_password=hashed_pw,
                full_name=u_spec["full_name"],
                role=u_spec["role"],
                department=u_spec["department"],
                is_active=True,
                must_change_password=True,
            )
            session.add(user_obj)
            generated_credentials[u_spec["username"]] = initial_pw
            logger.info(
                "Provisioned institutional account: %s (role: %s, must_change_password=True)",
                u_spec["username"],
                u_spec["role"],
            )
        elif existing_u.hashed_password in ("placeholder_hash_pending_auth", "bcrypt_placeholder_admin"):
            initial_pw = secrets.token_urlsafe(20)
            existing_u.hashed_password = hash_password(initial_pw)
            existing_u.must_change_password = True
            generated_credentials[u_spec["username"]] = initial_pw
            logger.info(
                "Upgraded legacy hash for institutional account: %s (must_change_password=True)",
                u_spec["username"],
            )

    await session.flush()
    return generated_credentials
