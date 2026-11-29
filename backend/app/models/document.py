"""
LandGov AI — Document, DocumentSource, and DocumentFile ORM Models.

Implements the evidentiary core:
- DocumentSource: Provenance and repository tracking.
- Document: Master immutable document metadata, cryptographic hash, and state.
- DocumentFile: File paths across storage tiers (originals, derived, thumbnails).

References:
    - Phase 0: docs/phase-0/database_design.md (Sections 3.2, 3.3, 3.4)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.field import ExtractedField, VerifiedField
    from app.models.job import ProcessingJob
    from app.models.page import DocumentPage
    from app.models.review import DocumentVersion, ReviewRecord
    from app.models.tag import DocumentTag
    from app.models.user import User


class DocumentSource(Base):
    """Institutional provenance registry for public repositories and archives."""

    __tablename__ = "document_sources"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    source_name: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )
    source_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )  # OFFICIAL_GAZETTE, PHYSICAL_REGISTER, CITIZEN_SUBMISSION, OGD_PORTAL
    organization_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    portal_url: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    license_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="GODL_INDIA",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    documents: Mapped[List["Document"]] = relationship(
        "Document",
        back_populates="source",
    )


class Document(Base):
    """Master evidentiary document entity with SHA-256 integrity and lifecycle tracking."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    file_number: Mapped[Optional[str]] = mapped_column(
        String(64),
        unique=True,
        nullable=True,
    )
    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    mime_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )  # application/pdf, image/tiff, image/png, image/jpeg
    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    sha256_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )
    document_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="UNCLASSIFIED",
    )  # PATTA_CHITTA, SETTLEMENT_REGISTER, FMB_SKETCH, ACQUISITION_GAZETTE_SEC11, UNCLASSIFIED
    processing_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="UPLOADED",
    )  # UPLOADED, DECOMPOSED, PREPROCESSED, OCR_COMPLETE, PENDING_REVIEW, VERIFIED, FAILED
    total_pages: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("document_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    source: Mapped[Optional["DocumentSource"]] = relationship(
        "DocumentSource",
        back_populates="documents",
        lazy="selectin",
    )
    uploader: Mapped["User"] = relationship(
        "User",
        back_populates="uploaded_documents",
        foreign_keys=[uploaded_by_user_id],
        lazy="selectin",
    )
    files: Mapped[List["DocumentFile"]] = relationship(
        "DocumentFile",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    pages: Mapped[List["DocumentPage"]] = relationship(
        "DocumentPage",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    jobs: Mapped[List["ProcessingJob"]] = relationship(
        "ProcessingJob",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    extracted_fields: Mapped[List["ExtractedField"]] = relationship(
        "ExtractedField",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    verified_fields: Mapped[List["VerifiedField"]] = relationship(
        "VerifiedField",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    reviews: Mapped[List["ReviewRecord"]] = relationship(
        "ReviewRecord",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    versions: Mapped[List["DocumentVersion"]] = relationship(
        "DocumentVersion",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    tags: Mapped[List["DocumentTag"]] = relationship(
        "DocumentTag",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        Index("idx_documents_sha256", "sha256_hash"),
        Index("idx_documents_status", "processing_status"),
        Index("idx_documents_type", "document_type"),
    )


class DocumentFile(Base):
    """File storage artifact registry across tiers (originals, derived, thumbnails)."""

    __tablename__ = "document_files"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    file_category: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )  # ORIGINAL_ARCHIVE, DECOMPOSED_PAGE, DERIVED_ENHANCED, THUMBNAIL, SEARCHABLE_PDF
    storage_path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    sha256_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    is_read_only: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="files",
    )

    __table_args__ = (
        Index("idx_document_files_doc_id", "document_id", "file_category"),
    )
