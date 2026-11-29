"""
LandGov AI — Document Tagging and Organization Endpoints.

Implements RESTful contracts for:
- GET /api/v1/tags: System-wide distinct tags and usage counts
- GET /api/v1/documents/{document_id}/tags: Retrieve tags assigned to a specific document
- POST /api/v1/documents/{document_id}/tags: Assign tags to a document
- DELETE /api/v1/documents/{document_id}/tags/{tag_name}: Remove a tag from a document

References:
    - Phase 0: docs/phase-0/requirements_specification.md (FR-015, FR-016)
    - Phase 0: docs/phase-0/database_design.md (Section 3.12)
"""

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_user, get_search_service
from app.models.user import User
from app.schemas.search import (
    DocumentTagsResponse,
    SystemTagsResponse,
    TagCreateRequest,
)
from app.services.search_service import SearchService

router = APIRouter(tags=["Document Organization & Tags"])


@router.get(
    "/tags",
    response_model=SystemTagsResponse,
    status_code=status.HTTP_200_OK,
    summary="List system-wide tags",
    description="Retrieve all unique tags across the organization with document usage counts.",
)
async def list_system_tags(
    search_service: SearchService = Depends(get_search_service),
    current_user: User = Depends(get_current_user),
) -> SystemTagsResponse:
    """Retrieve distinct tags and usage tallies."""
    return await search_service.get_system_tags(current_user=current_user)


@router.get(
    "/documents/{document_id}/tags",
    response_model=DocumentTagsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get document tags",
    description="Retrieve all organizational tags assigned to a specific document.",
)
async def get_document_tags(
    document_id: uuid.UUID,
    search_service: SearchService = Depends(get_search_service),
    current_user: User = Depends(get_current_user),
) -> DocumentTagsResponse:
    """Fetch tags for a target document."""
    return await search_service.get_document_tags(
        document_id=document_id,
        current_user=current_user,
    )


@router.post(
    "/documents/{document_id}/tags",
    response_model=DocumentTagsResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign tags to a document",
    description="Idempotently attach one or multiple tags to a document. Requires REVIEWER, REVENUE_OFFICER, or ADMIN role.",
)
async def add_document_tags(
    document_id: uuid.UUID,
    request: TagCreateRequest,
    search_service: SearchService = Depends(get_search_service),
    current_user: User = Depends(get_current_user),
) -> DocumentTagsResponse:
    """Attach tags to target document."""
    return await search_service.add_document_tags(
        document_id=document_id,
        request=request,
        current_user=current_user,
    )


@router.delete(
    "/documents/{document_id}/tags/{tag_name}",
    response_model=DocumentTagsResponse,
    status_code=status.HTTP_200_OK,
    summary="Remove a tag from a document",
    description="Detach a specific organizational tag from a document. Requires REVIEWER, REVENUE_OFFICER, or ADMIN role.",
)
async def remove_document_tag(
    document_id: uuid.UUID,
    tag_name: str,
    search_service: SearchService = Depends(get_search_service),
    current_user: User = Depends(get_current_user),
) -> DocumentTagsResponse:
    """Detach tag from target document."""
    return await search_service.remove_document_tag(
        document_id=document_id,
        tag_name=tag_name,
        current_user=current_user,
    )
