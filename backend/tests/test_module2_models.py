"""
LandGov AI — Module 2 Model Integrity, Constraint, and Referential Tests.

Verifies:
- All 10 Module 2 domain models and their relational mappings.
- Primary keys (UUIDv4) and foreign-key integrity.
- ON DELETE RESTRICT evidence protection for Module 1 documents.
- Cascading deletion rules within Module 2 child records.
- Unique constraints (normalized_parcel_id, document_number/sro_name/execution_date, report_ref).
- Check constraints (positive extents, chronological dates, share fractions, confidence scores).
- Proposed vs. accepted relationship transitions, alternative branches, and reviewer attribution.
- Mortgage charge correlation with discharge transactions.
- Re-inspection and backward compatibility with existing Module 1 models.
"""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.document import Document, DocumentSource
from app.models.module2.encumbrance import EncumbranceProperty, EncumbranceRecord
from app.models.module2.instrument import (
    InstrumentParty,
    InstrumentProperty,
    LegalInstrument,
    PropertySchedule,
)
from app.models.module2.lineage import LineageRelationship
from app.models.module2.party import CanonicalParty, CanonicalPartyMerge
from app.models.module2.property import Property, PropertyIdentifier, PropertyLineageTransition
from app.models.module2.reconciliation import ReconciliationRecord
from app.models.module2.title_report import TitleExaminationReport
from app.models.module2.transaction import RecordedTransaction
from app.models.user import User


# ---------------------------------------------------------------------------
# Helper Fixtures for Common Evidentiary Dependencies
# ---------------------------------------------------------------------------

async def create_test_user(db_session, username="officer_m2"):
    user = User(
        username=username,
        email=f"{username}@landgov.gov.in",
        hashed_password="hashed_pw_test",
        full_name="Officer Test",
        role="REVENUE_OFFICER",
    )
    db_session.add(user)
    await db_session.flush()
    return user


async def create_test_document(db_session, uploader):
    source = DocumentSource(
        source_name="Tamil Nadu SRO Archive",
        source_type="PHYSICAL_REGISTER",
        organization_name="Registration Dept",
    )
    db_session.add(source)
    await db_session.flush()

    doc = Document(
        source_id=source.id,
        uploaded_by_user_id=uploader.id,
        document_type="SALE_DEED",
        original_filename="sale_deed_1995.pdf",
        sha256_hash=uuid.uuid4().hex + uuid.uuid4().hex,  # 64-char hex
        mime_type="application/pdf",
        file_size_bytes=102400,
    )
    db_session.add(doc)
    await db_session.flush()
    return doc


async def create_test_property(db_session, survey_no="142", subdiv="1A"):
    prop = Property(
        state_code="IN-TN",
        district_name="Tiruvallur",
        taluk_name="Poonamallee",
        village_code="629123",
        village_name="Perumalpattu",
        survey_number=survey_no,
        subdivision_number=subdiv,
        normalized_parcel_id=f"IN-TN:TIRUVALLUR:POONAMALLEE:629123:{survey_no}:{subdiv}",
        total_extent_sq_meters=Decimal("4046.8600"),
        current_land_use="AGRICULTURAL",
    )
    db_session.add(prop)
    await db_session.flush()
    return prop


# ---------------------------------------------------------------------------
# Test Cases
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_property_creation_and_defaults(db_session):
    """Verify Property model creation, defaults, and normalized parcel ID."""
    prop = await create_test_property(db_session, survey_no="101", subdiv="2B")

    assert prop.id is not None
    assert isinstance(prop.id, uuid.UUID)
    assert prop.state_code == "IN-TN"
    assert prop.current_land_use == "AGRICULTURAL"
    assert prop.normalized_parcel_id == "IN-TN:TIRUVALLUR:POONAMALLEE:629123:101:2B"
    assert prop.created_at is not None
    assert prop.updated_at is not None


@pytest.mark.asyncio
async def test_property_unique_constraint(db_session):
    """Verify unique constraint on normalized_parcel_id."""
    await create_test_property(db_session, survey_no="102", subdiv="1")

    # Duplicate normalized_parcel_id
    duplicate_prop = Property(
        state_code="IN-TN",
        district_name="Tiruvallur",
        taluk_name="Poonamallee",
        village_code="629123",
        village_name="Perumalpattu",
        survey_number="102",
        subdivision_number="1",
        normalized_parcel_id="IN-TN:TIRUVALLUR:POONAMALLEE:629123:102:1",
    )
    db_session.add(duplicate_prop)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_property_check_constraint_extent(db_session):
    """Verify check constraint rejecting negative total_extent_sq_meters."""
    invalid_prop = Property(
        state_code="IN-TN",
        district_name="Tiruvallur",
        taluk_name="Poonamallee",
        village_code="629123",
        village_name="Perumalpattu",
        survey_number="103",
        subdivision_number="1",
        normalized_parcel_id="IN-TN:TIRUVALLUR:POONAMALLEE:629123:103:1",
        total_extent_sq_meters=Decimal("-50.0000"),
    )
    db_session.add(invalid_prop)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_property_identifier_alias_mapping(db_session):
    """Verify PropertyIdentifier alias creation and cascade on property deletion."""
    uploader = await create_test_user(db_session, username="uploader_alias")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="104", subdiv="A")

    alias = PropertyIdentifier(
        property_id=prop.id,
        identifier_type="OLD_SURVEY_NO",
        identifier_value="89",
        effective_from_year=1950,
        effective_to_year=1985,
        source_document_id=doc.id,
        notes="Old UDR survey number before re-survey",
    )
    db_session.add(alias)
    await db_session.flush()

    assert alias.id is not None
    assert alias.property.id == prop.id
    assert alias.source_document.id == doc.id


