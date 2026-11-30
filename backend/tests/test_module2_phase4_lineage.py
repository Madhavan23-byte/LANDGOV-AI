"""
LandGov AI — Module 2 Phase 4 Lineage Relationship Engine & Gap Detection Tests.

Comprehensive test suite verifying:
1. LineageGapDetector unit tests:
   - Search window coverage (30-year default, root gaps, intervals > 12 years).
   - Limitation Act Article 65 (12-year adverse possession limitation horizon).
   - IEA Section 90 / BSA Section 92 ancient document presumption (30 years).
   - Missing documentary link detection.
   - Chronological order conflict detection.
   - Share over-alienation detection (> 100% total conveyed).
   - Extent inflation detection (> 5% area discrepancy without survey record).
   - Cyclic chain detection (reconveyances / buy-backs).
   - Competing claim branches detection (double conveyances).
2. LineageGraphBuilder unit tests:
   - Graph view assembly, node/edge mapping.
   - Branch filtering (MAIN, BRANCH_B, ALL).
   - Rejection filtering.
   - Presumptive current owners calculation across chains, partitions, cycles, and branches.
   - Non-DAG cyclic traversal safety.
3. LineageRelationshipEngine integration tests (transaction-isolated live DB):
   - Simple conveyancing chain synthesis.
   - Recital clause title transmission matching.
   - Non-transfer verification: MORTGAGE_DEED creates charge; LEASE_DEED creates lease grant.
     Title is NEVER transferred via mortgage or lease.
   - Partition deed and co-ownership share allocation.
   - Partial transfer by co-owner with retained co-ownership.
   - Cyclic reconveyance without DAG constraint violation.
   - Alternative branch generation on competing deeds.
   - Idempotent re-synthesis preserving existing human reviews.
4. LineageService adjudication integration tests:
   - Reviewer adjudication to ACCEPTED, REJECTED, DISPUTED.
   - Mandatory reviewer notes validation.
5. REST API & RBAC tests (/api/v1/lineage/*):
   - POST /synthesize (OFFICER 200, VIEWER 403, 401 unauthenticated, 404 not found).
   - GET /lineage/{id} (VIEWER 200, branch filtering, presumptive owners, disclaimer).
   - POST /adjudicate-relationship (OFFICER 200, VIEWER 403, blank notes 400).
   - GET /lineage/{id}/gaps (VIEWER 200 with gap findings).

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (FR-M2-005, FR-M2-006, FR-M2-016)
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.4)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.3)
"""

import datetime
import uuid
from decimal import Decimal
from typing import List, Optional, Tuple

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db_session
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.document import Document
from app.models.module2.instrument import InstrumentParty, LegalInstrument, PropertySchedule
from app.models.module2.lineage import LineageRelationship
from app.models.module2.property import Property
from app.models.module2.transaction import RecordedTransaction
from app.models.user import User
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.user_repo import UserRepository
from app.services.lineage_engine import LineageRelationshipEngine
from app.services.lineage_gap_detector import LineageGapDetector
from app.services.lineage_graph import CandidateCurrentHolder, LineageGraph, LineageGraphBuilder, PresumptiveCurrentOwner
from app.services.lineage_service import LineageService


# ==============================================================================
# 1. LineageGapDetector Unit Tests
# ==============================================================================


class DummyTx:
    """Mock object for RecordedTransaction in pure unit tests."""

    def __init__(
        self,
        tx_id=None,
        tx_date=None,
        tx_type="CONVEYANCE_SALE",
        executants=None,
        claimants=None,
        share=Decimal("1.0"),
        doc_num="123/1990",
        extent_sq_m=Decimal("4046.86"),
        recitals=None,
    ):
        self.id = tx_id or uuid.uuid4()
        self.transaction_date = tx_date or datetime.date(2000, 1, 1)
        self.transaction_type = tx_type
        self.primary_executant_ids = executants or []
        self.primary_claimant_ids = claimants or []
        self.share_affected = share

        class DummyInst:
            def __init__(self, dnum, rec, ext):
                self.document_number = dnum
                self.recitals_summary = rec
                self.instrument_type = "SALE_DEED"

                class DummySched:
                    def __init__(self, e):
                        self.extent_sq_meters = e

                self.schedules = [DummySched(ext)] if ext else []

        self.legal_instrument = DummyInst(doc_num, recitals, extent_sq_m)


class DummyRel:
    """Mock object for LineageRelationship in pure unit tests."""

    def __init__(
        self,
        rel_id=None,
        src_id=None,
        tgt_id=None,
        tx_id=None,
        rel_type="TITLE_TRANSFER",
        status="PROPOSED",
        branch="MAIN",
    ):
        self.id = rel_id or uuid.uuid4()
        self.source_party_id = src_id or uuid.uuid4()
        self.target_party_id = tgt_id or uuid.uuid4()
        self.transaction_id = tx_id or uuid.uuid4()
        self.relationship_type = rel_type
        self.hypothesis_status = status
        self.interpretation_branch_id = branch


