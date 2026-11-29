"""
LandGov AI — ReviewRecord and DocumentVersion ORM Models.

Human verification events and immutable state version snapshots.

References:
    - Phase 0: docs/phase-0/database_design.md (Sections 3.9, 3.11)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.field import VerifiedField
    from app.models.user import User


class ReviewRecord(Base):
    """Formal human reviewer sign-off, decision, and audit tracking."""

    __tablename__ = "review_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    review_decision: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )  # ACCEPTED, MODIFIED_AND_ACCEPTED, REJECTED_UNREADABLE
    reviewer_remarks: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="reviews",
    )
    reviewer: Mapped["User"] = relationship(
        "User",
        back_populates="reviews",
    )
    verified_fields: Mapped[List["VerifiedField"]] = relationship(
        "VerifiedField",
        back_populates="review_record",
        cascade="all, delete-orphan",
    )


class DocumentVersion(Base):
    """Immutable state snapshot capturing document verified state over time."""

    __tablename__ = "document_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    change_summary: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    state_snapshot: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
    )  # Serialized snapshot of verified fields
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="versions",
    )
    created_by: Mapped["User"] = relationship(
        "User",
        back_populates="document_versions",
    )

    __table_args__ = (
        UniqueConstraint(
            "document_id", "version_number", name="uq_document_versions_doc_ver"
        ),
    )
