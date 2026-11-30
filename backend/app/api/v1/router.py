"""
LandGov AI — API v1 Router Aggregation.

Collects all v1 endpoint sub-routers into a single router
mounted on the application under the configured API_V1_PREFIX.
"""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    documents,
    encumbrances,
    fields,
    health,
    instruments,
    lineage,
    ocr,
    processing,
    properties,
    reconciliation,
    reviews,
    search,
    tags,
    title_reports,
)

api_v1_router = APIRouter()

# Authentication endpoints: /api/v1/auth/login, /api/v1/auth/me, /api/v1/auth/refresh
api_v1_router.include_router(auth.router)

# Health check endpoints: /api/v1/health, /api/v1/health/database
api_v1_router.include_router(health.router)

# Document ingestion & preservation endpoints: /api/v1/documents
api_v1_router.include_router(documents.router)

# Processing job status endpoints: /api/v1/processing
api_v1_router.include_router(processing.router)

# OCR engine status endpoints: /api/v1/ocr
api_v1_router.include_router(ocr.router)

# Human review queue endpoints: /api/v1/reviews
api_v1_router.include_router(reviews.router)

# Granular field verification endpoints: /api/v1/fields
api_v1_router.include_router(fields.router)

# Unified search & discovery endpoints: /api/v1/search, /api/v1/search/suggestions
api_v1_router.include_router(search.router)

# Document organization and tagging endpoints: /api/v1/tags, /api/v1/documents/{id}/tags
api_v1_router.include_router(tags.router)

# Module 2 Property normalization & resolution endpoints: /api/v1/properties
api_v1_router.include_router(properties.router)

# Module 2 Legal instrument ingestion and query endpoints: /api/v1/instruments
api_v1_router.include_router(instruments.router)

# Module 2 Lineage relationship engine & gap detection endpoints: /api/v1/lineage
api_v1_router.include_router(lineage.router)

# Module 2 Encumbrance matching and liability analysis endpoints: /api/v1/encumbrances
api_v1_router.include_router(encumbrances.router)

# Module 2 Multi-record reconciliation & cross-verification endpoints: /api/v1/reconciliation
api_v1_router.include_router(reconciliation.router)

# Module 2 Title examination reports & risk evaluation endpoints: /api/v1/title-reports
api_v1_router.include_router(title_reports.router)