@pytest.mark.asyncio
async def test_legal_instrument_and_parties(db_session):
    """Verify LegalInstrument creation, party role association, and schedule boundaries."""
    uploader = await create_test_user(db_session, username="uploader_inst")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="105", subdiv="3")

    instrument = LegalInstrument(
        property_id=prop.id,
        document_id=doc.id,
        instrument_type="SALE_DEED",
        registration_status="REGISTERED",
        document_number="1234/1995",
        book_number="1",
        sro_name="Poonamallee",
        execution_date=date(1995, 4, 12),
        registration_date=date(1995, 4, 15),
        consideration_amount=Decimal("150000.00"),
        market_value=Decimal("160000.00"),
        stamp_duty_paid=Decimal("12000.00"),
        recitals_summary="Vendor purchased vide Doc No 450/1980.",
        is_verified=True,
    )
    db_session.add(instrument)
    await db_session.flush()

    vendor = InstrumentParty(
        legal_instrument_id=instrument.id,
        party_role="VENDOR",
        party_order=1,
        full_name="Ramasamy Gounder",
        relation_type="S/O",
        relative_name="Muthusamy Gounder",
        id_proof_type="PAN",
        id_proof_masked="XXXXX1234K",
        share_fraction=Decimal("1.0000"),
    )
    vendee = InstrumentParty(
        legal_instrument_id=instrument.id,
        party_role="VENDEE",
        party_order=2,
        full_name="Kandasamy",
        relation_type="S/O",
        relative_name="Ramasamy Gounder",
        id_proof_type="AADHAAR_MASKED",
        id_proof_masked="XXXX-XXXX-9876",
        share_fraction=Decimal("1.0000"),
    )
    schedule = PropertySchedule(
        legal_instrument_id=instrument.id,
        extent_stated=Decimal("1.0000"),
        unit_of_measure="ACRES_CENTS",
        extent_sq_meters=Decimal("4046.8600"),
        north_boundary="Survey No 104 Road",
        south_boundary="Land of Palanisamy",
        east_boundary="Cart track",
        west_boundary="Irrigation channel",
    )
    db_session.add_all([vendor, vendee, schedule])
    await db_session.flush()
    await db_session.refresh(instrument, ["parties", "schedules"])

    assert len(instrument.parties) == 2
    assert len(instrument.schedules) == 1
    assert instrument.schedules[0].extent_sq_meters == Decimal("4046.8600")


@pytest.mark.asyncio
async def test_evidence_protection_on_delete_restrict(db_session):
    """Verify that deleting a Module 1 Document referenced by a LegalInstrument is blocked by ON DELETE RESTRICT."""
    uploader = await create_test_user(db_session, username="uploader_del")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="106", subdiv="1")

    instrument = LegalInstrument(
        property_id=prop.id,
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="5678/2000",
        sro_name="Poonamallee",
        execution_date=date(2000, 1, 10),
        registration_date=date(2000, 1, 10),
    )
    db_session.add(instrument)
    await db_session.flush()

    # Attempt to delete the underlying evidentiary Document
    await db_session.delete(doc)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_legal_instrument_date_check_constraint(db_session):
    """Verify check constraint rejecting registration_date < execution_date."""
    uploader = await create_test_user(db_session, username="uploader_date_ck")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="107", subdiv="A")

    invalid_instrument = LegalInstrument(
        property_id=prop.id,
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="999/2010",
        sro_name="Poonamallee",
        execution_date=date(2010, 5, 20),
        registration_date=date(2010, 5, 10),  # Registration before execution
    )
    db_session.add(invalid_instrument)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_party_share_fraction_check_constraint(db_session):
    """Verify check constraint rejecting share_fraction <= 0 or > 1.0."""
    uploader = await create_test_user(db_session, username="uploader_share_ck")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="108", subdiv="1")

    instrument = LegalInstrument(
        property_id=prop.id,
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="1001/2012",
        sro_name="Poonamallee",
        execution_date=date(2012, 6, 1),
    )
    db_session.add(instrument)
    await db_session.flush()

    # Invalid share > 1.0
    invalid_party = InstrumentParty(
        legal_instrument_id=instrument.id,
        party_role="VENDOR",
        full_name="Excess Shareholder",
        share_fraction=Decimal("1.5000"),
    )
    db_session.add(invalid_party)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_recorded_transactions_and_lineage_relationships(db_session):
    """Verify RecordedTransaction and LineageRelationship proposed vs accepted workflow."""
    uploader = await create_test_user(db_session, username="officer_lineage")
    reviewer = await create_test_user(db_session, username="reviewer_lineage")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="109", subdiv="1")

    instrument = LegalInstrument(
        property_id=prop.id,
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="2002/2015",
        sro_name="Poonamallee",
        execution_date=date(2015, 8, 10),
    )
    db_session.add(instrument)
    await db_session.flush()

    p_vendor = InstrumentParty(
        legal_instrument_id=instrument.id,
        party_role="VENDOR",
        full_name="Vendor A",
        share_fraction=Decimal("1.0000"),
    )
    p_vendee = InstrumentParty(
        legal_instrument_id=instrument.id,
        party_role="VENDEE",
        full_name="Vendee B",
        share_fraction=Decimal("1.0000"),
    )
    db_session.add_all([p_vendor, p_vendee])
    await db_session.flush()

    tx = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=instrument.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=date(2015, 8, 10),
        primary_executant_ids=[str(p_vendor.id)],
        primary_claimant_ids=[str(p_vendee.id)],
        share_affected=Decimal("1.0000"),
        consideration_amount=Decimal("500000.00"),
        transaction_status="EFFECTIVE",
    )
    db_session.add(tx)
    await db_session.flush()

    # 1. Proposed relationship by algorithm
    rel = LineageRelationship(
        property_id=prop.id,
        source_party_id=p_vendor.id,
        target_party_id=p_vendee.id,
        transaction_id=tx.id,
        relationship_type="TITLE_TRANSFER",
        hypothesis_status="PROPOSED",
        interpretation_branch_id="MAIN",
        confidence_score=Decimal("0.95"),
    )
    db_session.add(rel)
    await db_session.flush()

    assert rel.id is not None
    assert rel.hypothesis_status == "PROPOSED"
    assert rel.confidence_score == Decimal("0.95")

    # 2. Reviewer adjudication: ACCEPTED
    rel.hypothesis_status = "ACCEPTED"
    rel.reviewer_user_id = reviewer.id
    rel.reviewed_at = datetime.now(timezone.utc)
    rel.reviewer_notes = "Verified recitals and execution signatures."
    await db_session.flush()

    assert rel.hypothesis_status == "ACCEPTED"
    assert rel.reviewer.username == "reviewer_lineage"


