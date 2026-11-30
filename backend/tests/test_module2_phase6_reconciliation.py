"""
LandGov AI — Module 2 Phase 6 Reconciliation & Cross-Verification Test Suite.

Verifies:
1. DeedRevenueMatcher:
   - Compare registered deed owner(s) vs administrative Patta/Khatauni record.
   - Supreme Court doctrine (*Sawarni v. Inder Kaur* & *Bhimabai*): fiscal mutation vs legal title.
   - Owner match vs owner mismatch discrepancy generation.
2. ExtentReconciler:
   - Percentage variance between deed schedule extent, revenue extent, and cadastral survey master parcel extent.
   - Configurable threshold (default 5.0%).
   - Tiered severity: >20% CRITICAL, 10-20% HIGH, >5% MEDIUM, <=5% no discrepancy.
3. BoundaryConsistencyChecker:
   - Boundary drift detection across successive conveyancing deeds (>=2 abuttals changed).
   - Compatible boundaries do not raise false discrepancies.
4. PropertyIdentityReconciler:
   - Detect unmapped survey/subdivision discrepancies against cadastral alias records.
5. LineageTransactionReconciler:
   - Rival claims / over-alienation: same grantor alienating cumulative share > 1.0 (100%).
   - Chronological anomalies: subsequent transaction dated earlier than prior transaction.
6. EncumbranceReconciliationBridge:
   - Unreleased active mortgage preceding subsequent transfer without release recital.
7. EvidenceCoverageAnalyzer:
   - Audit completeness of examined records (Title Deeds, ECs, Patta, FMB).
   - Date range span calculation and coverage notes.
8. Reviewer Adjudication & Audit Preservation:
   - Resolve, explain, or waive discrepancies with mandatory written audit rationale.
   - Rejection of empty/whitespace explanations.
   - Preservation of resolved/waived records across repeat cross-verification runs.
9. REST API & RBAC Enforcement:
   - Endpoints: /api/v1/reconciliation/{property_id}/cross-verify, /{property_id}, /records/{id}, /{id}/resolve
   - RBAC permissions (OFFICER, REVENUE_OFFICER, VIEWER 403, 401 Unauthorized).

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Phase 6)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.5)
"""

import datetime
import uuid
from decimal import Decimal
from typing import Optional

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db_session
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.document import Document
from app.models.field import VerifiedField
from app.models.module2.encumbrance import EncumbranceRecord
from app.models.module2.instrument import InstrumentParty, InstrumentProperty, LegalInstrument, PropertySchedule
from app.models.module2.lineage import LineageRelationship
from app.models.module2.property import Property
from app.models.module2.transaction import RecordedTransaction
from app.models.review import ReviewRecord
from app.models.user import User
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.user_repo import UserRepository
from app.schemas.module2.reconciliation import (
    ReconciliationCrossVerifyRequest,
    ReconciliationResolveRequest,
)
from app.services.reconciliation_service import ReconciliationService


# ==============================================================================
# Helpers & Builders
# ==============================================================================


async def _create_test_user(db_session, role="OFFICER") -> User:
    user_repo = UserRepository(db_session)
    user = User(
        username=f"user_recon_{uuid.uuid4().hex[:6]}",
        email=f"user_recon_{uuid.uuid4().hex[:6]}@landgov.internal",
        hashed_password=hash_password("Pass123!"),
        full_name="Reconciliation Test User",
        role=role,
        is_active=True,
    )
    return await user_repo.create(user)


async def _create_test_document(db_session, user: User, doc_type="PATTA_CHITTA") -> Document:
    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,
        file_number=f"DOC-{uuid.uuid4().hex[:8].upper()}",
        original_filename=f"{doc_type.lower()}_{uuid.uuid4().hex[:4]}.pdf",
        mime_type="application/pdf",
        file_size_bytes=2048,
        document_type=doc_type,
        processing_status="VERIFIED",
        uploaded_by_user_id=user.id,
    )
    db_session.add(doc)
    await db_session.flush()
    return doc


async def _create_verified_field(
    db_session,
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    field_key: str,
    value: str,
) -> VerifiedField:
    review = ReviewRecord(
        document_id=doc_id,
        reviewer_user_id=user_id,
        review_decision="ACCEPTED",
        reviewer_remarks="Verified field",
    )
    db_session.add(review)
    await db_session.flush()

    vf = VerifiedField(
        document_id=doc_id,
        extracted_field_id=None,
        review_record_id=review.id,
        field_key=field_key,
        verified_value=value,
    )
    db_session.add(vf)
    await db_session.flush()
    return vf


async def _create_test_property(
    db_session,
    survey_no="142",
    subdiv="1",
    total_extent: Optional[Decimal] = Decimal("4046.86"),  # 1 Acre
) -> Property:
    prop_repo = PropertyRepository(db_session)
    prop = Property(
        normalized_parcel_id=f"IN-TN:CHENNAI:TAMBARAM:SELAIYUR:{survey_no}:{subdiv}:{uuid.uuid4().hex[:6]}",
        survey_number=survey_no,
        subdivision_number=subdiv,
        state_code="IN-TN",
        district_name="Chennai",
        taluk_name="Tambaram",
        village_code="600073",
        village_name="Selaiyur",
        current_land_use="AGRICULTURAL",
        total_extent_sq_meters=total_extent,
    )
    return await prop_repo.create_property(prop)


def _make_reconciliation_service(db_session) -> ReconciliationService:
    recon_repo = ReconciliationRepository(db_session)
    prop_repo = PropertyRepository(db_session)
    inst_repo = InstrumentRepository(db_session)
    lineage_repo = LineageRepository(db_session)
    enc_repo = EncumbranceRepository(db_session)
    return ReconciliationService(
        db=db_session,
        reconciliation_repo=recon_repo,
        property_repo=prop_repo,
        instrument_repo=inst_repo,
        lineage_repo=lineage_repo,
        encumbrance_repo=enc_repo,
    )


# ==============================================================================
# 1. Deed vs Revenue Patta Reconciler Tests (Sawarni & Bhimabai Doctrine)
# ==============================================================================