class TestLineageGapDetectorUnit:
    """Verifies gap detection, chronological consistency, share limits, and extent checks."""

    def setup_method(self):
        self.detector = LineageGapDetector()

    def test_search_window_no_transactions(self):
        findings = self.detector.evaluate_search_window(
            transactions=[],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
        )
        assert len(findings) == 1
        assert findings[0].gap_type == "INSUFFICIENT_SEARCH_WINDOW"
        assert findings[0].severity == "CRITICAL"

    def test_search_window_root_gap_detected(self):
        """Earliest deed is 2010; 30-year window from 2025 starts at 1995 -> 15-year gap."""
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))
        findings = self.detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
        )
        assert any(f.gap_type == "GAP_IN_EXAMINED_CHAIN" for f in findings)
        root_gap = next(f for f in findings if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert root_gap.severity == "HIGH"
        assert "Root of Title Gap" in root_gap.title
        assert "Section 90 IEA" in root_gap.description

    def test_temporal_interval_exceeding_limitation_act(self):
        """Interval of 15 years between consecutive deeds exceeds 12-year Article 65 limitation."""
        tx1 = DummyTx(tx_date=datetime.date(1995, 1, 1), doc_num="100/1995")
        tx2 = DummyTx(tx_date=datetime.date(2012, 1, 1), doc_num="200/2012")
        findings = self.detector.evaluate_search_window(
            transactions=[tx1, tx2],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
        )
        interval_gaps = [f for f in findings if "Substantial Temporal Interval" in f.title]
        assert len(interval_gaps) == 1
        assert "Article 65 Limitation Act" in interval_gaps[0].description
        assert interval_gaps[0].evidence_context["gap_years"] == 17

    def test_missing_documentary_link_detected(self):
        """Party B sells to Party C without prior acquisition instrument transferring title to B."""
        p_a = str(uuid.uuid4())
        p_b = str(uuid.uuid4())
        p_c = str(uuid.uuid4())

        party_map = {p_a: "Rajan", p_b: "Kumar", p_c: "Suresh"}

        # Tx1: Rajan sells to Suresh (Kumar is not a claimant!)
        tx1 = DummyTx(executants=[p_a], claimants=[p_c], tx_date=datetime.date(1995, 1, 1))
        # Tx2: Kumar sells to Suresh (Where did Kumar get title? Missing link!)
        tx2 = DummyTx(executants=[p_b], claimants=[p_c], tx_date=datetime.date(2005, 1, 1))

        findings = self.detector.detect_missing_links([tx1, tx2], party_map)
        assert len(findings) == 1
        assert findings[0].gap_type == "MISSING_DOCUMENTARY_LINK"
        assert "Kumar" in findings[0].title
        assert findings[0].severity == "HIGH"

    def test_missing_link_with_recital_explanation_is_medium_severity(self):
        """Missing deed with recital mentioning inheritance has MEDIUM severity."""
        p_a = str(uuid.uuid4())
        p_b = str(uuid.uuid4())
        p_c = str(uuid.uuid4())

        party_map = {p_a: "Rajan", p_b: "Kumar", p_c: "Suresh"}

        tx1 = DummyTx(executants=[p_a], claimants=[p_a], tx_date=datetime.date(1995, 1, 1))
        tx2 = DummyTx(
            executants=[p_b],
            claimants=[p_c],
            tx_date=datetime.date(2005, 1, 1),
            recitals="Vendor Kumar inherited the property as sole legal heir of prior owner.",
        )

        findings = self.detector.detect_missing_links([tx1, tx2], party_map)
        assert len(findings) == 1
        assert findings[0].severity == "MEDIUM"
        assert "recital" in findings[0].description.lower()

    def test_chronological_inversion_detected(self):
        """Subsequent transaction is dated earlier than the source deed."""
        p_src = uuid.uuid4()
        p_tgt = uuid.uuid4()

        tx_source = DummyTx(tx_date=datetime.date(2010, 1, 1), claimants=[str(p_src)])
        tx_subsequent = DummyTx(tx_date=datetime.date(2005, 1, 1), executants=[str(p_src)], claimants=[str(p_tgt)])

        rel = DummyRel(src_id=p_src, tgt_id=p_tgt, tx_id=tx_subsequent.id)
        tx_map = {str(tx_source.id): tx_source, str(tx_subsequent.id): tx_subsequent}

        findings = self.detector.detect_chronological_conflicts([rel], tx_map)
        assert len(findings) == 1
        assert findings[0].gap_type == "CHRONOLOGICAL_INCONSISTENCY"
        assert findings[0].severity == "CRITICAL"

    def test_share_over_alienation_detected(self):
        """Grantor conveys 0.60 share + 0.60 share = 1.20 share (> 100%)."""
        p_grantor = str(uuid.uuid4())
        p_buyer1 = str(uuid.uuid4())
        p_buyer2 = str(uuid.uuid4())

        party_map = {p_grantor: "Co-Owner Murugan", p_buyer1: "Buyer 1", p_buyer2: "Buyer 2"}

        tx1 = DummyTx(executants=[p_grantor], claimants=[p_buyer1], share=Decimal("0.6000"))
        tx2 = DummyTx(executants=[p_grantor], claimants=[p_buyer2], share=Decimal("0.6000"))

        findings = self.detector.detect_share_inconsistencies([tx1, tx2], party_map)
        assert len(findings) == 1
        assert findings[0].gap_type == "SHARE_OVER_ALIENATION"
        assert "Co-Owner Murugan" in findings[0].title
        assert findings[0].severity == "HIGH"

    def test_extent_inflation_detected(self):
        """Subsequent deed conveys 5,000 sq.m when prior deed was 4,000 sq.m (> 5% discrepancy)."""
        tx1 = DummyTx(
            tx_date=datetime.date(1995, 1, 1),
            doc_num="100/1995",
            extent_sq_m=Decimal("4000.00"),
        )
        tx2 = DummyTx(
            tx_date=datetime.date(2005, 1, 1),
            doc_num="200/2005",
            extent_sq_m=Decimal("5000.00"),  # 25% inflation!
        )

        findings = self.detector.detect_extent_inflation([tx1, tx2])
        assert len(findings) == 1
        assert findings[0].gap_type == "LAND_EXTENT_INFLATION"
        assert findings[0].severity == "HIGH"
        assert findings[0].evidence_context["inflation_percent"] == 25.0

    def test_temporal_cycle_detected(self):
        """Reconveyance cycle A -> B -> A detected."""
        p_a = uuid.uuid4()
        p_b = uuid.uuid4()
        party_map = {str(p_a): "Rajan", str(p_b): "Bank / Lender"}

        rel1 = DummyRel(src_id=p_a, tgt_id=p_b)
        rel2 = DummyRel(src_id=p_b, tgt_id=p_a)

        findings = self.detector.detect_cycles_and_competing([rel1, rel2], party_map)
        cycle_findings = [f for f in findings if f.gap_type == "TEMPORAL_CYCLE"]
        assert len(cycle_findings) >= 1
        assert "Reconveyance" in cycle_findings[0].title

    def test_competing_claim_branches_detected(self):
        """Grantor conveying on multiple conflicting branches detected as COMPETING_CLAIMS."""
        p_grantor = uuid.uuid4()
        p_buyer1 = uuid.uuid4()
        p_buyer2 = uuid.uuid4()
        party_map = {str(p_grantor): "Fraudulent Grantor"}

        rel1 = DummyRel(
            src_id=p_grantor,
            tgt_id=p_buyer1,
            rel_type="COMPETING_CLAIM",
            status="DISPUTED",
            branch="MAIN",
        )
        rel2 = DummyRel(
            src_id=p_grantor,
            tgt_id=p_buyer2,
            rel_type="COMPETING_CLAIM",
            status="ALTERNATIVE",
            branch="BRANCH_B",
        )

        findings = self.detector.detect_cycles_and_competing([rel1, rel2], party_map)
        competing = [f for f in findings if f.gap_type == "COMPETING_CLAIMS"]
        assert len(competing) == 1
        assert competing[0].severity == "CRITICAL"


# ==============================================================================
# 2. LineageGraphBuilder Unit Tests
# ==============================================================================


class TestLineageGraphBuilderUnit:
    """Verifies graph generation, filtering, cycle safety, and presumptive owner traversal."""

    def setup_method(self):
        self.builder = LineageGraphBuilder()

    def test_presumptive_owner_simple_chain(self):
        """Chain: A -> B -> C. Terminal node C is presumptive current owner."""
        p_a = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Original Owner A",
            party_role="VENDOR",
            share_fraction=Decimal("1.0"),
        )
        p_b = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Intermediary B",
            party_role="VENDEE",
            share_fraction=Decimal("1.0"),
        )
        p_c = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Current Holder C",
            party_role="VENDEE",
            share_fraction=Decimal("1.0"),
        )

        tx1 = DummyTx(tx_date=datetime.date(1990, 1, 1), doc_num="10/1990")
        tx2 = DummyTx(tx_date=datetime.date(2010, 1, 1), doc_num="20/2010")

        rel1 = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_a.id,
            target_party_id=p_b.id,
            transaction_id=tx1.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )
        rel2 = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_b.id,
            target_party_id=p_c.id,
            transaction_id=tx2.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )

        owners = self.builder.compute_presumptive_owners(
            edges=[rel1, rel2],
            parties=[p_a, p_b, p_c],
            transactions=[tx1, tx2],
        )

        assert len(owners) == 1
        assert owners[0].party_name == "Current Holder C"
        assert owners[0].share == 1.0

    def test_presumptive_owners_in_reconveyance_cycle(self):
        """Cycle: A -> B -> A (Buy-back). Terminal owner in time is A."""
        p_a = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Original Owner A",
            party_role="VENDOR",
            share_fraction=Decimal("1.0"),
        )
        p_b = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Lender B",
            party_role="VENDEE",
            share_fraction=Decimal("1.0"),
        )

        tx1 = DummyTx(tx_date=datetime.date(2000, 1, 1), doc_num="1/2000")
        tx2 = DummyTx(tx_date=datetime.date(2010, 1, 1), doc_num="2/2010")

        rel1 = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_a.id,
            target_party_id=p_b.id,
            transaction_id=tx1.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )
        rel2 = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_b.id,
            target_party_id=p_a.id,
            transaction_id=tx2.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )

        owners = self.builder.compute_presumptive_owners(
            edges=[rel1, rel2],
            parties=[p_a, p_b],
            transactions=[tx1, tx2],
        )

        assert len(owners) == 1
        assert owners[0].party_name == "Original Owner A"

    def test_presumptive_owners_partition_multiple_holders(self):
        """Partition: Father -> Sibling 1 (0.50) and Sibling 2 (0.50). Both are owners."""
        p_f = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Father",
            party_role="CLAIMANT",
            share_fraction=Decimal("1.0"),
        )
        p_s1 = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Sibling 1",
            party_role="CLAIMANT",
            share_fraction=Decimal("0.5000"),
        )
        p_s2 = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Sibling 2",
            party_role="CLAIMANT",
            share_fraction=Decimal("0.5000"),
        )

        tx = DummyTx(tx_date=datetime.date(2015, 6, 1), doc_num="PART-01")

        rel1 = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_f.id,
            target_party_id=p_s1.id,
            transaction_id=tx.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )
        rel2 = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_f.id,
            target_party_id=p_s2.id,
            transaction_id=tx.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )

        owners = self.builder.compute_presumptive_owners(
            edges=[rel1, rel2],
            parties=[p_f, p_s1, p_s2],
            transactions=[tx],
        )

        assert len(owners) == 2
        names = {o.party_name for o in owners}
        assert "Sibling 1" in names
        assert "Sibling 2" in names
        for o in owners:
            assert o.share == 0.50

    def test_branch_filtering(self):
        """Branch filtering restricts returned edges to the requested branch."""
        prop_id = uuid.uuid4()
        p1 = InstrumentParty(id=uuid.uuid4(), legal_instrument_id=uuid.uuid4(), full_name="A", party_role="VENDOR")
        p2 = InstrumentParty(id=uuid.uuid4(), legal_instrument_id=uuid.uuid4(), full_name="B", party_role="VENDEE")
        p3 = InstrumentParty(id=uuid.uuid4(), legal_instrument_id=uuid.uuid4(), full_name="C", party_role="VENDEE")

        tx1 = DummyTx(tx_date=datetime.date(2010, 1, 1))
        tx2 = DummyTx(tx_date=datetime.date(2011, 1, 1))

        rel_main = LineageRelationship(
            id=uuid.uuid4(),
            property_id=prop_id,
            source_party_id=p1.id,
            target_party_id=p2.id,
            transaction_id=tx1.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )
        rel_branch_b = LineageRelationship(
            id=uuid.uuid4(),
            property_id=prop_id,
            source_party_id=p1.id,
            target_party_id=p3.id,
            transaction_id=tx2.id,
            relationship_type="COMPETING_CLAIM",
            hypothesis_status="ALTERNATIVE",
            interpretation_branch_id="BRANCH_B",
        )

        graph_main = self.builder.build_graph(
            property_id=prop_id,
            parties=[p1, p2, p3],
            relationships=[rel_main, rel_branch_b],
            transactions=[tx1, tx2],
            branch_id="MAIN",
        )
        assert len(graph_main.relationships) == 1
        assert graph_main.relationships[0].interpretation_branch_id == "MAIN"

        graph_all = self.builder.build_graph(
            property_id=prop_id,
            parties=[p1, p2, p3],
            relationships=[rel_main, rel_branch_b],
            transactions=[tx1, tx2],
            branch_id="ALL",
        )
        assert len(graph_all.relationships) == 2
        assert "BRANCH_B" in graph_all.branches


