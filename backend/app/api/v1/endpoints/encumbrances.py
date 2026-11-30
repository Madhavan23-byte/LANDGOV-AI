"""
LandGov AI — Module 2 Encumbrance and Liability API Endpoints.

Provides REST endpoints for:
- Linking Encumbrance Certificates (Form 15 & Form 16) and auto-correlating charges
  (POST /api/v1/encumbrances/link-ec)
- Correlating active charges with discharge/reconveyance transactions
  (POST /api/v1/encumbrances/{charge_id}/correlate-discharge)
- Reviewing property liabilities, active charges, and reconciliation discrepancies
  (GET /api/v1/encumbrances/{property_id})
- Adjudicating encumbrance hypotheses with reviewer justification
  (POST /api/v1/encumbrances/{charge_id}/adjudicate)

RBAC:
    Write / Link / Adjudicate operations: REVIEWER, OFFICER, SUPERVISOR, ADMIN
    Read / Analysis operations:           VIEWER, REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN, AUDITOR

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.4)
"""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_db_session,
    require_role,
)
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.property_repo import PropertyRepository
from app.schemas.module2.encumbrance import (
    CorrelateDischargeRequest,
    CorrelateDischargeResponse,
    ECLinkRequest,
    ECLinkResponse,
    EncumbranceAdjudicateRequest,
    EncumbranceRecordResponse,
    PropertyEncumbranceAnalysisResponse,
)
from app.services.encumbrance_service import EncumbranceService

router = APIRouter(prefix="/encumbrances", tags=["Module 2 — Encumbrance & Liability Engine"])


def _make_encumbrance_service(db: AsyncSession) -> EncumbranceService:
    """Construct EncumbranceService with database repositories."""
    enc_repo = EncumbranceRepository(session=db)
    prop_repo = PropertyRepository(session=db)
    return EncumbranceService(
        db=db,
        encumbrance_repo=enc_repo,
        property_repo=prop_repo,
    )


@router.post(
    "/link-ec",
    response_model=ECLinkResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest and link Encumbrance Certificate",
    description=(
        "Ingests a certified Encumbrance Certificate (Form 15 statement of encumbrances "
        "or Form 16 Nil EC). Auto-correlates entries against registered mortgage and "
        "discharge deeds, detects coverage gaps, duplicate entries, and contradictions."
    ),
)
async def link_encumbrance_certificate(
    payload: ECLinkRequest,
    current_user=Depends(
        require_role("REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> ECLinkResponse:
    """Ingest and link an Encumbrance Certificate (write operation)."""
    service = _make_encumbrance_service(db)
    return await service.link_encumbrance_certificate(payload)


@router.post(
    "/{charge_id}/correlate-discharge",
    response_model=CorrelateDischargeResponse,
    status_code=status.HTTP_200_OK,
    summary="Correlate active charge with discharge transaction",
    description=(
        "Correlates an active mortgage charge with a registered Deed of Reconveyance "
        "or Receipt of Discharge. Supports full discharge as well as partial redemption "
        "by amount or specific property parcel in multi-property mortgages."
    ),
)
async def correlate_discharge(
    charge_id: uuid.UUID,
    payload: CorrelateDischargeRequest,
    current_user=Depends(
        require_role("REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> CorrelateDischargeResponse:
    """Correlate a mortgage charge with discharge deed (write operation)."""
    service = _make_encumbrance_service(db)
    return await service.correlate_discharge(charge_id=charge_id, payload=payload)


@router.get(
    "/{property_id}",
    response_model=PropertyEncumbranceAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Get property encumbrance analysis and liability summary",
    description=(
        "Returns active, partially discharged, and unmatched charges affecting the parcel, "
        "along with multi-property allocations, reconciliation discrepancies, and an "
        "evidence-backed financial liability summary. All balances carry statutory disclaimers."
    ),
)
async def get_property_encumbrance_analysis(
    property_id: uuid.UUID,
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> PropertyEncumbranceAnalysisResponse:
    """Inspect encumbrance liabilities and reconciliation findings (read-only)."""
    service = _make_encumbrance_service(db)
    return await service.get_property_encumbrance_analysis(property_id=property_id)


@router.post(
    "/{charge_id}/adjudicate",
    response_model=EncumbranceRecordResponse,
    status_code=status.HTTP_200_OK,
    summary="Adjudicate encumbrance record status",
    description=(
        "Allows an authorized officer to mark an encumbrance record as ACTIVE, DISCHARGED, "
        "PARTIALLY_DISCHARGED, DISPUTED, UNMATCHED, or WAIVED with mandatory audit rationale."
    ),
)
async def adjudicate_encumbrance(
    charge_id: uuid.UUID,
    payload: EncumbranceAdjudicateRequest,
    current_user=Depends(
        require_role("REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> EncumbranceRecordResponse:
    """Adjudicate encumbrance record status with audit justification (write operation)."""
    service = _make_encumbrance_service(db)
    return await service.adjudicate_encumbrance(
        charge_id=charge_id,
        payload=payload,
        reviewer_user_id=current_user.id,
    )