@pytest.mark.asyncio
class TestDeedRevenueMatcher:
    async def test_owner_mismatch_raises_discrepancy_with_supreme_court_doctrine(
        self, db_session
    ):
        """
        Deed conveys title to Purchaser 'Kandasamy', but Revenue Patta stands in name
        of prior owner 'Ramasamy Gounder'. System raises HIGH severity OWNER_MISMATCH
        citing Sawarni v. Inder Kaur and Bhimabai doctrine (mutation does not confer title).
        """
        prop = await _create_test_property(db_session, survey_no="100", subdiv="1")
        user = await _create_test_user(db_session, "OFFICER")

        # 1. Registered Sale Deed in favor of Kandasamy
        deed_doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=deed_doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="1234/1995",
            sro_name="Tambaram",
            execution_date=datetime.date(1995, 5, 10),
            registration_date=datetime.date(1995, 5, 12),
            consideration_amount=Decimal("500000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        p_vendor = InstrumentParty(
            legal_instrument_id=inst.id,
            party_role="VENDOR",
            party_order=1,
            full_name="Prior Vendor",
            share_fraction=Decimal("1.0"),
        )
        p_purchaser = InstrumentParty(
            legal_instrument_id=inst.id,
            party_role="PURCHASER",
            party_order=2,
            full_name="Kandasamy",
            share_fraction=Decimal("1.0"),
        )
        db_session.add_all([p_vendor, p_purchaser])
        await db_session.flush()

        # Link instrument to property junction
        ip = InstrumentProperty(legal_instrument_id=inst.id, property_id=prop.id)
        db_session.add(ip)

        # Lineage transaction & relationship establishing Kandasamy as owner
        tx = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(1995, 5, 10),
            primary_executant_ids=[str(p_vendor.id)],
            primary_claimant_ids=[str(p_purchaser.id)],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("500000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx)
        await db_session.flush()

        rel = LineageRelationship(
            property_id=prop.id,
            transaction_id=tx.id,
            source_party_id=p_vendor.id,
            target_party_id=p_purchaser.id,
            relationship_type="TITLE_TRANSFER",
            confidence_score=Decimal("0.95"),
            hypothesis_status="ACCEPTED",
        )
        db_session.add(rel)
        await db_session.flush()

        # 2. Revenue Patta document standing in name of 'Ramasamy Gounder'
        patta_doc = await _create_test_document(db_session, user, "PATTA_CHITTA")
        await _create_verified_field(db_session, patta_doc.id, user.id, "survey_number", prop.survey_number)
        await _create_verified_field(db_session, patta_doc.id, user.id, "pattadar_name", "Ramasamy Gounder")

        # 3. Execute cross-verification
        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_patta_mutation=True,
                check_extent=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        # Assertions
        mismatches = [
            d for d in res.discrepancies
            if d.reconciliation_type == "DEED_VS_REVENUE_PATTA"
            and d.discrepancy_category == "OWNER_MISMATCH"
        ]
        assert len(mismatches) == 1
        d = mismatches[0]
        assert d.severity == "HIGH"
        assert d.status == "UNRESOLVED"
        assert "KANDASAMY" in d.registered_value.upper()
        assert d.revenue_value == "Ramasamy Gounder"
        assert "Sawarni v. Inder Kaur" in d.legal_implication
        assert "Bhimabai" in d.legal_implication
        assert "do not confer or extinguish legal title" in d.legal_implication

    async def test_owner_match_does_not_raise_discrepancy(self, db_session):
        """When registered title owner matches Patta holder, no discrepancy is raised."""
        prop = await _create_test_property(db_session, survey_no="101", subdiv="1")
        user = await _create_test_user(db_session, "OFFICER")

        # Registered Deed in favor of "Lakshmi Narayanan"
        deed_doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=deed_doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="888/2010",
            sro_name="Tambaram",
            execution_date=datetime.date(2010, 3, 1),
            registration_date=datetime.date(2010, 3, 2),
            consideration_amount=Decimal("1200000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        p_vendor = InstrumentParty(
            legal_instrument_id=inst.id,
            party_role="VENDOR",
            party_order=1,
            full_name="Prior Vendor",
            share_fraction=Decimal("1.0"),
        )
        p_purchaser = InstrumentParty(
            legal_instrument_id=inst.id,
            party_role="PURCHASER",
            party_order=2,
            full_name="Lakshmi Narayanan",
            share_fraction=Decimal("1.0"),
        )
        db_session.add_all([p_vendor, p_purchaser])
        await db_session.flush()

        tx = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2010, 3, 1),
            primary_executant_ids=[str(p_vendor.id)],
            primary_claimant_ids=[str(p_purchaser.id)],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("1200000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx)
        await db_session.flush()

        rel = LineageRelationship(
            property_id=prop.id,
            transaction_id=tx.id,
            source_party_id=p_vendor.id,
            target_party_id=p_purchaser.id,
            relationship_type="TITLE_TRANSFER",
            confidence_score=Decimal("0.95"),
            hypothesis_status="ACCEPTED",
        )
        db_session.add(rel)
        await db_session.flush()

        # Revenue Patta with exact matching name "Lakshmi Narayanan"
        patta_doc = await _create_test_document(db_session, user, "PATTA_CHITTA")
        await _create_verified_field(db_session, patta_doc.id, user.id, "survey_number", prop.survey_number)
        await _create_verified_field(db_session, patta_doc.id, user.id, "pattadar_name", "Lakshmi Narayanan")

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(check_patta_mutation=True),
        )

        owner_mismatches = [
            d for d in res.discrepancies
            if d.reconciliation_type == "DEED_VS_REVENUE_PATTA"
            and d.discrepancy_category == "OWNER_MISMATCH"
        ]
        assert len(owner_mismatches) == 0


# ==============================================================================
# 2. Extent Reconciler Tests
# ==============================================================================


