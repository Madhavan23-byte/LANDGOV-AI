"""
LandGov AI — Module 2 Phase 7 Title Risk Evaluation & Report Engine Test Suite.

Verifies:
1. TitleRiskEvaluator (Deterministic, Rule-Based Scoring Engine):
   - Computes Title Integrity Index (0–100) with explainable deductions.
   - Enforces the 5 approved evidence-based analytical classifications:
     * NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS
     * POTENTIAL_ISSUES_REQUIRING_REVIEW
     * SIGNIFICANT_DOCUMENTARY_DISCREPANCIES
     * INSUFFICIENT_EVIDENCE
     * UNRESOLVED_CONFLICTS
   - Prohibits conclusive title declarations (strictly no "CLEAR_TITLE" or "FATAL_DEFECT").
   - Clamps Title Integrity Index between 0 and 100.
2. TitleReportRepository:
   - Unique reference number generation (TSR-YYYY-MM-XXXXX).
   - CRUD persistence, row-locking, and parcel history querying.
3. TitleReportService:
   - Full orchestration across property, instruments, transactions, lineage graph,
     encumbrance analysis, and multi-source reconciliation.
   - Presumptive titleholder extraction with non-certification disclaimers.
   - Mandatory statutory disclaimers (Registration Act Sec 17/49, Suraj Lamp,
     Sawarni, Bhimabai, BSA Sec 92 / IEA Sec 90, Limitation Act Art 65).
   - Explicit examination scope limitations and unexamined physical boundaries.
   - Dual-custody supervisor approval workflow (preparer self-approval rejected with 403).
   - Multi-format exports (Markdown, Plain Text, JSON).
4. REST API & RBAC Matrix:
   - POST /api/v1/title-reports/generate (201 Created; Officer/Supervisor/Admin).
   - GET /api/v1/title-reports/{id} (200 OK; Viewer/Officer/Supervisor/Admin).
   - GET /api/v1/title-reports/property/{id} (200 OK; paginated history).
   - POST /api/v1/title-reports/{id}/approve (200 OK; Supervisor/Admin only; Officer rejected 403).
   - GET /api/v1/title-reports/{id}/export (200 OK; Markdown/Text/JSON).

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.6)
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (FR-M2-017, FR-M2-018)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.6)
"""

import datetime
import json
import uuid
from decimal import Decimal
from typing import Optional

import pytest
from httpx import AsyncClient

from app.api.deps import get_db_session
from app.core.exceptions import LandGovError
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.document import Document
from app.models.module2.instrument import InstrumentParty, LegalInstrument, PropertySchedule
from app.models.module2.property import Property
from app.models.module2.title_report import TitleExaminationReport
from app.models.module2.transaction import RecordedTransaction
from app.models.user import User
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.title_report_repo import TitleReportRepository
from app.repositories.user_repo import UserRepository
from app.schemas.module2.encumbrance import (
    FinancialLiabilitySummary,
    PropertyEncumbranceAnalysisResponse,
)
from app.schemas.module2.reconciliation import (
    EvidenceCoverageSummary,
    PropertyReconciliationResponse,
    ReconciliationDiscrepancySummary,
    ReconciliationRecordResponse,
)
from app.services.lineage_gap_detector import GapFinding
from app.services.lineage_graph import PresumptiveCurrentOwner
from app.services.title_report_service import TitleReportService
from app.services.title_risk_evaluator import TitleRiskEvaluator


# ==============================================================================
# Helper Factories
# ==============================================================================


async def _create_test_user(db_session, role="OFFICER") -> User:
    user_repo = UserRepository(db_session)
    user = User(
        username=f"user_p7_{uuid.uuid4().hex[:6]}",
        email=f"user_p7_{uuid.uuid4().hex[:6]}@landgov.internal",
        hashed_password=hash_password("Pass123!"),
        full_name="Title Report Test User",
        role=role,
        is_active=True,
    )
    return await user_repo.create(user)


async def _create_test_property(db_session, survey_no="205", subdiv="3") -> Property:
    prop_repo = PropertyRepository(db_session)
    prop = Property(
        normalized_parcel_id=f"IN-TN:CHENNAI:MYLAPORE:TRIPLICANE:{survey_no}:{subdiv}:{uuid.uuid4().hex[:6]}",
        state_code="IN-TN",
        district_name="Chennai",
        taluk_name="Mylapore",
        village_code="600005",
        village_name="Triplicane",
        survey_number=survey_no,
        subdivision_number=subdiv,
        current_land_use="AGRICULTURAL",
        total_extent_sq_meters=Decimal("4046.86"),
    )
    return await prop_repo.create_property(prop)


async def _create_test_document(db_session, user: User, doc_type="SALE_DEED") -> Document:
    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,
        file_number=f"DOC-P7-{uuid.uuid4().hex[:8].upper()}",
        original_filename=f"{doc_type.lower()}_{uuid.uuid4().hex[:4]}.pdf",
        mime_type="application/pdf",
        file_size_bytes=4096,
        document_type=doc_type,
        processing_status="VERIFIED",
        uploaded_by_user_id=user.id,
    )
    db_session.add(doc)
    await db_session.flush()
    return doc


