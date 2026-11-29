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

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.exceptions import (
    InvalidCredentialsError,
    PermissionDeniedError,
    RateLimitExceededError,
)
from app.core.rate_limiter import get_login_rate_limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.database.session import get_db_session
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.schemas.auth import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    LoginRequest,
    TokenResponse,
    UserSummary,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Institutional Authentication"])


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Operator authentication and token issuance",
    description="Validate institutional credentials with rate limiting and issue a signed HS256 JWT access token.",
)
async def login(
    credentials: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Authenticate institutional operator and issue signed Bearer access token."""
    limiter = get_login_rate_limiter()

    # Determine rate limiting keys (client IP and requested username)
    client_ip = (
        request.headers.get("X-Forwarded-For", request.client.host if request.client else "unknown")
        .split(",")[0]
        .strip()
    )
    ip_key = f"ip:{client_ip}"
    user_key = f"user:{credentials.username.strip().lower()}"

    # Check if either IP or username is locked out
    is_limited, retry_after = await limiter.is_rate_limited(ip_key)
    if not is_limited:
        is_limited, retry_after = await limiter.is_rate_limited(user_key)
    if is_limited:
        logger.warning(
            "Rate limit triggered for login attempt on '%s' from IP '%s'. Retry after %ds.",
            credentials.username,
            client_ip,
            retry_after,
        )
        raise RateLimitExceededError(retry_after=retry_after)

    user_repo = UserRepository(db)
    user = await user_repo.get_by_username(credentials.username.strip())

    if user is None:
        logger.warning("Authentication failed: unknown user '%s'", credentials.username)
        locked_ip, retry_ip = await limiter.record_failure(ip_key)
        locked_u, retry_u = await limiter.record_failure(user_key)
        if locked_ip or locked_u:
            raise RateLimitExceededError(retry_after=max(retry_ip, retry_u))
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
        locked_ip, retry_ip = await limiter.record_failure(ip_key)
        locked_u, retry_u = await limiter.record_failure(user_key)
        if locked_ip or locked_u:
            raise RateLimitExceededError(retry_after=max(retry_ip, retry_u))
        raise InvalidCredentialsError()

    # Successful authentication: reset rate limiter counters
    await limiter.reset(ip_key)
    await limiter.reset(user_key)

    settings = get_settings()
    token_data = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "must_change_password": user.must_change_password,
    }
    access_token = create_access_token(token_data)
    expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60

    logger.info("User '%s' authenticated successfully with role '%s'", user.username, user.role)

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_seconds=expires_in,
        must_change_password=user.must_change_password,
        user=UserSummary.model_validate(user),
    )


@router.post(
    "/change-password",
    response_model=ChangePasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Change account password",
    description="Forced or routine password change. Mandatory before normal account access for initial credentials.",
)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> ChangePasswordResponse:
    """Change user password, unblocking normal account access."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise InvalidCredentialsError(message="Current password verification failed.")

    if len(payload.new_password) < 8:
        raise PermissionDeniedError(
            role=current_user.role,
            action="change_password",
            message="New password must be at least 8 characters long.",
        )

    if payload.new_password == payload.current_password:
        raise PermissionDeniedError(
            role=current_user.role,
            action="change_password",
            message="New password cannot be identical to the current password.",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    current_user.must_change_password = False
    await db.flush()

    logger.info(
        "User '%s' changed password successfully. Forced password requirement cleared.",
        current_user.username,
    )
    return ChangePasswordResponse(
        message="Password updated successfully. Full system access is now enabled.",
        must_change_password=False,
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