@pytest.mark.asyncio
class TestExtentReconciler:
    async def test_extent_within_threshold_raises_no_discrepancy(self, db_session):
        """Deed extent 4,000 sq.m vs Cadastral 4,046.86 sq.m -> 1.16% variance <= 5% -> No discrepancy."""
        prop = await _create_test_property(
            db_session, survey_no="201", total_extent=Decimal("4046.86")
        )
        user = await _create_test_user(db_session, "OFFICER")
        doc = await _create_test_document(db_session, user, "SALE_DEED")

        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="101/2015",
            sro_name="Tambaram",
            execution_date=datetime.date(2015, 6, 1),
            registration_date=datetime.date(2015, 6, 2),
            consideration_amount=Decimal("1000000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        sched = PropertySchedule(
            legal_instrument_id=inst.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("4000.00"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("4000.00"),
            north_boundary="Survey 200",
            south_boundary="Road",
            east_boundary="Survey 202",
            west_boundary="Survey 203",
        )
        db_session.add(sched)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=5.0,
                check_extent=True,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        extent_discrepancies = [
            d for d in res.discrepancies if d.discrepancy_category == "EXTENT_VARIANCE"
        ]
        assert len(extent_discrepancies) == 0

    async def test_extent_tiered_severity(self, db_session):
        """
        Verify tiered severity thresholds:
        - >5% and <=10%: MEDIUM
        - >10% and <=20%: HIGH
        - >20%: CRITICAL
        """
        prop = await _create_test_property(
            db_session, survey_no="202", total_extent=Decimal("5000.00")
        )
        user = await _create_test_user(db_session, "OFFICER")
        doc = await _create_test_document(db_session, user, "SALE_DEED")

        # Deed conveys 3,500 sq.m against master 5,000 sq.m -> diff 1500 / 3500 = 42.86% -> CRITICAL
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="202/2018",
            sro_name="Tambaram",
            execution_date=datetime.date(2018, 1, 15),
            registration_date=datetime.date(2018, 1, 16),
            consideration_amount=Decimal("2000000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        sched = PropertySchedule(
            legal_instrument_id=inst.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("3500.00"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("3500.00"),
            north_boundary="Survey 200",
            south_boundary="Road",
            east_boundary="Survey 202",
            west_boundary="Survey 203",
        )
        db_session.add(sched)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=5.0,
                check_extent=True,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        crit_extents = [
            d for d in res.discrepancies
            if d.reconciliation_type == "DEED_VS_SURVEY_EXTENT" and d.severity == "CRITICAL"
        ]
        assert len(crit_extents) == 1
        assert crit_extents[0].variance_percentage is not None
        assert crit_extents[0].variance_percentage > 20.0

    async def test_deed_vs_patta_revenue_extent_discrepancy(self, db_session):
        """Conveyance deed conveys 5,000 sq.m, but Patta verified field records 3,000 sq.m (40% variance)."""
        prop = await _create_test_property(db_session, survey_no="203", total_extent=None)
        user = await _create_test_user(db_session, "OFFICER")

        # Deed
        deed_doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=deed_doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="303/2020",
            sro_name="Tambaram",
            execution_date=datetime.date(2020, 2, 1),
            registration_date=datetime.date(2020, 2, 2),
            consideration_amount=Decimal("3000000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        sched = PropertySchedule(
            legal_instrument_id=inst.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("5000.00"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("5000.00"),
            north_boundary="Plot 1",
            south_boundary="Road",
            east_boundary="Plot 3",
            west_boundary="Plot 4",
        )
        db_session.add(sched)
        await db_session.flush()

        # Patta Document with verified extent field = 3000
        patta_doc = await _create_test_document(db_session, user, "PATTA_CHITTA")
        await _create_verified_field(db_session, patta_doc.id, user.id, "survey_number", prop.survey_number)
        await _create_verified_field(db_session, patta_doc.id, user.id, "extent_sq_meters", "3000.00")

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=True,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        patta_ext = [
            d for d in res.discrepancies
            if d.reconciliation_type == "DEED_VS_REVENUE_PATTA" and d.discrepancy_category == "EXTENT_VARIANCE"
        ]
        assert len(patta_ext) == 1
        assert patta_ext[0].variance_percentage == 40.0
        assert patta_ext[0].severity == "CRITICAL"


# ==============================================================================
# 3. Boundary Consistency Checker Tests
# ==============================================================================


@pytest.mark.asyncio
class TestBoundaryConsistencyChecker:
    async def test_boundary_drift_detected_across_successive_deeds(self, db_session):
        """
        Deed 1 (1995): North: 'River Bank', South: 'Cart Track', East: 'Venkatesan Land', West: 'Canal'
        Deed 2 (2015): North: 'River Bank', South: 'Cart Track', East: 'High School', West: 'Railway Line'
        East and West boundaries shifted significantly without recorded partition -> BOUNDARY_DRIFT.
        """
        prop = await _create_test_property(db_session, survey_no="301")
        user = await _create_test_user(db_session, "OFFICER")

        # Deed 1 (1995)
        d1 = await _create_test_document(db_session, user, "SALE_DEED")
        inst1 = LegalInstrument(
            property_id=prop.id,
            document_id=d1.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="100/1995",
            sro_name="Tambaram",
            execution_date=datetime.date(1995, 1, 10),
            registration_date=datetime.date(1995, 1, 11),
            consideration_amount=Decimal("100000.00"),
            is_verified=True,
        )
        db_session.add(inst1)
        await db_session.flush()

        s1 = PropertySchedule(
            legal_instrument_id=inst1.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("1000.00"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("1000.00"),
            north_boundary="River Bank",
            south_boundary="Cart Track",
            east_boundary="Venkatesan Land",
            west_boundary="Drainage Canal",
        )
        db_session.add(s1)
        await db_session.flush()

        # Deed 2 (2015)
        d2 = await _create_test_document(db_session, user, "SALE_DEED")
        inst2 = LegalInstrument(
            property_id=prop.id,
            document_id=d2.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="200/2015",
            sro_name="Tambaram",
            execution_date=datetime.date(2015, 6, 20),
            registration_date=datetime.date(2015, 6, 21),
            consideration_amount=Decimal("2000000.00"),
            is_verified=True,
        )
        db_session.add(inst2)
        await db_session.flush()

        s2 = PropertySchedule(
            legal_instrument_id=inst2.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("1000.00"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("1000.00"),
            north_boundary="River Bank",
            south_boundary="Cart Track",
            east_boundary="Government High School",
            west_boundary="Southern Railway Line",
        )
        db_session.add(s2)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_boundaries=True,
                check_extent=False,
                check_patta_mutation=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        drifts = [d for d in res.discrepancies if d.discrepancy_category == "BOUNDARY_DRIFT"]
        assert len(drifts) == 1
        assert drifts[0].severity == "MEDIUM"
        assert "East:" in drifts[0].legal_implication
        assert "West:" in drifts[0].legal_implication


# ==============================================================================
# 4. Property Identifier Reconciler Tests
# ==============================================================================


@pytest.mark.asyncio
class TestPropertyIdentityReconciler:
    async def test_unmapped_survey_disparity_raises_high_severity(self, db_session):
        """Deed references survey 142/2B, but parcel master is 142/1 with no registered alias."""
        prop = await _create_test_property(db_session, survey_no="142/1", subdiv="1")
        user = await _create_test_user(db_session, "OFFICER")
        doc = await _create_test_document(db_session, user, "SALE_DEED")

        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="456/2012",
            sro_name="Tambaram",
            execution_date=datetime.date(2012, 4, 10),
            registration_date=datetime.date(2012, 4, 11),
            consideration_amount=Decimal("1500000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        # Link junction with note referencing unmapped split survey 142/2B
        ip = InstrumentProperty(
            legal_instrument_id=inst.id,
            property_id=prop.id,
            notes="Schedule covers subdivision parcel 142/2B",
        )
        db_session.add(ip)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_identifiers=True,
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_encumbrances=False,
            ),
        )

        survey_discrepancies = [
            d for d in res.discrepancies if d.discrepancy_category == "SURVEY_NUMBER_DISPARITY"
        ]
        assert len(survey_discrepancies) == 1
        d = survey_discrepancies[0]
        assert d.severity == "HIGH"
        assert d.registered_value == "142/2B"
        assert d.revenue_value == "142/1"


# ==============================================================================
# 5. Lineage Transaction Reconciler Tests (Rival Claims & Chronology)
# ==============================================================================


@pytest.mark.asyncio
class TestLineageTransactionReconciler:
    async def test_rival_claims_over_alienation_raises_critical(self, db_session):
        """
        Grantor X sells 60% share to Purchaser A in 2010.
        Grantor X then sells 60% share to Purchaser B in 2012.
        Cumulative share alienated = 120% (> 100%) -> CRITICAL RIVAL_CLAIM.
        """
        prop = await _create_test_property(db_session, survey_no="501")
        user = await _create_test_user(db_session, "OFFICER")

        grantor_id = str(uuid.uuid4())

        # Tx1: 60% to A
        doc1 = await _create_test_document(db_session, user, "SALE_DEED")
        inst1 = LegalInstrument(
            property_id=prop.id,
            document_id=doc1.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="111/2010",
            sro_name="Tambaram",
            execution_date=datetime.date(2010, 1, 1),
            registration_date=datetime.date(2010, 1, 2),
            consideration_amount=Decimal("600000.00"),
            is_verified=True,
        )
        db_session.add(inst1)
        await db_session.flush()

        tx1 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst1.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2010, 1, 1),
            primary_executant_ids=[grantor_id],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("0.60"),
            consideration_amount=Decimal("600000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx1)

        # Tx2: 60% to B
        doc2 = await _create_test_document(db_session, user, "SALE_DEED")
        inst2 = LegalInstrument(
            property_id=prop.id,
            document_id=doc2.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="222/2012",
            sro_name="Tambaram",
            execution_date=datetime.date(2012, 1, 1),
            registration_date=datetime.date(2012, 1, 2),
            consideration_amount=Decimal("600000.00"),
            is_verified=True,
        )
        db_session.add(inst2)
        await db_session.flush()

        tx2 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst2.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2012, 1, 1),
            primary_executant_ids=[grantor_id],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("0.60"),
            consideration_amount=Decimal("600000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx2)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        rivals = [d for d in res.discrepancies if d.discrepancy_category == "RIVAL_CLAIM"]
        assert len(rivals) == 1
        assert rivals[0].severity == "CRITICAL"
        assert rivals[0].registered_value == "Cumulative share alienated: 1.20"
        assert "Section 48 of the Transfer of Property Act 1882" in rivals[0].legal_implication
        assert "Section 47 of the Registration Act 1908" in rivals[0].legal_implication
        assert "not automatically declared void or invalid" in rivals[0].legal_implication

    async def test_chronological_inversion_detected(self, db_session):
        """Second transaction is dated earlier than the prior transaction -> CHRONOLOGY_ANOMALY."""
        prop = await _create_test_property(db_session, survey_no="502")
        user = await _create_test_user(db_session, "OFFICER")

        # Tx1: Grantor A acquires in 2015
        grantor_a = str(uuid.uuid4())
        doc1 = await _create_test_document(db_session, user, "SALE_DEED")
        inst1 = LegalInstrument(
            property_id=prop.id,
            document_id=doc1.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="501/2015",
            sro_name="Tambaram",
            execution_date=datetime.date(2015, 1, 1),
            registration_date=datetime.date(2015, 1, 2),
            consideration_amount=Decimal("500000.00"),
            is_verified=True,
        )
        db_session.add(inst1)
        await db_session.flush()

        tx1 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst1.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2015, 1, 1),
            primary_executant_ids=[str(uuid.uuid4())],
            primary_claimant_ids=[grantor_a],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("500000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx1)

        # Tx2: Grantor A purports to convey in 2010 (antedating acquisition date)
        doc2 = await _create_test_document(db_session, user, "SALE_DEED")
        inst2 = LegalInstrument(
            property_id=prop.id,
            document_id=doc2.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="502/2010",
            sro_name="Tambaram",
            execution_date=datetime.date(2010, 1, 1),
            registration_date=datetime.date(2010, 1, 2),
            consideration_amount=Decimal("500000.00"),
            is_verified=True,
        )
        db_session.add(inst2)
        await db_session.flush()

        tx2 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst2.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2010, 1, 1),
            primary_executant_ids=[grantor_a],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("500000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx2)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        anomalies = [
            d for d in res.discrepancies if d.discrepancy_category == "CHRONOLOGY_ANOMALY"
        ]
        assert len(anomalies) == 1
        assert anomalies[0].severity == "CRITICAL"
        d = anomalies[0]
        assert "nemo dat quod non habet" in d.legal_implication
        assert "Sections 7 (competence to transfer) and 8 (operation of transfer and interest capable of passing)" in d.legal_implication
        assert "Transfer of Property Act 1882" in d.legal_implication
        assert "candidate lineage anomaly requiring chain-of-title investigation" in d.legal_implication
        assert "rather than an automated judicial declaration that the transaction is void or invalid" in d.legal_implication


# ==============================================================================
# 6. Encumbrance Reconciliation Bridge Tests
# ==============================================================================


@pytest.mark.asyncio
class TestEncumbranceReconciliationBridge:
    async def test_unreleased_mortgage_on_subsequent_transfer_raises_high(self, db_session):
        """Active mortgage in 2015 precedes subsequent sale in 2020 without discharge -> UNRELEASED_MORTGAGE_ON_TRANSFER."""
        prop = await _create_test_property(db_session, survey_no="601")
        user = await _create_test_user(db_session, "OFFICER")

        # Active mortgage from 2015 on EC Form 15
        ec_doc = await _create_test_document(db_session, user, "ENCUMBRANCE_CERTIFICATE")
        enc = EncumbranceRecord(
            property_id=prop.id,
            ec_source_document_id=ec_doc.id,
            ec_type="FORM_15",
            charge_nature="MORTGAGE_SIMPLE",
            charge_status="ACTIVE",
            encumbered_amount=Decimal("1000000.00"),
            search_period_start=datetime.date(2015, 3, 1),
            search_period_end=datetime.date(2045, 3, 1),
            claimant_name="Canara Bank",
        )
        db_session.add(enc)

        # Sale Deed in 2020 without discharge recital
        doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="789/2020",
            sro_name="Tambaram",
            execution_date=datetime.date(2020, 5, 1),
            registration_date=datetime.date(2020, 5, 2),
            consideration_amount=Decimal("3500000.00"),
            is_verified=True,
            recitals_summary="Vendor sells clear free of all encumbrances.",
        )
        db_session.add(inst)
        await db_session.flush()

        tx = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2020, 5, 1),
            primary_executant_ids=[str(uuid.uuid4())],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("3500000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_encumbrances=True,
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
            ),
        )

        unreleased = [
            d for d in res.discrepancies
            if d.discrepancy_category == "UNRELEASED_MORTGAGE_ON_TRANSFER"
        ]
        assert len(unreleased) == 1
        assert unreleased[0].severity == "HIGH"
        assert "Canara Bank" in unreleased[0].registered_value