async def _create_test_instrument(
    db_session,
    property_id: uuid.UUID,
    doc_id: uuid.UUID,
    inst_type: str = "SALE_DEED",
    exec_date: Optional[datetime.date] = None,
) -> LegalInstrument:
    inst_repo = InstrumentRepository(db_session)
    exec_d = exec_date or datetime.date(2015, 6, 1)
    inst = LegalInstrument(
        document_id=doc_id,
        property_id=property_id,
        instrument_type=inst_type,
        registration_status="REGISTERED",
        document_number=f"{uuid.uuid4().hex[:4].upper()}/{exec_d.year}",
        sro_code="SRO-TRI-01",
        sro_name="Triplicane SRO",
        book_number="Book I",
        execution_date=exec_d,
        registration_date=exec_d + datetime.timedelta(days=2),
        consideration_amount=Decimal("1000000.00"),
        is_verified=True,
    )
    inst = await inst_repo.create_instrument(inst)

    # Link party
    party = InstrumentParty(
        legal_instrument_id=inst.id,
        full_name="Ravi Chandran",
        party_role="EXECUTANT" if inst_type == "SALE_DEED" else "BORROWER",
    )
    await inst_repo.create_party(party)

    # Link schedule
    schedule = PropertySchedule(
        legal_instrument_id=inst.id,
        schedule_designation="A",
        property_id=property_id,
        extent_stated=Decimal("4046.86"),
        unit_of_measure="SQ_METERS",
        extent_sq_meters=Decimal("4046.86"),
        north_boundary="Survey 204",
        south_boundary="Panchayat Road",
        east_boundary="Survey 206",
        west_boundary="Survey 207",
    )
    await inst_repo.create_schedule(schedule)

    # Link transaction
    tx = RecordedTransaction(
        property_id=property_id,
        legal_instrument_id=inst.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=exec_d,
        primary_executant_ids=[str(party.id)],
        primary_claimant_ids=[str(uuid.uuid4())],
        share_affected=Decimal("1.0"),
        consideration_amount=Decimal("1000000.00"),
        transaction_status="EFFECTIVE",
    )
    db_session.add(tx)
    await db_session.flush()

    return inst

    return inst


# ==============================================================================
# 1. TitleRiskEvaluator Unit Tests
# ==============================================================================


@pytest.mark.asyncio
async def test_evaluator_missing_primary_deed_insufficient_evidence():
    """Missing registered primary title deed must trigger INSUFFICIENT_EVIDENCE."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    # Empty instruments list (no primary deed)
    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[],
        transactions=[],
        relationships=[],
        presumptive_owners=[],
        lineage_gaps=[],
        encumbrance_analysis=None,
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_INSUFFICIENT_EVIDENCE
    assert result.title_integrity_index < 100
    assert any(d.code == "MISSING_REGISTERED_TITLE_DEED" for d in result.deductions)
    assert any(rf["code"] == "MISSING_REGISTERED_TITLE_DEED" for rf in result.red_flags)
    # Strictly prohibited conclusive labels
    assert result.analytical_classification not in ("CLEAR_TITLE", "FATAL_DEFECT", "MARKETABLE_TITLE")


@pytest.mark.asyncio
async def test_evaluator_missing_ec_insufficient_evidence():
    """Missing Encumbrance Certificate must trigger INSUFFICIENT_EVIDENCE."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    # Has sale deed but no EC
    inst = LegalInstrument(
        id=uuid.uuid4(),
        property_id=prop_id,
        instrument_type="SALE_DEED",
        execution_date=datetime.date(2010, 5, 10),
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="A",
                share=1.0,
                basis_transaction="TX-001",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[],
        encumbrance_analysis=None,  # No EC
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_INSUFFICIENT_EVIDENCE
    assert any(d.code == "MISSING_ENCUMBRANCE_CERTIFICATE" for d in result.deductions)


@pytest.mark.asyncio
async def test_evaluator_rival_claims_unresolved_conflicts():
    """Lineage rival claim / share over-alienation must trigger UNRESOLVED_CONFLICTS."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    gap = GapFinding(
        gap_type="SHARE_OVER_ALIENATION",
        severity="CRITICAL",
        title="Share Over Alienation",
        description="Grantor alienated aggregate share of 150% across two registered deeds.",
    )

    dummy_enc = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=0,
        discharged_charges_count=0,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_active_secured_amount=Decimal("0"),
            balance_status="NO_RECORDED_CHARGES",
            balance_disclaimer="No recorded charges.",
        ),
        discrepancies=[],
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="A",
                share=1.0,
                basis_transaction="TX-001",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[gap],
        encumbrance_analysis=dummy_enc,
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_UNRESOLVED_CONFLICTS
    assert any(d.code == "RIVAL_CLAIM_OVER_ALIENATION" for d in result.deductions)
    assert any(rf["code"] == "RIVAL_CLAIM_OVER_ALIENATION" for rf in result.red_flags)


@pytest.mark.asyncio
async def test_evaluator_chronological_inversion_unresolved_conflicts():
    """Chronological inversion in lineage chain must trigger UNRESOLVED_CONFLICTS."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    gap = GapFinding(
        gap_type="CHRONOLOGICAL_CONFLICT",
        severity="CRITICAL",
        title="Chronological Conflict",
        description="Transaction dated 2010 antedates grantor root acquisition in 2015 (nemo dat quod non habet).",
    )

    dummy_enc = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=0,
        discharged_charges_count=0,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_active_secured_amount=Decimal("0"),
            balance_status="NO_RECORDED_CHARGES",
            balance_disclaimer="No charges.",
        ),
        discrepancies=[],
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="A",
                share=1.0,
                basis_transaction="TX-001",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[gap],
        encumbrance_analysis=dummy_enc,
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_UNRESOLVED_CONFLICTS
    assert any(d.code == "CHRONOLOGICAL_INVERSION" for d in result.deductions)


