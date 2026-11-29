"""
LandGov AI — Test Fixtures and Configuration.

Provides pytest fixtures including test settings, mock database sessions,
transaction-isolated live database sessions, and asynchronous HTTPX test clients.
"""

import sys
from pathlib import Path
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

# Ensure backend directory is in Python path for test discovery
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def test_settings() -> Settings:
    """Return an isolated test configuration."""
    return Settings(
        APP_NAME="LandGov AI Test",
        APP_VERSION="0.1.0-test",
        APP_ENV="testing",
        DEBUG=True,
        API_V1_PREFIX="/api/v1",
        DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/landgov_ai_test",
        LOG_LEVEL="DEBUG",
        CORS_ORIGINS=["http://testserver"],
        MAX_UPLOAD_SIZE_MB=25,
    )


@pytest.fixture
def mock_db_session_connected() -> AsyncMock:
    """Return a mock database session that simulates a successful connection."""
    session = AsyncMock(spec=AsyncSession)
    mock_result = MagicMock()
    mock_result.scalar_one.return_value = 1
    session.execute.return_value = mock_result
    return session


@pytest.fixture
def mock_db_session_disconnected() -> AsyncMock:
    """Return a mock database session that simulates a connection failure."""
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = ConnectionRefusedError(
        "Connection refused by database"
    )
    return session


@pytest_asyncio.fixture
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    """Provide an asynchronous HTTP client wired to the FastAPI application."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide a transaction-isolated database session that rolls back after test completion."""
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    async with engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False)
        try:
            yield session
        finally:
            await session.close()
            if trans.is_active:
                await trans.rollback()
    await engine.dispose()
