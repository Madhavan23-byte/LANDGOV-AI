"""
LandGov AI — Configuration Unit Tests.

Verifies Pydantic Settings loading, defaults, environment validation,
and rejection of invalid configurations.
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def test_default_settings():
    """Verify that default settings instantiate with expected values."""
    settings = Settings()
    assert settings.APP_NAME == "LandGov AI"
    assert settings.APP_VERSION == "0.1.0"
    assert settings.APP_ENV == "development"
    assert settings.DEBUG is True
    assert settings.API_V1_PREFIX == "/api/v1"
    assert "postgresql+asyncpg://" in settings.DATABASE_URL
    assert settings.LOG_LEVEL == "INFO"
    assert settings.MAX_UPLOAD_SIZE_MB == 50


def test_custom_valid_settings():
    """Verify that custom valid values are accepted."""
    settings = Settings(
        APP_NAME="LandGov Custom",
        APP_ENV="production",
        SECRET_KEY="production-secure-key-32-characters-minimum-for-hs256!",
        ALLOW_INSECURE_TEST_FALLBACK=False,
        DEBUG=False,
        LOG_LEVEL="WARNING",
        MAX_UPLOAD_SIZE_MB=100,
    )
    assert settings.APP_NAME == "LandGov Custom"
    assert settings.APP_ENV == "production"
    assert settings.DEBUG is False
    assert settings.LOG_LEVEL == "WARNING"
    assert settings.MAX_UPLOAD_SIZE_MB == 100
    assert settings.ALLOW_INSECURE_TEST_FALLBACK is False


def test_production_rejects_default_or_weak_secret_key():
    """Verify that production rejects default or short fallback secret keys."""
    # 1. Default development key rejected
    with pytest.raises(ValidationError) as exc:
        Settings(
            APP_ENV="production",
            ALLOW_INSECURE_TEST_FALLBACK=False,
        )
    assert "Insecure SECRET_KEY" in str(exc.value)

    # 2. Too short key (< 32 chars) rejected
    with pytest.raises(ValidationError) as exc:
        Settings(
            APP_ENV="production",
            SECRET_KEY="short-secret-key",
            ALLOW_INSECURE_TEST_FALLBACK=False,
        )
    assert "Weak SECRET_KEY" in str(exc.value)

    # 3. Development fallback secret rejected in staging
    with pytest.raises(ValidationError) as exc:
        Settings(
            APP_ENV="staging",
            SECRET_KEY="landgov-ai-super-secret-key-change-in-production-2026",
            ALLOW_INSECURE_TEST_FALLBACK=False,
        )
    assert "Insecure SECRET_KEY" in str(exc.value)


def test_production_rejects_insecure_fallback_flag():
    """Verify that production rejects ALLOW_INSECURE_TEST_FALLBACK = True."""
    with pytest.raises(ValidationError) as exc:
        Settings(
            APP_ENV="production",
            SECRET_KEY="production-secure-key-32-characters-minimum-for-hs256!",
            ALLOW_INSECURE_TEST_FALLBACK=True,
        )
    assert "ALLOW_INSECURE_TEST_FALLBACK must be False in production" in str(exc.value)


def test_invalid_app_env_rejected():
    """Verify that an invalid APP_ENV triggers a ValidationError."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(APP_ENV="invalid_env")
    assert "APP_ENV must be one of" in str(exc_info.value)


def test_invalid_log_level_rejected():
    """Verify that an invalid LOG_LEVEL triggers a ValidationError."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(LOG_LEVEL="VERBOSE")
    assert "LOG_LEVEL must be one of" in str(exc_info.value)


def test_invalid_upload_size_rejected():
    """Verify that negative or excessive upload sizes trigger ValidationError."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(MAX_UPLOAD_SIZE_MB=0)
    assert "MAX_UPLOAD_SIZE_MB must be between 1 and 500" in str(exc_info.value)

    with pytest.raises(ValidationError) as exc_info:
        Settings(MAX_UPLOAD_SIZE_MB=1000)
    assert "MAX_UPLOAD_SIZE_MB must be between 1 and 500" in str(exc_info.value)


def test_settings_singleton_cached():
    """Verify get_settings() returns the same cached instance."""
    s1 = get_settings()
    s2 = get_settings()
    assert s1 is s2