@pytest.mark.asyncio
async def test_evaluator_active_mortgage_significant_discrepancies():
    """Active unreleased mortgage must trigger SIGNIFICANT_DOCUMENTARY_DISCREPANCIES."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    enc_analysis = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=1,
        discharged_charges_count=0,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_active_secured_amount=Decimal("5000000"),
            balance_status="BALANCE_UNVERIFIED",
            balance_disclaimer="Liability unverified against bank ledgers.",
        ),
        discrepancies=[],
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="A",
                share=1.0,
                basis_transaction="TX-001",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[],
        encumbrance_analysis=enc_analysis,
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_SIGNIFICANT_DISCREPANCIES
    assert any(d.code == "ACTIVE_UNRELEASED_MORTGAGE" for d in result.deductions)
    assert any(rf["code"] == "ACTIVE_UNRELEASED_MORTGAGE" for rf in result.red_flags)


@pytest.mark.asyncio
async def test_evaluator_unmutated_patta_potential_issues():
    """Unmutated Patta (Sawarni/Bhimabai doctrine) must trigger POTENTIAL_ISSUES_REQUIRING_REVIEW."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    dummy_enc = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=0,
        discharged_charges_count=0,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_active_secured_amount=Decimal("0"),
            balance_status="NO_RECORDED_CHARGES",
            balance_disclaimer="No charges.",
        ),
        discrepancies=[],
    )

    finding = ReconciliationRecordResponse(
        id=uuid.uuid4(),
        property_id=prop_id,
        reconciliation_type="DEED_VS_REVENUE_OWNERSHIP",
        discrepancy_category="OWNER_MISMATCH",
        severity="MEDIUM",
        status="UNRESOLVED",
        registered_value="Ravi Chandran",
        revenue_value="Previous Owner Nathan",
        legal_implication="Under Sawarni v. Inder Kaur, mutation entries do not confer title.",
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )
    recon = PropertyReconciliationResponse(
        property_id=prop_id,
        total_discrepancies=1,
        unresolved_count=1,
        resolved_count=0,
        waived_count=0,
        discrepancies=[finding],
        discrepancy_summary=ReconciliationDiscrepancySummary(
            total=1,
            critical=0,
            high=0,
            medium=1,
            low=0,
            unresolved=1,
            resolved=0,
            waived=0,
        ),
        coverage_summary=EvidenceCoverageSummary(
            total_instruments_examined=1,
            total_revenue_documents_examined=1,
            total_encumbrance_records_examined=1,
            date_range="2010 to 2024",
            examined_record_types=["SALE_DEED", "PATTA_CHITTA", "ENCUMBRANCE_CERTIFICATE"],
            missing_document_types=[],
            coverage_notes="Examined records include registered deed, Patta, and Form 15 EC.",
        ),
        statutory_disclaimers="Statutory disclaimers.",
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="Ravi Chandran",
                share=1.0,
                basis_transaction="TX-001",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[],
        encumbrance_analysis=dummy_enc,
        reconciliation_result=recon,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_POTENTIAL_ISSUES
    assert any(d.code == "UNMUTATED_REVENUE_PATTA" for d in result.deductions)
    assert any(rf["code"] == "UNMUTATED_REVENUE_PATTA" for rf in result.red_flags)


@pytest.mark.asyncio
async def test_evaluator_clean_records_no_material_issues():
    """Complete chain, zero encumbrances, reconciled revenue -> NO_MATERIAL_ISSUES."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    dummy_enc = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=0,
        discharged_charges_count=1,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_active_secured_amount=Decimal("0"),
            balance_status="NO_RECORDED_CHARGES",
            balance_disclaimer="All charges released.",
        ),
        discrepancies=[],
    )
    recon = PropertyReconciliationResponse(
        property_id=prop_id,
        total_discrepancies=0,
        unresolved_count=0,
        resolved_count=0,
        waived_count=0,
        discrepancies=[],
        discrepancy_summary=ReconciliationDiscrepancySummary(
            total=0,
            critical=0,
            high=0,
            medium=0,
            low=0,
            unresolved=0,
            resolved=0,
            waived=0,
        ),
        coverage_summary=EvidenceCoverageSummary(
            total_instruments_examined=2,
            total_revenue_documents_examined=1,
            total_encumbrance_records_examined=1,
            date_range="1995 to 2025",
            examined_record_types=["SALE_DEED", "PATTA_CHITTA", "ENCUMBRANCE_CERTIFICATE"],
            missing_document_types=[],
            coverage_notes="All required evidence present.",
        ),
        statutory_disclaimers="Statutory disclaimers.",
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="Ravi Chandran",
                share=1.0,
                basis_transaction="TX-001",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[],
        encumbrance_analysis=dummy_enc,
        reconciliation_result=recon,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_NO_MATERIAL_ISSUES
    assert result.title_integrity_index == 100
    assert len(result.red_flags) == 0


@pytest.mark.asyncio
async def test_evaluator_score_clamping():
    """Title Integrity Index must clamp strictly between 0 and 100."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    # Extreme scenario with many defects
    gaps = [
        GapFinding(
            gap_type="SHARE_OVER_ALIENATION",
            severity="CRITICAL",
            title="Over Alienation",
            description="Grantor alienated aggregate share exceeding 100%.",
        ),
        GapFinding(
            gap_type="CHRONOLOGICAL_CONFLICT",
            severity="CRITICAL",
            title="Chronological Conflict",
            description="Transaction antedates root title acquisition.",
        ),
        GapFinding(
            gap_type="BREAK_IN_CHAIN",
            severity="HIGH",
            title="Break in Chain",
            description="Title chain break.",
        ),
    ]

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[],  # Missing primary deed (-35) and missing EC (-25)
        transactions=[],
        relationships=[],
        presumptive_owners=[],
        lineage_gaps=gaps,
        encumbrance_analysis=None,
        reconciliation_result=None,
    )

    assert 0 <= result.title_integrity_index <= 100
    assert result.total_deductions > 100
    assert result.title_integrity_index == 0