@pytest.mark.asyncio
async def test_encumbrance_charge_correlation(db_session):
    """Verify EncumbranceRecord correlating mortgage creation with discharge transaction."""
    uploader = await create_test_user(db_session, username="uploader_enc")
    doc_ec = await create_test_document(db_session, uploader)
    doc_mortgage = await create_test_document(db_session, uploader)
    doc_release = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="110", subdiv="1")

    # 1. Mortgage Instrument & Transaction
    inst_mortgage = LegalInstrument(
        property_id=prop.id,
        document_id=doc_mortgage.id,
        instrument_type="MORTGAGE_DEED",
        document_number="890/2010",
        sro_name="Poonamallee",
        execution_date=date(2010, 6, 20),
    )
    db_session.add(inst_mortgage)
    await db_session.flush()

    tx_mortgage = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst_mortgage.id,
        transaction_type="MORTGAGE_CREATION",
        transaction_date=date(2010, 6, 20),
        primary_executant_ids=[uuid.uuid4().hex],
        primary_claimant_ids=[uuid.uuid4().hex],
        consideration_amount=Decimal("500000.00"),
        transaction_status="EFFECTIVE",
    )
    db_session.add(tx_mortgage)
    await db_session.flush()

    # 2. Active Encumbrance Record
    enc = EncumbranceRecord(
        property_id=prop.id,
        ec_source_document_id=doc_ec.id,
        ec_type="FORM_15",
        search_period_start=date(2000, 1, 1),
        search_period_end=date(2025, 12, 31),
        originating_transaction_id=tx_mortgage.id,
        charge_nature="MORTGAGE_SIMPLE",
        charge_status="ACTIVE",
        claimant_name="State Bank of India",
        encumbered_amount=Decimal("500000.00"),
    )
    db_session.add(enc)
    await db_session.flush()

    assert enc.charge_status == "ACTIVE"

    # 3. Discharge Instrument & Transaction
    inst_release = LegalInstrument(
        property_id=prop.id,
        document_id=doc_release.id,
        instrument_type="RECONVEYANCE_DEED",
        document_number="1120/2015",
        sro_name="Poonamallee",
        execution_date=date(2015, 8, 14),
    )
    db_session.add(inst_release)
    await db_session.flush()

    tx_release = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst_release.id,
        transaction_type="MORTGAGE_DISCHARGE_RELEASE",
        transaction_date=date(2015, 8, 14),
        primary_executant_ids=[uuid.uuid4().hex],
        primary_claimant_ids=[uuid.uuid4().hex],
        transaction_status="EFFECTIVE",
    )
    db_session.add(tx_release)
    await db_session.flush()

    # 4. Correlate charge to discharge
    enc.charge_status = "DISCHARGED"
    enc.discharge_transaction_id = tx_release.id
    enc.discharge_date = date(2015, 8, 14)
    enc.notes = "Discharged vide Reconveyance Doc No 1120/2015"
    await db_session.flush()

    assert enc.charge_status == "DISCHARGED"
    assert enc.discharge_transaction.transaction_type == "MORTGAGE_DISCHARGE_RELEASE"


@pytest.mark.asyncio
async def test_reconciliation_record_lifecycle(db_session):
    """Verify ReconciliationRecord discrepancy tracking and resolution."""
    officer = await create_test_user(db_session, username="officer_recon")
    prop = await create_test_property(db_session, survey_no="111", subdiv="1")

    recon = ReconciliationRecord(
        property_id=prop.id,
        reconciliation_type="DEED_VS_REVENUE_PATTA",
        discrepancy_category="OWNER_MISMATCH",
        severity="HIGH",
        status="UNRESOLVED",
        registered_value="Kandasamy",
        revenue_value="Ramasamy Gounder",
        legal_implication="Sale Deed executed in 1995 but Patta has not been mutated in purchaser's name.",
    )
    db_session.add(recon)
    await db_session.flush()

    assert recon.status == "UNRESOLVED"

    # Resolution
    recon.status = "EXPLAINED"
    recon.explanation = "Mutation application submitted vide Ref MUT/2026/891."
    recon.resolved_by_user_id = officer.id
    recon.resolved_at = datetime.now(timezone.utc)
    await db_session.flush()

    assert recon.status == "EXPLAINED"
    assert recon.resolved_by.username == "officer_recon"


@pytest.mark.asyncio
async def test_title_examination_report_and_analytical_classifications(db_session):
    """Verify TitleExaminationReport schema, analytical classification, and check constraints."""
    preparer = await create_test_user(db_session, username="preparer_report")
    approver = await create_test_user(db_session, username="approver_report")
    prop = await create_test_property(db_session, survey_no="112", subdiv="1")

    report = TitleExaminationReport(
        property_id=prop.id,
        report_reference_no="TSR-2026-11-TEST01",
        search_period_years=30,
        search_start_date=date(1995, 1, 1),
        search_end_date=date(2025, 1, 1),
        analytical_classification="POTENTIAL_ISSUES_REQUIRING_REVIEW",
        title_integrity_index=78,
        examined_records_coverage={
            "total_documents_examined": 3,
            "examined_types": ["SALE_DEED", "MORTGAGE_DEED", "PATTA_CHITTA"],
            "unexamined_gaps": [],
        },
        examination_limitations="Limited to digitized records provided. Prior root deeds before 1995 unexamined.",
        red_flags=[{"code": "UNMUTATED_PATTA", "severity": "HIGH"}],
        current_presumptive_owners=[{"name": "Kandasamy", "share": 1.0}],
        statutory_disclaimers="This report is an evidence-based analytical summary under Registration Act 1908...",
        prepared_by_user_id=preparer.id,
        approved_by_user_id=approver.id,
        approved_at=datetime.now(timezone.utc),
    )
    db_session.add(report)
    await db_session.flush()

    assert report.id is not None
    assert report.analytical_classification == "POTENTIAL_ISSUES_REQUIRING_REVIEW"
    assert report.title_integrity_index == 78
    assert report.prepared_by.username == "preparer_report"
    assert report.approved_by.username == "approver_report"