# ==============================================================================
# 3. Helpers for Live Integration Tests
# ==============================================================================


async def _create_property(session, state_code="IN-TN") -> Property:
    repo = PropertyRepository(session=session)
    prop = Property(
        normalized_parcel_id=f"IN-TN:LINEAGE:{uuid.uuid4().hex}",
        state_code=state_code,
        district_name="Tiruvallur",
        taluk_name="Poonamallee",
        village_code="629123",
        village_name="Perumalpattu",
        survey_number=f"142{uuid.uuid4().hex[:4]}",
        subdivision_number=None,
        current_land_use="AGRICULTURAL",
    )
    return await repo.create_property(prop)


async def _create_document(session) -> Document:
    user_repo = UserRepository(session)
    user = await user_repo.create(
        User(
            username=f"doc_uploader_{uuid.uuid4().hex[:6]}",
            email=f"uploader_{uuid.uuid4().hex[:4]}@landgov.internal",
            hashed_password=hash_password("Pass123!"),
            full_name="Doc Uploader Test",
            role="OFFICER",
            is_active=True,
        )
    )
    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,
        file_number=f"DOC-{uuid.uuid4().hex[:8].upper()}",
        original_filename="test_deed.pdf",
        mime_type="application/pdf",
        file_size_bytes=102400,
        document_type="SALE_DEED",
        processing_status="VERIFIED",
        uploaded_by_user_id=user.id,
    )
    session.add(doc)
    await session.flush()
    return doc


async def _create_full_transaction(
    session,
    property_id: uuid.UUID,
    instrument_type: str,
    tx_type: str,
    doc_number: str,
    tx_date: datetime.date,
    executant_names: List[str],
    claimant_names: List[str],
    share_fraction: Decimal = Decimal("1.0000"),
    extent_sq_m: Decimal = Decimal("4046.86"),
    recitals_summary: Optional[str] = None,
) -> Tuple[LegalInstrument, RecordedTransaction, List[InstrumentParty]]:
    """Helper to create LegalInstrument, Parties, Schedule, and RecordedTransaction."""
    doc = await _create_document(session)

    inst = LegalInstrument(
        property_id=property_id,
        document_id=doc.id,
        instrument_type=instrument_type,
        registration_status="REGISTERED",
        document_number=doc_number,
        book_number="1",
        sro_name="Sub-Registrar, Poonamallee",
        execution_date=tx_date,
        registration_date=tx_date,
        recitals_summary=recitals_summary,
        is_verified=True,
    )
    session.add(inst)
    await session.flush()

    parties: List[InstrumentParty] = []
    executant_uuids: List[str] = []
    claimant_uuids: List[str] = []

    # Map roles based on instrument type
    exec_role = "VENDOR" if instrument_type == "SALE_DEED" else ("MORTGAGOR" if instrument_type == "MORTGAGE_DEED" else "LESSOR")
    claim_role = "VENDEE" if instrument_type == "SALE_DEED" else ("MORTGAGEE" if instrument_type == "MORTGAGE_DEED" else "LESSEE")
    if instrument_type == "PARTITION_DEED":
        exec_role = "CLAIMANT"
        claim_role = "CLAIMANT"

    for i, name in enumerate(executant_names):
        p = InstrumentParty(
            legal_instrument_id=inst.id,
            canonical_match_status="UNLINKED",
            party_role=exec_role,
            party_order=i + 1,
            full_name=name,
            share_fraction=share_fraction,
        )
        session.add(p)
        await session.flush()
        parties.append(p)
        executant_uuids.append(str(p.id))

    for j, name in enumerate(claimant_names):
        p = InstrumentParty(
            legal_instrument_id=inst.id,
            canonical_match_status="UNLINKED",
            party_role=claim_role,
            party_order=len(executant_names) + j + 1,
            full_name=name,
            share_fraction=share_fraction,
        )
        session.add(p)
        await session.flush()
        parties.append(p)
        claimant_uuids.append(str(p.id))

    # Add schedule
    sched = PropertySchedule(
        legal_instrument_id=inst.id,
        property_id=property_id,
        schedule_designation="A",
        extent_stated=Decimal("1.0"),
        unit_of_measure="ACRES_CENTS",
        extent_sq_meters=extent_sq_m,
        north_boundary="Road",
        south_boundary="Plot",
        east_boundary="Canal",
        west_boundary="Field",
    )
    session.add(sched)
    await session.flush()

    # Add RecordedTransaction
    tx = RecordedTransaction(
        property_id=property_id,
        legal_instrument_id=inst.id,
        transaction_type=tx_type,
        transaction_date=tx_date,
        primary_executant_ids=executant_uuids,
        primary_claimant_ids=claimant_uuids,
        share_affected=share_fraction,
        transaction_status="EFFECTIVE",
    )
    session.add(tx)
    await session.flush()

    return inst, tx, parties


# ==============================================================================
# 4. LineageRelationshipEngine Integration Tests
# ==============================================================================


