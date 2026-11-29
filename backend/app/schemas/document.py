"""
LandGov AI — Document API Pydantic Schemas.

Request and response schemas for document ingestion, retrieval, and cryptographic verification.
Internal filesystem paths are strictly redacted from all client-facing responses.

References:
    - Phase 0: docs/phase-0/api_specification.md (Document Management Endpoints)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-004: Information Exposure)
"""

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class DocumentFileSummary(BaseModel):
    """Summary of a stored file artifact (internal storage path redacted)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique file artifact identifier")
    file_category: str = Field(
        ..., description="Storage tier category (e.g. ORIGINAL_ARCHIVE)"
    )
    file_size_bytes: int = Field(..., description="Artifact size in bytes")
    sha256_hash: str = Field(..., description="Cryptographic SHA-256 hash")
    is_read_only: bool = Field(..., description="Write-protection status")
    created_at: datetime = Field(..., description="Artifact creation timestamp")


class DocumentCreateResponse(BaseModel):
    """Response returned upon successful document upload and registration."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique master document UUID")
    file_number: Optional[str] = Field(
        None, description="Assigned land revenue file number"
    )
    original_filename: str = Field(..., description="Sanitized client filename")
    mime_type: str = Field(..., description="Validated MIME type")
    file_size_bytes: int = Field(..., description="Original file size in bytes")
    sha256_hash: str = Field(
        ..., description="64-character SHA-256 cryptographic digest"
    )
    document_type: str = Field(..., description="Document classification")
    processing_status: str = Field(
        ..., description="Current processing lifecycle status"
    )
    total_pages: int = Field(..., description="Total page count")
    source_id: Optional[uuid.UUID] = Field(
        None, description="Institutional provenance source UUID"
    )
    uploaded_by_user_id: uuid.UUID = Field(..., description="Uploader user UUID")
    created_at: datetime = Field(..., description="Upload timestamp")
    download_url: str = Field(..., description="Secure original retrieval URL")


class DocumentDetailResponse(DocumentCreateResponse):
    """Detailed document representation with jurisdictional properties and file artifacts."""

    district: Optional[str] = Field(None, description="District revenue jurisdiction")
    taluk: Optional[str] = Field(None, description="Taluk revenue jurisdiction")
    village: Optional[str] = Field(None, description="Village revenue jurisdiction")
    survey_number: Optional[str] = Field(None, description="Primary survey number")
    subdivision: Optional[str] = Field(None, description="Land parcel subdivision")
    updated_at: datetime = Field(..., description="Last modification timestamp")
    files: List[DocumentFileSummary] = Field(
        default_factory=list, description="Associated file artifacts"
    )


class DocumentListResponse(BaseModel):
    """Paginated list of documents with metadata summaries."""

    items: List[DocumentCreateResponse] = Field(
        ..., description="Collection of document records"
    )
    total: int = Field(..., description="Total count matching filter criteria")
    page: int = Field(..., description="Current page number (1-based)")
    page_size: int = Field(..., description="Maximum items per page")
    total_pages: int = Field(..., description="Calculated total pages")


class IntegrityVerificationResponse(BaseModel):
    """Result of cryptographic original-file integrity check."""

    document_id: uuid.UUID = Field(..., description="Master document UUID")
    is_intact: bool = Field(
        ..., description="True if disk content matches registered SHA-256"
    )
    stored_sha256: str = Field(..., description="Authoritative hash stored in database")
    computed_sha256: str = Field(
        ..., description="Hash computed from current disk content"
    )
    file_size_bytes: int = Field(..., description="Actual byte size on disk")
    verification_status: str = Field(
        ..., description="VERIFIED_INTACT or INTEGRITY_COMPROMISED"
    )
    verified_at: datetime = Field(..., description="Verification execution timestamp")
