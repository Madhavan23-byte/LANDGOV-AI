"""
LandGov AI — Module 2 Lineage Relationship API Endpoints.

Provides REST endpoints for:
- Synthesizing candidate ownership relationships and gap analysis (POST /api/v1/lineage/{property_id}/synthesize)
- Inspecting multi-relational lineage graphs and presumptive owners (GET /api/v1/lineage/{property_id})
- Adjudicating relationship hypotheses with audit rationale (POST /api/v1/lineage/{property_id}/adjudicate-relationship)
- Reviewing focused title gaps and discrepancies (GET /api/v1/lineage/{property_id}/gaps)

RBAC:
    Write / Adjudicate operations: REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN
    Read / Graph inspection:       VIEWER, REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN, AUDITOR

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.3)
"""

import datetime
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.audit_helper import record_module2_audit_event
from app.api.deps import (
    get_db_session,
    require_role,
)
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.schemas.module2.lineage import (
    LineageGraphResponse,
    LineagePartyNodeResponse,
    LineageRelationshipResponse,
    LineageSynthesizeResponse,
    PresumptiveOwnerResponse,
    RelationshipAdjudicateRequest,
    RelationshipAdjudicateResponse,
)
from app.services.lineage_engine import LineageRelationshipEngine
from app.services.lineage_gap_detector import LineageGapDetector
from app.services.lineage_graph import LineageGraphBuilder
from app.services.lineage_service import LineageService

router = APIRouter(prefix="/lineage", tags=["Module 2 — Lineage Relationships Engine"])


def _make_lineage_service(db: AsyncSession) -> LineageService:
    """Construct LineageService with repository dependencies."""
    property_repo = PropertyRepository(session=db)
    instrument_repo = InstrumentRepository(session=db)
    lineage_repo = LineageRepository(session=db)
    gap_detector = LineageGapDetector()
    graph_builder = LineageGraphBuilder()
    engine = LineageRelationshipEngine(
        property_repo=property_repo,
        instrument_repo=instrument_repo,
        lineage_repo=lineage_repo,
        gap_detector=gap_detector,
    )
    return LineageService(
        db=db,
        property_repo=property_repo,
        instrument_repo=instrument_repo,
        lineage_repo=lineage_repo,
        engine=engine,
        graph_builder=graph_builder,
        gap_detector=gap_detector,
    )


