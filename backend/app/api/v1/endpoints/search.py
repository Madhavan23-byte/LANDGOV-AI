"""
LandGov AI — Search and Discovery Endpoints.

Implements RESTful contracts matching Phase 0 Section 5.1:
- GET /api/v1/search: Multi-criteria discovery across metadata, OCR full-text, and verified land entities
- GET /api/v1/search/suggestions: Fast prefix autocomplete for search bar navigation

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 5.1)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-015, FR-016)
"""

from datetime import datetime
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_current_user, get_search_service
from app.models.user import User
from app.schemas.search import SearchResponse, SearchSuggestionsResponse
from app.services.search_service import SearchService

router = APIRouter(tags=["Search & Discovery"])


@router.get(
    "/search",
    response_model=SearchResponse,
    status_code=status.HTTP_200_OK,
    summary="Multi-criteria document and full-text search",
    description=(
        "Search across document metadata, raw OCR text streams, machine-extracted entities, "
        "and human-verified fields with explicit provenance tiering, relevance scoring, "
        "and context snippet generation. Fully compliant with Phase 0 Section 5.1."
    ),
)
async def search_documents(
    q: Optional[str] = Query(
        None,
        description="Full-text search query across English, Tamil, and Hindi Unicode text",
    ),
    survey_no: Optional[str] = Query(
        None,
        description="Filter by exact or partial survey or subdivision number (e.g. '142/2B')",
    ),
    patta_no: Optional[str] = Query(
        None,
        description="Filter by revenue patta number",
    ),
    village: Optional[str] = Query(
        None,
        description="Filter by revenue village name (Tamil, Hindi, or English)",
    ),
    taluk: Optional[str] = Query(
        None,
        description="Filter by revenue taluk name",
    ),
    district: Optional[str] = Query(
        None,
        description="Filter by revenue district name",
    ),
    state: Optional[str] = Query(
        None,
        description="Filter by state jurisdiction",
    ),
    owner_name: Optional[str] = Query(
        None,
        description="Filter by Pattadar or landowner name",
    ),
    status: Optional[str] = Query(
        None,
        description="Filter by document processing status (e.g. VERIFIED, PENDING_REVIEW)",
    ),
    document_type: Optional[str] = Query(
        None,
        description="Filter by land record type (e.g. PATTA_CHITTA, SETTLEMENT_REGISTER)",
    ),
    source_id: Optional[uuid.UUID] = Query(
        None,
        description="Filter by institutional source ID",
    ),
    date_from: Optional[datetime] = Query(
        None,
        description="Filter documents uploaded on or after this timestamp",
    ),
    date_to: Optional[datetime] = Query(
        None,
        description="Filter documents uploaded on or before this timestamp",
    ),
    tag: Optional[str] = Query(
        None,
        description="Filter documents by organizational tag (e.g. 'urgent', 'disputed')",
    ),
    is_verified_only: bool = Query(
        False,
        description="Strict legal mode: restrict matches exclusively to human-verified fields",
    ),
    sort_by: str = Query(
        "relevance",
        description="Sort ordering: relevance, created_at_desc, created_at_asc, filename_asc, filename_desc",
    ),
    page: int = Query(1, ge=1, description="1-indexed page number"),
    page_size: int = Query(20, ge=1, le=100, description="Hits per page"),
    search_service: SearchService = Depends(get_search_service),
    current_user: User = Depends(get_current_user),
) -> SearchResponse:
    """Execute unified search across documents and evidence layers."""
    return await search_service.search(
        current_user=current_user,
        q=q,
        survey_no=survey_no,
        patta_no=patta_no,
        village=village,
        taluk=taluk,
        district=district,
        state=state,
        owner_name=owner_name,
        status=status,
        document_type=document_type,
        source_id=source_id,
        date_from=date_from,
        date_to=date_to,
        tag=tag,
        is_verified_only=is_verified_only,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/search/suggestions",
    response_model=SearchSuggestionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Prefix autocomplete suggestions",
    description="Retrieve entity and keyword autocomplete suggestions for search bar typing.",
)
async def get_search_suggestions(
    q: Optional[str] = Query(
        None,
        description="Prefix query term",
    ),
    prefix: Optional[str] = Query(
        None,
        description="Prefix query term (alias for q)",
    ),
    limit: int = Query(
        10,
        ge=1,
        le=50,
        description="Maximum suggestion count",
    ),
    search_service: SearchService = Depends(get_search_service),
    current_user: User = Depends(get_current_user),
) -> SearchSuggestionsResponse:
    """Retrieve autocomplete suggestions."""
    target_prefix = prefix or q or ""
    return await search_service.get_suggestions(
        prefix=target_prefix,
        current_user=current_user,
        limit=limit,
    )