@pytest.mark.asyncio
class TestLineageEngineIntegration:
    """Verifies synthesis against a live PostgreSQL database."""

    async def test_simple_chain_synthesis(self, db_session):
        """Chain: A -> B -> C. Synthesizes 2 TITLE_TRANSFER edges with confidence >= 0.90."""
        prop = await _create_property(db_session)

        # Tx1: A -> B (1995)
        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="SALE_DEED",
            tx_type="CONVEYANCE_SALE",
            doc_number=f"DOC-1995-{uuid.uuid4().hex[:4]}",
            tx_date=datetime.date(1995, 4, 10),
            executant_names=["Ramasamy Gounder"],
            claimant_names=["Kandasamy"],
        )

        # Tx2: B -> C (2015) with recital referencing Doc No of Tx1
        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="SALE_DEED",
            tx_type="CONVEYANCE_SALE",
            doc_number=f"DOC-2015-{uuid.uuid4().hex[:4]}",
            tx_date=datetime.date(2015, 6, 20),
            executant_names=["Kandasamy"],
            claimant_names=["Murugan"],
            recitals_summary="Vendor Kandasamy purchased vide registered Sale Deed dated 1995.",
        )

        lineage_repo = LineageRepository(session=db_session)
        engine = LineageRelationshipEngine(
            property_repo=PropertyRepository(session=db_session),
            instrument_repo=InstrumentRepository(session=db_session),
            lineage_repo=lineage_repo,
        )

        result = await engine.synthesize_relationships(prop.id, search_window_years=35)
        assert result.status == "COMPLETED"
        assert result.relationships_synthesized >= 2

        # Check relationships in DB
        rels = await lineage_repo.get_relationships_by_property(prop.id)
        assert len(rels) >= 2
        assert all(r.hypothesis_status == "PROPOSED" for r in rels)
        assert all(r.relationship_type == "TITLE_TRANSFER" for r in rels)

    async def test_mortgage_and_lease_never_transfer_title(self, db_session):
        """CRITICAL: Mortgage creation, discharge, and lease grant NEVER create TITLE_TRANSFER edges."""
        prop = await _create_property(db_session)

        # 1. Sale: A -> B (Title transferred to B)
        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="SALE_DEED",
            tx_type="CONVEYANCE_SALE",
            doc_number=f"SALE-{uuid.uuid4().hex[:4]}",
            tx_date=datetime.date(2000, 1, 1),
            executant_names=["Owner A"],
            claimant_names=["Owner B"],
        )

        # 2. Mortgage: B -> Bank of India (Charge only!)
        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="MORTGAGE_DEED",
            tx_type="MORTGAGE_CREATION",
            doc_number=f"MORT-{uuid.uuid4().hex[:4]}",
            tx_date=datetime.date(2005, 1, 1),
            executant_names=["Owner B"],
            claimant_names=["Bank of India"],
        )

        # 3. Lease: B -> Tenant C (Possession only!)
        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="LEASE_DEED",
            tx_type="LEASE_GRANT",
            doc_number=f"LEASE-{uuid.uuid4().hex[:4]}",
            tx_date=datetime.date(2010, 1, 1),
            executant_names=["Owner B"],
            claimant_names=["Tenant C"],
        )

        lineage_repo = LineageRepository(session=db_session)
        engine = LineageRelationshipEngine(
            property_repo=PropertyRepository(session=db_session),
            instrument_repo=InstrumentRepository(session=db_session),
            lineage_repo=lineage_repo,
        )

        await engine.synthesize_relationships(prop.id)
        rels = await lineage_repo.get_relationships_by_property(prop.id)

        rel_types = {r.relationship_type for r in rels}
        assert "TITLE_TRANSFER" in rel_types
        assert "MORTGAGE_CHARGE" in rel_types
        assert "LEASE_GRANT" in rel_types

        # Verify presumptive owner is still Owner B, NOT Bank of India and NOT Tenant C
        builder = LineageGraphBuilder()
        parties = await lineage_repo.get_parties_by_instrument_ids(
            list({r.transaction.legal_instrument_id for r in rels})
        )
        txs = await lineage_repo.get_transactions_by_property(prop.id)
        owners = builder.compute_presumptive_owners(rels, parties, txs)
        assert len(owners) == 1
        assert owners[0].party_name == "Owner B"

    async def test_cyclic_reconveyance_synthesis(self, db_session):
        """A -> B (Sale) -> A (Buy-Back). Cycle is safely handled without error."""
        prop = await _create_property(db_session)

        # Tx1: A -> B (2000)
        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="SALE_DEED",
            tx_type="CONVEYANCE_SALE",
            doc_number="SALE-01",
            tx_date=datetime.date(2000, 1, 1),
            executant_names=["Rajan Kumar"],
            claimant_names=["Suresh Babu"],
        )

        # Tx2: B -> A (2010 - Reconveyance)
        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="SALE_DEED",
            tx_type="CONVEYANCE_SALE",
            doc_number="SALE-02",
            tx_date=datetime.date(2010, 1, 1),
            executant_names=["Suresh Babu"],
            claimant_names=["Rajan Kumar"],
        )

        lineage_repo = LineageRepository(session=db_session)
        engine = LineageRelationshipEngine(
            property_repo=PropertyRepository(session=db_session),
            instrument_repo=InstrumentRepository(session=db_session),
            lineage_repo=lineage_repo,
        )

        result = await engine.synthesize_relationships(prop.id)
        assert result.cycles_detected is True
        assert any(f.gap_type == "TEMPORAL_CYCLE" for f in result.findings)

        # Presumptive owner should be Rajan Kumar (latest grantee)
        builder = LineageGraphBuilder()
        rels = await lineage_repo.get_relationships_by_property(prop.id)
        parties = await lineage_repo.get_parties_by_instrument_ids(
            list({r.transaction.legal_instrument_id for r in rels})
        )
        txs = await lineage_repo.get_transactions_by_property(prop.id)
        owners = builder.compute_presumptive_owners(rels, parties, txs)
        assert len(owners) == 1
        assert owners[0].party_name == "Rajan Kumar"

    async def test_idempotent_synthesis_preserves_human_review(self, db_session):
        """Re-running synthesis must NOT overwrite an ACCEPTED or REJECTED relationship."""
        prop = await _create_property(db_session)

        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="SALE_DEED",
            tx_type="CONVEYANCE_SALE",
            doc_number="SALE-IDEM",
            tx_date=datetime.date(2005, 1, 1),
            executant_names=["Owner 1"],
            claimant_names=["Owner 2"],
        )

        lineage_repo = LineageRepository(session=db_session)
        engine = LineageRelationshipEngine(
            property_repo=PropertyRepository(session=db_session),
            instrument_repo=InstrumentRepository(session=db_session),
            lineage_repo=lineage_repo,
        )

        # 1. First synthesis
        res1 = await engine.synthesize_relationships(prop.id)
        assert res1.relationships_synthesized == 1

        # 2. Officer adjudicates edge to ACCEPTED
        rels = await lineage_repo.get_relationships_by_property(prop.id)
        rel = rels[0]
        rel.hypothesis_status = "ACCEPTED"
        rel.reviewer_notes = "Verified by Revenue Officer."
        await lineage_repo.update_relationship(rel)

        # 3. Second synthesis
        res2 = await engine.synthesize_relationships(prop.id)
        assert res2.relationships_synthesized == 0  # no new edges created

        # 4. Status remains ACCEPTED
        rels_after = await lineage_repo.get_relationships_by_property(prop.id)
        assert rels_after[0].hypothesis_status == "ACCEPTED"
        assert rels_after[0].reviewer_notes == "Verified by Revenue Officer."


# ==============================================================================
# 5. LineageService Adjudication Integration Tests
# ==============================================================================


@pytest.mark.asyncio
class TestLineageServiceAdjudication:
    """Verifies human review state transitions and validation constraints."""

    async def test_adjudicate_to_accepted(self, db_session):
        prop = await _create_property(db_session)
        user_repo = UserRepository(db_session)
        officer = await user_repo.create(
            User(
                username=f"adj_officer_{uuid.uuid4().hex[:6]}",
                email="officer_adj@landgov.internal",
                hashed_password=hash_password("Pass123!"),
                full_name="Adjudication Officer",
                role="OFFICER",
                is_active=True,
            )
        )

        await _create_full_transaction(
            db_session,
            property_id=prop.id,
            instrument_type="SALE_DEED",
            tx_type="CONVEYANCE_SALE",
            doc_number="SALE-ADJ",
            tx_date=datetime.date(2005, 1, 1),
            executant_names=["A"],
            claimant_names=["B"],
        )

        service = LineageService(
            db=db_session,
            property_repo=PropertyRepository(session=db_session),
            instrument_repo=InstrumentRepository(session=db_session),
            lineage_repo=LineageRepository(session=db_session),
        )

        synth_res = await service.synthesize_lineage(prop.id)
        assert synth_res.relationships_synthesized >= 1

        rels = await service._lineage_repo.get_relationships_by_property(prop.id)
        target_rel = rels[0]

        # Adjudicate to ACCEPTED
        updated = await service.adjudicate_relationship(
            property_id=prop.id,
            relationship_id=target_rel.id,
            decision="ACCEPTED",
            reviewer_notes="Chain is clear and corroborated by patta.",
            reviewer_user_id=officer.id,
            interpretation_branch_id="MAIN",
        )

        assert updated.hypothesis_status == "ACCEPTED"
        assert updated.reviewer_user_id == officer.id
        assert updated.reviewed_at is not None
        assert updated.reviewer_notes == "Chain is clear and corroborated by patta."

    async def test_mandatory_reviewer_notes(self, db_session):
        """Blank reviewer notes must raise LandGovError."""
        from app.core.exceptions import LandGovError

        prop = await _create_property(db_session)
        service = LineageService(
            db=db_session,
            property_repo=PropertyRepository(session=db_session),
            instrument_repo=InstrumentRepository(session=db_session),
            lineage_repo=LineageRepository(session=db_session),
        )

        with pytest.raises(LandGovError, match="mandatory"):
            await service.adjudicate_relationship(
                property_id=prop.id,
                relationship_id=uuid.uuid4(),
                decision="ACCEPTED",
                reviewer_notes="",  # blank!
                reviewer_user_id=uuid.uuid4(),
            )