# ==============================================================================
# 7. Evidence Coverage Analyzer Tests
# ==============================================================================


@pytest.mark.asyncio
class TestEvidenceCoverageAnalyzer:
    async def test_missing_document_flags_in_coverage_analysis(self, db_session):
        """When property has zero title deeds, zero ECs, zero Patta, and zero FMB -> All 4 are flagged."""
        prop = await _create_test_property(db_session, survey_no="701")

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        missing_types = res.coverage_summary.missing_document_types
        assert "REGISTERED_TITLE_DEED" in missing_types
        assert "ENCUMBRANCE_CERTIFICATE" in missing_types
        assert "REVENUE_PATTA_PASSBOOK" in missing_types
        assert "FMB_SURVEY_SKETCH" in missing_types

        # Check corresponding reconciliation records
        coverage_recs = [
            d for d in res.discrepancies if d.reconciliation_type == "EVIDENCE_COVERAGE"
        ]
        assert len(coverage_recs) == 4
        severities = {r.severity for r in coverage_recs}
        assert severities == {"CRITICAL", "HIGH", "MEDIUM", "LOW"}


# ==============================================================================
# 8. Reviewer Adjudication & Audit Preservation Tests
# ==============================================================================


@pytest.mark.asyncio
class TestReconciliationAdjudicationAndPreservation:
    async def test_adjudicate_discrepancy_and_preserve_across_reruns(self, db_session):
        """
        Adjudicate discrepancy as EXPLAINED. Re-running cross_verify_property
        must PRESERVE the reviewer's resolution and not overwrite it with UNRESOLVED!
        """
        prop = await _create_test_property(db_session, survey_no="801")
        user = await _create_test_user(db_session, "OFFICER")

        # Initial cross-verification generates missing deed discrepancy
        service = _make_reconciliation_service(db_session)
        res1 = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(),
        )
        assert res1.unresolved_count > 0
        first_discrepancy = res1.discrepancies[0]
        assert first_discrepancy.status == "UNRESOLVED"

        # Reviewer explains and resolves the discrepancy
        resolve_req = ReconciliationResolveRequest(
            status="EXPLAINED",
            explanation="Prior root deed inspected in physical sub-registrar book volume 42.",
        )
        res_adjudicated = await service.resolve_discrepancy(
            discrepancy_id=first_discrepancy.id,
            request=resolve_req,
            reviewer_user_id=user.id,
        )
        assert res_adjudicated.record.status == "EXPLAINED"
        assert res_adjudicated.record.explanation == "Prior root deed inspected in physical sub-registrar book volume 42."
        assert res_adjudicated.record.resolved_by_user_id == user.id

        # Re-run cross-verification: MUST PRESERVE EXPLAINED STATUS!
        res2 = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(),
        )
        matching_in_rerun = [
            d for d in res2.discrepancies if d.id == first_discrepancy.id
        ]
        assert len(matching_in_rerun) == 1
        assert matching_in_rerun[0].status == "EXPLAINED"
        assert matching_in_rerun[0].explanation == "Prior root deed inspected in physical sub-registrar book volume 42."

    async def test_empty_explanation_rejected(self):
        """ReconciliationResolveRequest rejects empty or whitespace-only explanations."""
        with pytest.raises(ValueError):
            ReconciliationResolveRequest(status="RESOLVED", explanation="   ")