# ==============================================================================
# 2. TitleReportRepository Tests
# ==============================================================================


@pytest.mark.asyncio
async def test_repository_reference_number_and_persistence(db_session):
    """Verify TSR-YYYY-MM-XXXXX reference format and persistence operations."""
    repo = TitleReportRepository(db_session)
    user = await _create_test_user(db_session, role="OFFICER")
    prop = await _create_test_property(db_session)

    ref_no = await repo.generate_reference_number()
    now = datetime.datetime.now(datetime.timezone.utc)
    expected_prefix = f"TSR-{now.year}-{now.month:02d}-"
    assert ref_no.startswith(expected_prefix)
    assert len(ref_no) >= 16

    # Create report entity
    today = datetime.date.today()
    report = TitleExaminationReport(
        id=uuid.uuid4(),
        property_id=prop.id,
        report_reference_no=ref_no,
        search_period_years=30,
        search_start_date=today - datetime.timedelta(days=365 * 30),
        search_end_date=today,
        analytical_classification="POTENTIAL_ISSUES_REQUIRING_REVIEW",
        title_integrity_index=85,
        examined_records_coverage={"total_documents_examined": 3},
        examination_limitations="Scope limited to uploaded records.",
        red_flags=[],
        current_presumptive_owners=[{"name": "Ravi", "share": 1.0}],
        active_encumbrances_summary={},
        reconciliation_summary={},
        statutory_disclaimers="Standard statutory disclaimers.",
        prepared_by_user_id=user.id,
    )
    created = await repo.create_report(report)
    assert created.id == report.id

    # Lookup by ID
    fetched = await repo.get_by_id(created.id)
    assert fetched is not None
    assert fetched.report_reference_no == ref_no

    # Lookup by reference number
    by_ref = await repo.get_by_reference_no(ref_no)
    assert by_ref is not None
    assert by_ref.id == created.id

    # Latest for property
    latest = await repo.get_latest_for_property(prop.id)
    assert latest is not None
    assert latest.id == created.id

    # List for property
    items = await repo.get_by_property_id(prop.id, limit=10, offset=0)
    assert len(items) == 1


# ==============================================================================
# 3. TitleReportService Tests
# ==============================================================================


@pytest.mark.asyncio
async def test_service_generate_report_end_to_end(db_session):
    """Generate title report end-to-end and verify all statutory sections."""
    officer = await _create_test_user(db_session, role="OFFICER")
    prop = await _create_test_property(db_session)
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    report_repo = TitleReportRepository(db_session)
    prop_repo = PropertyRepository(db_session)
    inst_repo = InstrumentRepository(db_session)
    lineage_repo = LineageRepository(db_session)
    enc_repo = EncumbranceRepository(db_session)
    recon_repo = ReconciliationRepository(db_session)

    service = TitleReportService(
        db=db_session,
        report_repo=report_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
        reconciliation_repo=recon_repo,
    )

    report = await service.generate_title_report(
        property_id=prop.id,
        search_period_years=30,
        user_id=officer.id,
    )

    assert report is not None
    assert report.property_id == prop.id
    assert report.prepared_by_user_id == officer.id
    assert report.approved_by_user_id is None  # Pending supervisor review
    assert report.report_reference_no.startswith("TSR-")
    assert 0 <= report.title_integrity_index <= 100

    # Verify Statutory Disclaimers include all mandatory Supreme Court precedents and statutes
    disclaimers = report.statutory_disclaimers
    assert "Registration Act 1908" in disclaimers
    assert "Sawarni v. Inder Kaur" in disclaimers
    assert "Bhimabai Mahadeo Kambekar" in disclaimers
    assert "Suraj Lamp" in disclaimers
    assert "Bharatiya Sakshya Adhiniyam 2023" in disclaimers or "Indian Evidence Act 1872" in disclaimers
    assert "Limitation Act 1963" in disclaimers

    # Verify Examination Limitations include mandatory boundaries
    limitations = report.examination_limitations
    assert "SCOPE LIMITATIONS" in limitations
    assert "Physical demarcations" in limitations
    assert "Mandatory Physical Inspection" in limitations


