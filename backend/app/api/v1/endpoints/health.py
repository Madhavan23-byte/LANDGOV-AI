"""
LandGov AI — Health Check Endpoints.

Provides application liveness and database readiness probes.

GET /api/v1/health          — Application health (always responds if server is up).
GET /api/v1/health/database — Database connectivity check.

References:
    - Phase 0: docs/phase-0/api_specification.md (Health endpoints)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-005: no credentials in responses)
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings, Settings
from app.database.init_db import check_database_connection
from app.database.session import get_db_session

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])


# ---------------------------------------------------------------------------
# Response Schemas
# ---------------------------------------------------------------------------


class HealthResponse(BaseModel):
    """Application health check response."""

    status: str
    application: str
    version: str
    environment: str
    timestamp: str


class DatabaseHealthResponse(BaseModel):
    """Database connectivity check response."""

    status: str
    database: str
    timestamp: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=HealthResponse,
    summary="Application Health Check",
    description="Returns basic application liveness status. Does not verify database connectivity.",
)
async def health_check(
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return application health metadata.

    This endpoint confirms the FastAPI process is running and serving
    requests. It does NOT imply the database is healthy.
    """
    return HealthResponse(
        status="healthy",
        application=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get(
    "/database",
    response_model=DatabaseHealthResponse,
    summary="Database Connectivity Check",
    description="Verifies that PostgreSQL is reachable via a lightweight SELECT 1 query.",
)
async def database_health_check(
    session: AsyncSession = Depends(get_db_session),
) -> DatabaseHealthResponse:
    """Verify that the PostgreSQL database is reachable.

    Executes a minimal `SELECT 1` query. Returns 200 on success,
    503 on failure. Never exposes connection strings or credentials.
    """
    try:
        is_connected = await check_database_connection(session)
        if is_connected:
            return DatabaseHealthResponse(
                status="connected",
                database="postgresql",
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
    except Exception as exc:
        logger.error("Database health check failed: %s", str(exc))

    # Return 503 if connection failed
    from app.core.exceptions import _build_error_response

    return _build_error_response(  # type: ignore[return-value]
        code="DATABASE_UNAVAILABLE",
        message="Database is not reachable.",
        status_code=503,
    )
