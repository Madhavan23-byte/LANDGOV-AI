"""
LandGov AI — Individual Field Verification Endpoints.

Provides RESTful operations for fine-grained inline field correction and inspection:
- PATCH /api/v1/fields/{field_id}/verification: Inline field correction (Phase 0 Sec 4.3)
- GET /api/v1/fields/{field_id}: Retrieve single field details and verification state

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 4.3)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-012, FR-013)
"""

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_user, get_review_service
from app.core.exceptions import EntityNotFoundError
from app.models.user import User
from app.schemas.review import (
    FieldReviewDetail,
    FieldVerificationPatchRequest,
    VerifiedFieldResponse,
)
from app.services.review_service import ReviewService

router = APIRouter(prefix="/fields", tags=["Field Verification"])


@router.patch(
    "/{field_id}/verification",
    response_model=VerifiedFieldResponse,
    status_code=status.HTTP_200_OK,
    summary="Inline correction of an individual extracted field",
    description="Fine-grained inline correction of an individual extracted field matching Phase 0 Section 4.3.",
)
async def patch_field_verification(
    field_id: uuid.UUID,
    request: FieldVerificationPatchRequest,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> VerifiedFieldResponse:
    """Submit inline verification or correction for a specific field."""
    return await review_service.patch_field_verification(
        field_id=field_id,
        request=request,
        reviewer_user=current_user,
    )


@router.get(
    "/{field_id}",
    response_model=FieldReviewDetail,
    summary="Retrieve single field review details and evidence",
    description="Inspect an individual field's bounding box, confidence, evidence, and verification state.",
)
async def get_field_detail(
    field_id: uuid.UUID,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> FieldReviewDetail:
    """Retrieve full review details and spatial evidence for a single extracted field."""
    ef = await review_service.extracted_repo.get_by_id(field_id)
    if ef is None:
        raise EntityNotFoundError(entity="ExtractedField", entity_id=str(field_id))

    status_resp = await review_service.get_document_review_status(ef.document_id)
    for field_detail in status_resp.fields:
        if field_detail.extracted_field_id == field_id:
            return field_detail

    raise EntityNotFoundError(entity="FieldReviewDetail", entity_id=str(field_id))
