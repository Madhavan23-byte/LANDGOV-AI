"""
LandGov AI — Centralized Application Configuration.

Uses Pydantic Settings to load and validate configuration from environment
variables and .env files. Provides a cached singleton via get_settings().

References:
    - Phase 0: docs/phase-0/system_architecture.md (Configuration flow)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-005, RSK-007)
"""

from functools import lru_cache
from typing import List, Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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
        env_file=".env",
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

    # Database — async PostgreSQL via asyncpg
    DATABASE_URL: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5432/landgov_ai"
    )
    DATABASE_ECHO: bool = False

    # Logging
    LOG_LEVEL: str = "INFO"

    # Security / Auth / CORS
    SECRET_KEY: str = "landgov-ai-super-secret-key-change-in-production-2026"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    ALLOW_INSECURE_TEST_FALLBACK: bool = True
    CORS_ORIGINS: List[str] = ["http://localhost:3000", "http://localhost:5173"]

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


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings singleton."""
    return Settings()