@pytest.mark.asyncio
async def test_legal_instrument_unique_constraint(db_session):
    """Verify unique constraint on (document_number, sro_name, execution_date)."""
    uploader = await create_test_user(db_session, username="uploader_inst_uq")
    doc1 = await create_test_document(db_session, uploader)
    doc2 = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="113", subdiv="1")

    inst1 = LegalInstrument(
        property_id=prop.id,
        document_id=doc1.id,
        instrument_type="SALE_DEED",
        document_number="4004/2018",
        sro_name="Poonamallee",
        execution_date=date(2018, 3, 15),
    )
    db_session.add(inst1)
    await db_session.flush()

    # Duplicate document_number + sro_name + execution_date
    inst2 = LegalInstrument(
        property_id=prop.id,
        document_id=doc2.id,
        instrument_type="SALE_DEED",
        document_number="4004/2018",
        sro_name="Poonamallee",
        execution_date=date(2018, 3, 15),
    )
    db_session.add(inst2)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_title_report_unique_and_check_constraints(db_session):
    """Verify unique constraint on report_reference_no and check constraint on integrity index."""
    preparer = await create_test_user(db_session, username="preparer_ck")
    prop = await create_test_property(db_session, survey_no="114", subdiv="1")

    r1 = TitleExaminationReport(
        property_id=prop.id,
        report_reference_no="TSR-2026-UNIQUE-01",
        search_period_years=30,
        search_start_date=date(1995, 1, 1),
        search_end_date=date(2025, 1, 1),
        analytical_classification="NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS",
        title_integrity_index=95,
        examined_records_coverage={"doc_count": 2},
        examination_limitations="None within examined scope.",
        statutory_disclaimers="Statutory notice.",
        prepared_by_user_id=preparer.id,
    )
    db_session.add(r1)
    await db_session.flush()

    # 1. Duplicate report_reference_no
    r2 = TitleExaminationReport(
        property_id=prop.id,
        report_reference_no="TSR-2026-UNIQUE-01",
        search_period_years=30,
        search_start_date=date(1995, 1, 1),
        search_end_date=date(2025, 1, 1),
        analytical_classification="NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS",
        title_integrity_index=90,
        examined_records_coverage={"doc_count": 2},
        examination_limitations="None.",
        statutory_disclaimers="Statutory notice.",
        prepared_by_user_id=preparer.id,
    )
    db_session.add(r2)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # 2. Invalid integrity index > 100
    r3 = TitleExaminationReport(
        property_id=prop.id,
        report_reference_no="TSR-2026-INVALID-SCORE",
        search_period_years=30,
        search_start_date=date(1995, 1, 1),
        search_end_date=date(2025, 1, 1),
        analytical_classification="NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS",
        title_integrity_index=105,  # Out of range (max 100)
        examined_records_coverage={"doc_count": 1},
        examination_limitations="None.",
        statutory_disclaimers="Statutory notice.",
        prepared_by_user_id=preparer.id,
    )
    db_session.add(r3)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_lineage_confidence_check_constraint(db_session):
    """Verify check constraint rejecting confidence_score outside [0.0, 1.0]."""
    uploader = await create_test_user(db_session, username="uploader_conf_ck")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="115", subdiv="1")

    inst = LegalInstrument(
        property_id=prop.id,
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="5005/2019",
        sro_name="Poonamallee",
        execution_date=date(2019, 1, 1),
    )
    db_session.add(inst)
    await db_session.flush()

    p1 = InstrumentParty(legal_instrument_id=inst.id, party_role="VENDOR", full_name="A")
    p2 = InstrumentParty(legal_instrument_id=inst.id, party_role="VENDEE", full_name="B")
    db_session.add_all([p1, p2])
    await db_session.flush()

    tx = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=date(2019, 1, 1),
        primary_executant_ids=[str(p1.id)],
        primary_claimant_ids=[str(p2.id)],
    )
    db_session.add(tx)
    await db_session.flush()

    # Invalid confidence score > 1.0
    invalid_rel = LineageRelationship(
        property_id=prop.id,
        source_party_id=p1.id,
        target_party_id=p2.id,
        transaction_id=tx.id,
        relationship_type="TITLE_TRANSFER",
        confidence_score=Decimal("1.25"),  # Invalid
    )
    db_session.add(invalid_rel)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_cascading_deletion_rules(db_session):
    """Verify cascading deletion of child records when Property or LegalInstrument is deleted."""
    uploader = await create_test_user(db_session, username="uploader_cascade")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="116", subdiv="1")

    # Add child identifier
    alias = PropertyIdentifier(
        property_id=prop.id,
        identifier_type="OLD_SURVEY_NO",
        identifier_value="99",
    )
    db_session.add(alias)
    await db_session.flush()
    alias_id = alias.id

    # Add legal instrument with party and schedule
    inst = LegalInstrument(
        property_id=prop.id,
        document_id=doc.id,
        instrument_type="GIFT_DEED",
        document_number="6006/2020",
        sro_name="Poonamallee",
        execution_date=date(2020, 2, 2),
    )
    db_session.add(inst)
    await db_session.flush()

    party = InstrumentParty(
        legal_instrument_id=inst.id,
        party_role="DONOR",
        full_name="Donor Father",
    )
    schedule = PropertySchedule(
        legal_instrument_id=inst.id,
        extent_stated=Decimal("0.5000"),
        unit_of_measure="ACRES_CENTS",
        extent_sq_meters=Decimal("2023.4300"),
        north_boundary="Street",
        south_boundary="Lane",
        east_boundary="Plot 1",
        west_boundary="Plot 2",
    )
    db_session.add_all([party, schedule])
    await db_session.flush()
    inst_id = inst.id
    party_id = party.id
    schedule_id = schedule.id

    # Deleting LegalInstrument should cascade to InstrumentParty and PropertySchedule
    await db_session.delete(inst)
    await db_session.flush()

    assert await db_session.get(LegalInstrument, inst_id) is None
    assert await db_session.get(InstrumentParty, party_id) is None
    assert await db_session.get(PropertySchedule, schedule_id) is None

    # Deleting Property should cascade to PropertyIdentifier
    await db_session.delete(prop)
    await db_session.flush()

    assert await db_session.get(PropertyIdentifier, alias_id) is None


# ---------------------------------------------------------------------------
# Phase 1.1 Validation Tests: Real-World Indian Land Record Scenarios
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_multi_property_legal_instrument(db_session):
    """Scenario 1: One legal instrument covering multiple properties and survey numbers."""
    uploader = await create_test_user(db_session, username="uploader_multiprop")
    doc = await create_test_document(db_session, uploader)
    prop1 = await create_test_property(db_session, survey_no="142", subdiv="1")
    prop2 = await create_test_property(db_session, survey_no="143", subdiv="2")

    # Single registered sale deed covering both parcels
    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="7007/2021",
        sro_name="Poonamallee",
        execution_date=date(2021, 5, 10),
        registration_date=date(2021, 5, 12),
        consideration_amount=Decimal("1500000.00"),
    )
    db_session.add(inst)
    await db_session.flush()

    # Link both properties via InstrumentProperty junction table
    link1 = InstrumentProperty(
        legal_instrument_id=inst.id,
        property_id=prop1.id,
        notes="Schedule A item 1: S.No. 142/1 (1.0 Acre)",
    )
    link2 = InstrumentProperty(
        legal_instrument_id=inst.id,
        property_id=prop2.id,
        notes="Schedule B item 2: S.No. 143/2 (0.50 Acre)",
    )
    db_session.add_all([link1, link2])
    await db_session.flush()
    await db_session.refresh(inst, ["instrument_properties"])

    assert len(inst.instrument_properties) == 2
    linked_prop_ids = {ip.property_id for ip in inst.instrument_properties}
    assert prop1.id in linked_prop_ids
    assert prop2.id in linked_prop_ids


