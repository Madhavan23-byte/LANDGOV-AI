"""
LandGov AI — Module 2 Legal Instrument API Endpoints.

Provides REST endpoints for linking Module 1 verified documents as legal
instruments and querying instrument details, parties and schedules.

Endpoints:
    POST   /api/v1/instruments/link              Link document as instrument (HTTP 201)
    GET    /api/v1/instruments/                  List instruments by property (HTTP 200)
    GET    /api/v1/instruments/{instrument_id}   Get instrument detail (HTTP 200)
    GET    /api/v1/instruments/{instrument_id}/parties    Get parties (HTTP 200)
    GET    /api/v1/instruments/{instrument_id}/schedules  Get schedules (HTTP 200)

RBAC:
    Write operations: REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN
    Read operations:  VIEWER, REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN, AUDITOR

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.2)
"""

import uuid
from typing import List

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.audit_helper import record_module2_audit_event
from app.api.deps import (
    get_db_session,
    require_role,
)
from app.core.exceptions import EntityNotFoundError
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.property_repo import PropertyRepository
from app.schemas.module2.instrument import (
    InstrumentIngestionResponse,
    InstrumentLinkRequest,
    InstrumentListResponse,
    InstrumentResponse,
    PartyResponse,
    ScheduleResponse,
)
from app.services.area_converter import AreaExtentConverter
from app.services.instrument_classification_service import InstrumentClassificationService
from app.services.instrument_ingestion_service import InstrumentIngestionService
from app.services.pii_masking import PiiMaskingService
from app.services.recital_clause_parser import RecitalClauseParser
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/instruments", tags=["Module 2 — Legal Instruments"])

# ---------------------------------------------------------------------------
# Dependency factories
# ---------------------------------------------------------------------------


def _make_ingestion_service(db: AsyncSession) -> InstrumentIngestionService:
    """Construct the ingestion service with all its dependencies."""
    return InstrumentIngestionService(
        db=db,
        property_repo=PropertyRepository(session=db),
        instrument_repo=InstrumentRepository(session=db),
        classification_service=InstrumentClassificationService(),
        pii_masking_service=PiiMaskingService(),
        recital_parser=RecitalClauseParser(),
        area_converter=AreaExtentConverter(),
    )


# ---------------------------------------------------------------------------
# Write endpoint — link instrument
# ---------------------------------------------------------------------------


@router.post(
    "/link",
    response_model=InstrumentIngestionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Link a Module 1 document as a legal instrument",
    description=(
        "Creates a LegalInstrument record from a verified Module 1 document. "
        "Also creates InstrumentParty records (PII-masked), an optional PropertySchedule, "
        "and a candidate RecordedTransaction based on the instrument type. "
        "NEVER certifies legal title. Canonical party matching is deferred to human review."
    ),
)
async def link_instrument(
    request: InstrumentLinkRequest,
    http_request: Request,
    current_user=Depends(
        require_role("REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> InstrumentIngestionResponse:
    """Link a Module 1 document as a legal instrument (write operation)."""
    service = _make_ingestion_service(db)
    result = await service.ingest_instrument(
        request=request,
        actor_user_id=current_user.id,
    )

    if result.is_new:
        await record_module2_audit_event(
            db,
            action="INSTRUMENT_LINKED",
            target_entity="legal_instruments",
            target_entity_id=result.instrument.id,
            actor_user_id=current_user.id,
            http_request=http_request,
            payload_after={
                "property_id": str(result.instrument.property_id) if result.instrument.property_id else None,
                "document_id": str(result.instrument.document_id),
                "instrument_type": result.instrument.instrument_type,
                "document_number": result.instrument.document_number,
                "sro_name": result.instrument.sro_name,
                "party_count": len(result.instrument.parties or []),
                "synthesized_transaction_id": str(result.synthesized_transaction_id)
                if result.synthesized_transaction_id
                else None,
            },
        )

    return InstrumentIngestionResponse(
        instrument=InstrumentResponse.model_validate(result.instrument),
        synthesized_transaction_id=result.synthesized_transaction_id,
        recital_references=result.recital_references,
        warnings=result.warnings,
        is_new=result.is_new,
    )


# ---------------------------------------------------------------------------
# Read endpoints
# NOTE: /link and / MUST come before /{instrument_id} to avoid route conflicts.
# ---------------------------------------------------------------------------


@router.get(
    "/",
    response_model=InstrumentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List instruments for a property",
    description=(
        "Returns paginated legal instruments associated with the specified property UUID. "
        "Includes instruments linked both via the primary property_id and via the "
        "multi-parcel junction table."
    ),
)
async def list_instruments(
    property_id: uuid.UUID = Query(..., description="Property UUID to filter instruments by"),
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(20, ge=1, le=100, description="Maximum items per page"),
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> InstrumentListResponse:
    """List legal instruments for a property (paginated)."""
    repo = InstrumentRepository(session=db)
    items, total = await repo.find_by_property(
        property_id=property_id,
        skip=skip,
        limit=limit,
    )
    return InstrumentListResponse(
        items=[InstrumentResponse.model_validate(i) for i in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{instrument_id}",
    response_model=InstrumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a legal instrument by ID",
)
async def get_instrument(
    instrument_id: uuid.UUID,
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> InstrumentResponse:
    """Fetch a legal instrument by its UUID."""
    repo = InstrumentRepository(session=db)
    instrument = await repo.get_by_id(instrument_id)
    if not instrument:
        raise EntityNotFoundError(entity="LegalInstrument", entity_id=str(instrument_id))
    return InstrumentResponse.model_validate(instrument)


@router.get(
    "/{instrument_id}/parties",
    response_model=List[PartyResponse],
    status_code=status.HTTP_200_OK,
    summary="List parties for a legal instrument",
    description=(
        "Returns all named parties for the instrument with PII masked. "
        "Canonical match status is included to surface pending human-review needs."
    ),
)
async def get_instrument_parties(
    instrument_id: uuid.UUID,
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> List[PartyResponse]:
    """List instrument parties (read-only, PII-masked)."""
    repo = InstrumentRepository(session=db)
    # Confirm instrument exists
    instrument = await repo.get_by_id(instrument_id)
    if not instrument:
        raise EntityNotFoundError(entity="LegalInstrument", entity_id=str(instrument_id))
    parties = await repo.get_parties(instrument_id)
    return [PartyResponse.model_validate(p) for p in parties]


@router.get(
    "/{instrument_id}/schedules",
    response_model=List[ScheduleResponse],
    status_code=status.HTTP_200_OK,
    summary="List property schedules for a legal instrument",
)
async def get_instrument_schedules(
    instrument_id: uuid.UUID,
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> List[ScheduleResponse]:
    """List property schedules (physical descriptions and boundaries) for an instrument."""
    repo = InstrumentRepository(session=db)
    instrument = await repo.get_by_id(instrument_id)
    if not instrument:
        raise EntityNotFoundError(entity="LegalInstrument", entity_id=str(instrument_id))
    schedules = await repo.get_schedules(instrument_id)
    return [ScheduleResponse.model_validate(s) for s in schedules]
