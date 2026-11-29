"""
LandGov AI — Optical Character Recognition (OCR) Schemas.

Pydantic v2 schemas for:
- OCR execution requests (single-page and batch document)
- OCR token coordinates, bounding boxes, and confidence levels
- Page-level OCR results and engine telemetry
- Document-level aggregated OCR summaries and engine status

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 3.3)
    - Phase 0: docs/phase-0/database_design.md (Section 3.7)
"""

from datetime import datetime
from typing import List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class OCRPageRequest(BaseModel):
    """Parameters for triggering OCR extraction on an individual page."""

    language: str = Field(
        "eng",
        description="Tesseract language code (e.g. 'eng', 'tam', 'hin', 'eng+tam')",
    )
    psm: int = Field(
        3,
        ge=1,
        le=13,
        description="Page Segmentation Mode (PSM) (default: 3 - Fully automatic page segmentation)",
    )
    source_image_mode: str = Field(
        "AUTO",
        description="Source image selection: 'AUTO' (respects Phase 5 recommendation), 'ENHANCED', or 'RAW'",
    )
    force_reprocess: bool = Field(
        False,
        description="Whether to overwrite existing OCR output for this page if previously processed",
    )


class OCRDocumentRequest(BaseModel):
    """Parameters for triggering document-wide OCR extraction."""

    language: str = Field(
        "eng",
        description="Tesseract language code (e.g. 'eng', 'tam', 'hin', 'eng+tam')",
    )
    psm: int = Field(
        3,
        ge=1,
        le=13,
        description="Page Segmentation Mode (default: 3)",
    )
    source_image_mode: str = Field(
        "AUTO",
        description="Source image selection: 'AUTO', 'ENHANCED', or 'RAW'",
    )
    force_reprocess: bool = Field(
        False,
        description="Whether to overwrite existing OCR outputs across all pages",
    )


class OCRTokenResponse(BaseModel):
    """Individual word token with spatial bounding box and confidence score."""

    model_config = ConfigDict(from_attributes=True)

    token: str = Field(..., description="Recognized character sequence")
    bbox: List[int] = Field(
        ...,
        description="Spatial coordinates [x, y, width, height] in pixel units",
    )
    confidence: float = Field(..., description="Engine confidence score (0.0 to 100.0)")
    line_num: int = Field(..., description="1-indexed line number on page")
    block_num: int = Field(..., description="Layout block index")
    par_num: int = Field(..., description="Paragraph index")
    word_num: int = Field(..., description="Word index within line")


class OCRResultResponse(BaseModel):
    """Page-level OCR extraction result with tokens, confidence, and transliteration."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="OCR result record UUID")
    page_id: uuid.UUID = Field(..., description="Parent page UUID")
    document_id: uuid.UUID = Field(..., description="Parent document UUID")
    page_number: int = Field(..., description="1-indexed page number")
    ocr_engine: str = Field(..., description="Engine used (e.g. TESSERACT)")
    ocr_engine_version: str = Field(..., description="Engine binary version")
    language: str = Field(..., description="Configured language pack")
    extracted_raw_text: str = Field(
        ..., description="Unmodified raw extracted text stream"
    )
    transliterated_text: Optional[str] = Field(
        None,
        description="Auxiliary ISO 15919 Romanized text (strictly isolated from raw text)",
    )
    average_confidence: float = Field(
        ..., description="Mean token confidence score (0.0 to 100.0)"
    )
    token_count: int = Field(..., description="Number of recognized word tokens")
    token_bounding_boxes: List[OCRTokenResponse] = Field(
        ..., description="Detailed token list with bounding boxes and coordinates"
    )
    is_empty_or_unreadable: bool = Field(
        ..., description="Flagged true if page is blank or average confidence < 30%"
    )
    source_image_used: str = Field(
        ..., description="Source raster tier: 'ENHANCED' or 'RAW_DECOMPOSED'"
    )
    is_verified: bool = Field(
        False,
        description="Mandatory legal disclaimer: Raw machine OCR is never treated as verified data",
    )
    processed_at: datetime = Field(..., description="Timestamp of OCR execution")


class DocumentOCRSummaryResponse(BaseModel):
    """Document-wide aggregated OCR summary."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(..., description="Document UUID")
    job_id: uuid.UUID = Field(..., description="Associated background job UUID")
    total_pages_processed: int = Field(..., description="Count of pages processed")
    average_confidence: float = Field(
        ..., description="Document-wide mean confidence score"
    )
    language: str = Field(..., description="Configured OCR language")
    pages: List[OCRResultResponse] = Field(
        ..., description="Per-page OCR extraction outcomes"
    )


class OCREngineStatusResponse(BaseModel):
    """Host environment OCR engine availability and language pack telemetry."""

    model_config = ConfigDict(from_attributes=True)

    engine_name: str = Field(..., description="Engine identifier (e.g. TESSERACT)")
    is_available: bool = Field(
        ..., description="Whether engine executable is available on host"
    )
    version: str = Field(..., description="Engine version string")
    available_languages: List[str] = Field(
        ..., description="Installed language packs detected in TESSDATA_PREFIX"
    )
    confidence_threshold: float = Field(
        ...,
        description="System confidence threshold below which tokens are flagged for review",
    )