@pytest.mark.asyncio
async def test_multi_schedule_legal_instrument(db_session):
    """Scenario 2: Multiple property schedules (A, B, C) within a single instrument."""
    uploader = await create_test_user(db_session, username="uploader_multisched")
    doc = await create_test_document(db_session, uploader)
    prop1 = await create_test_property(db_session, survey_no="144", subdiv="1")
    prop2 = await create_test_property(db_session, survey_no="144", subdiv="2")

    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="PARTITION_DEED",
        document_number="8008/2022",
        sro_name="Poonamallee",
        execution_date=date(2022, 6, 1),
    )
    db_session.add(inst)
    await db_session.flush()

    sched_a = PropertySchedule(
        legal_instrument_id=inst.id,
        schedule_designation="A",
        property_id=prop1.id,
        extent_stated=Decimal("1.5000"),
        unit_of_measure="ACRES_CENTS",
        extent_sq_meters=Decimal("6070.2800"),
        north_boundary="Main Road",
        south_boundary="Schedule B Land",
        east_boundary="Cart Track",
        west_boundary="Canal",
    )
    sched_b = PropertySchedule(
        legal_instrument_id=inst.id,
        schedule_designation="B",
        property_id=prop2.id,
        extent_stated=Decimal("1.5000"),
        unit_of_measure="ACRES_CENTS",
        extent_sq_meters=Decimal("6070.2800"),
        north_boundary="Schedule A Land",
        south_boundary="Palanisamy Land",
        east_boundary="Cart Track",
        west_boundary="Canal",
    )
    db_session.add_all([sched_a, sched_b])
    await db_session.flush()
    await db_session.refresh(inst, ["schedules"])

    assert len(inst.schedules) == 2
    designations = {s.schedule_designation for s in inst.schedules}
    assert designations == {"A", "B"}


@pytest.mark.asyncio
async def test_multi_schedule_unique_constraint_enforcement(db_session):
    """Scenario 2.1: Duplicate schedule designation for the same deed raises IntegrityError."""
    uploader = await create_test_user(db_session, username="uploader_sched_uq")
    doc = await create_test_document(db_session, uploader)

    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="8009/2022",
        sro_name="Poonamallee",
        execution_date=date(2022, 7, 1),
    )
    db_session.add(inst)
    await db_session.flush()

    s1 = PropertySchedule(
        legal_instrument_id=inst.id,
        schedule_designation="A",
        extent_stated=Decimal("1.0000"),
        unit_of_measure="ACRES_CENTS",
        extent_sq_meters=Decimal("4046.8600"),
        north_boundary="N", south_boundary="S", east_boundary="E", west_boundary="W",
    )
    db_session.add(s1)
    await db_session.flush()

    # Duplicate designation 'A' for the same instrument
    s2 = PropertySchedule(
        legal_instrument_id=inst.id,
        schedule_designation="A",
        extent_stated=Decimal("2.0000"),
        unit_of_measure="ACRES_CENTS",
        extent_sq_meters=Decimal("8093.7200"),
        north_boundary="N2", south_boundary="S2", east_boundary="E2", west_boundary="W2",
    )
    db_session.add(s2)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_canonical_party_cross_document_resolution(db_session):
    """Scenario 3: Same party appearing across multiple instruments linked to CanonicalParty."""
    uploader = await create_test_user(db_session, username="uploader_canon")
    doc1 = await create_test_document(db_session, uploader)
    doc2 = await create_test_document(db_session, uploader)

    # 1. Master Canonical Party
    canonical = CanonicalParty(
        canonical_name="Ramasamy Gounder",
        entity_type="INDIVIDUAL",
        pan_masked="ABCDE1234F",
        aadhaar_masked="XXXX-XXXX-4321",
        primary_address="12 East Street, Perumalpattu, Tiruvallur",
    )
    db_session.add(canonical)
    await db_session.flush()

    # 2. Appearance 1: Vendee in 1970 deed as "Ramasamy Gounder, S/o Muthusamy"
    inst1 = LegalInstrument(
        document_id=doc1.id,
        instrument_type="SALE_DEED",
        document_number="100/1970",
        sro_name="Poonamallee",
        execution_date=date(1970, 3, 1),
    )
    db_session.add(inst1)
    await db_session.flush()

    party1 = InstrumentParty(
        legal_instrument_id=inst1.id,
        canonical_party_id=canonical.id,
        party_role="VENDEE",
        full_name="Ramasamy Gounder",
        relation_type="S/O",
        relative_name="Muthusamy Gounder",
        share_fraction=Decimal("1.0000"),
    )

    # 3. Appearance 2: Mortgagor in 1985 deed with name variation "K. Ramaswamy"
    inst2 = LegalInstrument(
        document_id=doc2.id,
        instrument_type="MORTGAGE_DEED",
        document_number="250/1985",
        sro_name="Poonamallee",
        execution_date=date(1985, 9, 15),
    )
    db_session.add(inst2)
    await db_session.flush()

    party2 = InstrumentParty(
        legal_instrument_id=inst2.id,
        canonical_party_id=canonical.id,
        party_role="MORTGAGOR",
        full_name="K. Ramaswamy",
        alias_names=["Ramasamy Gounder"],
        relation_type="S/O",
        relative_name="Muthusamy",
        share_fraction=Decimal("1.0000"),
    )
    db_session.add_all([party1, party2])
    await db_session.flush()
    await db_session.refresh(canonical, ["instrument_appearances"])

    assert len(canonical.instrument_appearances) == 2
    roles = {p.party_role for p in canonical.instrument_appearances}
    names = {p.full_name for p in canonical.instrument_appearances}
    assert roles == {"VENDEE", "MORTGAGOR"}
    assert names == {"Ramasamy Gounder", "K. Ramaswamy"}


@pytest.mark.asyncio
async def test_coownership_and_partition_flow(db_session):
    """Scenario 4: Co-ownership, fractional transfers, and partition allocations."""
    uploader = await create_test_user(db_session, username="uploader_coown")
    doc_partition = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="145", subdiv="1")

    inst_partition = LegalInstrument(
        document_id=doc_partition.id,
        instrument_type="PARTITION_DEED",
        document_number="9009/2023",
        sro_name="Poonamallee",
        execution_date=date(2023, 11, 20),
    )
    db_session.add(inst_partition)
    await db_session.flush()

    # Three legal heirs dividing coparcenary estate into 1/3 shares
    heir_a = InstrumentParty(
        legal_instrument_id=inst_partition.id,
        party_role="SETTLEE",
        full_name="Heir A (Brother 1)",
        share_fraction=Decimal("0.3333"),
    )
    heir_b = InstrumentParty(
        legal_instrument_id=inst_partition.id,
        party_role="SETTLEE",
        full_name="Heir B (Brother 2)",
        share_fraction=Decimal("0.3333"),
    )
    heir_c = InstrumentParty(
        legal_instrument_id=inst_partition.id,
        party_role="SETTLEE",
        full_name="Heir C (Sister)",
        share_fraction=Decimal("0.3334"),
    )
    db_session.add_all([heir_a, heir_b, heir_c])
    await db_session.flush()

    tx_partition = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst_partition.id,
        transaction_type="PARTITION_ALLOCATION",
        transaction_date=date(2023, 11, 20),
        primary_executant_ids=[str(heir_a.id), str(heir_b.id), str(heir_c.id)],
        primary_claimant_ids=[str(heir_a.id), str(heir_b.id), str(heir_c.id)],
        share_affected=Decimal("1.0000"),
    )
    db_session.add(tx_partition)
    await db_session.flush()

    # Lineage devolution relationships for each heir
    rel_a = LineageRelationship(
        property_id=prop.id,
        source_party_id=heir_a.id,
        target_party_id=heir_a.id,
        transaction_id=tx_partition.id,
        relationship_type="CO_OWNERSHIP_SHARE",
        confidence_score=Decimal("1.00"),
    )
    rel_b = LineageRelationship(
        property_id=prop.id,
        source_party_id=heir_b.id,
        target_party_id=heir_b.id,
        transaction_id=tx_partition.id,
        relationship_type="CO_OWNERSHIP_SHARE",
        confidence_score=Decimal("1.00"),
    )
    db_session.add_all([rel_a, rel_b])
    await db_session.flush()

    assert heir_a.share_fraction + heir_b.share_fraction + heir_c.share_fraction == Decimal("1.0000")


