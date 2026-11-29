"""
LandGov AI — API v1 Router Aggregation.

Collects all v1 endpoint sub-routers into a single router
mounted on the application under the configured API_V1_PREFIX.
"""

from fastapi import APIRouter

from app.api.v1.endpoints import health

api_v1_router = APIRouter()

# Health check endpoints: /api/v1/health, /api/v1/health/database
api_v1_router.include_router(health.router)
