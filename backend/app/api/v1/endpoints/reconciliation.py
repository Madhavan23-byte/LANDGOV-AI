"""
LandGov AI — Module 2 Multi-Record Reconciliation & Cross-Verification API Endpoints.

Provides REST endpoints for:
- Executing multi-record cross-verification across deed records, administrative
  revenue registers, cadastral surveys, and encumbrance certificates
  (POST /api/v1/reconciliation/{property_id}/cross-verify)
- Inspecting property parcel reconciliation findings, discrepancies, and coverage
  (GET /api/v1/reconciliation/{property_id})
- Fetching a specific reconciliation discrepancy record
  (GET /api/v1/reconciliation/records/{discrepancy_id})
- Adjudicating, explaining, or waiving a discrepancy finding with audit rationale
  (POST /api/v1/reconciliation/{discrepancy_id}/resolve)

RBAC:
    Write / Cross-Verify / Resolve: OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN
    Read / Inspect Discrepancies:   VIEWER, REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN, AUDITOR

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.5)
"""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.audit_helper import record_module2_audit_event
from app.api.deps import (
    get_db_session,
    require_role,
)
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.schemas.module2.reconciliation import (
    PropertyReconciliationResponse,
    ReconciliationCrossVerifyRequest,
    ReconciliationRecordResponse,
    ReconciliationResolveRequest,
    ReconciliationResolveResponse,
)
from app.services.reconciliation_service import ReconciliationService

router = APIRouter(prefix="/reconciliation", tags=["Module 2 — Reconciliation & Cross-Verification Engine"])


def _make_reconciliation_service(db: AsyncSession) -> ReconciliationService:
    """Construct ReconciliationService with database repositories."""
    recon_repo = ReconciliationRepository(session=db)
    prop_repo = PropertyRepository(session=db)
    inst_repo = InstrumentRepository(session=db)
    lineage_repo = LineageRepository(session=db)
    enc_repo = EncumbranceRepository(session=db)
    return ReconciliationService(
        db=db,
        reconciliation_repo=recon_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
    )


@router.post(
    "/{property_id}/cross-verify",
    response_model=PropertyReconciliationResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute multi-record cross-verification for property",
    description=(
        "Executes comprehensive multi-record cross-verification comparing registered deed ownership "
        "against administrative Patta/Khatauni registers (Sawarni & Bhimabai doctrine), cadastral "
        "survey extents, boundary schedules, survey identifiers, lineage transfer validity, and "
        "unreleased encumbrance liabilities. Returns discrepancies and evidence coverage analysis."
    ),
)
async def execute_cross_verification(
    property_id: uuid.UUID,
    http_request: Request,
    payload: Optional[ReconciliationCrossVerifyRequest] = None,
    current_user=Depends(
        require_role("OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> PropertyReconciliationResponse:
    """Execute multi-record cross-verification for a property (write operation)."""
    service = _make_reconciliation_service(db)
    req = payload or ReconciliationCrossVerifyRequest()
    result = await service.cross_verify_property(property_id=property_id, request=req)
    await record_module2_audit_event(
        db,
        action="RECONCILIATION_EXECUTED",
        target_entity="properties",
        target_entity_id=property_id,
        actor_user_id=current_user.id,
        http_request=http_request,
        payload_after={
            "total_discrepancies": result.total_discrepancies,
            "unresolved_count": result.unresolved_count,
        },
    )
    return result


@router.get(
    "/{property_id}",
    response_model=PropertyReconciliationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get property reconciliation analysis and discrepancies",
    description=(
        "Returns active, resolved, and waived discrepancy records for a property parcel, "
        "along with discrepancy severity counts, documentary evidence coverage, and statutory disclaimers."
    ),
)
async def get_property_reconciliation(
    property_id: uuid.UUID,
    status_filter: Optional[str] = Query(None, alias="status", description="Filter by status (e.g. UNRESOLVED, RESOLVED, WAIVED)"),
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> PropertyReconciliationResponse:
    """Inspect property reconciliation findings and discrepancy summary (read-only)."""
    service = _make_reconciliation_service(db)
    return await service.get_property_reconciliation(property_id=property_id, status=status_filter)


@router.get(
    "/records/{discrepancy_id}",
    response_model=ReconciliationRecordResponse,
    status_code=status.HTTP_200_OK,
    summary="Get reconciliation discrepancy record by ID",
    description="Returns details of an individual discrepancy record by its UUID.",
)
async def get_discrepancy_by_id(
    discrepancy_id: uuid.UUID,
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> ReconciliationRecordResponse:
    """Inspect a specific discrepancy record (read-only)."""
    service = _make_reconciliation_service(db)
    return await service.get_discrepancy_by_id(discrepancy_id=discrepancy_id)


@router.post(
    "/{discrepancy_id}/resolve",
    response_model=ReconciliationResolveResponse,
    status_code=status.HTTP_200_OK,
    summary="Resolve, explain, or waive reconciliation discrepancy",
    description=(
        "Allows an authorized reviewing officer to mark a discrepancy as RESOLVED, EXPLAINED, "
        "or WAIVED with mandatory written audit rationale."
    ),
)
async def resolve_discrepancy(
    discrepancy_id: uuid.UUID,
    payload: ReconciliationResolveRequest,
    http_request: Request,
    current_user=Depends(
        require_role("OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> ReconciliationResolveResponse:
    """Resolve, explain, or waive discrepancy with mandatory rationale (write operation)."""
    prior_rec = await ReconciliationRepository(session=db).get_by_id(discrepancy_id)
    payload_before = (
        {"status": prior_rec.status, "explanation": prior_rec.explanation}
        if prior_rec
        else None
    )
    service = _make_reconciliation_service(db)
    result = await service.resolve_discrepancy(
        discrepancy_id=discrepancy_id,
        request=payload,
        reviewer_user_id=current_user.id,
    )
    await record_module2_audit_event(
        db,
        action="DISCREPANCY_RESOLVED",
        target_entity="reconciliation_records",
        target_entity_id=discrepancy_id,
        actor_user_id=current_user.id,
        http_request=http_request,
        payload_before=payload_before,
        payload_after={
            "status": result.record.status,
            "explanation": result.record.explanation,
        },
    )
    return result