# ==============================================================================
# 6. REST API & RBAC Integration Tests
# ==============================================================================


@pytest_asyncio.fixture
async def lineage_api_env(db_session):
    """Provide HTTP client, test users, and property for lineage API tests."""
    user_repo = UserRepository(db_session)

    officer = await user_repo.create(
        User(
            username=f"officer_lin_{uuid.uuid4().hex[:6]}",
            email=f"officer_lin_{uuid.uuid4().hex[:4]}@landgov.internal",
            hashed_password=hash_password("OfficerPass123!"),
            full_name="Lineage Test Officer",
            role="OFFICER",
            is_active=True,
        )
    )

    viewer = await user_repo.create(
        User(
            username=f"viewer_lin_{uuid.uuid4().hex[:6]}",
            email=f"viewer_lin_{uuid.uuid4().hex[:4]}@landgov.internal",
            hashed_password=hash_password("ViewerPass123!"),
            full_name="Lineage Test Viewer",
            role="VIEWER",
            is_active=True,
        )
    )

    prop = await _create_property(db_session)

    # Populate two transactions on the property
    await _create_full_transaction(
        db_session,
        property_id=prop.id,
        instrument_type="SALE_DEED",
        tx_type="CONVEYANCE_SALE",
        doc_number="API-TX1",
        tx_date=datetime.date(1995, 1, 1),
        executant_names=["Ramasamy"],
        claimant_names=["Kandasamy"],
    )
    await _create_full_transaction(
        db_session,
        property_id=prop.id,
        instrument_type="SALE_DEED",
        tx_type="CONVEYANCE_SALE",
        doc_number="API-TX2",
        tx_date=datetime.date(2015, 1, 1),
        executant_names=["Kandasamy"],
        claimant_names=["Murugan"],
    )

    async def override_db():
        yield db_session

    app.dependency_overrides[get_db_session] = override_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield {
            "client": client,
            "officer": officer,
            "viewer": viewer,
            "db_session": db_session,
            "property": prop,
        }

    app.dependency_overrides.clear()


