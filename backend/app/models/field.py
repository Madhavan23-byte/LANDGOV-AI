"""
LandGov AI — ExtractedField and VerifiedField ORM Models.

Strictly separates raw machine extractions from human-verified records:
- ExtractedField: Model/regex extracted key-value pairs with spatial bounding boxes.
- VerifiedField: Authoritative verified entity values signed off by reviewers.

References:
    - Phase 0: docs/phase-0/database_design.md (Sections 3.8, 3.10)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.page import DocumentPage
    from app.models.review import ReviewRecord


class ExtractedField(Base):
    """Raw machine-extracted key-value entity with bounding box and confidence."""

    __tablename__ = "extracted_fields"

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
    page_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("document_pages.id", ondelete="CASCADE"),
        nullable=False,
    )
    field_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )  # e.g., SURVEY_NUMBER, SUBDIVISION, EXTENT_ACRES, PATTADAR_NAME
    raw_field_value: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    confidence_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )  # 0.0 - 100.0
    bounding_box: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
    )  # Spatial location [x, y, w, h] or polygon coordinates
    extractor_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="extracted_fields",
    )
    page: Mapped["DocumentPage"] = relationship(
        "DocumentPage",
        back_populates="extracted_fields",
    )
    verified_field: Mapped[Optional["VerifiedField"]] = relationship(
        "VerifiedField",
        back_populates="extracted_field",
        uselist=False,
    )

    __table_args__ = (
        Index("idx_extracted_fields_doc_key", "document_id", "field_key"),
    )


class VerifiedField(Base):
    """Authoritative land record field confirmed or corrected by a human reviewer."""

    __tablename__ = "verified_fields"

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
    extracted_field_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("extracted_fields.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("review_records.id", ondelete="CASCADE"),
        nullable=False,
    )
    field_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    verified_value: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    previous_value: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    is_altered_by_human: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="verified_fields",
    )
    extracted_field: Mapped[Optional["ExtractedField"]] = relationship(
        "ExtractedField",
        back_populates="verified_field",
    )
    review_record: Mapped["ReviewRecord"] = relationship(
        "ReviewRecord",
        back_populates="verified_fields",
    )

    __table_args__ = (Index("idx_verified_fields_lookup", "document_id", "field_key"),)
