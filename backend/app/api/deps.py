"""
LandGov AI — API Dependency Providers.

Provides FastAPI dependency injectors for:
- Database sessions (`get_db_session`)
- Physical storage subsystem (`get_storage_service`)
- Authenticated user resolution (`get_current_user`)

References:
    - Phase 0: docs/phase-0/system_architecture.md
    - Phase 0: docs/phase-0/security_and_risk_assessment.md
"""

import uuid
from typing import Optional

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.extraction.service import FieldExtractionService
from app.models.user import User
from app.ocr.service import OCRService
from app.repositories.user_repo import UserRepository
from app.services.processing_service import ProcessingService
from app.services.review_service import ReviewService
from app.services.search_service import SearchService
from app.services.storage_service import StorageService

# Singleton storage service instance
_storage_service: Optional[StorageService] = None


def get_storage_service() -> StorageService:
    """Provide the storage service singleton."""
    global _storage_service
    if _storage_service is None:
        _storage_service = StorageService()
    return _storage_service


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
) -> User:
    """Resolve the operating user actor from header or default institutional admin.

    Supports explicit user ID via `X-User-Id` header (for automated testing and services),
    falling back to the default institutional admin seeded in Phase 2.

    Args:
        request: FastAPI HTTP Request.
        db: Database session.
        x_user_id: Optional UUID header.

    Returns:
        User domain entity.
    """
    user_repo = UserRepository(db)

    if x_user_id:
        try:
            target_id = uuid.UUID(x_user_id)
            user = await user_repo.get_by_id(target_id)
            if user:
                return user
        except ValueError:
            pass

    # Fallback to seeded default administrator
    admin_user = await user_repo.get_by_username("admin")
    if admin_user:
        return admin_user

    # If no users exist, provision a system fallback administrator
    fallback_admin = User(
        username="admin",
        email="admin@landgov.internal",
        hashed_password="bcrypt_placeholder_admin",
        full_name="System Administrator",
        role="ADMIN",
        department="Central Land Governance Administration",
    )
    return await user_repo.create(fallback_admin)


async def get_processing_service(
    db: AsyncSession = Depends(get_db_session),
    storage: StorageService = Depends(get_storage_service),
) -> ProcessingService:
    """Provide initialized document processing service."""
    return ProcessingService(db=db, storage_service=storage)


async def get_ocr_service(
    db: AsyncSession = Depends(get_db_session),
    storage: StorageService = Depends(get_storage_service),
) -> OCRService:
    """Provide initialized OCR text extraction service."""
    return OCRService(db=db, storage_service=storage)


async def get_field_extraction_service(
    db: AsyncSession = Depends(get_db_session),
) -> FieldExtractionService:
    """Provide initialized structured field extraction service."""
    return FieldExtractionService(db=db)


async def get_review_service(
    db: AsyncSession = Depends(get_db_session),
) -> ReviewService:
    """Provide initialized human verification and review service."""
    return ReviewService(db=db)


async def get_search_service(
    db: AsyncSession = Depends(get_db_session),
) -> SearchService:
    """Provide initialized search and document organization service."""
    return SearchService(session=db)
