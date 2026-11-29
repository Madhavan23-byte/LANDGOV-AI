"""
LandGov AI — User and Identity ORM Models.

Defines the User entity representing administrative, revenue, and reviewer
personnel, supporting Role-Based Access Control (RBAC).

References:
    - Phase 0: docs/phase-0/database_design.md (Section 3.1)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, DateTime, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.audit import AuditLog
    from app.models.document import Document
    from app.models.review import DocumentVersion, ReviewRecord


class User(Base):
    """User account entity for authentication and audit accountability."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    username: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
    )
    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="REVENUE_OFFICER",
    )  # ADMIN, REVENUE_OFFICER, REVIEWER, AUDITOR
    department: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    must_change_password: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    uploaded_documents: Mapped[List["Document"]] = relationship(
        "Document",
        back_populates="uploader",
        foreign_keys="Document.uploaded_by_user_id",
    )
    reviews: Mapped[List["ReviewRecord"]] = relationship(
        "ReviewRecord",
        back_populates="reviewer",
    )
    audit_logs: Mapped[List["AuditLog"]] = relationship(
        "AuditLog",
        back_populates="actor",
    )
    document_versions: Mapped[List["DocumentVersion"]] = relationship(
        "DocumentVersion",
        back_populates="created_by",
    )

    __table_args__ = (Index("idx_users_role", "role"),)