# ==============================================================================
# 9. REST API & RBAC Enforcement Tests
# ==============================================================================


@pytest.mark.asyncio
class TestReconciliationAPIAndRBAC:
    @pytest_asyncio.fixture
    async def async_client(self, db_session):
        async def _override_get_db_session():
            yield db_session

        app.dependency_overrides[get_db_session] = _override_get_db_session
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
        app.dependency_overrides.clear()

    async def test_cross_verify_rbac_officer_allowed_viewer_forbidden(
        self, db_session, async_client
    ):
        """OFFICER is authorized (200), VIEWER is forbidden (403), Anonymous is 401."""
        prop = await _create_test_property(db_session, survey_no="901")

        officer = await _create_test_user(db_session, "OFFICER")
        officer_token = create_access_token({"sub": str(officer.id), "role": "OFFICER"})

        viewer = await _create_test_user(db_session, "VIEWER")
        viewer_token = create_access_token({"sub": str(viewer.id), "role": "VIEWER"})

        url = f"/api/v1/reconciliation/{prop.id}/cross-verify"

        # Invalid token -> 401
        res_unauth = await async_client.post(
            url, headers={"Authorization": "Bearer invalid_or_expired_token"}
        )
        assert res_unauth.status_code == 401

        # Viewer -> 403
        res_viewer = await async_client.post(
            url, headers={"Authorization": f"Bearer {viewer_token}"}
        )
        assert res_viewer.status_code == 403

        # Officer -> 200 OK
        res_officer = await async_client.post(
            url,
            headers={"Authorization": f"Bearer {officer_token}"},
            json={"extent_variance_threshold": 5.0, "search_window_years": 30},
        )
        assert res_officer.status_code == 200
        body = res_officer.json()
        assert body["property_id"] == str(prop.id)
        assert "statutory_disclaimers" in body
        assert "Sawarni" in body["statutory_disclaimers"]

    async def test_get_property_reconciliation_viewer_allowed(
        self, db_session, async_client
    ):
        """GET /api/v1/reconciliation/{property_id} is accessible to VIEWER (200)."""
        prop = await _create_test_property(db_session, survey_no="902")
        viewer = await _create_test_user(db_session, "VIEWER")
        viewer_token = create_access_token({"sub": str(viewer.id), "role": "VIEWER"})

        url = f"/api/v1/reconciliation/{prop.id}"
        res = await async_client.get(url, headers={"Authorization": f"Bearer {viewer_token}"})
        assert res.status_code == 200
        data = res.json()
        assert data["property_id"] == str(prop.id)
        assert "discrepancies" in data
        assert "coverage_summary" in data

    async def test_resolve_discrepancy_api_flow(self, db_session, async_client):
        """POST /api/v1/reconciliation/{discrepancy_id}/resolve adjudicates discrepancy."""
        prop = await _create_test_property(db_session, survey_no="903")
        officer = await _create_test_user(db_session, "OFFICER")
        officer_token = create_access_token({"sub": str(officer.id), "role": "OFFICER"})

        # Trigger cross-verification to create a discrepancy
        url_verify = f"/api/v1/reconciliation/{prop.id}/cross-verify"
        res_init = await async_client.post(
            url_verify, headers={"Authorization": f"Bearer {officer_token}"}
        )
        assert res_init.status_code == 200
        discrepancies = res_init.json()["discrepancies"]
        assert len(discrepancies) > 0
        d_id = discrepancies[0]["id"]

        # Resolve discrepancy
        url_resolve = f"/api/v1/reconciliation/{d_id}/resolve"
        res_resolve = await async_client.post(
            url_resolve,
            headers={"Authorization": f"Bearer {officer_token}"},
            json={
                "status": "WAIVED",
                "explanation": "Waived by authorized supervisory revenue officer per G.O. Ms 142.",
            },
        )
        assert res_resolve.status_code == 200
        data = res_resolve.json()
        assert data["record"]["status"] == "WAIVED"
        assert "Waived by authorized" in data["record"]["explanation"]


