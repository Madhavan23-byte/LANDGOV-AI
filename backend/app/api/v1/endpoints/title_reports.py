"""
LandGov AI — Module 2 Title Examination Reports API Endpoints.

Provides REST endpoints for:
- Generating evidence-based Title Examination Reports (POST /api/v1/title-reports/generate)
- Inspecting a specific Title Examination Report (GET /api/v1/title-reports/{report_id})
- Fetching reports generated for a property parcel (GET /api/v1/title-reports/property/{property_id})
- Supervisory approval under dual-custody verification (POST /api/v1/title-reports/{report_id}/approve)
- Exporting structured audit documents in Markdown, Text, or JSON (GET /api/v1/title-reports/{report_id}/export)

RBAC Matrix:
    Generate Report:      OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN
    Approve Report:       SUPERVISOR, ADMIN (Dual custody: officer self-approval rejected)
    Read / Export Report: VIEWER, REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN, AUDITOR

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.6)
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.6)
"""

import uuid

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
from app.repositories.title_report_repo import TitleReportRepository
from app.schemas.module2.title_report import (
    TitleExaminationReportResponse,
    TitleReportApproveRequest,
    TitleReportExportResponse,
    TitleReportGenerateRequest,
    TitleReportListResponse,
)
from app.services.title_report_service import TitleReportService

router = APIRouter(prefix="/title-reports", tags=["Module 2 — Title Examination Reports"])


def _make_title_report_service(db: AsyncSession) -> TitleReportService:
    """Construct TitleReportService with required database repositories."""
    report_repo = TitleReportRepository(session=db)
    prop_repo = PropertyRepository(session=db)
    inst_repo = InstrumentRepository(session=db)
    lineage_repo = LineageRepository(session=db)
    enc_repo = EncumbranceRepository(session=db)
    recon_repo = ReconciliationRepository(session=db)
    return TitleReportService(
        db=db,
        report_repo=report_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
        reconciliation_repo=recon_repo,
    )


@router.post(
    "/generate",
    response_model=TitleExaminationReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate evidence-based Title Examination Report",
    description=(
        "Synthesizes deed lineage, SRO encumbrances, and revenue cross-verification findings "
        "to evaluate title integrity, assign an evidence-based analytical classification "
        "(strictly non-guarantee), compute the Title Integrity Index (0-100), and generate "
        "an auditable Title Examination Report (TSR-YYYY-MM-XXXXX)."
    ),
)
async def generate_title_report(
    payload: TitleReportGenerateRequest,
    http_request: Request,
    current_user=Depends(
        require_role("OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> TitleExaminationReportResponse:
    """Generate and persist a Title Examination Report for a property parcel."""
    service = _make_title_report_service(db)
    report = await service.generate_title_report(
        property_id=payload.property_id,
        search_period_years=payload.search_period_years,
        user_id=current_user.id,
        include_disputed=payload.include_disputed,
        extent_variance_threshold=payload.extent_variance_threshold,
    )
    await record_module2_audit_event(
        db,
        action="TITLE_REPORT_GENERATED",
        target_entity="title_examination_reports",
        target_entity_id=report.id,
        actor_user_id=current_user.id,
        http_request=http_request,
        payload_after={
            "report_reference_no": report.report_reference_no,
            "property_id": str(report.property_id),
            "analytical_classification": report.analytical_classification,
            "title_integrity_index": report.title_integrity_index,
        },
    )
    return TitleExaminationReportResponse.model_validate(report)


@router.get(
    "/{report_id}",
    response_model=TitleExaminationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Title Examination Report by ID",
    description="Inspect a complete Title Examination Report, its findings, score, and statutory disclaimers.",
)
async def get_title_report_by_id(
    report_id: uuid.UUID,
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> TitleExaminationReportResponse:
    """Fetch a single Title Examination Report by its UUID."""
    service = _make_title_report_service(db)
    report = await service.get_report_by_id(report_id)
    return TitleExaminationReportResponse.model_validate(report)


@router.get(
    "/property/{property_id}",
    response_model=TitleReportListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Title Examination Reports for property",
    description="Fetch paginated historical Title Examination Reports generated for a land parcel.",
)
async def get_reports_by_property(
    property_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100, description="Page size limit"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> TitleReportListResponse:
    """Fetch all Title Examination Reports generated for a property."""
    service = _make_title_report_service(db)
    items, total = await service.get_reports_by_property(property_id=property_id, limit=limit, offset=offset)
    return TitleReportListResponse(
        items=[TitleExaminationReportResponse.model_validate(r) for r in items],
        total=total,
    )


@router.post(
    "/{report_id}/approve",
    response_model=TitleExaminationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve Title Examination Report (Supervisor Dual-Custody)",
    description=(
        "Records supervisory legal review and sign-off on a Title Examination Report. "
        "Enforces dual custody: an officer cannot approve a report they generated."
    ),
)
async def approve_title_report(
    report_id: uuid.UUID,
    payload: TitleReportApproveRequest,
    http_request: Request,
    current_user=Depends(
        require_role("SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> TitleExaminationReportResponse:
    """Approve a Title Examination Report under supervisory dual-custody review."""
    service = _make_title_report_service(db)
    updated = await service.approve_title_report(
        report_id=report_id,
        supervisor_user_id=current_user.id,
        notes=payload.notes,
    )
    await record_module2_audit_event(
        db,
        action="TITLE_REPORT_APPROVED",
        target_entity="title_examination_reports",
        target_entity_id=updated.id,
        actor_user_id=current_user.id,
        http_request=http_request,
        payload_before={"approved_by_user_id": None},
        payload_after={
            "approved_by_user_id": str(current_user.id),
            "report_reference_no": updated.report_reference_no,
            "notes": payload.notes.strip(),
        },
    )
    return TitleExaminationReportResponse.model_validate(updated)


@router.get(
    "/{report_id}/export",
    response_model=TitleReportExportResponse,
    status_code=status.HTTP_200_OK,
    summary="Export Title Examination Report document",
    description="Generates formatted export document in MARKDOWN, TEXT, or JSON format.",
)
async def export_title_report(
    report_id: uuid.UUID,
    export_format: str = Query("MARKDOWN", alias="format", description="Export format: MARKDOWN, TEXT, JSON"),
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> TitleReportExportResponse:
    """Export a Title Examination Report in the requested presentation format."""
    service = _make_title_report_service(db)
    return await service.export_title_report(report_id=report_id, export_format=export_format)
