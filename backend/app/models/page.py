"""
LandGov AI — DocumentPage ORM Model.

Decomposed single-page details, pixel geometry, and Image Quality Assessment (IQA) metrics.

References:
    - Phase 0: docs/phase-0/database_design.md (Section 3.5)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    DateTime,
    Float,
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
    from app.models.field import ExtractedField
    from app.models.ocr import OCRResult


class DocumentPage(Base):
    """Decomposed page entity tracking dimensions, IQA blur/skew metrics, and rasters."""

    __tablename__ = "document_pages"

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
    page_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )  # 1-indexed
    width_pixels: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    height_pixels: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    dpi: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=300,
    )
    blur_score: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )  # Laplacian variance score
    skew_angle: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )  # Detected skew in degrees
    quality_flag: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="ACCEPTABLE",
    )  # ACCEPTABLE, LOW_RESOLUTION, BLURRED, SEVERE_SKEW
    raw_page_image_path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    enhanced_image_path: Mapped[Optional[str]] = mapped_column(
        Text,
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
        back_populates="pages",
    )
    ocr_results: Mapped[List["OCRResult"]] = relationship(
        "OCRResult",
        back_populates="page",
        cascade="all, delete-orphan",
    )
    extracted_fields: Mapped[List["ExtractedField"]] = relationship(
        "ExtractedField",
        back_populates="page",
    )

    __table_args__ = (
        UniqueConstraint(
            "document_id", "page_number", name="uq_document_pages_doc_num"
        ),
    )
