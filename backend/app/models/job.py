"""
LandGov AI — ProcessingJob ORM Model.

Asynchronous document processing lifecycle and job execution state tracking.

References:
    - Phase 0: docs/phase-0/database_design.md (Section 3.6)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document


class ProcessingJob(Base):
    """Asynchronous background pipeline job tracking."""

    __tablename__ = "processing_jobs"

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
    job_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )  # FULL_PIPELINE, PAGE_DECOMPOSITION, OCR_EXTRACTION, FIELD_PARSING
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="QUEUED",
    )  # QUEUED, PROCESSING, COMPLETED, FAILED, CANCELLED
    progress_percent: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    error_message: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    execution_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="jobs",
    )

    __table_args__ = (Index("idx_processing_jobs_doc_status", "document_id", "status"),)