@pytest.mark.asyncio
async def test_survey_subdivision_lineage(db_session):
    """Scenario 5: Parent survey parcel subdivided into child parcels."""
    parent_prop = await create_test_property(db_session, survey_no="146", subdiv=None)

    child_1 = Property(
        state_code="IN-TN",
        district_name="Tiruvallur",
        taluk_name="Poonamallee",
        village_code="629123",
        village_name="Perumalpattu",
        survey_number="146",
        subdivision_number="1",
        normalized_parcel_id="IN-TN:TIRUVALLUR:POONAMALLEE:629123:146:1",
        total_extent_sq_meters=Decimal("2023.4300"),
        parent_property_id=parent_prop.id,
    )
    child_2 = Property(
        state_code="IN-TN",
        district_name="Tiruvallur",
        taluk_name="Poonamallee",
        village_code="629123",
        village_name="Perumalpattu",
        survey_number="146",
        subdivision_number="2",
        normalized_parcel_id="IN-TN:TIRUVALLUR:POONAMALLEE:629123:146:2",
        total_extent_sq_meters=Decimal("2023.4300"),
        parent_property_id=parent_prop.id,
    )
    db_session.add_all([child_1, child_2])
    await db_session.flush()
    await db_session.refresh(parent_prop, ["subdivisions"])

    assert len(parent_prop.subdivisions) == 2
    subdiv_numbers = {c.subdivision_number for c in parent_prop.subdivisions}
    assert subdiv_numbers == {"1", "2"}
    assert child_1.parent_property.id == parent_prop.id


@pytest.mark.asyncio
async def test_partial_mortgage_discharge_flow(db_session):
    """Scenario 6: Mortgage creation, partial discharge, and full redemption."""
    uploader = await create_test_user(db_session, username="uploader_part_mort")
    doc_ec = await create_test_document(db_session, uploader)
    doc_mortgage = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="147", subdiv="1")

    inst_mort = LegalInstrument(
        document_id=doc_mortgage.id,
        instrument_type="MORTGAGE_DEED",
        document_number="500/2010",
        sro_name="Poonamallee",
        execution_date=date(2010, 4, 1),
    )
    db_session.add(inst_mort)
    await db_session.flush()

    tx_mort = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst_mort.id,
        transaction_type="MORTGAGE_CREATION",
        transaction_date=date(2010, 4, 1),
        primary_executant_ids=[uuid.uuid4().hex],
        primary_claimant_ids=[uuid.uuid4().hex],
        consideration_amount=Decimal("1000000.00"),
    )
    db_session.add(tx_mort)
    await db_session.flush()

    # 1. Active charge: Rs. 10 Lakhs
    enc = EncumbranceRecord(
        property_id=prop.id,
        ec_source_document_id=doc_ec.id,
        ec_type="FORM_15",
        search_period_start=date(2010, 1, 1),
        search_period_end=date(2025, 12, 31),
        originating_transaction_id=tx_mort.id,
        charge_nature="MORTGAGE_SIMPLE",
        charge_status="ACTIVE",
        claimant_name="Canara Bank",
        encumbered_amount=Decimal("1000000.00"),
    )
    db_session.add(enc)
    await db_session.flush()
    assert enc.charge_status == "ACTIVE"

    # 2. Partial discharge: Rs. 4 Lakhs repaid, Rs. 6 Lakhs remaining
    enc.charge_status = "PARTIALLY_DISCHARGED"
    enc.released_amount = Decimal("400000.00")
    enc.remaining_amount = Decimal("600000.00")
    enc.notes = "Partial release of 1 acre upon payment of Rs. 4,00,000."
    await db_session.flush()

    assert enc.charge_status == "PARTIALLY_DISCHARGED"
    assert enc.released_amount == Decimal("400000.00")
    assert enc.remaining_amount == Decimal("600000.00")

    # 3. Final full discharge
    enc.charge_status = "DISCHARGED"
    enc.released_amount = Decimal("1000000.00")
    enc.remaining_amount = Decimal("0.00")
    await db_session.flush()
    assert enc.charge_status == "DISCHARGED"


