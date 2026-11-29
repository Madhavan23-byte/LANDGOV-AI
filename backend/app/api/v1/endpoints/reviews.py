"""
LandGov AI — Human Verification Queue Endpoints.

Provides RESTful operations for inspecting the verification backlog:
- GET /api/v1/reviews/queue: Paginated list of documents awaiting human verification

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 4)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-012)
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user, get_review_service
from app.models.user import User
from app.schemas.review import ReviewQueueResponse
from app.services.review_service import ReviewService

router = APIRouter(prefix="/reviews", tags=["Human Verification & Reviews"])


@router.get(
    "/queue",
    response_model=ReviewQueueResponse,
    summary="List documents awaiting human verification",
    description="Retrieve paginated review queue of documents pending review or partially reviewed with priority rankings.",
)
async def get_review_queue(
    status: Optional[str] = Query(
        None,
        description="Filter by processing status (e.g. PENDING_REVIEW, PARTIALLY_REVIEWED)",
    ),
    document_type: Optional[str] = Query(
        None,
        description="Filter by land record type (e.g. PATTA_CHITTA, SETTLEMENT_REGISTER)",
    ),
    skip: int = Query(0, ge=0, description="Offset for pagination"),
    limit: int = Query(20, ge=1, le=100, description="Page size limit"),
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> ReviewQueueResponse:
    """Retrieve documents in the human verification queue."""
    # Enforce read/review permission
    review_service.verify_reviewer_permission(current_user, action="view_review_queue")
    return await review_service.get_review_queue(
        status=status,
        document_type=document_type,
        skip=skip,
        limit=limit,
    )
