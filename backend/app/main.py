"""
LandGov AI — FastAPI Application Entry Point.

Creates and configures the FastAPI application with:
- Versioned API routing under /api/v1/
- CORS middleware
- Global exception handlers
- Structured logging
- Application lifecycle hooks (startup/shutdown)

Usage:
    uvicorn app.main:app --reload

References:
    - Phase 0: docs/phase-0/system_architecture.md
    - Phase 0: docs/phase-0/api_specification.md
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import get_storage_service
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.database.session import dispose_engine

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Application lifecycle: startup and shutdown hooks."""
    settings = get_settings()
    setup_logging(log_level=settings.LOG_LEVEL, app_name=settings.APP_NAME)

    # Initialize physical storage directories
    storage = get_storage_service()
    storage.ensure_directories()

    # Seed institutional users and document sources
    try:
        from app.database.session import AsyncSessionLocal
        from app.database.init_db import seed_initial_data

        async with AsyncSessionLocal() as session:
            await seed_initial_data(session)
            await session.commit()
    except Exception as e:
        logger.warning("Initial database seeding deferred: %s", e)

    logger.info(
        "%s v%s starting in '%s' environment.",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.APP_ENV,
    )
    yield
    # Shutdown
    logger.info("Shutting down %s...", settings.APP_NAME)
    await dispose_engine()


def create_application() -> FastAPI:
    """Build and configure the FastAPI application.

    Returns:
        A fully configured FastAPI instance.
    """
    settings = get_settings()

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Python-first integrated land record digitization and "
            "acquisition intelligence platform for India."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # --- CORS ---
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Global Exception Handlers ---
    register_exception_handlers(application)

    # --- API Routers ---
    application.include_router(
        api_v1_router,
        prefix=settings.API_V1_PREFIX,
    )

    return application


# Module-level application instance for uvicorn
app = create_application()