@pytest.mark.asyncio
async def test_property_deletion_evidence_retention_blocked(db_session):
    """Scenario 7: ON DELETE RESTRICT prevents deleting Property with historical transactions or encumbrances."""
    uploader = await create_test_user(db_session, username="uploader_del_block")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="148", subdiv="1")

    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="9999/2024",
        sro_name="Poonamallee",
        execution_date=date(2024, 1, 1),
    )
    db_session.add(inst)
    await db_session.flush()

    tx = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=date(2024, 1, 1),
        primary_executant_ids=[uuid.uuid4().hex],
        primary_claimant_ids=[uuid.uuid4().hex],
    )
    db_session.add(tx)
    await db_session.flush()

    # Attempting to delete the Property must be BLOCKED by ON DELETE RESTRICT on recorded_transactions
    await db_session.delete(prop)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_multi_parent_parcel_merger_and_split_transitions(db_session):
    """Verify Risk 1: Multi-parent parcel merger and split transitions with constraints."""
    p1 = await create_test_property(db_session, survey_no="201", subdiv="0")
    p2 = await create_test_property(db_session, survey_no="202", subdiv="0")
    p_merged = await create_test_property(db_session, survey_no="201-202", subdiv="0")

    # Amalgamate p1 and p2 into p_merged (multi-parent merger)
    trans1 = PropertyLineageTransition(
        parent_property_id=p1.id,
        child_property_id=p_merged.id,
        transition_type="MERGER_AMALGAMATION",
        order_reference_number="REV/RDO/2026/01",
        effective_date=date(2026, 1, 1),
    )
    trans2 = PropertyLineageTransition(
        parent_property_id=p2.id,
        child_property_id=p_merged.id,
        transition_type="MERGER_AMALGAMATION",
        order_reference_number="REV/RDO/2026/01",
        effective_date=date(2026, 1, 1),
    )
    db_session.add_all([trans1, trans2])
    await db_session.flush()

    await db_session.refresh(p_merged, ["parent_lineage_transitions"])
    assert len(p_merged.parent_lineage_transitions) == 2
    parent_ids = {t.parent_property_id for t in p_merged.parent_lineage_transitions}
    assert parent_ids == {p1.id, p2.id}

    # Verify self-parent check constraint: parent cannot be child
    invalid_trans = PropertyLineageTransition(
        parent_property_id=p1.id,
        child_property_id=p1.id,
        transition_type="SUBDIVISION_SPLIT",
    )
    db_session.add(invalid_trans)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_canonical_party_matching_provenance_and_merge_audit(db_session):
    """Verify Risk 2: Match provenance, approval audit, and canonical party merge lifecycle."""
    officer = await create_test_user(db_session, username="adjudicator_m2")
    uploader = await create_test_user(db_session, username="uploader_canon")
    doc = await create_test_document(db_session, uploader)

    cp1 = CanonicalParty(
        canonical_name="Ramasamy Murugan Gounder",
        entity_type="INDIVIDUAL",
        pan_masked="ABCDE1234F",
    )
    cp2 = CanonicalParty(
        canonical_name="M. Ramasamy",
        entity_type="INDIVIDUAL",
        pan_masked="ABCDE1234F",
    )
    db_session.add_all([cp1, cp2])
    await db_session.flush()

    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="4444/2026",
        sro_name="Pollachi",
        execution_date=date(2026, 2, 1),
    )
    db_session.add(inst)
    await db_session.flush()

    # Link instrument party with match provenance and human review audit
    party = InstrumentParty(
        legal_instrument_id=inst.id,
        canonical_party_id=cp1.id,
        party_role="VENDOR",
        party_order=1,
        full_name="Ramasamy s/o Murugan",
        canonical_match_status="CONFIRMED",
        canonical_match_basis="GOVERNMENT_ID_MATCH",
        canonical_confidence_score=Decimal("0.98"),
        canonical_reviewed_by_user_id=officer.id,
        canonical_reviewed_at=datetime.now(timezone.utc),
        canonical_review_notes="Verified against PAN and patta father name match.",
    )
    db_session.add(party)
    await db_session.flush()

    await db_session.refresh(party, ["canonical_reviewer", "canonical_party"])
    assert party.canonical_match_status == "CONFIRMED"
    assert party.canonical_confidence_score == Decimal("0.98")
    assert party.canonical_reviewer.username == "adjudicator_m2"

    # Merge cp2 into cp1 with audit record
    merge_audit = CanonicalPartyMerge(
        surviving_party_id=cp1.id,
        absorbed_party_id=cp2.id,
        merger_reason="Identical PAN and landholding recitals in SRO records",
        evidence_summary="Verified PAN ABCDE1234F in Doc 4444/2026",
        status="APPROVED",
        proposed_by_user_id=officer.id,
        approved_by_user_id=officer.id,
        approved_at=datetime.now(timezone.utc),
    )
    db_session.add(merge_audit)
    await db_session.flush()

    await db_session.refresh(cp1, ["merges_as_survivor"])
    assert len(cp1.merges_as_survivor) == 1
    assert cp1.merges_as_survivor[0].status == "APPROVED"

    # Check constraint: cannot merge a party into itself
    invalid_merge = CanonicalPartyMerge(
        surviving_party_id=cp1.id,
        absorbed_party_id=cp1.id,
        merger_reason="Self merge test",
        evidence_summary="Invalid",
    )
    db_session.add(invalid_merge)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_multi_property_mortgage_financial_consistency_and_parcel_releases(db_session):
    """Verify Risk 3: Financial consistency constraints and multi-property parcel release tracking."""
    uploader = await create_test_user(db_session, username="uploader_mort")
    doc = await create_test_document(db_session, uploader)
    prop_a = await create_test_property(db_session, survey_no="301", subdiv="1")
    prop_b = await create_test_property(db_session, survey_no="302", subdiv="1")

    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="MORTGAGE_DEED",
        document_number="5555/2026",
        sro_name="Tambaram",
        execution_date=date(2026, 3, 1),
    )
    db_session.add(inst)
    await db_session.flush()

    tx = RecordedTransaction(
        property_id=prop_a.id,
        legal_instrument_id=inst.id,
        transaction_type="MORTGAGE_CREATION",
        transaction_date=date(2026, 3, 1),
        primary_executant_ids=[uuid.uuid4().hex],
        primary_claimant_ids=[uuid.uuid4().hex],
    )
    db_session.add(tx)
    await db_session.flush()

    # Constraint Check 1: Released amount cannot exceed encumbered amount
    invalid_enc1 = EncumbranceRecord(
        property_id=prop_a.id,
        ec_source_document_id=doc.id,
        ec_type="FORM_15",
        search_period_start=date(2000, 1, 1),
        search_period_end=date(2026, 1, 1),
        originating_transaction_id=tx.id,
        charge_nature="MORTGAGE_SIMPLE",
        charge_status="PARTIALLY_DISCHARGED",
        claimant_name="Bank of Baroda",
        encumbered_amount=Decimal("1000000.00"),
        released_amount=Decimal("1500000.00"),  # > encumbered
        remaining_amount=Decimal("0.00"),
    )
    db_session.add(invalid_enc1)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # Constraint Check 2: Encumbered amount must equal released + remaining balance
    # Re-fetch required dependencies after rollback
    uploader = await create_test_user(db_session, username="uploader_mort2")
    doc = await create_test_document(db_session, uploader)
    prop_a = await create_test_property(db_session, survey_no="303", subdiv="1")
    prop_b = await create_test_property(db_session, survey_no="304", subdiv="1")
    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="MORTGAGE_DEED",
        document_number="5556/2026",
        sro_name="Tambaram",
        execution_date=date(2026, 3, 1),
    )
    db_session.add(inst)
    await db_session.flush()
    tx = RecordedTransaction(
        property_id=prop_a.id,
        legal_instrument_id=inst.id,
        transaction_type="MORTGAGE_CREATION",
        transaction_date=date(2026, 3, 1),
        primary_executant_ids=[uuid.uuid4().hex],
        primary_claimant_ids=[uuid.uuid4().hex],
    )
    db_session.add(tx)
    await db_session.flush()

    invalid_enc2 = EncumbranceRecord(
        property_id=prop_a.id,
        ec_source_document_id=doc.id,
        ec_type="FORM_15",
        search_period_start=date(2000, 1, 1),
        search_period_end=date(2026, 1, 1),
        originating_transaction_id=tx.id,
        charge_nature="MORTGAGE_SIMPLE",
        charge_status="PARTIALLY_DISCHARGED",
        claimant_name="Bank of Baroda",
        encumbered_amount=Decimal("1000000.00"),
        released_amount=Decimal("300000.00"),
        remaining_amount=Decimal("600000.00"),  # 300k + 600k != 1M
    )
    db_session.add(invalid_enc2)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # Valid Multi-Property Mortgage with Partial Parcel Release
    uploader = await create_test_user(db_session, username="uploader_mort3")
    doc = await create_test_document(db_session, uploader)
    prop_a = await create_test_property(db_session, survey_no="305", subdiv="1")
    prop_b = await create_test_property(db_session, survey_no="306", subdiv="1")
    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="MORTGAGE_DEED",
        document_number="5557/2026",
        sro_name="Tambaram",
        execution_date=date(2026, 3, 1),
    )
    db_session.add(inst)
    await db_session.flush()
    tx = RecordedTransaction(
        property_id=prop_a.id,
        legal_instrument_id=inst.id,
        transaction_type="MORTGAGE_CREATION",
        transaction_date=date(2026, 3, 1),
        primary_executant_ids=[uuid.uuid4().hex],
        primary_claimant_ids=[uuid.uuid4().hex],
    )
    db_session.add(tx)
    await db_session.flush()

    valid_enc = EncumbranceRecord(
        ec_source_document_id=doc.id,
        ec_type="FORM_15",
        search_period_start=date(2000, 1, 1),
        search_period_end=date(2026, 1, 1),
        originating_transaction_id=tx.id,
        charge_nature="MORTGAGE_SIMPLE",
        charge_status="PARTIALLY_DISCHARGED",
        claimant_name="State Bank of India",
        encumbered_amount=Decimal("5000000.00"),
        released_amount=Decimal("2000000.00"),
        remaining_amount=Decimal("3000000.00"),
    )
    db_session.add(valid_enc)
    await db_session.flush()

    # Prop A is released from mortgage; Prop B remains encumbered
    ep_a = EncumbranceProperty(
        encumbrance_record_id=valid_enc.id,
        property_id=prop_a.id,
        parcel_charge_status="RELEASED",
        allocated_amount=Decimal("2000000.00"),
        release_date=date(2026, 4, 1),
    )
    ep_b = EncumbranceProperty(
        encumbrance_record_id=valid_enc.id,
        property_id=prop_b.id,
        parcel_charge_status="ENCUMBERED",
        allocated_amount=Decimal("3000000.00"),
    )
    db_session.add_all([ep_a, ep_b])
    await db_session.flush()

    await db_session.refresh(valid_enc, ["encumbrance_properties"])
    assert len(valid_enc.encumbrance_properties) == 2
    status_map = {ep.property_id: ep.parcel_charge_status for ep in valid_enc.encumbrance_properties}
    assert status_map[prop_a.id] == "RELEASED"
    assert status_map[prop_b.id] == "ENCUMBERED"


