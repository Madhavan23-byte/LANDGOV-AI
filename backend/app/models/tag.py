"""
LandGov AI — DocumentTag ORM Model.

Supports organizational metadata, tags, and collections for land records:
- Attaches flexible categorization labels (e.g., 'disputed', 'urgent', 'acquisition-phase-1')
- Leaves immutable original scans and historical versions untouched.

References:
    - Phase 0: docs/phase-0/database_design.md
    - Phase 0: docs/phase-0/requirements_specification.md (FR-016)
"""

from datetime import datetime
from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.user import User


class DocumentTag(Base):
    """Categorization label and organizational tag for land documents."""

    __tablename__ = "document_tags"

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
    tag_name: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="tags",
    )
    created_by: Mapped[Optional["User"]] = relationship(
        "User",
    )

    __table_args__ = (
        UniqueConstraint("document_id", "tag_name", name="uq_document_tags_doc_tag"),
        Index("idx_document_tags_name", "tag_name"),
        Index("idx_document_tags_doc_id", "document_id"),
    )
