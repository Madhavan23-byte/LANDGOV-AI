"""
LandGov AI — Institutional Authentication & Session Endpoints.

Provides RESTful operations for:
- POST /api/v1/auth/login: Authenticate credentials and issue signed JWT access token.
- GET /api/v1/auth/me: Inspect currently authenticated operator session and RBAC privileges.
- POST /api/v1/auth/refresh: Re-issue a fresh JWT token for an active session.

References:
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (Section 3)
    - Phase 11: Security Audit & Hardening
"""

import logging

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.exceptions import InvalidCredentialsError, PermissionDeniedError
from app.core.security import create_access_token, verify_password
from app.database.session import get_db_session
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.schemas.auth import LoginRequest, TokenResponse, UserSummary

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Institutional Authentication"])


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Operator authentication and token issuance",
    description="Validate institutional credentials and issue a cryptographically signed HS256 JWT access token.",
)
async def login(
    credentials: LoginRequest,
    db: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Authenticate institutional operator and issue signed Bearer access token."""
    user_repo = UserRepository(db)
    user = await user_repo.get_by_username(credentials.username.strip())

    if user is None:
        logger.warning("Authentication failed: unknown user '%s'", credentials.username)
        raise InvalidCredentialsError()

    if not user.is_active:
        logger.warning("Authentication denied: user '%s' is deactivated", user.username)
        raise PermissionDeniedError(
            role=user.role,
            action="login",
            message="User account is deactivated. Contact system administrator.",
        )

    if not verify_password(credentials.password, user.hashed_password):
        logger.warning("Authentication failed: invalid password for user '%s'", user.username)
        raise InvalidCredentialsError()

    settings = get_settings()
    token_data = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
    }
    access_token = create_access_token(token_data)
    expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60

    logger.info("User '%s' authenticated successfully with role '%s'", user.username, user.role)

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_seconds=expires_in,
        user=UserSummary.model_validate(user),
    )


@router.get(
    "/me",
    response_model=UserSummary,
    summary="Inspect current authenticated session",
    description="Return the verified profile, role, and department of the currently authenticated actor.",
)
async def get_current_session(
    current_user: User = Depends(get_current_user),
) -> UserSummary:
    """Return authenticated operator profile and permissions."""
    return UserSummary.model_validate(current_user)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh session token",
    description="Issue a new cryptographic JWT token for the currently authenticated active session.",
)
async def refresh_token(
    current_user: User = Depends(get_current_user),
) -> TokenResponse:
    """Re-issue fresh token for active user."""
    settings = get_settings()
    token_data = {
        "sub": str(current_user.id),
        "username": current_user.username,
        "role": current_user.role,
    }
    access_token = create_access_token(token_data)
    expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_seconds=expires_in,
        user=UserSummary.model_validate(current_user),
    )
