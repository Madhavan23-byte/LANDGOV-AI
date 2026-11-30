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

from app.core.config import get_settings
from app.core.exceptions import AuthenticationRequiredError, PermissionDeniedError
from app.core.security import decode_access_token
from app.database.session import get_db_session
from app.extraction.service import FieldExtractionService
from app.models.user import User
from app.ocr.service import OCRService
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.user_repo import UserRepository
from app.services.area_converter import AreaExtentConverter
from app.services.instrument_classification_service import InstrumentClassificationService
from app.services.instrument_ingestion_service import InstrumentIngestionService
from app.services.lineage_engine import LineageRelationshipEngine
from app.services.lineage_gap_detector import LineageGapDetector
from app.services.lineage_graph import LineageGraphBuilder
from app.services.lineage_service import LineageService
from app.services.pii_masking import PiiMaskingService
from app.services.processing_service import ProcessingService
from app.services.property_resolution_service import PropertyResolutionService
from app.services.recital_clause_parser import RecitalClauseParser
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


def _check_user_access(user: User, request: Request) -> User:
    """Enforce account active status and forced initial password rotation."""
    if not user.is_active:
        raise PermissionDeniedError(
            role=user.role,
            action="access_endpoint",
            message="User account is deactivated. Contact system administrator.",
        )
    if user.must_change_password:
        allowed_prefixes = (
            "/api/v1/auth/change-password",
            "/api/v1/auth/me",
            "/api/v1/auth/refresh",
        )
        if not any(request.url.path.startswith(prefix) for prefix in allowed_prefixes):
            raise PermissionDeniedError(
                role=user.role,
                action="normal_account_use",
                message="Password change is required before normal system use. Please call /api/v1/auth/change-password.",
            )
    return user


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
) -> User:
    """Resolve the operating user actor from cryptographic Bearer token or test fallback.

    Enforces cryptographic JWT validation in production. Supports testing fallback
    only when explicitly enabled via configuration and non-production environments.

    Args:
        request: FastAPI HTTP Request.
        db: Database session.
        x_user_id: Optional legacy test header.

    Returns:
        Validated User domain entity.

    Raises:
        AuthenticationRequiredError: When unauthenticated or token is invalid/expired.
    """
    settings = get_settings()
    user_repo = UserRepository(db)

    # 1. Primary: Cryptographic Bearer Token Validation
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        payload = decode_access_token(token)
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise AuthenticationRequiredError("Token payload missing subject UUID.")

        try:
            target_id = uuid.UUID(user_id_str)
            user = await user_repo.get_by_id(target_id)
            if not user:
                raise AuthenticationRequiredError("User account not found or deactivated.")
            return _check_user_access(user, request)
        except ValueError as exc:
            raise AuthenticationRequiredError("Invalid subject UUID in token.") from exc

    # 2. Hardened Production Guard: Reject all unauthenticated requests
    if not settings.ALLOW_INSECURE_TEST_FALLBACK or settings.APP_ENV not in ("testing", "development"):
        raise AuthenticationRequiredError(
            "Authentication required. Please provide a valid Bearer token in the Authorization header."
        )

    # 3. Development / Test Fallback (Backward Compatibility for existing test suites)
    if x_user_id:
        try:
            target_id = uuid.UUID(x_user_id)
            user = await user_repo.get_by_id(target_id)
            if user:
                return _check_user_access(user, request)
        except ValueError:
            pass

    # Fallback to seeded default administrator in test environment
    admin_user = await user_repo.get_by_username("admin")
    if admin_user:
        return _check_user_access(admin_user, request)

    # If no users exist in test database, provision fallback
    fallback_admin = User(
        username="admin",
        email="admin@landgov.internal",
        hashed_password="bcrypt_placeholder_admin",
        full_name="System Administrator",
        role="ADMIN",
        department="Central Land Governance Administration",
    )
    return await user_repo.create(fallback_admin)


def require_role(*allowed_roles: str):
    """FastAPI dependency provider enforcing Role-Based Access Control (RBAC)."""

    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        allowed_set = {r.upper() for r in allowed_roles}
        user_role = (current_user.role or "").upper()
        if user_role not in allowed_set:
            raise PermissionDeniedError(
                role=user_role,
                action="access_endpoint",
                message=f"Access denied. User role '{user_role}' is not authorized. Required: {', '.join(sorted(allowed_set))}.",
            )
        return current_user

    return role_checker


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


async def get_property_repository(
    db: AsyncSession = Depends(get_db_session),
) -> PropertyRepository:
    """Provide initialized property and identifier repository."""
    return PropertyRepository(session=db)


async def get_property_resolution_service(
    db: AsyncSession = Depends(get_db_session),
) -> PropertyResolutionService:
    """Provide initialized property resolution and registration service."""
    repo = PropertyRepository(session=db)
    return PropertyResolutionService(repository=repo)


async def get_instrument_repository(
    db: AsyncSession = Depends(get_db_session),
) -> InstrumentRepository:
    """Provide initialized instrument and party repository."""
    return InstrumentRepository(session=db)


async def get_instrument_ingestion_service(
    db: AsyncSession = Depends(get_db_session),
) -> InstrumentIngestionService:
    """Provide initialized instrument ingestion service with all dependencies."""
    return InstrumentIngestionService(
        db=db,
        property_repo=PropertyRepository(session=db),
        instrument_repo=InstrumentRepository(session=db),
        classification_service=InstrumentClassificationService(),
        pii_masking_service=PiiMaskingService(),
        recital_parser=RecitalClauseParser(),
        area_converter=AreaExtentConverter(),
    )


async def get_lineage_repository(
    db: AsyncSession = Depends(get_db_session),
) -> LineageRepository:
    """Provide initialized lineage repository."""
    return LineageRepository(session=db)


async def get_lineage_service(
    db: AsyncSession = Depends(get_db_session),
) -> LineageService:
    """Provide initialized lineage engine and adjudication service."""
    property_repo = PropertyRepository(session=db)
    instrument_repo = InstrumentRepository(session=db)
    lineage_repo = LineageRepository(session=db)
    gap_detector = LineageGapDetector()
    graph_builder = LineageGraphBuilder()
    engine = LineageRelationshipEngine(
        property_repo=property_repo,
        instrument_repo=instrument_repo,
        lineage_repo=lineage_repo,
        gap_detector=gap_detector,
    )
    return LineageService(
        db=db,
        property_repo=property_repo,
        instrument_repo=instrument_repo,
        lineage_repo=lineage_repo,
        engine=engine,
        graph_builder=graph_builder,
        gap_detector=gap_detector,
    )


