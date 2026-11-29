"""
LandGov AI — Health and API Infrastructure Tests.

Verifies:
- Application liveness probe (`/api/v1/health`)
- Database readiness probe (`/api/v1/health/database`) on both success and failure
- API documentation accessibility (`/docs`, `/redoc`)
- Standardized error response structure
- No credentials or stack traces leaked
"""

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.database.session import get_db_session
from app.main import app


@pytest.mark.asyncio
async def test_application_health_returns_200(async_client: AsyncClient):
    """Verify GET /api/v1/health returns 200 and expected metadata."""
    response = await async_client.get("/api/v1/health")
    assert response.status_code == 200

    data = response.json()
    settings = get_settings()

    assert data["status"] == "healthy"
    assert data["application"] == settings.APP_NAME
    assert data["version"] == settings.APP_VERSION
    assert data["environment"] == settings.APP_ENV
    assert "timestamp" in data


@pytest.mark.asyncio
async def test_database_health_connected(
    async_client: AsyncClient, mock_db_session_connected
):
    """Verify GET /api/v1/health/database returns 200 when DB is reachable."""
    # Override the database session dependency with the connected mock
    app.dependency_overrides[get_db_session] = lambda: mock_db_session_connected

    try:
        response = await async_client.get("/api/v1/health/database")
        assert response.status_code == 200

        data = response.json()
        assert data["status"] == "connected"
        assert data["database"] == "postgresql"
        assert "timestamp" in data
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_database_health_unavailable(
    async_client: AsyncClient, mock_db_session_disconnected
):
    """Verify GET /api/v1/health/database returns 503 when DB is unreachable."""
    # Override the database session dependency with the failing mock
    app.dependency_overrides[get_db_session] = lambda: mock_db_session_disconnected

    try:
        response = await async_client.get("/api/v1/health/database")
        assert response.status_code == 503

        data = response.json()
        assert "error" in data
        assert data["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert "Database is not reachable" in data["error"]["message"]
        assert "timestamp" in data["error"]

        # Ensure no sensitive credentials or internal paths leaked
        raw_text = response.text
        assert "password" not in raw_text.lower()
        assert "postgres:" not in raw_text
        assert "localhost" not in raw_text
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_database_health_live_connection(async_client: AsyncClient):
    """Verify GET /api/v1/health/database directly against the live database."""
    response = await async_client.get("/api/v1/health/database")
    # In an environment with configured PostgreSQL, this returns 200 connected
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "connected"
    assert data["database"] == "postgresql"
    assert "timestamp" in data


@pytest.mark.asyncio
async def test_api_documentation_endpoints(async_client: AsyncClient):
    """Verify that Swagger UI and ReDoc endpoints are available."""
    docs_resp = await async_client.get("/docs")
    assert docs_resp.status_code == 200

    redoc_resp = await async_client.get("/redoc")
    assert redoc_resp.status_code == 200


@pytest.mark.asyncio
async def test_openapi_json_available(async_client: AsyncClient):
    """Verify that the OpenAPI JSON specification is generated correctly."""
    resp = await async_client.get("/openapi.json")
    assert resp.status_code == 200
    data = resp.json()
    assert data["info"]["title"] == "LandGov AI"
    assert "/api/v1/health" in data["paths"]
    assert "/api/v1/health/database" in data["paths"]


@pytest.mark.asyncio
async def test_nonexistent_route_returns_standard_error(async_client: AsyncClient):
    """Verify that 404 responses conform to the standard error structure."""
    response = await async_client.get("/api/v1/nonexistent-endpoint-xyz")
    assert response.status_code == 404
    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "HTTP_ERROR"
    assert "timestamp" in data["error"]
