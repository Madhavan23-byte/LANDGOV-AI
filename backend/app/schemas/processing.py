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