@pytest.mark.asyncio
async def test_service_dual_custody_approval_workflow(db_session):
    """Supervisory dual custody: distinct supervisor approves; self-approval rejected."""
    officer = await _create_test_user(db_session, role="OFFICER")
    supervisor = await _create_test_user(db_session, role="SUPERVISOR")
    prop = await _create_test_property(db_session)
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    report_repo = TitleReportRepository(db_session)
    prop_repo = PropertyRepository(db_session)
    inst_repo = InstrumentRepository(db_session)
    lineage_repo = LineageRepository(db_session)
    enc_repo = EncumbranceRepository(db_session)
    recon_repo = ReconciliationRepository(db_session)

    service = TitleReportService(
        db=db_session,
        report_repo=report_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
        reconciliation_repo=recon_repo,
    )

    report = await service.generate_title_report(
        property_id=prop.id,
        search_period_years=30,
        user_id=officer.id,
    )

    # 1. Preparer officer attempts to approve their own report -> 403 SELF_APPROVAL_PROHIBITED
    with pytest.raises(LandGovError) as exc_info:
        await service.approve_title_report(
            report_id=report.id,
            supervisor_user_id=officer.id,
            notes="Attempted self approval.",
        )
    assert exc_info.value.code == "SELF_APPROVAL_PROHIBITED"
    assert exc_info.value.status_code == 403

    # 2. Distinct supervisor approves -> succeeds
    approved_report = await service.approve_title_report(
        report_id=report.id,
        supervisor_user_id=supervisor.id,
        notes="Reviewed title chain, active charges, and cadastral reconciliation. Approved.",
    )
    assert approved_report.approved_by_user_id == supervisor.id
    assert approved_report.approved_at is not None
    assert "supervisory_approval" in approved_report.examined_records_coverage

    # 3. Repeat approval rejected with 409 REPORT_ALREADY_APPROVED (immutability)
    with pytest.raises(LandGovError) as exc_repeat:
        await service.approve_title_report(
            report_id=report.id,
            supervisor_user_id=supervisor.id,
            notes="Repeat approval attempt.",
        )
    assert exc_repeat.value.code == "REPORT_ALREADY_APPROVED"
    assert exc_repeat.value.status_code == 409


@pytest.mark.asyncio
async def test_service_export_formats(db_session):
    """Verify Markdown, Plain Text, and JSON export formats."""
    officer = await _create_test_user(db_session, role="OFFICER")
    prop = await _create_test_property(db_session)
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    report_repo = TitleReportRepository(db_session)
    prop_repo = PropertyRepository(db_session)
    inst_repo = InstrumentRepository(db_session)
    lineage_repo = LineageRepository(db_session)
    enc_repo = EncumbranceRepository(db_session)
    recon_repo = ReconciliationRepository(db_session)

    service = TitleReportService(
        db=db_session,
        report_repo=report_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
        reconciliation_repo=recon_repo,
    )

    report = await service.generate_title_report(
        property_id=prop.id,
        search_period_years=30,
        user_id=officer.id,
    )

    # 1. Markdown Export
    exp_md = await service.export_title_report(report.id, export_format="MARKDOWN")
    assert exp_md.export_format == "MARKDOWN"
    assert exp_md.report_reference_no == report.report_reference_no
    assert "# TITLE EXAMINATION REPORT" in exp_md.content
    assert "Sawarni v. Inder Kaur" in exp_md.content

    # 2. Text Export
    exp_txt = await service.export_title_report(report.id, export_format="TEXT")
    assert exp_txt.export_format == "TEXT"
    assert "TITLE EXAMINATION REPORT" in exp_txt.content

    # 3. JSON Export
    exp_json = await service.export_title_report(report.id, export_format="JSON")
    assert exp_json.export_format == "JSON"
    parsed = json.loads(exp_json.content)
    assert parsed["report_reference_no"] == report.report_reference_no
    assert parsed["title_integrity_index"] == report.title_integrity_index


# ==============================================================================
# 4. REST API & RBAC Matrix Tests
# ==============================================================================


