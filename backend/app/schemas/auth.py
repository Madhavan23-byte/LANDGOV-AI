"""
LandGov AI — Authentication & Token Pydantic Schemas.
"""

from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Credentials payload for institutional login."""

    username: str = Field(..., min_length=1, max_length=64, description="User username")
    password: str = Field(..., min_length=1, description="Plaintext password")


class UserSummary(BaseModel):
    """Institutional operator identity profile."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique user UUID")
    username: str = Field(..., description="Unique username")
    full_name: str = Field(..., description="Full name of operator")
    email: str = Field(..., description="Official government/institutional email")
    role: str = Field(..., description="Assigned institutional RBAC role")
    department: Optional[str] = Field(None, description="Department or revenue wing")
    is_active: bool = Field(True, description="Account active status")
    must_change_password: bool = Field(False, description="Forced password change required")


class TokenResponse(BaseModel):
    """Cryptographic Bearer token issued upon successful authentication."""

    access_token: str = Field(..., description="Cryptographically signed HS256 JWT")
    token_type: str = Field("bearer", description="Token scheme identifier")
    expires_in_seconds: int = Field(..., description="Token lifespan in seconds")
    must_change_password: bool = Field(False, description="Forced password change required")
    user: UserSummary = Field(..., description="Authenticated user summary")


class ChangePasswordRequest(BaseModel):
    """Credentials payload for changing account password."""

    current_password: str = Field(..., min_length=1, description="Current plaintext password")
    new_password: str = Field(..., min_length=8, description="New strong password (min 8 characters)")


class ChangePasswordResponse(BaseModel):
    """Result of account password update."""

    message: str = Field("Password updated successfully.", description="Status message")
    must_change_password: bool = Field(False, description="Updated must_change_password status")