@router.post(
    "/{property_id}/synthesize",
    response_model=LineageSynthesizeResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize candidate lineage relationships",
    description=(
        "Analyzes recorded transactions for the property to infer candidate title transfer, "
        "mortgage charge, release, and co-ownership relationships. Identifies chronological "
        "conflicts, root-of-title gaps, and alternative interpretation branches. "
        "All newly inferred edges are recorded with status PROPOSED."
    ),
)
async def synthesize_lineage(
    property_id: uuid.UUID,
    search_window_years: int = Query(30, ge=1, le=100, description="Evaluation search window in years"),
    extent_discrepancy_threshold: float = Query(5.0, ge=0.1, le=100.0, description="Area discrepancy threshold percentage (defaults to 5.0%)"),
    proceeding_status: Optional[str] = Query(None, description="Transitional proceeding context: PENDING_IMMEDIATELY_BEFORE_2024_07_01, INITIATED_ON_OR_AFTER_2024_07_01, CONCLUDED_BEFORE_2024_07_01, etc."),
    proceeding_filing_date: Optional[datetime.date] = Query(None, description="Filing date of proceeding to determine BSA Sec 170(2) transitional regime"),
    guideline_source: Optional[str] = Query(None, description="Institutional guideline source (e.g. Customary practice, Bank policy name)"),
    proceeding_disposal_date: Optional[datetime.date] = Query(None, description="Disposal/conclusion date of proceeding if concluded"),
    proceeding_verification_status: Optional[str] = Query(None, description="Verification status: VERIFIED, UNVERIFIED, or DISPUTED"),
    proceeding_source: Optional[str] = Query(None, description="Source/forum of proceeding (e.g. eCourts, District Court)"),
    proceeding_case_number: Optional[str] = Query(None, description="Court case or proceeding identification number"),
    reviewer_decision: Optional[str] = Query(None, description="Reviewer decision or classification rationale"),
    http_request: Request = None,  # type: ignore[assignment]
    current_user=Depends(
        require_role("REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> LineageSynthesizeResponse:
    """Synthesize candidate lineage relationships (write operation)."""
    service = _make_lineage_service(db)
    guideline_context = {"guideline_source": guideline_source} if guideline_source else None
    proceeding_evidence = {
        "case_number": proceeding_case_number,
        "source": proceeding_source,
        "verification_status": proceeding_verification_status,
        "reviewer_decision": reviewer_decision,
    }
    result = await service.synthesize_lineage(
        property_id=property_id,
        search_window_years=search_window_years,
        extent_discrepancy_threshold=Decimal(str(extent_discrepancy_threshold)),
        proceeding_status=proceeding_status,
        proceeding_filing_date=proceeding_filing_date,
        guideline_context=guideline_context,
        proceeding_disposal_date=proceeding_disposal_date,
        proceeding_evidence=proceeding_evidence,
    )
    await record_module2_audit_event(
        db,
        action="LINEAGE_SYNTHESIZED",
        target_entity="properties",
        target_entity_id=property_id,
        actor_user_id=current_user.id,
        http_request=http_request,
        payload_after={
            "search_window_years": result.search_window_years,
            "relationships_synthesized": result.relationships_synthesized,
            "status": result.status,
            "cycles_detected": result.cycles_detected,
        },
    )
    return LineageSynthesizeResponse(
        property_id=result.property_id,
        search_window_years=result.search_window_years,
        relationships_synthesized=result.relationships_synthesized,
        status=result.status,
        branches=result.branches,
        cycles_detected=result.cycles_detected,
        undocumented_gaps=result.undocumented_gaps,
    )


@router.get(
    "/{property_id}",
    response_model=LineageGraphResponse,
    status_code=status.HTTP_200_OK,
    summary="Get multi-relational lineage graph",
    description=(
        "Returns the complete lineage graph for a property parcel, including party nodes, "
        "relationship edges (proposed and reviewed), presumptive current title holders, "
        "and alternative branches. Disclaims conclusive title certification."
    ),
)
async def get_lineage_graph(
    property_id: uuid.UUID,
    branch_id: str = Query("ALL", description="Branch identifier: ALL, MAIN, BRANCH_A, BRANCH_B"),
    include_rejected: bool = Query(False, description="Include rejected relationship hypotheses"),
    search_window_years: int = Query(30, ge=1, le=100, description="Search window duration"),
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> LineageGraphResponse:
    """Retrieve lineage graph and presumptive owners (read-only)."""
    service = _make_lineage_service(db)
    graph = await service.get_lineage_graph(
        property_id=property_id,
        search_window_years=search_window_years,
        branch_id=branch_id,
        include_rejected=include_rejected,
    )

    return LineageGraphResponse(
        property_id=graph.property_id,
        search_window_years=graph.search_window_years,
        parties=[
            LineagePartyNodeResponse(
                id=p.id,
                full_name=p.full_name,
                party_role=p.party_role,
                canonical_party_id=p.canonical_party_id,
                alias_names=p.alias_names,
                id_proof_masked=p.id_proof_masked,
                share_fraction=p.share_fraction,
            )
            for p in graph.parties
        ],
        relationships=[
            LineageRelationshipResponse(
                id=r.id,
                source_party_id=r.source_party_id,
                target_party_id=r.target_party_id,
                transaction_id=r.transaction_id,
                relationship_type=r.relationship_type,
                hypothesis_status=r.hypothesis_status,
                interpretation_branch_id=r.interpretation_branch_id,
                confidence_score=r.confidence_score,
                is_gap_bridge=r.is_gap_bridge,
                reviewed_by_user_id=r.reviewed_by_user_id,
                reviewed_at=r.reviewed_at,
                reviewer_notes=r.reviewer_notes,
                transaction_date=r.transaction_date,
                document_number=r.document_number,
                instrument_type=r.instrument_type,
            )
            for r in graph.relationships
        ],
        presumptive_current_owners=[
            PresumptiveOwnerResponse(
                party_id=o.party_id,
                party_name=o.party_name,
                share=o.share,
                basis_transaction=o.basis_transaction,
                branch_id=o.branch_id,
                confidence=o.confidence,
                is_disputed=getattr(o, "is_disputed", False),
                evidence_status=getattr(o, "evidence_status", "PROPOSED"),
                statutory_disclaimer=getattr(
                    o,
                    "statutory_disclaimer",
                    "Candidate interest derived solely from examined records; does not constitute legal title.",
                ),
            )
            for o in graph.presumptive_current_owners
        ],
        branches=graph.branches,
        has_cycles=graph.has_cycles,
        disclaimer=graph.disclaimer,
        evidence_coverage_notes=getattr(graph, "evidence_coverage_notes", ""),
    )


@router.post(
    "/{property_id}/adjudicate-relationship",
    response_model=RelationshipAdjudicateResponse,
    status_code=status.HTTP_200_OK,
    summary="Adjudicate a proposed lineage relationship",
    description=(
        "Allows an authorized officer to accept, reject, or mark as disputed a proposed "
        "relationship edge. Mandatory reviewer notes and user provenance are recorded."
    ),
)
async def adjudicate_relationship(
    property_id: uuid.UUID,
    payload: RelationshipAdjudicateRequest,
    http_request: Request,
    current_user=Depends(
        require_role("REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> RelationshipAdjudicateResponse:
    """Adjudicate a lineage relationship hypothesis (adjudication action)."""
    prior_rel = await LineageRepository(session=db).get_relationship_by_id(payload.relationship_id)
    payload_before = (
        {
            "hypothesis_status": prior_rel.hypothesis_status,
            "interpretation_branch_id": prior_rel.interpretation_branch_id,
        }
        if prior_rel and prior_rel.property_id == property_id
        else None
    )
    service = _make_lineage_service(db)
    updated_rel = await service.adjudicate_relationship(
        property_id=property_id,
        relationship_id=payload.relationship_id,
        decision=payload.decision,
        reviewer_notes=payload.reviewer_notes,
        reviewer_user_id=current_user.id,
        interpretation_branch_id=payload.interpretation_branch_id,
    )
    await record_module2_audit_event(
        db,
        action="LINEAGE_RELATIONSHIP_ADJUDICATED",
        target_entity="lineage_relationships",
        target_entity_id=updated_rel.id,
        actor_user_id=current_user.id,
        http_request=http_request,
        payload_before=payload_before,
        payload_after={
            "property_id": str(property_id),
            "hypothesis_status": updated_rel.hypothesis_status,
            "interpretation_branch_id": updated_rel.interpretation_branch_id,
            "reviewer_notes": updated_rel.reviewer_notes,
        },
    )
    return RelationshipAdjudicateResponse(
        relationship=LineageRelationshipResponse.model_validate(updated_rel),
        message=f"Relationship successfully adjudicated to {updated_rel.hypothesis_status}.",
    )


@router.get(
    "/{property_id}/gaps",
    response_model=List[Dict[str, Any]],
    status_code=status.HTTP_200_OK,
    summary="Get title gap findings",
    description=(
        "Returns detailed gap findings, missing documentary links, chronological conflicts, "
        "share inconsistencies, and extent inflation risks for the property."
    ),
)
async def get_property_gap_findings(
    property_id: uuid.UUID,
    search_window_years: int = Query(30, ge=1, le=100, description="Search window duration"),
    extent_discrepancy_threshold: float = Query(5.0, ge=0.1, le=100.0, description="Area discrepancy threshold percentage (defaults to 5.0%)"),
    proceeding_status: Optional[str] = Query(None, description="Transitional proceeding context: PENDING_IMMEDIATELY_BEFORE_2024_07_01, INITIATED_ON_OR_AFTER_2024_07_01, CONCLUDED_BEFORE_2024_07_01, etc."),
    proceeding_filing_date: Optional[datetime.date] = Query(None, description="Filing date of proceeding to determine BSA Sec 170(2) transitional regime"),
    guideline_source: Optional[str] = Query(None, description="Institutional guideline source (e.g. Customary practice, Bank policy name)"),
    proceeding_disposal_date: Optional[datetime.date] = Query(None, description="Disposal/conclusion date of proceeding if concluded"),
    proceeding_verification_status: Optional[str] = Query(None, description="Verification status: VERIFIED, UNVERIFIED, or DISPUTED"),
    proceeding_source: Optional[str] = Query(None, description="Source/forum of proceeding (e.g. eCourts, District Court)"),
    proceeding_case_number: Optional[str] = Query(None, description="Court case or proceeding identification number"),
    reviewer_decision: Optional[str] = Query(None, description="Reviewer decision or classification rationale"),
    _current_user=Depends(
        require_role("VIEWER", "REVIEWER", "OFFICER", "REVENUE_OFFICER", "SUPERVISOR", "ADMIN", "AUDITOR")
    ),
    db: AsyncSession = Depends(get_db_session),
) -> List[Dict[str, Any]]:
    """Inspect detected title gaps and discrepancies (read-only)."""
    service = _make_lineage_service(db)
    guideline_context = {"guideline_source": guideline_source} if guideline_source else None
    proceeding_evidence = {
        "case_number": proceeding_case_number,
        "source": proceeding_source,
        "verification_status": proceeding_verification_status,
        "reviewer_decision": reviewer_decision,
    }
    findings = await service.get_gap_findings(
        property_id=property_id,
        search_window_years=search_window_years,
        extent_discrepancy_threshold=Decimal(str(extent_discrepancy_threshold)),
        proceeding_status=proceeding_status,
        proceeding_filing_date=proceeding_filing_date,
        guideline_context=guideline_context,
        proceeding_disposal_date=proceeding_disposal_date,
        proceeding_evidence=proceeding_evidence,
    )
    return [
        {
            "gap_type": f.gap_type,
            "severity": f.severity,
            "title": f.title,
            "description": f.description,
            "evidence_context": f.evidence_context,
            "recommendation": f.recommendation,
        }
        for f in findings
    ]