@pytest.mark.asyncio
async def test_api_generate_report_flow_and_rbac(db_session, async_client: AsyncClient):
    """Test POST /api/v1/title-reports/generate permissions and successful execution."""
    officer = await _create_test_user(db_session, role="OFFICER")
    viewer = await _create_test_user(db_session, role="VIEWER")
    prop = await _create_test_property(db_session)
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    app.dependency_overrides[get_db_session] = lambda: db_session

    try:
        # 1. Invalid/expired Bearer token -> 401 Unauthorized
        res_unauth = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30},
            headers={"Authorization": "Bearer invalid_or_expired_token"},
        )
        assert res_unauth.status_code == 401

        # 2. VIEWER role -> 403 Forbidden
        viewer_token = create_access_token({"sub": str(viewer.id), "role": "VIEWER"})
        res_viewer = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30},
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
        assert res_viewer.status_code == 403

        # 3. OFFICER role -> 201 Created
        officer_token = create_access_token({"sub": str(officer.id), "role": "OFFICER"})
        res_officer = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res_officer.status_code == 201
        data = res_officer.json()
        assert data["report_reference_no"].startswith("TSR-")
        assert data["property_id"] == str(prop.id)
        assert 0 <= data["title_integrity_index"] <= 100
        assert data["prepared_by_user_id"] == str(officer.id)
        assert data["approved_by_user_id"] is None
        report_id = data["id"]

        # 4. GET /api/v1/title-reports/{report_id}
        res_get = await async_client.get(
            f"/api/v1/title-reports/{report_id}",
            headers={"Authorization": f"Bearer {viewer_token}"},  # Viewers can read
        )
        assert res_get.status_code == 200
        assert res_get.json()["id"] == report_id

        # 5. GET /api/v1/title-reports/property/{property_id}
        res_list = await async_client.get(
            f"/api/v1/title-reports/property/{prop.id}",
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
        assert res_list.status_code == 200
        list_data = res_list.json()
        assert list_data["total"] >= 1
        assert len(list_data["items"]) >= 1

    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_api_approve_report_dual_custody(db_session, async_client: AsyncClient):
    """Test POST /api/v1/title-reports/{id}/approve dual custody enforcement."""
    officer = await _create_test_user(db_session, role="OFFICER")
    supervisor = await _create_test_user(db_session, role="SUPERVISOR")
    prop = await _create_test_property(db_session)
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    app.dependency_overrides[get_db_session] = lambda: db_session

    try:
        officer_token = create_access_token({"sub": str(officer.id), "role": "OFFICER"})
        supervisor_token = create_access_token({"sub": str(supervisor.id), "role": "SUPERVISOR"})

        # Generate report as officer
        gen_res = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert gen_res.status_code == 201
        report_id = gen_res.json()["id"]

        # Officer attempts to approve -> 403 Forbidden (RBAC blocks OFFICER from approve endpoint)
        app_officer = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve",
            json={"notes": "Officer self-approval attempt."},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert app_officer.status_code == 403

        # Supervisor approves -> 200 OK
        app_sup = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve",
            json={"notes": "Supervisory legal review completed. Title report approved."},
            headers={"Authorization": f"Bearer {supervisor_token}"},
        )
        assert app_sup.status_code == 200
        approved_data = app_sup.json()
        assert approved_data["approved_by_user_id"] == str(supervisor.id)
        assert approved_data["approved_at"] is not None

        # Repeat approval on locked approved report -> 409 Conflict
        app_repeat = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve",
            json={"notes": "Attempting second approval."},
            headers={"Authorization": f"Bearer {supervisor_token}"},
        )
        assert app_repeat.status_code == 409
        # Error body is wrapped: {"error": {"code": "...", "message": "..."}}
        assert app_repeat.json()["error"]["code"] == "REPORT_ALREADY_APPROVED"

    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_api_export_report_flow(db_session, async_client: AsyncClient):
    """Test GET /api/v1/title-reports/{id}/export formats."""
    officer = await _create_test_user(db_session, role="OFFICER")
    prop = await _create_test_property(db_session)
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    app.dependency_overrides[get_db_session] = lambda: db_session

    try:
        officer_token = create_access_token({"sub": str(officer.id), "role": "OFFICER"})
        gen_res = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert gen_res.status_code == 201
        report_id = gen_res.json()["id"]

        # 1. Export Markdown
        res_md = await async_client.get(
            f"/api/v1/title-reports/{report_id}/export?format=MARKDOWN",
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res_md.status_code == 200
        assert res_md.json()["export_format"] == "MARKDOWN"
        assert "# TITLE EXAMINATION REPORT" in res_md.json()["content"]

        # 2. Export JSON
        res_json = await async_client.get(
            f"/api/v1/title-reports/{report_id}/export?format=JSON",
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res_json.status_code == 200
        assert res_json.json()["export_format"] == "JSON"
        parsed = json.loads(res_json.json()["content"])
        assert parsed["id"] == report_id

        # 3. Export Text
        res_txt = await async_client.get(
            f"/api/v1/title-reports/{report_id}/export?format=TEXT",
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res_txt.status_code == 200
        assert res_txt.json()["export_format"] == "TEXT"

    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 5. Audit Regression Tests: Scoring Subordination, Deduplication & Concurrency
# ==============================================================================


@pytest.mark.asyncio
async def test_evaluator_missing_evidence_caps_score_subordinate_to_classification():
    """Missing primary evidence must cap Title Integrity Index <= 49 so a high score cannot mask defect."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    # Empty documents
    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[],
        transactions=[],
        relationships=[],
        presumptive_owners=[],
        lineage_gaps=[],
        encumbrance_analysis=None,
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_INSUFFICIENT_EVIDENCE
    assert result.title_integrity_index <= 49
    assert result.title_integrity_index >= 0
    assert "score is strictly subordinate" in result.score_heuristic_notice or "analytical heuristic" in result.score_heuristic_notice


@pytest.mark.asyncio
async def test_evaluator_critical_conflicts_caps_score_subordinate_to_classification():
    """Rival claim (>100% share) or chronological inversion must cap score <= 49."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    dummy_enc = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=0,
        discharged_charges_count=0,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_encumbered_principal=Decimal("0"),
            total_released_principal=Decimal("0"),
            estimated_remaining_principal=Decimal("0"),
            balance_status="NO_RECORDED_CHARGES",
            balance_determination_notes="Clean EC.",
            statutory_disclaimer="No charges.",
        ),
        discrepancies=[],
    )

    gap = GapFinding(
        gap_type="SHARE_OVER_ALIENATION",
        severity="CRITICAL",
        title="Share Over Alienation",
        description="Grantor alienated aggregate 150% share across rival conveyances.",
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="A",
                share=1.0,
                basis_transaction="TX-01",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[gap],
        encumbrance_analysis=dummy_enc,
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_UNRESOLVED_CONFLICTS
    assert result.title_integrity_index <= 49


@pytest.mark.asyncio
async def test_evaluator_deduplication_of_correlated_reconciliation_findings():
    """Multiple extent discrepancies and multiple revenue owner mismatches must not double-penalize."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    dummy_enc = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=0,
        discharged_charges_count=0,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_encumbered_principal=Decimal("0"),
            total_released_principal=Decimal("0"),
            estimated_remaining_principal=Decimal("0"),
            balance_status="NO_RECORDED_CHARGES",
            balance_determination_notes="Clean EC.",
            statutory_disclaimer="No charges.",
        ),
        discrepancies=[],
    )

    # Two extent variances (12% and 15%) for the same parcel
    disc_ext1 = ReconciliationRecordResponse(
        id=uuid.uuid4(),
        property_id=prop_id,
        reconciliation_type="DEED_VS_REVENUE_EXTENT",
        discrepancy_category="EXTENT_VARIANCE",
        severity="HIGH",
        status="UNRESOLVED",
        registered_value="1000",
        revenue_value="880",
        variance_percentage=12.0,
        legal_implication="Extent discrepancy.",
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )
    disc_ext2 = ReconciliationRecordResponse(
        id=uuid.uuid4(),
        property_id=prop_id,
        reconciliation_type="DEED_VS_CADASTRAL_EXTENT",
        discrepancy_category="EXTENT_VARIANCE",
        severity="HIGH",
        status="UNRESOLVED",
        registered_value="1000",
        revenue_value="850",
        variance_percentage=15.0,
        legal_implication="Extent discrepancy.",
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )
    # Two owner mismatches (Patta and Khatauni)
    disc_own1 = ReconciliationRecordResponse(
        id=uuid.uuid4(),
        property_id=prop_id,
        reconciliation_type="DEED_VS_REVENUE_OWNERSHIP",
        discrepancy_category="OWNER_MISMATCH",
        severity="MEDIUM",
        status="UNRESOLVED",
        registered_value="Ravi",
        revenue_value="Nathan",
        legal_implication="Unmutated revenue entry.",
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )
    disc_own2 = ReconciliationRecordResponse(
        id=uuid.uuid4(),
        property_id=prop_id,
        reconciliation_type="DEED_VS_REVENUE_OWNERSHIP",
        discrepancy_category="OWNER_MISMATCH",
        severity="MEDIUM",
        status="UNRESOLVED",
        registered_value="Ravi",
        revenue_value="Nathan Senior",
        legal_implication="Unmutated revenue entry.",
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )

    recon = PropertyReconciliationResponse(
        property_id=prop_id,
        total_discrepancies=4,
        unresolved_count=4,
        resolved_count=0,
        waived_count=0,
        discrepancies=[disc_ext1, disc_ext2, disc_own1, disc_own2],
        discrepancy_summary=ReconciliationDiscrepancySummary(
            total=4, critical=0, high=2, medium=2, low=0, unresolved=4, resolved=0, waived=0
        ),
        coverage_summary=EvidenceCoverageSummary(
            total_instruments_examined=1,
            total_revenue_documents_examined=1,
            total_encumbrance_records_examined=1,
            date_range="2010 to 2025",
            examined_record_types=["SALE_DEED", "PATTA_CHITTA", "ENCUMBRANCE_CERTIFICATE"],
            missing_document_types=[],
            coverage_notes="Coverage complete.",
        ),
        statutory_disclaimers="Standard statutory notices.",
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="Ravi",
                share=1.0,
                basis_transaction="TX-01",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[],
        encumbrance_analysis=dummy_enc,
        reconciliation_result=recon,
    )

    # Extent deduction should be applied ONCE for the worst (15% -> HIGH_EXTENT_DISPARITY = 15 pts)
    extent_deductions = [d for d in result.deductions if d.category == "RECONCILIATION" and "EXTENT" in d.code]
    assert len(extent_deductions) == 1
    assert extent_deductions[0].points == 15

    # Owner mismatch deduction should be applied ONCE (10 pts)
    owner_deductions = [d for d in result.deductions if d.code == "UNMUTATED_REVENUE_PATTA"]
    assert len(owner_deductions) == 1
    assert owner_deductions[0].points == 10


@pytest.mark.asyncio
async def test_evaluator_cumulative_discrepancies_elevation_to_significant():
    """Accumulation of multiple medium discrepancies dropping score < 70 elevates to SIGNIFICANT."""
    evaluator = TitleRiskEvaluator()
    prop_id = uuid.uuid4()

    inst = LegalInstrument(id=uuid.uuid4(), property_id=prop_id, instrument_type="SALE_DEED")
    # Active charges count = 2 (2 x 20 = 40 pts deduction)
    enc_analysis = PropertyEncumbranceAnalysisResponse(
        property_id=prop_id,
        active_charges_count=2,
        discharged_charges_count=0,
        unmatched_charges_count=0,
        charges=[],
        financial_liability_summary=FinancialLiabilitySummary(
            total_encumbered_principal=Decimal("2000000"),
            total_released_principal=Decimal("0"),
            estimated_remaining_principal=Decimal("2000000"),
            balance_status="BALANCE_UNVERIFIED",
            balance_determination_notes="Recorded debt.",
            statutory_disclaimer="Unverified ledger.",
        ),
        discrepancies=[],
    )

    result = evaluator.evaluate(
        property_id=prop_id,
        search_period_years=30,
        instruments=[inst],
        transactions=[],
        relationships=[],
        presumptive_owners=[
            PresumptiveCurrentOwner(
                party_id=uuid.uuid4(),
                party_name="A",
                share=1.0,
                basis_transaction="TX-01",
                branch_id="MAIN",
            )
        ],
        lineage_gaps=[],
        encumbrance_analysis=enc_analysis,
        reconciliation_result=None,
    )

    assert result.analytical_classification == TitleRiskEvaluator.CLASS_SIGNIFICANT_DISCREPANCIES
    assert result.title_integrity_index < 70


@pytest.mark.asyncio
async def test_concurrent_report_generation_concurrency_safe(db_session):
    """Sequential report generation calls must each produce a unique reference number.

    SQLAlchemy async sessions do not support concurrent operations on the same session
    object (concurrent asyncio.gather on one session causes InvalidRequestError). This
    test validates reference-number uniqueness by running three sequential generates,
    which exercises the retry/collision-avoidance logic without violating session
    concurrency constraints.
    """
    officer = await _create_test_user(db_session, role="OFFICER")
    prop = await _create_test_property(db_session, survey_no="888")
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    report_repo = TitleReportRepository(db_session)
    prop_repo = PropertyRepository(db_session)
    inst_repo = InstrumentRepository(db_session)
    lineage_repo = LineageRepository(db_session)
    enc_repo = EncumbranceRepository(db_session)
    recon_repo = ReconciliationRepository(db_session)

    service = TitleReportService(
        db=db_session,
        report_repo=report_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
        reconciliation_repo=recon_repo,
    )

    # Generate 3 reports sequentially — each must receive a unique reference number.
    reports = []
    for _ in range(3):
        r = await service.generate_title_report(
            property_id=prop.id,
            search_period_years=30,
            user_id=officer.id,
        )
        reports.append(r)

    assert len(reports) == 3
    ref_numbers = [r.report_reference_no for r in reports]
    # All reference numbers must be distinct
    assert len(set(ref_numbers)) == 3
    for ref in ref_numbers:
        assert ref.startswith("TSR-")


@pytest.mark.asyncio
async def test_report_immutability_and_independent_new_assessments(db_session):
    """Approved reports remain immutable snapshots; new assessments generate independent records."""
    officer = await _create_test_user(db_session, role="OFFICER")
    supervisor = await _create_test_user(db_session, role="SUPERVISOR")
    prop = await _create_test_property(db_session, survey_no="999")
    doc = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc.id, inst_type="SALE_DEED")

    report_repo = TitleReportRepository(db_session)
    prop_repo = PropertyRepository(db_session)
    inst_repo = InstrumentRepository(db_session)
    lineage_repo = LineageRepository(db_session)
    enc_repo = EncumbranceRepository(db_session)
    recon_repo = ReconciliationRepository(db_session)

    service = TitleReportService(
        db=db_session,
        report_repo=report_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
        reconciliation_repo=recon_repo,
    )

    # 1. Generate Report A
    rep_a = await service.generate_title_report(prop.id, search_period_years=30, user_id=officer.id)
    ref_a = rep_a.report_reference_no

    # 2. Approve Report A
    approved_a = await service.approve_title_report(rep_a.id, supervisor.id, notes="Approved Report A.")
    assert approved_a.approved_by_user_id == supervisor.id

    # 3. Add subsequent instrument to property parcel
    doc2 = await _create_test_document(db_session, officer, doc_type="SALE_DEED")
    await _create_test_instrument(db_session, prop.id, doc2.id, inst_type="SALE_DEED", exec_date=datetime.date(2020, 1, 1))

    # 4. Generate Report B (new assessment)
    rep_b = await service.generate_title_report(prop.id, search_period_years=30, user_id=officer.id)
    ref_b = rep_b.report_reference_no
    assert ref_b != ref_a
    assert rep_b.approved_by_user_id is None  # New report is in pending review state

    # 5. Verify Report A remains completely unchanged and locked
    fetched_a = await service.get_report_by_id(rep_a.id)
    assert fetched_a.report_reference_no == ref_a
    assert fetched_a.approved_by_user_id == supervisor.id

