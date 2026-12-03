"""
LandGov AI — Centralized Application Configuration.

Uses Pydantic Settings to load and validate configuration from environment
variables and .env files. Provides a cached singleton via get_settings().

References:
    - Phase 0: docs/phase-0/system_architecture.md (Configuration flow)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-005, RSK-007)
"""

from functools import lru_cache
import ipaddress
from typing import List, Optional

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEVELOPMENT_FALLBACK_SECRETS = {
    "landgov-ai-super-secret-key-change-in-production-2026",
    "landgov_ai_secure_super_secret_key_change_in_production_2026_jwt_signing",
    "secret",
    "changeme",
    "admin",
    "password",
    "default",
}


class Settings(BaseSettings):
    """Application-wide settings loaded from environment variables.

    Attributes:
        APP_NAME: Display name of the application.
        APP_VERSION: Semantic version string.
        APP_ENV: Deployment environment (development, staging, production).
        DEBUG: Enable debug mode (verbose logging, detailed errors).
        API_V1_PREFIX: URL prefix for all v1 API routes.
        DATABASE_URL: Async PostgreSQL connection string for SQLAlchemy.
        DATABASE_ECHO: Echo SQL statements to log (development only).
        LOG_LEVEL: Minimum log severity (DEBUG, INFO, WARNING, ERROR).
        CORS_ORIGINS: Allowed CORS origin domains.
        MAX_UPLOAD_SIZE_MB: Maximum document upload size in megabytes.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application Identity
    APP_NAME: str = "LandGov AI"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    DEBUG: bool = True

    # API Configuration
    API_V1_PREFIX: str = "/api/v1"

    # Database — async PostgreSQL via asyncpg (least-privilege role separation)
    DATABASE_URL: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5432/landgov_ai"
    )
    ALEMBIC_DATABASE_URL: Optional[str] = None
    AUTH_DATABASE_URL: Optional[str] = None
    PLATFORM_DATABASE_URL: Optional[str] = None
    MAINTENANCE_DATABASE_URL: Optional[str] = None
    RUNTIME_DB_ROLE: str = "landgov_app"
    DATABASE_ECHO: bool = False

    # Logging
    LOG_LEVEL: str = "INFO"

    # Security / Auth / CORS
    SECRET_KEY: str = "landgov-ai-super-secret-key-change-in-production-2026"
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "landgov-ai-auth"
    JWT_AUDIENCE: str = "landgov-ai-api"
    JWT_KID: str = "jwt-v1"
    JWT_CLOCK_SKEW_SECONDS: int = 30
    MAX_JWT_TTL_SECONDS: int = 14400
    PLATFORM_ASSERTION_AUDIENCE: str = "landgov-ai-pg-platform"
    PLATFORM_ASSERTION_KID: str = "plat-v1"
    PLATFORM_ASSERTION_HMAC_SECRET: Optional[str] = None
    PLATFORM_ASSERTION_MAX_TTL_SECONDS: int = 60
    PLATFORM_ASSERTION_CLOCK_SKEW_SECONDS: int = 5
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    ALLOW_INSECURE_TEST_FALLBACK: bool = True
    CORS_ORIGINS: List[str] = ["http://localhost:3000", "http://localhost:5173"]
    TRUSTED_PROXY_CIDRS: List[str] = ["127.0.0.1/32", "::1/128"]

    # Login Rate Limiting
    LOGIN_RATE_LIMIT_ENABLED: bool = True
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 60
    LOGIN_RATE_LIMIT_LOCKOUT_SECONDS: int = 300

    # Upload limits (enforced in later phases)
    MAX_UPLOAD_SIZE_MB: int = 50

    # Storage subsystem root directory
    STORAGE_ROOT: str = "storage"

    # OCR Subsystem Configuration
    TESSERACT_CMD: Optional[str] = None
    TESSERACT_DEFAULT_LANG: str = "eng+tam"
    OCR_CONFIDENCE_THRESHOLD: float = 70.0
    OCR_TIMEOUT_SECONDS: int = 60

    @field_validator("APP_ENV")
    @classmethod
    def validate_app_env(cls, v: str) -> str:
        allowed = {"development", "staging", "production", "testing"}
        if v.lower() not in allowed:
            raise ValueError(f"APP_ENV must be one of {allowed}, got '{v}'")
        return v.lower()

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if v.upper() not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {allowed}, got '{v}'")
        return v.upper()

    @field_validator("MAX_UPLOAD_SIZE_MB")
    @classmethod
    def validate_upload_size(cls, v: int) -> int:
        if v < 1 or v > 500:
            raise ValueError(f"MAX_UPLOAD_SIZE_MB must be between 1 and 500, got {v}")
        return v

    @field_validator("TRUSTED_PROXY_CIDRS")
    @classmethod
    def validate_trusted_proxy_cidrs(cls, v: List[str]) -> List[str]:
        validated: List[str] = []
        for entry in v:
            net = ipaddress.ip_network(entry.strip(), strict=False)
            validated.append(str(net))
        return validated

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        env = self.APP_ENV.lower()
        if env in ("staging", "production"):
            sec = (self.SECRET_KEY or "").strip()
            if not sec:
                raise ValueError("SECRET_KEY must be configured in staging and production.")
            if sec in DEVELOPMENT_FALLBACK_SECRETS or "change-in-production" in sec.lower():
                raise ValueError(
                    f"Insecure SECRET_KEY: development fallback or default secret is prohibited in {env}."
                )
            if len(sec) < 32:
                raise ValueError(
                    f"Weak SECRET_KEY: secret must be at least 32 characters in {env}, got {len(sec)}."
                )
            if self.ALLOW_INSECURE_TEST_FALLBACK:
                raise ValueError(
                    f"ALLOW_INSECURE_TEST_FALLBACK must be False in {env}."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings singleton."""
    return Settings()
