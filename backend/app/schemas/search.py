"""
LandGov AI — Search and Document Organization Schemas.

Pydantic v2 schemas for:
- Full-text search requests and multi-parameter filters (Phase 0 Section 5.1)
- Search hit responses with tiered provenance (RAW_OCR, MACHINE_EXTRACTED, HUMAN_VERIFIED)
- Contextual snippet highlighting with <b>matched</b> terms
- Prefix autocomplete search suggestions
- Organizational document tagging and category management

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 5.1)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-015, FR-016)
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Search Hit & Response Schemas
# ---------------------------------------------------------------------------


class SearchHit(BaseModel):
    """Discrete search result item citing document provenance and highlighted snippet."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(..., description="Target document UUID")
    file_number: Optional[str] = Field(
        None, description="Official government file number"
    )
    original_filename: str = Field(..., description="Uploaded file name")
    document_type: str = Field(
        ..., description="Revenue classification (e.g. PATTA_CHITTA)"
    )
    processing_status: str = Field(
        ..., description="Lifecycle status (e.g. VERIFIED, PENDING_REVIEW)"
    )
    matched_field: str = Field(
        ...,
        description="Matched field identifier (e.g. SURVEY_NUMBER, VILLAGE, PATTADAR_NAME, RAW_OCR, FILENAME)",
    )
    matched_value: str = Field(..., description="Extracted or matched string value")
    matched_field_tier: str = Field(
        ...,
        description="Evidentiary provenance tier: HUMAN_VERIFIED, MACHINE_EXTRACTED, RAW_OCR, DOCUMENT_METADATA, or ORGANIZATIONAL_TAG",
    )
    is_verified: bool = Field(
        ...,
        description="Mandatory legal disclaimer: True if confirmed by human reviewer; False if raw OCR or machine extraction",
    )
    verified_value: Optional[str] = Field(
        None,
        description="Human-certified value if verified; None if unverified",
    )
    source_page: Optional[int] = Field(
        None, description="1-indexed source page number if applicable"
    )
    confidence_score: Optional[float] = Field(
        None, description="Extraction or OCR confidence score (0-100)"
    )
    text_snippet: str = Field(
        ...,
        description="Surrounding text context with <b>query</b> highlighting",
    )
    score: float = Field(..., description="Relevance ranking score")
    created_at: datetime = Field(..., description="Document upload timestamp")
    tags: List[str] = Field(
        default_factory=list, description="Associated organizational tags"
    )


class SearchResponse(BaseModel):
    """Unified search response matching Phase 0 Section 5.1 with metadata filtering and pagination."""

    model_config = ConfigDict(from_attributes=True)

    query: Optional[str] = Field(None, description="Primary search term query")
    total_hits: int = Field(
        ..., description="Total matching hit count across all pages"
    )
    page: int = Field(1, ge=1, description="Current page number")
    page_size: int = Field(20, ge=1, le=100, description="Items per page")
    total_pages: int = Field(..., description="Total pages calculated")
    hits: List[SearchHit] = Field(..., description="Ranked list of search results")
    filters_applied: Dict[str, Any] = Field(
        default_factory=dict,
        description="Map of applied multi-criteria filter parameters",
    )


# ---------------------------------------------------------------------------
# Search Suggestions (Autocomplete)
# ---------------------------------------------------------------------------


class SearchSuggestionItem(BaseModel):
    """Autocomplete or prefix search suggestion."""

    text: str = Field(..., description="Suggested keyword or entity")
    category: str = Field(
        ...,
        description="Entity category (e.g. SURVEY_NUMBER, VILLAGE, PATTADAR_NAME, DOCUMENT_TYPE, TAG)",
    )
    document_count: int = Field(
        1, description="Number of documents containing this entity"
    )


class SearchSuggestionsResponse(BaseModel):
    """Response containing suggestions for search bar autocomplete."""

    query: str
    suggestions: List[SearchSuggestionItem]


# ---------------------------------------------------------------------------
# Document Tagging & Organization Schemas
# ---------------------------------------------------------------------------


class TagCreateRequest(BaseModel):
    """Request payload to tag a document."""

    tag_name: Optional[str] = Field(
        None, description="Single tag to add (e.g. 'urgent', 'disputed')"
    )
    tags: Optional[List[str]] = Field(None, description="List of tags to add in bulk")


class TagResponse(BaseModel):
    """Single tag representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    tag_name: str
    created_at: datetime


class DocumentTagsResponse(BaseModel):
    """Tags assigned to a specific document."""

    document_id: uuid.UUID
    total_tags: int
    tags: List[str]


class SystemTagSummaryItem(BaseModel):
    """System-wide tag usage tally."""

    tag_name: str
    usage_count: int


class SystemTagsResponse(BaseModel):
    """System-wide collection of tags and counts."""

    total_distinct_tags: int
    tags: List[SystemTagSummaryItem]
