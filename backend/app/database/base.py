"""
LandGov AI — SQLAlchemy Declarative Base.

Provides the shared declarative base class that all ORM models will inherit
from. Models will be defined in Phase 2 (database design implementation).

References:
    - Phase 0: docs/phase-0/database_design.md (12-table schema)
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all LandGov AI ORM models.

    All domain entity models (documents, pages, ocr_results, audit_logs,
    etc.) must inherit from this base so that Alembic auto-discovers them
    for migration generation.
    """

    pass
