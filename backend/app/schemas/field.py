"""
LandGov AI — Structured Information Extraction Schemas.

Pydantic v2 schemas for:
- Field extraction requests (page-level and document-wide)
- Extracted field representations with spatial coordinates, confidence, and provenance
- Document fields summary and response envelopes matching Phase 0 API specifications

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 4.1)
    - Phase 0: docs/phase-0/database_design.md (Section 3.8)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-011, NFR-009)
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ExtractFieldsRequest(BaseModel):
    """Parameters for triggering structured information extraction."""

    force_reprocess: bool = Field(
        False,
        description="Whether to overwrite existing extractions for this document/page",
    )
    language_hint: Optional[str] = Field(
        None,
        description="Optional language hint (e.g. 'eng', 'tam', 'hin') to prioritize specific patterns",
    )
    min_confidence: float = Field(
        0.0,
        ge=0.0,
        le=100.0,
        description="Minimum confidence score threshold for retained fields",
    )


class ExtractedFieldResponse(BaseModel):
    """Discrete machine-extracted land record entity with provenance and coordinates."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Extracted field unique UUID")
    document_id: uuid.UUID = Field(..., description="Parent document UUID")
    page_id: uuid.UUID = Field(..., description="Source page UUID")
    page_number: int = Field(..., description="1-indexed source page number")
    field_key: str = Field(
        ...,
        description="Domain field identifier (e.g. SURVEY_NUMBER, SUBDIVISION, TALUK, PATTADAR_NAME)",
    )
    raw_value: str = Field(
        ...,
        description="Exact raw character sequence extracted from OCR",
    )
    normalized_value: Optional[Any] = Field(
        None,
        description="Canonicalized / parsed value (e.g. ISO 8601 date, float extent, cleaned number)",
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Empirical extraction confidence score (0.0 to 100.0)",
    )
    bounding_box: List[int] = Field(
        ...,
        description="Spatial coordinates [x, y, width, height] enclosing the field tokens on page raster",
    )
    evidence_text: Optional[str] = Field(
        None,
        description="Contextual text window or line demonstrating the extraction provenance",
    )
    extraction_method: str = Field(
        ...,
        description="Algorithm applied (e.g. RULE_BASED_PATTERN, CONTEXT_KEYWORD, TABULAR_COLUMN)",
    )
    extractor_version: str = Field(
        ...,
        description="Version string of the field extraction parser",
    )
    alternative_candidates: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Conflicting or alternative extraction candidates preserved for reviewer comparison",
    )
    is_verified: bool = Field(
        False,
        description="Mandatory legal disclaimer: machine extractions are never verified without human sign-off",
    )
    verified_value: Optional[str] = Field(
        None,
        description="Human-confirmed value (null until formal review in Phase 8)",
    )
    extracted_at: datetime = Field(..., description="Timestamp of extraction execution")


class DocumentFieldsResponse(BaseModel):
    """Complete collection of structured fields for a document matching Phase 0 Section 4.1."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(..., description="Document UUID")
    total_fields: int = Field(..., description="Total count of extracted fields")
    fields: List[ExtractedFieldResponse] = Field(
        ..., description="List of structured land record entities"
    )


class FieldExtractionSummaryResponse(BaseModel):
    """Execution summary for document-wide or page-level information extraction."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(..., description="Document UUID")
    job_id: uuid.UUID = Field(..., description="Associated background job UUID")
    total_pages_processed: int = Field(
        ..., description="Count of pages evaluated during this extraction"
    )
    total_fields_extracted: int = Field(
        ..., description="Total count of fields extracted"
    )
    fields_by_category: Dict[str, int] = Field(
        default_factory=dict,
        description="Field counts grouped by semantic category",
    )
    fields: List[ExtractedFieldResponse] = Field(
        ..., description="All extracted field objects"
    )