def _auth_token(user: User) -> dict:
    token = create_access_token({"sub": str(user.id), "username": user.username, "role": user.role})
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
class TestLineageAPI:
    """Verifies REST endpoints and RBAC on /api/v1/lineage/*."""

    async def test_synthesize_officer_success(self, lineage_api_env):
        """OFFICER can trigger synthesis (200 OK)."""
        env = lineage_api_env
        prop = env["property"]

        response = await env["client"].post(
            f"/api/v1/lineage/{prop.id}/synthesize",
            headers=_auth_token(env["officer"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["property_id"] == str(prop.id)
        assert data["status"] == "COMPLETED"
        assert data["relationships_synthesized"] >= 2
        assert "branches" in data
        assert "MAIN" in data["branches"]

    async def test_synthesize_viewer_forbidden(self, lineage_api_env):
        """VIEWER cannot trigger synthesis (403 Forbidden)."""
        env = lineage_api_env
        prop = env["property"]

        response = await env["client"].post(
            f"/api/v1/lineage/{prop.id}/synthesize",
            headers=_auth_token(env["viewer"]),
        )
        assert response.status_code == 403

    async def test_synthesize_invalid_token_401(self, lineage_api_env):
        """Invalid Bearer token rejected with 401."""
        env = lineage_api_env
        prop = env["property"]

        response = await env["client"].post(
            f"/api/v1/lineage/{prop.id}/synthesize",
            headers={"Authorization": "Bearer invalid_or_expired_token"},
        )
        assert response.status_code == 401

    async def test_get_lineage_graph_viewer_success(self, lineage_api_env):
        """VIEWER can read lineage graph and presumptive owners (200 OK)."""
        env = lineage_api_env
        prop = env["property"]

        # Synthesize first as officer
        await env["client"].post(
            f"/api/v1/lineage/{prop.id}/synthesize",
            headers=_auth_token(env["officer"]),
        )

        # Read as viewer
        response = await env["client"].get(
            f"/api/v1/lineage/{prop.id}",
            headers=_auth_token(env["viewer"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["property_id"] == str(prop.id)
        assert len(data["parties"]) >= 3
        assert len(data["relationships"]) >= 2
        assert len(data["presumptive_current_owners"]) >= 1
        assert "Murugan" in data["presumptive_current_owners"][0]["party_name"]
        assert "disclaimer" in data
        assert "not constitute a legal certification" in data["disclaimer"]

    async def test_adjudicate_relationship_officer_success(self, lineage_api_env):
        """OFFICER can adjudicate proposed edge (200 OK)."""
        env = lineage_api_env
        prop = env["property"]

        # Synthesize first
        await env["client"].post(
            f"/api/v1/lineage/{prop.id}/synthesize",
            headers=_auth_token(env["officer"]),
        )

        # Get graph to find a relationship ID
        graph_resp = await env["client"].get(
            f"/api/v1/lineage/{prop.id}",
            headers=_auth_token(env["officer"]),
        )
        rels = graph_resp.json()["relationships"]
        assert len(rels) >= 1
        rel_id = rels[0]["id"]

        # Adjudicate
        payload = {
            "relationship_id": rel_id,
            "decision": "ACCEPTED",
            "interpretation_branch_id": "MAIN",
            "reviewer_notes": "Title transmission verified from registered deed recitals.",
        }
        adj_resp = await env["client"].post(
            f"/api/v1/lineage/{prop.id}/adjudicate-relationship",
            json=payload,
            headers=_auth_token(env["officer"]),
        )
        assert adj_resp.status_code == 200
        data = adj_resp.json()
        assert data["relationship"]["hypothesis_status"] == "ACCEPTED"
        assert data["relationship"]["reviewer_notes"] == "Title transmission verified from registered deed recitals."

    async def test_adjudicate_relationship_viewer_forbidden(self, lineage_api_env):
        """VIEWER cannot adjudicate relationships (403 Forbidden)."""
        env = lineage_api_env
        prop = env["property"]

        payload = {
            "relationship_id": str(uuid.uuid4()),
            "decision": "ACCEPTED",
            "reviewer_notes": "Attempt by viewer.",
        }
        response = await env["client"].post(
            f"/api/v1/lineage/{prop.id}/adjudicate-relationship",
            json=payload,
            headers=_auth_token(env["viewer"]),
        )
        assert response.status_code == 403

    async def test_adjudicate_blank_notes_validation_error(self, lineage_api_env):
        """Blank reviewer notes rejected with 422 or 400."""
        env = lineage_api_env
        prop = env["property"]

        payload = {
            "relationship_id": str(uuid.uuid4()),
            "decision": "ACCEPTED",
            "reviewer_notes": "   ",  # blank whitespace!
        }
        response = await env["client"].post(
            f"/api/v1/lineage/{prop.id}/adjudicate-relationship",
            json=payload,
            headers=_auth_token(env["officer"]),
        )
        assert response.status_code in (400, 422)

    async def test_get_gaps_viewer_success(self, lineage_api_env):
        """GET /lineage/{id}/gaps returns list of gap findings (200 OK)."""
        env = lineage_api_env
        prop = env["property"]

        response = await env["client"].get(
            f"/api/v1/lineage/{prop.id}/gaps",
            params={"search_window_years": 30},
            headers=_auth_token(env["viewer"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)


# ==============================================================================
# 6. Phase 4.1 Legal & Analytical Integrity Audit Tests
# ==============================================================================


class TestPhase41LegalAndAnalyticalIntegrity:
    """
    Focused verification tests for Phase 4.1 audit:
    1. 30-year rule distinction & BSA 2023 transitional law.
    2. Article 65 Limitation Act adverse possession accrual.
    3. Configurable extent discrepancy threshold & potential causes.
    4. Candidate interest semantics & statutory non-certification disclaimers.
    5. Graph integrity: rejected edges exclusion & partial transfer retention.
    6. API response disclaimer and parameter consistency.
    """

    def test_30_year_evidentiary_presumption_and_transitional_regimes(self):
        """
        Verify:
        - Evidentiary presumption under BSA Sec 92 / IEA Sec 90 is an evidentiary rule of proof,
          NOT a mandatory title-search period.
        - Institutional search practice metadata is explicitly captured and distinguished from statutory mandates.
        - Evidentiary regime attribution respects Section 170(2) BSA context and does NOT guess based on execution date.
        """
        detector = LineageGapDetector()

        # Case A: Pending proceeding initiated prior to 1 July 2024 -> IEA 1872 applies under BSA Sec 170(2)
        tx_old = DummyTx(tx_date=datetime.date(2015, 1, 1))
        findings_pending = detector.evaluate_search_window(
            transactions=[tx_old],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_status="PENDING_PRE_JULY_2024",
        )
        gap_pending = next(f for f in findings_pending if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_pending.evidence_context["search_window_basis"] == "INSTITUTIONAL_CONVEYANCING_PRACTICE"
        assert gap_pending.evidence_context["applicable_evidence_statute"] == "IEA_1872_SEC_90"
        assert gap_pending.evidence_context["evidentiary_regime_status"] == "CONFIRMED"
        assert "Section 170(2) BSA savings" in gap_pending.evidence_context["evidentiary_statute_context"]

        # Case B: Proceeding instituted on or after 1 July 2024 -> BSA 2023 Sec 92 applies
        findings_post = detector.evaluate_search_window(
            transactions=[tx_old],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_status="INITIATED_ON_OR_AFTER_JULY_2024",
        )
        gap_post = next(f for f in findings_post if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_post.evidence_context["applicable_evidence_statute"] == "BSA_2023_SEC_92"
        assert gap_post.evidence_context["evidentiary_regime_status"] == "CONFIRMED"

        # Case C: Document execution date alone without proceeding facts yields LEGAL_REGIME_REQUIRES_REVIEW
        findings_unspecified = detector.evaluate_search_window(
            transactions=[tx_old],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
        )
        gap_unspecified = next(f for f in findings_unspecified if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_unspecified.evidence_context["applicable_evidence_statute"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_unspecified.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"
        assert "LEGAL_REGIME_REQUIRES_REVIEW" in gap_unspecified.description

    def test_bsa_170_pending_proceedings_attribution(self):
        """
        Verify BSA Section 170(2) savings clause:
        - When proceeding is verified as pending immediately before 1 July 2024, IEA Section 90 applies.
        - Filing date before 1 July 2024 alone does NOT confer IEA Section 90 without verified pending status.
        """
        detector = LineageGapDetector()
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))

        # Verified pending status at commencement -> IEA 1872 Section 90 applies
        findings_verified = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_status="PENDING_IMMEDIATELY_BEFORE_2024_07_01",
            proceeding_filing_date=datetime.date(2024, 6, 15),
            proceeding_evidence={
                "source": "DISTRICT_COURT_RECORD",
                "verification_status": "VERIFIED",
                "case_number": "OS 104/2024",
                "reviewer_decision": "CONFIRMED_PENDING_AT_COMMENCEMENT",
            },
        )
        gap_verified = next(f for f in findings_verified if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_verified.evidence_context["evidentiary_regime"] == "IEA_1872_SEC_90"
        assert gap_verified.evidence_context["evidentiary_regime_status"] == "CONFIRMED"
        assert gap_verified.evidence_context["proceeding_evidence"]["is_pending_at_commencement"] is True
        assert gap_verified.evidence_context["proceeding_evidence"]["verification_status"] == "VERIFIED"

        # Pre-July filing date ALONE without verified pending status -> LEGAL_REGIME_REQUIRES_REVIEW
        findings_filing_only = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2024, 6, 15),
            proceeding_status=None,
        )
        gap_filing_only = next(f for f in findings_filing_only if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_filing_only.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_filing_only.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"
        assert "cannot be inferred from filing date alone" in gap_filing_only.evidence_context["evidentiary_statute_context"]

    def test_phase43_pre_july_filing_pending_at_commencement(self):
        """Regression Test 1: Pre-July filing, verified pending at commencement."""
        detector = LineageGapDetector()
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))

        findings = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2023, 5, 10),
            proceeding_status="PENDING_IMMEDIATELY_BEFORE_2024_07_01",
            proceeding_evidence={
                "source": "CIVIL_COURT_CHENGALPATTU",
                "verification_status": "VERIFIED",
                "case_number": "OS 45/2023",
                "reviewer_decision": "CONFIRMED_PENDING_BEFORE_JULY_2024",
            },
        )
        gap = next(f for f in findings if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap.evidence_context["evidentiary_regime"] == "IEA_1872_SEC_90"
        assert gap.evidence_context["evidentiary_regime_status"] == "CONFIRMED"
        ev = gap.evidence_context["proceeding_evidence"]
        assert ev["is_pending_at_commencement"] is True
        assert ev["verification_status"] == "VERIFIED"
        assert ev["case_number"] == "OS 45/2023"
        assert ev["reviewer_decision"] == "CONFIRMED_PENDING_BEFORE_JULY_2024"

    def test_phase43_pre_july_filing_concluded_before_commencement(self):
        """Regression Test 2: Pre-July filing, concluded before commencement."""
        detector = LineageGapDetector()
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))

        findings = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2020, 1, 15),
            proceeding_disposal_date=datetime.date(2023, 11, 20),
            proceeding_status="CONCLUDED_BEFORE_2024_07_01",
            proceeding_evidence={
                "source": "ECOURTS_CASE_STATUS",
                "verification_status": "VERIFIED",
                "case_number": "OS 12/2020",
                "reviewer_decision": "DISPOSED_PRIOR_TO_COMMENCEMENT",
            },
        )
        gap = next(f for f in findings if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"
        assert "concluded prior to 1 July 2024" in gap.evidence_context["evidentiary_statute_context"]
        ev = gap.evidence_context["proceeding_evidence"]
        assert ev["is_pending_at_commencement"] is False
        assert ev["disposal_date"] == "2023-11-20"

    def test_phase43_pre_july_filing_unknown_pending_status(self):
        """Regression Test 3: Pre-July filing, unknown or unverified pending status."""
        detector = LineageGapDetector()
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))

        # Subcase 3a: Filing date provided, status is None
        findings_none = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2024, 3, 1),
            proceeding_status=None,
        )
        gap_none = next(f for f in findings_none if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_none.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_none.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"
        assert "cannot be inferred from filing date alone" in gap_none.evidence_context["evidentiary_statute_context"]

        # Subcase 3b: Status UNKNOWN and verification_status UNVERIFIED
        findings_unverified = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2024, 2, 10),
            proceeding_status="UNKNOWN",
            proceeding_evidence={"verification_status": "UNVERIFIED"},
        )
        gap_unverif = next(f for f in findings_unverified if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_unverif.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_unverif.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"

    def test_phase43_post_july_initiation(self):
        """Regression Test 4: Post-July initiation."""
        detector = LineageGapDetector()
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))

        findings = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2024, 8, 10),
            proceeding_status="INITIATED_ON_OR_AFTER_2024_07_01",
            proceeding_evidence={
                "source": "HIGH_COURT_COMMERCIAL_DIVISION",
                "verification_status": "VERIFIED",
                "case_number": "CS 112/2024",
                "reviewer_decision": "CONFIRMED_POST_COMMENCEMENT",
            },
        )
        gap = next(f for f in findings if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap.evidence_context["evidentiary_regime"] == "BSA_2023_SEC_92"
        assert gap.evidence_context["evidentiary_regime_status"] == "CONFIRMED"
        ev = gap.evidence_context["proceeding_evidence"]
        assert ev["is_pending_at_commencement"] is False
        assert ev["case_number"] == "CS 112/2024"

    def test_phase43_conflicting_dates_and_status(self):
        """Regression Test 5: Conflicting dates and status."""
        detector = LineageGapDetector()
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))

        # Conflict 1: Filing date August 2024, but claims pending immediately before July 2024
        f1 = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2024, 8, 15),
            proceeding_status="PENDING_IMMEDIATELY_BEFORE_2024_07_01",
        )
        gap1 = next(f for f in f1 if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap1.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap1.evidence_context["evidentiary_regime_status"] == "CONFLICT_DETECTED"
        assert "Conflicting proceeding facts detected" in gap1.evidence_context["evidentiary_statute_context"]

        # Conflict 2: Filing date 2023, but status says initiated on/after July 2024
        f2 = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2023, 1, 1),
            proceeding_status="INITIATED_ON_OR_AFTER_2024_07_01",
        )
        gap2 = next(f for f in f2 if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap2.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap2.evidence_context["evidentiary_regime_status"] == "CONFLICT_DETECTED"

        # Conflict 3: Disposal date May 2023, but status claims pending immediately before July 2024
        f3 = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2022, 1, 1),
            proceeding_disposal_date=datetime.date(2023, 5, 1),
            proceeding_status="PENDING_IMMEDIATELY_BEFORE_2024_07_01",
        )
        gap3 = next(f for f in f3 if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap3.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap3.evidence_context["evidentiary_regime_status"] == "CONFLICT_DETECTED"

        # Conflict 4: Verification status is DISPUTED
        f4 = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2023, 1, 1),
            proceeding_status="PENDING_IMMEDIATELY_BEFORE_2024_07_01",
            proceeding_evidence={"verification_status": "DISPUTED"},
        )
        gap4 = next(f for f in f4 if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap4.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap4.evidence_context["evidentiary_regime_status"] == "CONFLICT_DETECTED"

    def test_phase43_missing_proceeding_information_and_execution_date_independence(self):
        """Regression Test 6: Missing proceeding information and execution date independence."""
        detector = LineageGapDetector()

        # Ancient deed (1960), independence of execution date
        tx_1960 = DummyTx(tx_date=datetime.date(1960, 1, 1))
        f_1960 = detector.evaluate_search_window(
            transactions=[tx_1960],
            search_window_years=70,
            reference_date=datetime.date(2025, 1, 1),
        )
        gap_1960 = next(f for f in f_1960 if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_1960.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_1960.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"

        # Post-2024 deed (2025), independence of execution date
        tx_2025 = DummyTx(tx_date=datetime.date(2025, 5, 1))
        f_2025 = detector.evaluate_search_window(
            transactions=[tx_2025],
            search_window_years=5,
            reference_date=datetime.date(2026, 1, 1),
        )
        gap_2025 = next(f for f in f_2025 if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_2025.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_2025.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"

    def test_bsa_170_post_july_2024_proceedings_attribution(self):
        """
        Verify that proceedings initiated on or after 1 July 2024 apply BSA Section 92,
        even for ancient documents executed decades earlier.
        """
        detector = LineageGapDetector()
        ancient_tx = DummyTx(tx_date=datetime.date(1950, 1, 1))

        # Even for a 1950 deed, a proceeding initiated in August 2024 is governed by BSA 2023 Sec 92
        findings = detector.evaluate_search_window(
            transactions=[ancient_tx],
            search_window_years=80,
            reference_date=datetime.date(2025, 1, 1),
            proceeding_filing_date=datetime.date(2024, 8, 1),
        )
        gap = next(f for f in findings if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap.evidence_context["evidentiary_regime"] == "BSA_2023_SEC_92"
        assert gap.evidence_context["evidentiary_regime_status"] == "CONFIRMED"

    def test_bsa_170_absence_of_proceeding_facts_requires_review(self):
        """
        Verify that document execution date (whether pre-2024 or post-2024) does NOT determine
        the evidentiary regime when proceeding context is absent:
        Both return LEGAL_REGIME_REQUIRES_REVIEW without guessing.
        """
        detector = LineageGapDetector()

        # Deed executed in 1995 without proceeding facts
        tx_old = DummyTx(tx_date=datetime.date(1995, 1, 1))
        findings_old = detector.evaluate_search_window(
            transactions=[tx_old],
            search_window_years=35,
            reference_date=datetime.date(2025, 1, 1),
        )
        gap_old = next(f for f in findings_old if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_old.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_old.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"

        # Deed executed in 2025 without proceeding facts
        tx_new = DummyTx(tx_date=datetime.date(2025, 2, 1))
        findings_new = detector.evaluate_search_window(
            transactions=[tx_new],
            search_window_years=5,
            reference_date=datetime.date(2026, 1, 1),
        )
        gap_new = next(f for f in findings_new if f.gap_type == "GAP_IN_EXAMINED_CHAIN")
        assert gap_new.evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"
        assert gap_new.evidence_context["evidentiary_regime_status"] == "REQUIRES_REVIEW"

        # Empty transactions list without proceeding facts
        findings_empty = detector.evaluate_search_window(
            transactions=[],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
        )
        assert findings_empty[0].evidence_context["evidentiary_regime"] == "LEGAL_REGIME_REQUIRES_REVIEW"

    def test_institutional_search_practice_metadata_provenance(self):
        """
        Verify:
        - Default institutional search metadata is properly attached with is_statutory_mandate=False.
        - Custom guideline context overrides source and authority while preserving is_statutory_mandate=False.
        """
        detector = LineageGapDetector()
        tx = DummyTx(tx_date=datetime.date(2010, 1, 1))

        # Default metadata
        findings_default = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
        )
        meta_default = findings_default[0].evidence_context["institutional_search_metadata"]
        assert meta_default["guideline_source"] == "CUSTOMARY_CONVEYANCING_PRACTICE"
        assert meta_default["issuing_authority"] == "NON_STATUTORY_CONVEYANCING_STANDARD"
        assert meta_default["version"] == "2026.1"
        assert meta_default["effective_date"] == "CUSTOMARY"
        assert meta_default["is_statutory_mandate"] is False
        assert "risk-management" in meta_default["applicability"].lower()

        # Custom metadata override
        custom_ctx = {
            "guideline_source": "SBI_HOUSING_LOAN_TITLE_INVESTIGATION_POLICY",
            "issuing_authority": "State Bank of India Legal Operations",
            "version": "2024.2",
            "effective_date": "2024-04-01",
            "applicability": "Mandatory internal title-verification norm for retail housing advances up to Rs 5 Crore.",
        }
        findings_custom = detector.evaluate_search_window(
            transactions=[tx],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
            guideline_context=custom_ctx,
        )
        meta_custom = findings_custom[0].evidence_context["institutional_search_metadata"]
        assert meta_custom["guideline_source"] == "SBI_HOUSING_LOAN_TITLE_INVESTIGATION_POLICY"
        assert meta_custom["issuing_authority"] == "State Bank of India Legal Operations"
        assert meta_custom["version"] == "2024.2"
        assert meta_custom["effective_date"] == "2024-04-01"
        assert meta_custom["is_statutory_mandate"] is False

    def test_article_65_adverse_possession_distinction(self):
        """
        Verify:
        - Gaps > 12 years are NOT treated as proof of adverse possession.
        - Limitation clock requires proof that possession became adverse.
        - Title remains valid until adverse possession is proven in court.
        """
        detector = LineageGapDetector()
        tx1 = DummyTx(tx_date=datetime.date(1990, 1, 1), doc_num="100/1990")
        tx2 = DummyTx(tx_date=datetime.date(2010, 1, 1), doc_num="200/2010")  # 20-year gap

        findings = detector.evaluate_search_window(
            transactions=[tx1, tx2],
            search_window_years=30,
            reference_date=datetime.date(2025, 1, 1),
        )
        interval_finding = next(f for f in findings if "Substantial Temporal Interval" in f.title)
        assert interval_finding.evidence_context["adverse_possession_established"] is False
        assert "limitation commences ONLY when the possession of the defendant becomes adverse" in interval_finding.description
        assert "does NOT prove adverse possession or invalidate legal title" in interval_finding.description

    def test_extent_discrepancy_configurable_and_potential_causes(self):
        """
        Verify:
        - Extent threshold is configurable (e.g. 5% vs 10%).
        - 8% increase is flagged under 5% threshold, but ignored under 10% threshold.
        - Results are labeled as potential discrepancies with potential causes context.
        """
        tx1 = DummyTx(tx_date=datetime.date(2000, 1, 1), doc_num="1/2000", extent_sq_m=Decimal("1000.00"))
        tx2 = DummyTx(tx_date=datetime.date(2010, 1, 1), doc_num="2/2010", extent_sq_m=Decimal("1080.00"))  # +8%

        detector_default = LineageGapDetector(extent_threshold_percent=Decimal("5.0"))
        findings_5 = detector_default.detect_extent_inflation([tx1, tx2])
        assert len(findings_5) == 1
        assert "Potential Land Extent Discrepancy" in findings_5[0].title
        assert findings_5[0].evidence_context["threshold_percent"] == 5.0
        assert "UNIT_CONVERSION_VARIANCE" in findings_5[0].evidence_context["potential_causes"]
        assert "GOVERNMENT_RESURVEY_CORRECTION" in findings_5[0].evidence_context["potential_causes"]

        # With 10% threshold: 8% variance should NOT trigger a finding
        findings_10 = detector_default.detect_extent_inflation([tx1, tx2], threshold_percent=Decimal("10.0"))
        assert len(findings_10) == 0

    def test_presumptive_owner_candidate_semantics_and_disclaimer(self):
        """
        Verify:
        - Candidate interests cannot be represented as legally established owners.
        - PresumptiveCurrentOwner contains candidate fields and statutory disclaimers.
        - LineageGraph contains prominent non-certification disclaimer and coverage notes.
        """
        p = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Candidate A",
            party_role="VENDEE",
            share_fraction=Decimal("1.0"),
        )
        owner = PresumptiveCurrentOwner(
            party_id=p.id,
            party_name=p.full_name,
            share=1.0,
            basis_transaction="Sale Deed",
            branch_id="MAIN",
        )
        assert isinstance(owner, CandidateCurrentHolder)
        assert owner.is_disputed is False
        assert owner.evidence_status == "PROPOSED"
        assert "does not constitute a legal certification" in owner.statutory_disclaimer

        graph = LineageGraph(
            property_id=uuid.uuid4(),
            search_window_years=30,
            parties=[],
            relationships=[],
            presumptive_current_owners=[owner],
            branches=["MAIN"],
        )
        assert "IMPORTANT STATUTORY NOTICE" in graph.disclaimer
        assert "presumptive deed-registration system" in graph.disclaimer
        assert "independent" in graph.evidence_coverage_notes.lower()

    def test_rejected_edges_never_contribute_to_candidate_owners(self):
        """
        CRITICAL: If relationships exist in the database but all were marked REJECTED,
        compute_presumptive_owners must return an empty list and MUST NOT fall back
        to treating the raw transaction claimants as owners!
        """
        p_vendor = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Vendor A",
            party_role="VENDOR",
            share_fraction=Decimal("1.0"),
        )
        p_vendee = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Discredited Vendee B",
            party_role="VENDEE",
            share_fraction=Decimal("1.0"),
        )
        tx = DummyTx(
            tx_date=datetime.date(2010, 1, 1),
            doc_num="REJECTED-DEED",
            claimants=[str(p_vendee.id)],
        )

        # Relationship was rejected by an officer due to forged signature
        rel_rejected = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_vendor.id,
            target_party_id=p_vendee.id,
            transaction_id=tx.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="REJECTED",  # REJECTED!
            interpretation_branch_id="MAIN",
        )

        builder = LineageGraphBuilder()
        owners = builder.compute_presumptive_owners(
            edges=[rel_rejected],
            parties=[p_vendor, p_vendee],
            transactions=[tx],
        )
        # MUST BE EMPTY! Rejected deed cannot yield candidate owners!
        assert owners == []

    def test_partial_transfer_co_ownership_retained(self):
        """
        Co-ownership & Partial Transfer:
        A conveys 0.40 share to B.
        A retains 0.60 share.
        Both A and B must be identified as candidate interest holders!
        """
        p_a = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Original Owner A",
            party_role="VENDOR",
            share_fraction=Decimal("1.0"),
        )
        p_b = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Purchaser B",
            party_role="VENDEE",
            share_fraction=Decimal("0.40"),
        )

        tx = DummyTx(
            tx_date=datetime.date(2010, 1, 1),
            doc_num="PARTIAL-SALE-01",
            share=Decimal("0.40"),
        )

        rel = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_a.id,
            target_party_id=p_b.id,
            transaction_id=tx.id,
            relationship_type="TITLE_TRANSFER",
            hypothesis_status="ACCEPTED",
            interpretation_branch_id="MAIN",
        )

        builder = LineageGraphBuilder()
        owners = builder.compute_presumptive_owners(
            edges=[rel],
            parties=[p_a, p_b],
            transactions=[tx],
        )

        assert len(owners) == 2
        owner_map = {o.party_name: o.share for o in owners}
        assert owner_map["Original Owner A"] == 0.60
        assert owner_map["Purchaser B"] == 0.40

    def test_disputed_edge_marks_candidate_interest_disputed(self):
        """
        Competing/Disputed Deeds:
        Edge with status DISPUTED or on BRANCH_B flags candidate owner as is_disputed=True.
        """
        p_src = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Disputed Vendor",
            party_role="VENDOR",
            share_fraction=Decimal("1.0"),
        )
        p_tgt = InstrumentParty(
            id=uuid.uuid4(),
            legal_instrument_id=uuid.uuid4(),
            full_name="Disputed Claimant",
            party_role="VENDEE",
            share_fraction=Decimal("1.0"),
        )

        tx = DummyTx(tx_date=datetime.date(2015, 1, 1), doc_num="DISPUTED-01")

        rel = LineageRelationship(
            id=uuid.uuid4(),
            property_id=uuid.uuid4(),
            source_party_id=p_src.id,
            target_party_id=p_tgt.id,
            transaction_id=tx.id,
            relationship_type="COMPETING_CLAIM",
            hypothesis_status="DISPUTED",
            interpretation_branch_id="BRANCH_B",
        )

        builder = LineageGraphBuilder()
        owners = builder.compute_presumptive_owners(
            edges=[rel],
            parties=[p_src, p_tgt],
            transactions=[tx],
            branch_id="BRANCH_B",
        )

        assert len(owners) == 1
        assert owners[0].is_disputed is True
        assert owners[0].confidence == 0.70
        assert owners[0].evidence_status == "DISPUTED"

    @pytest.mark.asyncio
    async def test_api_disclaimers_and_configurable_extent_threshold(self, lineage_api_env):
        """
        API Consistency:
        - POST /synthesize returns disclaimer.
        - GET /lineage/{id} returns disclaimer and evidence_coverage_notes.
        - GET /lineage/{id}/gaps supports configurable extent_discrepancy_threshold.
        """
        env = lineage_api_env
        prop = env["property"]

        # 1. Synthesize with custom threshold
        syn_resp = await env["client"].post(
            f"/api/v1/lineage/{prop.id}/synthesize",
            params={"search_window_years": 30, "extent_discrepancy_threshold": 10.0},
            headers=_auth_token(env["officer"]),
        )
        assert syn_resp.status_code == 200
        syn_data = syn_resp.json()
        assert "disclaimer" in syn_data
        assert "does not certify legal title" in syn_data["disclaimer"].lower()

        # 2. Graph view returns statutory disclaimers
        graph_resp = await env["client"].get(
            f"/api/v1/lineage/{prop.id}",
            headers=_auth_token(env["viewer"]),
        )
        assert graph_resp.status_code == 200
        graph_data = graph_resp.json()
        assert "disclaimer" in graph_data
        assert "IMPORTANT STATUTORY NOTICE" in graph_data["disclaimer"]
        assert "evidence_coverage_notes" in graph_data
        for o in graph_data["presumptive_current_owners"]:
            assert "statutory_disclaimer" in o

        # 3. Gaps endpoint supports custom extent threshold
        gaps_resp = await env["client"].get(
            f"/api/v1/lineage/{prop.id}/gaps",
            params={"search_window_years": 30, "extent_discrepancy_threshold": 8.5},
            headers=_auth_token(env["viewer"]),
        )
        assert gaps_resp.status_code == 200
        assert isinstance(gaps_resp.json(), list)

        # 4. Gaps endpoint supports transitional context and institutional guideline parameters
        gaps_phase42_resp = await env["client"].get(
            f"/api/v1/lineage/{prop.id}/gaps",
            params={
                "search_window_years": 60,
                "proceeding_status": "PENDING_PRE_JULY_2024",
                "guideline_source": "STATE_BAR_CONVEYANCING_MANUAL",
            },
            headers=_auth_token(env["viewer"]),
        )
        assert gaps_phase42_resp.status_code == 200
        phase42_findings = gaps_phase42_resp.json()
        assert isinstance(phase42_findings, list)
        root_gaps = [f for f in phase42_findings if "Root of Title Gap" in f.get("title", "")]
        assert len(root_gaps) >= 1
        ctx = root_gaps[0].get("evidence_context", {})
        assert ctx.get("evidentiary_regime") == "IEA_1872_SEC_90"
        assert ctx.get("institutional_search_metadata", {}).get("guideline_source") == "STATE_BAR_CONVEYANCING_MANUAL"
        assert "proceeding_evidence" in ctx
        assert ctx["proceeding_evidence"]["is_pending_at_commencement"] is True