@pytest.mark.asyncio
async def test_lineage_relationship_evidence_retention_and_edge_concurrency(db_session):
    """Verify Risk 4: ON DELETE RESTRICT on lineage relationships and edge concurrency uniqueness."""
    uploader = await create_test_user(db_session, username="uploader_lin_ret")
    doc = await create_test_document(db_session, uploader)
    prop = await create_test_property(db_session, survey_no="401", subdiv="1")

    inst = LegalInstrument(
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="6666/2026",
        sro_name="Tambaram",
        execution_date=date(2026, 1, 1),
    )
    db_session.add(inst)
    await db_session.flush()

    p_vendor = InstrumentParty(
        legal_instrument_id=inst.id,
        party_role="VENDOR",
        full_name="Vendor A",
    )
    p_vendee = InstrumentParty(
        legal_instrument_id=inst.id,
        party_role="VENDEE",
        full_name="Vendee B",
    )
    db_session.add_all([p_vendor, p_vendee])
    await db_session.flush()

    tx = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=date(2026, 1, 1),
        primary_executant_ids=[p_vendor.id.hex],
        primary_claimant_ids=[p_vendee.id.hex],
    )
    db_session.add(tx)
    await db_session.flush()

    rel = LineageRelationship(
        property_id=prop.id,
        source_party_id=p_vendor.id,
        target_party_id=p_vendee.id,
        transaction_id=tx.id,
        relationship_type="TITLE_TRANSFER",
        hypothesis_status="PROPOSED",
        interpretation_branch_id="MAIN",
        confidence_score=Decimal("1.00"),
    )
    db_session.add(rel)
    await db_session.flush()

    # Concurrency Test: Duplicate identical relationship edge must be rejected
    dup_rel = LineageRelationship(
        property_id=prop.id,
        source_party_id=p_vendor.id,
        target_party_id=p_vendee.id,
        transaction_id=tx.id,
        relationship_type="TITLE_TRANSFER",
        interpretation_branch_id="MAIN",
        confidence_score=Decimal("1.00"),
    )
    db_session.add(dup_rel)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # Re-verify ON DELETE RESTRICT on property: deleting property referenced by lineage must be BLOCKED
    uploader = await create_test_user(db_session, username="uploader_lin_del")
    doc = await create_test_document(db_session, uploader)
    prop2 = await create_test_property(db_session, survey_no="402", subdiv="1")
    inst2 = LegalInstrument(
        document_id=doc.id,
        instrument_type="SALE_DEED",
        document_number="6667/2026",
        sro_name="Tambaram",
        execution_date=date(2026, 1, 1),
    )
    db_session.add(inst2)
    await db_session.flush()
    p_v1 = InstrumentParty(legal_instrument_id=inst2.id, party_role="VENDOR", full_name="V1")
    p_v2 = InstrumentParty(legal_instrument_id=inst2.id, party_role="VENDEE", full_name="V2")
    db_session.add_all([p_v1, p_v2])
    await db_session.flush()
    tx2 = RecordedTransaction(
        property_id=prop2.id,
        legal_instrument_id=inst2.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=date(2026, 1, 1),
        primary_executant_ids=[p_v1.id.hex],
        primary_claimant_ids=[p_v2.id.hex],
    )
    db_session.add(tx2)
    await db_session.flush()
    rel2 = LineageRelationship(
        property_id=prop2.id,
        source_party_id=p_v1.id,
        target_party_id=p_v2.id,
        transaction_id=tx2.id,
        relationship_type="TITLE_TRANSFER",
    )
    db_session.add(rel2)
    await db_session.flush()

    # Attempt delete prop2 -> Must raise IntegrityError due to RESTRICT
    await db_session.delete(prop2)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


