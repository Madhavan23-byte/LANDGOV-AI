"""
LandGov AI — Property Parcel Management & Resolution Endpoints.

Implements REST API endpoints for:
- Cadastral parcel registration & identity normalization
- Property listing and detail retrieval
- Historical / resurvey alias management
- Multi-candidate parcel resolution with ambiguity guardrails

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.1)
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.1)
"""

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.audit_helper import record_module2_audit_event
from app.api.deps import get_property_repository, get_property_resolution_service, require_role
from app.core.exceptions import EntityNotFoundError, LandGovError
from app.models.document import Document
from app.models.user import User
from app.repositories.property_repo import PropertyRepository
from app.schemas.module2.property import (
    CandidateMatchResponse,
    PropertyCreateRequest,
    PropertyIdentifierCreateRequest,
    PropertyIdentifierResponse,
    PropertyListResponse,
    PropertyResolveRequest,
    PropertyResolveResponse,
    PropertyResponse,
)
from app.services.property_resolution_service import PropertyResolutionService

router = APIRouter(prefix="/properties", tags=["Properties"])


READ_ROLES = ("VIEWER", "AUDITOR", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
WRITE_ROLES = ("OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")


@router.post(
    "/",
    response_model=PropertyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register and normalize a cadastral land parcel",
)
async def register_property(
    request: PropertyCreateRequest,
    http_request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    service: PropertyResolutionService = Depends(get_property_resolution_service),
) -> PropertyResponse:
    """Register a new land parcel with survey normalization and LGD validation."""
    if request.parent_property_id is not None:
        parent = await service.repo.get_by_id(request.parent_property_id)
        if not parent:
            raise EntityNotFoundError(
                entity="Property", entity_id=str(request.parent_property_id)
            )
    try:
        property_obj, is_new, lgd_result = await service.register_property(
            state_code=request.state_code,
            district_name=request.district_name,
            taluk_name=request.taluk_name,
            village_code=request.village_code,
            village_name=request.village_name,
            survey_number=request.survey_number,
            subdivision_number=request.subdivision_number,
            total_extent_sq_meters=request.total_extent_sq_meters,
            current_land_use=request.current_land_use,
            parent_property_id=request.parent_property_id,
        )
        if is_new:
            await record_module2_audit_event(
                service.repo.session,
                action="PROPERTY_REGISTERED",
                target_entity="properties",
                target_entity_id=property_obj.id,
                actor_user_id=current_user.id,
                http_request=http_request,
                payload_after={
                    "normalized_parcel_id": property_obj.normalized_parcel_id,
                    "state_code": property_obj.state_code,
                    "survey_number": property_obj.survey_number,
                    "subdivision_number": property_obj.subdivision_number,
                },
            )
        return PropertyResponse.model_validate(property_obj)
    except ValueError as exc:
        raise LandGovError(
            code="INVALID_PROPERTY_INPUT",
            message=str(exc),
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


@router.get(
    "/",
    response_model=PropertyListResponse,
    summary="List cadastral properties with geographic filtering",
)
async def list_properties(
    state_code: Optional[str] = Query(None, description="ISO/LGD state code filter"),
    district: Optional[str] = Query(None, description="District name search filter"),
    village: Optional[str] = Query(None, description="Village name or code filter"),
    survey_no: Optional[str] = Query(None, description="Exact survey number filter"),
    skip: Optional[int] = Query(None, ge=0, description="Offset pagination index"),
    offset: Optional[int] = Query(None, ge=0, description="Offset pagination alias (API spec compatibility)"),
    limit: int = Query(20, ge=1, le=100, description="Page limit"),
    current_user: User = Depends(require_role(*READ_ROLES)),
    repo: PropertyRepository = Depends(get_property_repository),
) -> PropertyListResponse:
    """List registered properties with optional filters."""
    effective_skip = skip if skip is not None else (offset if offset is not None else 0)
    items, total = await repo.list_properties(
        state_code=state_code,
        district=district,
        village=village,
        survey_no=survey_no,
        skip=effective_skip,
        limit=limit,
    )
    return PropertyListResponse(
        items=[PropertyResponse.model_validate(p) for p in items],
        total=total,
        skip=effective_skip,
        limit=limit,
    )


@router.post(
    "/resolve",
    response_model=PropertyResolveResponse,
    summary="Resolve an incoming parcel reference against registered parcels and aliases",
)
async def resolve_property(
    request: PropertyResolveRequest,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    service: PropertyResolutionService = Depends(get_property_resolution_service),
) -> PropertyResolveResponse:
    """Resolve an incoming parcel against existing records using exact, alias, and parent matching."""
    try:
        outcome = await service.resolve_property(
            state_code=request.state_code,
            district_name=request.district_name,
            taluk_name=request.taluk_name,
            village_code=request.village_code,
            survey_number=request.survey_number,
            subdivision_number=request.subdivision_number,
            alias_value=request.alias_value,
            alias_type=request.alias_type,
        )

        candidates_resp: List[CandidateMatchResponse] = []
        for c in outcome.candidates:
            candidates_resp.append(
                CandidateMatchResponse(
                    property_id=c.property_id,
                    normalized_parcel_id=c.normalized_parcel_id,
                    match_type=c.match_type,
                    confidence_score=c.confidence_score,
                    explanation=c.explanation,
                    property=PropertyResponse.model_validate(c.property_entity),
                )
            )

        primary_resp = None
        if outcome.primary_match:
            primary_resp = CandidateMatchResponse(
                property_id=outcome.primary_match.property_id,
                normalized_parcel_id=outcome.primary_match.normalized_parcel_id,
                match_type=outcome.primary_match.match_type,
                confidence_score=outcome.primary_match.confidence_score,
                explanation=outcome.primary_match.explanation,
                property=PropertyResponse.model_validate(outcome.primary_match.property_entity),
            )

        return PropertyResolveResponse(
            resolved=outcome.resolved,
            primary_match=primary_resp,
            candidates=candidates_resp,
            ambiguity_detected=outcome.ambiguity_detected,
            resolution_notes=outcome.resolution_notes,
            normalized_query=outcome.normalized_query,
        )
    except ValueError as exc:
        raise LandGovError(
            code="INVALID_PROPERTY_INPUT",
            message=str(exc),
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


@router.get(
    "/{property_id}",
    response_model=PropertyResponse,
    summary="Get property parcel details by UUID",
)
async def get_property(
    property_id: uuid.UUID,
    current_user: User = Depends(require_role(*READ_ROLES)),
    repo: PropertyRepository = Depends(get_property_repository),
) -> PropertyResponse:
    """Retrieve complete parcel details including attached historical aliases."""
    prop = await repo.get_by_id(property_id)
    if not prop:
        raise EntityNotFoundError(entity="Property", entity_id=str(property_id))
    return PropertyResponse.model_validate(prop)


@router.post(
    "/{property_id}/aliases",
    response_model=PropertyIdentifierResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add historical / resurvey alias identifier to parcel",
)
async def add_property_alias(
    property_id: uuid.UUID,
    request: PropertyIdentifierCreateRequest,
    http_request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    repo: PropertyRepository = Depends(get_property_repository),
) -> PropertyIdentifierResponse:
    """Attach a historical, resurvey, or Khasra alias identifier to a parcel."""
    prop = await repo.get_by_id(property_id)
    if not prop:
        raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

    if (
        request.effective_from_year is not None
        and request.effective_to_year is not None
        and request.effective_from_year > request.effective_to_year
    ):
        raise LandGovError(
            code="INVALID_YEAR_RANGE",
            message="effective_from_year cannot exceed effective_to_year.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if request.source_document_id is not None:
        doc_stmt = select(Document.id).where(Document.id == request.source_document_id)
        doc_res = await repo.session.execute(doc_stmt)
        if doc_res.scalar_one_or_none() is None:
            raise EntityNotFoundError(
                entity="Document", entity_id=str(request.source_document_id)
            )

    try:
        alias = await repo.add_identifier_alias(
            property_id=property_id,
            identifier_type=request.identifier_type,
            identifier_value=request.identifier_value,
            effective_from_year=request.effective_from_year,
            effective_to_year=request.effective_to_year,
            source_document_id=request.source_document_id,
            notes=request.notes,
        )
        await record_module2_audit_event(
            repo.session,
            action="PROPERTY_ALIAS_ADDED",
            target_entity="property_identifiers",
            target_entity_id=alias.id,
            actor_user_id=current_user.id,
            http_request=http_request,
            payload_after={
                "property_id": str(property_id),
                "identifier_type": alias.identifier_type,
                "identifier_value": alias.identifier_value,
                "notes": request.notes,
            },
        )
        return PropertyIdentifierResponse.model_validate(alias)
    except (IntegrityError, SQLAlchemyError, ValueError) as exc:
        raise LandGovError(
            code="ALIAS_PERSISTENCE_ERROR",
            message="Failed to attach alias identifier due to invalid reference or data constraint.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


@router.get(
    "/{property_id}/aliases",
    response_model=List[PropertyIdentifierResponse],
    summary="List all historical and resurvey aliases for a parcel",
)
async def get_property_aliases(
    property_id: uuid.UUID,
    current_user: User = Depends(require_role(*READ_ROLES)),
    repo: PropertyRepository = Depends(get_property_repository),
) -> List[PropertyIdentifierResponse]:
    """Retrieve all historical and resurvey aliases linked to a parcel."""
    prop = await repo.get_by_id(property_id)
    if not prop:
        raise EntityNotFoundError(entity="Property", entity_id=str(property_id))
    aliases = await repo.get_aliases(property_id)
    return [PropertyIdentifierResponse.model_validate(a) for a in aliases]