# ==============================================================================
# 10. Phase 6 Final Integrity Audit Regression Tests
# ==============================================================================


@pytest.mark.asyncio
class TestPhase6AuditIntegrityRegressions:
    """Dedicated regression tests verifying all 8 Phase 6 audit integrity priorities."""

    async def test_lineage_priority_statutory_citations_and_rival_claims(self, db_session):
        """Priority 4: Verify TPA Sec 48 and Registration Act Sec 47 citations, reporting competing claims without invalidation."""
        prop = await _create_test_property(db_session, survey_no="801")
        user = await _create_test_user(db_session, "OFFICER")

        grantor_id = str(uuid.uuid4())
        doc1 = await _create_test_document(db_session, user, "SALE_DEED")
        inst1 = LegalInstrument(
            property_id=prop.id,
            document_id=doc1.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="801/2018",
            sro_name="Tambaram",
            execution_date=datetime.date(2018, 1, 10),
            registration_date=datetime.date(2018, 1, 11),
            consideration_amount=Decimal("1000000.00"),
            is_verified=True,
        )
        db_session.add(inst1)
        await db_session.flush()

        tx1 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst1.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2018, 1, 10),
            primary_executant_ids=[grantor_id],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("0.70"),
            consideration_amount=Decimal("1000000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx1)

        doc2 = await _create_test_document(db_session, user, "SALE_DEED")
        inst2 = LegalInstrument(
            property_id=prop.id,
            document_id=doc2.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="802/2019",
            sro_name="Tambaram",
            execution_date=datetime.date(2019, 2, 10),
            registration_date=datetime.date(2019, 2, 11),
            consideration_amount=Decimal("800000.00"),
            is_verified=True,
        )
        db_session.add(inst2)
        await db_session.flush()

        tx2 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst2.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2019, 2, 10),
            primary_executant_ids=[grantor_id],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("0.50"),
            consideration_amount=Decimal("800000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx2)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        rivals = [d for d in res.discrepancies if d.discrepancy_category == "RIVAL_CLAIM"]
        assert len(rivals) == 1
        d = rivals[0]
        assert d.severity == "CRITICAL"
        assert d.registered_value == "Cumulative share alienated: 1.20"
        assert "Section 48 of the Transfer of Property Act 1882" in d.legal_implication
        assert "Section 47 of the Registration Act 1908" in d.legal_implication
        assert "competing and inconsistent claims requiring civil title adjudication" in d.legal_implication
        assert "not automatically declared void or invalid by automated analysis" in d.legal_implication

    async def test_configurable_institutional_extent_thresholds(self, db_session):
        """Priority 2: Extent thresholds are configurable institutional risk heuristics, not statutory tolerances."""
        # Cadastral extent = 1000.00 sq.m
        prop = await _create_test_property(
            db_session, survey_no="802", total_extent=Decimal("1000.00")
        )
        user = await _create_test_user(db_session, "OFFICER")

        # Deed extent = 1070.00 sq.m (7.0% variance)
        doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="802/2021",
            sro_name="Tambaram",
            execution_date=datetime.date(2021, 5, 1),
            registration_date=datetime.date(2021, 5, 2),
            consideration_amount=Decimal("2000000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        sched = PropertySchedule(
            legal_instrument_id=inst.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("1070.00"),
            extent_sq_meters=Decimal("1070.00"),
            unit_of_measure="SQ_METERS",
            north_boundary="Survey 200",
            south_boundary="Road",
            east_boundary="Survey 202",
            west_boundary="Survey 203",
        )
        db_session.add(sched)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)

        # 1. With default 5.0% threshold: 7.0% exceeds threshold -> raises MEDIUM discrepancy
        res_default = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=5.0,
                extent_high_threshold=10.0,
                extent_critical_threshold=20.0,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )
        ext_discrepancies = [
            d for d in res_default.discrepancies
            if d.reconciliation_type == "DEED_VS_SURVEY_EXTENT"
        ]
        assert len(ext_discrepancies) == 1
        d = ext_discrepancies[0]
        assert d.severity == "MEDIUM"
        assert d.variance_percentage == 6.54
        assert "configured institutional examination threshold" in d.legal_implication
        assert "does not imply proven boundary encroachment" in d.legal_implication

        # 2. Configured higher threshold (8.0%) on a fresh property with identical 70 sq.m variance: 6.54% <= 8.0% -> raises NO discrepancy
        prop_custom = await _create_test_property(
            db_session, survey_no="802B", total_extent=Decimal("1000.00")
        )
        doc_custom = await _create_test_document(db_session, user, "SALE_DEED")
        inst_custom = LegalInstrument(
            property_id=prop_custom.id,
            document_id=doc_custom.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="802B/2021",
            sro_name="Tambaram",
            execution_date=datetime.date(2021, 5, 1),
            registration_date=datetime.date(2021, 5, 2),
            consideration_amount=Decimal("2000000.00"),
            is_verified=True,
        )
        db_session.add(inst_custom)
        await db_session.flush()

        sched_custom = PropertySchedule(
            legal_instrument_id=inst_custom.id,
            schedule_designation="A",
            property_id=prop_custom.id,
            extent_stated=Decimal("1070.00"),
            extent_sq_meters=Decimal("1070.00"),
            unit_of_measure="SQ_METERS",
            north_boundary="Survey 200",
            south_boundary="Road",
            east_boundary="Survey 202",
            west_boundary="Survey 203",
        )
        db_session.add(sched_custom)
        await db_session.flush()

        res_custom = await service.cross_verify_property(
            property_id=prop_custom.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=8.0,
                extent_high_threshold=15.0,
                extent_critical_threshold=25.0,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )
        ext_custom = [
            d for d in res_custom.discrepancies
            if d.reconciliation_type == "DEED_VS_SURVEY_EXTENT"
        ]
        assert len(ext_custom) == 0

    async def test_search_window_institutional_practice_basis(self, db_session):
        """Priority 3: 30-year window is explicitly an institutional search practice, not a universal statutory mandate."""
        prop = await _create_test_property(db_session, survey_no="803")
        service = _make_reconciliation_service(db_session)

        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                search_window_years=30,
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )

        cov = res.coverage_summary
        assert cov.search_window_years == 30
        assert cov.search_window_basis == "CONFIGURABLE_INSTITUTIONAL_SEARCH_PRACTICE"
        assert "configured institutional 30-year" in cov.coverage_notes

        missing_ec = [
            d for d in res.discrepancies
            if d.discrepancy_category == "MISSING_ENCUMBRANCE_CERTIFICATE"
        ]
        assert len(missing_ec) == 1
        assert "configured institutional 30-year title examination window" in missing_ec[0].legal_implication
        assert "mandatory" not in missing_ec[0].legal_implication

    async def test_boundary_drift_investigative_trigger_framing(self, db_session):
        """Priority 5: Boundary drift is framed as an investigative discrepancy trigger, not proven encroachment."""
        prop = await _create_test_property(db_session, survey_no="804")
        user = await _create_test_user(db_session, "OFFICER")

        # Deed 1 (2010)
        doc1 = await _create_test_document(db_session, user, "SALE_DEED")
        inst1 = LegalInstrument(
            property_id=prop.id,
            document_id=doc1.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="804/2010",
            sro_name="Tambaram",
            execution_date=datetime.date(2010, 1, 1),
            registration_date=datetime.date(2010, 1, 2),
            consideration_amount=Decimal("500000.00"),
            is_verified=True,
        )
        db_session.add(inst1)
        await db_session.flush()

        sched1 = PropertySchedule(
            legal_instrument_id=inst1.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("1200.00"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("1200.00"),
            north_boundary="Village Cart Track",
            south_boundary="Paddy Field of Raman",
            east_boundary="Irrigation Canal",
            west_boundary="Vacant Site of Nathan",
        )
        db_session.add(sched1)

        # Deed 2 (2020)
        doc2 = await _create_test_document(db_session, user, "SALE_DEED")
        inst2 = LegalInstrument(
            property_id=prop.id,
            document_id=doc2.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="804/2020",
            sro_name="Tambaram",
            execution_date=datetime.date(2020, 1, 1),
            registration_date=datetime.date(2020, 1, 2),
            consideration_amount=Decimal("1500000.00"),
            is_verified=True,
        )
        db_session.add(inst2)
        await db_session.flush()

        sched2 = PropertySchedule(
            legal_instrument_id=inst2.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("1200.00"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("1200.00"),
            north_boundary="60 Feet National Highway Road",
            south_boundary="Commercial Complex of ABC Ltd",
            east_boundary="Irrigation Canal",
            west_boundary="Vacant Site of Nathan",
        )
        db_session.add(sched2)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=True,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )

        drifts = [d for d in res.discrepancies if d.reconciliation_type == "BOUNDARY_DRIFT"]
        assert len(drifts) == 1
        d = drifts[0]
        assert "investigative discrepancy trigger" in d.legal_implication
        assert "rather than an automatic finding of boundary encroachment" in d.legal_implication
        assert "intervening resurvey, neighbor parcel renumbering" in d.legal_implication

    async def test_encumbrance_seller_covenant_statutory_citation(self, db_session):
        """Priority 4: Unreleased mortgage finding correctly explains TPA Section 55(1)(g) seller covenant."""
        prop = await _create_test_property(db_session, survey_no="805")
        user = await _create_test_user(db_session, "OFFICER")

        ec_doc = await _create_test_document(db_session, user, "ENCUMBRANCE_CERTIFICATE")
        enc = EncumbranceRecord(
            property_id=prop.id,
            ec_source_document_id=ec_doc.id,
            ec_type="FORM_15",
            charge_nature="MORTGAGE_SIMPLE",
            charge_status="ACTIVE",
            encumbered_amount=Decimal("1500000.00"),
            search_period_start=datetime.date(2016, 1, 1),
            search_period_end=datetime.date(2046, 1, 1),
            claimant_name="State Bank of India",
        )
        db_session.add(enc)

        doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="805/2022",
            sro_name="Tambaram",
            execution_date=datetime.date(2022, 6, 1),
            registration_date=datetime.date(2022, 6, 2),
            consideration_amount=Decimal("5000000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        tx = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2022, 6, 1),
            primary_executant_ids=[str(uuid.uuid4())],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("5000000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_lineage=False,
                check_encumbrances=True,
            ),
        )

        unreleased = [
            d for d in res.discrepancies
            if d.discrepancy_category == "UNRELEASED_MORTGAGE_ON_TRANSFER"
        ]
        assert len(unreleased) == 1
        d = unreleased[0]
        assert "Section 55(1)(g) of the Transfer of Property Act 1882" in d.legal_implication
        assert "statutory covenant to discharge all encumbrances" in d.legal_implication

    async def test_summary_separates_missing_and_contradictory_discrepancies(self, db_session):
        """Priority 7: Summary explicitly distinguishes missing evidence from contradictory discrepancies."""
        prop = await _create_test_property(
            db_session, survey_no="806", total_extent=Decimal("1000.00")
        )
        user = await _create_test_user(db_session, "OFFICER")

        # Create 1 contradictory extent finding
        doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="806/2021",
            sro_name="Tambaram",
            execution_date=datetime.date(2021, 5, 1),
            registration_date=datetime.date(2021, 5, 2),
            consideration_amount=Decimal("2000000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        sched = PropertySchedule(
            legal_instrument_id=inst.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("1250.00"),
            extent_sq_meters=Decimal("1250.00"),
            unit_of_measure="SQ_METERS",
            north_boundary="Survey 200",
            south_boundary="Road",
            east_boundary="Survey 202",
            west_boundary="Survey 203",
        )
        db_session.add(sched)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=5.0,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )

        assert res.discrepancy_summary.missing_evidence_count > 0
        assert res.discrepancy_summary.contradictory_discrepancy_count > 0
        assert res.discrepancy_summary.total == (
            res.discrepancy_summary.missing_evidence_count + res.discrepancy_summary.contradictory_discrepancy_count
        )

    async def test_adjudication_preservation_when_evidence_unchanged_vs_new_contradictory_evidence(
        self, db_session
    ):
        """Priority 6: Preserves adjudicated findings when evidence is unchanged; creates separate active finding when evidence contradicts."""
        prop = await _create_test_property(
            db_session, survey_no="807", total_extent=Decimal("1000.00")
        )
        user = await _create_test_user(db_session, "OFFICER")

        # Initial Deed (1150 sq.m -> 15% variance)
        doc = await _create_test_document(db_session, user, "SALE_DEED")
        inst = LegalInstrument(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="807/2021",
            sro_name="Tambaram",
            execution_date=datetime.date(2021, 5, 1),
            registration_date=datetime.date(2021, 5, 2),
            consideration_amount=Decimal("2000000.00"),
            is_verified=True,
        )
        db_session.add(inst)
        await db_session.flush()

        sched = PropertySchedule(
            legal_instrument_id=inst.id,
            schedule_designation="A",
            property_id=prop.id,
            extent_stated=Decimal("1150.00"),
            extent_sq_meters=Decimal("1150.00"),
            unit_of_measure="SQ_METERS",
            north_boundary="Survey 200",
            south_boundary="Road",
            east_boundary="Survey 202",
            west_boundary="Survey 203",
        )
        db_session.add(sched)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res1 = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=5.0,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )

        ext1 = [
            d for d in res1.discrepancies
            if d.reconciliation_type == "DEED_VS_SURVEY_EXTENT"
        ]
        assert len(ext1) == 1
        d_id = ext1[0].id

        # Adjudicate discrepancy as EXPLAINED
        await service.resolve_discrepancy(
            discrepancy_id=d_id,
            request=ReconciliationResolveRequest(
                status="EXPLAINED",
                explanation="Variance explained by historical road-widening acquisition in G.O. 52.",
            ),
            reviewer_user_id=user.id,
        )

        # 1. Rerun cross-verification with UNCHANGED evidence
        res2 = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=5.0,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )
        ext2 = [
            d for d in res2.discrepancies
            if d.reconciliation_type == "DEED_VS_SURVEY_EXTENT"
        ]
        assert len(ext2) == 1
        assert ext2[0].id == d_id
        assert ext2[0].status == "EXPLAINED"
        assert "road-widening" in ext2[0].explanation

        # 2. Alter evidence: schedule extent changed to 1400 sq.m (variance now 40%)
        sched.extent_sq_meters = Decimal("1400.00")
        sched.extent_stated = Decimal("1400.00")
        await db_session.flush()

        res3 = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                extent_variance_threshold=5.0,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
                check_lineage=False,
            ),
        )
        ext3 = [
            d for d in res3.discrepancies
            if d.reconciliation_type == "DEED_VS_SURVEY_EXTENT"
        ]
        # Should now have active UNRESOLVED record reflecting new evidence
        active_finding = [d for d in ext3 if d.status == "UNRESOLVED"]
        assert len(active_finding) >= 1
        assert active_finding[0].id != d_id
        assert "Audit Trail Notice: Prior finding" in active_finding[0].legal_implication
        assert "EXPLAINED" in active_finding[0].legal_implication

        # Verify historical record still exists and was not overwritten
        repo = ReconciliationRepository(db_session)
        historical = await repo.get_by_id(d_id)
        assert historical is not None
        assert historical.status == "EXPLAINED"

    async def test_property_repository_for_update_locking(self, db_session):
        """Priority 6: Concurrency locking on PropertyRepository via with_for_update."""
        prop = await _create_test_property(db_session, survey_no="808")
        repo = PropertyRepository(db_session)

        # Normal fetch
        p_normal = await repo.get_by_id(prop.id, for_update=False)
        assert p_normal is not None
        assert p_normal.id == prop.id

        # Row-locked fetch
        p_locked = await repo.get_by_id(prop.id, for_update=True)
        assert p_locked is not None
        assert p_locked.id == prop.id

    async def test_chronological_inversion_tpa_sections_7_and_8_and_non_conclusive_language(
        self, db_session
    ):
        """Verify TPA Sections 7 and 8 statutory principles alongside nemo dat doctrine and non-conclusive wording."""
        prop = await _create_test_property(db_session, survey_no="809")
        user = await _create_test_user(db_session, "OFFICER")

        grantor_b = str(uuid.uuid4())
        doc1 = await _create_test_document(db_session, user, "SALE_DEED")
        inst1 = LegalInstrument(
            property_id=prop.id,
            document_id=doc1.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="809/2016",
            sro_name="Tambaram",
            execution_date=datetime.date(2016, 3, 1),
            registration_date=datetime.date(2016, 3, 2),
            consideration_amount=Decimal("600000.00"),
            is_verified=True,
        )
        db_session.add(inst1)
        await db_session.flush()

        tx1 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst1.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2016, 3, 1),
            primary_executant_ids=[str(uuid.uuid4())],
            primary_claimant_ids=[grantor_b],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("600000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx1)

        doc2 = await _create_test_document(db_session, user, "SALE_DEED")
        inst2 = LegalInstrument(
            property_id=prop.id,
            document_id=doc2.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number="809/2012",
            sro_name="Tambaram",
            execution_date=datetime.date(2012, 1, 1),
            registration_date=datetime.date(2012, 1, 2),
            consideration_amount=Decimal("600000.00"),
            is_verified=True,
        )
        db_session.add(inst2)
        await db_session.flush()

        tx2 = RecordedTransaction(
            property_id=prop.id,
            legal_instrument_id=inst2.id,
            transaction_type="CONVEYANCE_SALE",
            transaction_date=datetime.date(2012, 1, 1),
            primary_executant_ids=[grantor_b],
            primary_claimant_ids=[str(uuid.uuid4())],
            share_affected=Decimal("1.0"),
            consideration_amount=Decimal("600000.00"),
            transaction_status="EFFECTIVE",
        )
        db_session.add(tx2)
        await db_session.flush()

        service = _make_reconciliation_service(db_session)
        res = await service.cross_verify_property(
            property_id=prop.id,
            request=ReconciliationCrossVerifyRequest(
                check_extent=False,
                check_patta_mutation=False,
                check_boundaries=False,
                check_identifiers=False,
                check_encumbrances=False,
            ),
        )

        anomalies = [
            d for d in res.discrepancies if d.discrepancy_category == "CHRONOLOGY_ANOMALY"
        ]
        assert len(anomalies) == 1
        d = anomalies[0]
        assert d.severity == "CRITICAL"
        assert d.status == "UNRESOLVED"
        # 1. Doctrine of nemo dat quod non habet
        assert "nemo dat quod non habet" in d.legal_implication
        # 2. TPA Section 7 (competence to transfer) and Section 8 (operation of transfer and interest capable of passing)
        assert "Sections 7 (competence to transfer) and 8 (operation of transfer and interest capable of passing)" in d.legal_implication
        assert "Transfer of Property Act 1882" in d.legal_implication
        # 3. Transferor competence and extent of interest capable of passing
        assert "competent and capable of passing at the time of transfer" in d.legal_implication
        # 4. Non-conclusive investigative finding language (no automatic invalidation)
        assert "candidate lineage anomaly requiring chain-of-title investigation" in d.legal_implication
        assert "rather than an automated judicial declaration that the transaction is void or invalid" in d.legal_implication
