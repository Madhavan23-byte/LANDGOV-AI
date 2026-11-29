"""
LandGov AI — Page Processing & Quality Assessment Schemas.

Pydantic v2 schemas for:
- Page decomposition request parameters
- Decomposed page metadata and IQA metric representations
- Processing job execution status and diagnostics

References:
    - Phase 0: docs/phase-0/api_specification.md (Sections 2.5, 3.1, 3.2)
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class DecomposeRequest(BaseModel):
    """Parameters for triggering page decomposition and IQA analysis."""

    dpi: int = Field(
        300,
        ge=72,
        le=600,
        description="Target rendering raster resolution in DPI (default: 300 DPI)",
    )


class PageDetailResponse(BaseModel):
    """Metadata, optical dimensions, and IQA metrics for an individual page."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique page UUID")
    document_id: uuid.UUID = Field(..., description="Parent document UUID")
    page_number: int = Field(..., description="1-indexed sequence number")
    width_pixels: int = Field(..., description="Pixel width")
    height_pixels: int = Field(..., description="Pixel height")
    dpi: int = Field(..., description="Resolution in DPI")
    blur_score: Optional[float] = Field(
        None, description="Laplacian variance sharpness metric"
    )
    skew_angle: Optional[float] = Field(
        None, description="Detected tilt angle in degrees"
    )
    quality_flag: str = Field(..., description="Empirical quality classification flag")
    image_url: str = Field(
        ..., description="API endpoint to retrieve rendered page PNG image"
    )
    created_at: datetime = Field(..., description="Decomposition timestamp")


class DocumentPagesResponse(BaseModel):
    """Collection of decomposed pages for a document."""

    document_id: uuid.UUID = Field(..., description="Parent document UUID")
    total_pages: int = Field(..., description="Total page count")
    pages: List[PageDetailResponse] = Field(
        ..., description="Ordered list of page details"
    )


class ProcessingJobResponse(BaseModel):
    """Lifecycle status, progress, and diagnostic metrics of a processing job."""

    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID = Field(..., description="Unique processing job UUID")
    document_id: uuid.UUID = Field(..., description="Associated document UUID")
    job_type: str = Field(
        ..., description="Pipeline execution stage (e.g. PAGE_DECOMPOSITION)"
    )
    status: str = Field(
        ..., description="Job execution state (QUEUED, PROCESSING, COMPLETED, FAILED)"
    )
    progress_percent: int = Field(..., description="Progress percentage (0 to 100)")
    error_message: Optional[str] = Field(
        None, description="Diagnostic error message on failure"
    )
    execution_metadata: Optional[Dict[str, Any]] = Field(
        None, description="Execution metrics and quality summaries"
    )
    started_at: Optional[datetime] = Field(
        None, description="Execution dispatch timestamp"
    )
    completed_at: Optional[datetime] = Field(
        None, description="Execution termination timestamp"
    )


class EnhancePageRequest(BaseModel):
    """Parameters for triggering single page enhancement."""

    profile: str = Field(
        "STANDARD",
        description="Enhancement profile (STANDARD, FADED, NOISY, SKEWED, LOW_CONTRAST, STAMP_PRESERVING, BINARIZED, CUSTOM)",
    )
    preserve_color: bool = Field(
        False,
        description="Preserve stamp, seal, and annotation color channels",
    )
    binarize: bool = Field(
        False,
        description="Whether to generate high-contrast binary raster for OCR",
    )
    custom_params: Optional[Dict[str, Any]] = Field(
        None,
        description="Optional overrides for CLAHE clip limit, denoising method, etc.",
    )


class EnhanceDocumentRequest(BaseModel):
    """Parameters for triggering document-wide page enhancement."""

    profile: str = Field(
        "STANDARD",
        description="Enhancement profile (STANDARD, FADED, NOISY, SKEWED, LOW_CONTRAST, STAMP_PRESERVING, BINARIZED, CUSTOM)",
    )
    preserve_color: bool = Field(
        False,
        description="Preserve stamp, seal, and annotation color channels across all pages",
    )
    binarize: bool = Field(
        False,
        description="Whether to generate high-contrast binary rasters across all pages",
    )


class ImageMetricsResponse(BaseModel):
    """Optical and geometric measurements for page comparison."""

    model_config = ConfigDict(from_attributes=True)

    blur_score: float = Field(..., description="Laplacian variance sharpness metric")
    contrast: float = Field(..., description="Pixel intensity standard deviation")
    brightness: float = Field(..., description="Mean pixel intensity")
    skew_angle: float = Field(..., description="Detected orientation tilt in degrees")
    noise_metric: float = Field(..., description="High-frequency noise residual metric")
    width: int = Field(..., description="Width in pixels")
    height: int = Field(..., description="Height in pixels")
    dpi: int = Field(..., description="Resolution in DPI")


class PageEnhancementResponse(BaseModel):
    """Before/after metrics and artifact references for an enhanced page."""

    model_config = ConfigDict(from_attributes=True)

    page_id: uuid.UUID = Field(..., description="Page UUID")
    document_id: uuid.UUID = Field(..., description="Document UUID")
    page_number: int = Field(..., description="1-indexed sequence number")
    profile: str = Field(..., description="Applied enhancement profile")
    operations_applied: List[str] = Field(
        ..., description="List of pipeline operations executed"
    )
    skew_angle_corrected: float = Field(..., description="Degrees of rotation applied")
    enhanced_image_url: str = Field(
        ..., description="API endpoint to stream enhanced PNG raster"
    )
    raw_image_url: str = Field(
        ..., description="API endpoint to stream raw decomposed PNG raster"
    )
    before_metrics: ImageMetricsResponse = Field(
        ..., description="Metrics prior to enhancement"
    )
    after_metrics: ImageMetricsResponse = Field(
        ..., description="Metrics following enhancement"
    )
    is_improved: bool = Field(
        ..., description="Whether enhancement measurably improved quality"
    )
    recommendation: str = Field(
        ..., description="Recommendation: USE_ENHANCED or KEEP_ORIGINAL"
    )
    created_at: datetime = Field(..., description="Processing timestamp")


class DocumentEnhancementResponse(BaseModel):
    """Summary of batch document enhancement execution."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(..., description="Document UUID")
    job_id: uuid.UUID = Field(..., description="Associated processing job UUID")
    profile: str = Field(..., description="Applied enhancement profile")
    total_pages_enhanced: int = Field(..., description="Count of pages processed")
    pages: List[PageEnhancementResponse] = Field(
        ..., description="Per-page enhancement outcomes"
    )


class PageComparisonResponse(BaseModel):
    """Side-by-side comparison between raw decomposed page and enhanced page."""

    model_config = ConfigDict(from_attributes=True)

    page_id: uuid.UUID = Field(..., description="Page UUID")
    document_id: uuid.UUID = Field(..., description="Document UUID")
    page_number: int = Field(..., description="1-indexed sequence number")
    raw_image_url: str = Field(..., description="URL to stream raw decomposed PNG")
    enhanced_image_url: Optional[str] = Field(
        None, description="URL to stream enhanced PNG if exists"
    )
    raw_metrics: ImageMetricsResponse = Field(
        ..., description="Metrics of raw decomposed page"
    )
    enhanced_metrics: Optional[ImageMetricsResponse] = Field(
        None, description="Metrics of enhanced page if exists"
    )
    has_enhanced_version: bool = Field(
        ..., description="Whether enhanced version exists"
    )
    is_improved: Optional[bool] = Field(
        None, description="Whether enhancement improved quality"
    )
    recommendation: str = Field(
        ..., description="Recommendation: USE_ENHANCED or KEEP_ORIGINAL"
    )
