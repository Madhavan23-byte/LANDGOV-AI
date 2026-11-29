"""
LandGov AI — OCRResult ORM Model.

Page-level OCR engine output, bounding boxes, and confidence score telemetry.

References:
    - Phase 0: docs/phase-0/database_design.md (Section 3.7)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, List

from sqlalchemy import (
    JSON,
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
    from app.models.page import DocumentPage


class OCRResult(Base):
    """Raw OCR text output, per-token bounding boxes, and engine confidence metrics."""

    __tablename__ = "ocr_results"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("document_pages.id", ondelete="CASCADE"),
        nullable=False,
    )
    ocr_engine: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="TESSERACT",
    )  # TESSERACT, PADDLEOCR
    ocr_engine_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )  # e.g., '5.3.4'
    extracted_raw_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    token_bounding_boxes: Mapped[List[Any]] = mapped_column(
        JSON,
        nullable=False,
    )  # Array of [{token, bbox: [x,y,w,h], confidence}]
    average_confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    page: Mapped["DocumentPage"] = relationship(
        "DocumentPage",
        back_populates="ocr_results",
    )

    __table_args__ = (Index("idx_ocr_results_page_id", "page_id"),)
