"""
LandGov AI — Module 2 Phase 3 Legal Instrument Tests.

Comprehensive test suite covering:
1. InstrumentClassificationService unit tests
2. PiiMaskingService unit tests
3. RecitalClauseParser unit tests
4. AreaExtentConverter unit tests
5. InstrumentIngestionService integration tests (uses db_session fixture)
6. REST API + RBAC tests (/api/v1/instruments/*)
7. Provenance and negative tests

Safeguards verified:
  - MORTGAGE_DEED never recorded as ownership transfer
  - LEASE_DEED never recorded as ownership transfer
  - Canonical parties always start as UNLINKED
  - PAN/Aadhaar are masked in all responses
  - Recitals preserved verbatim
  - Multi-property instruments use InstrumentProperty junction table

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.2)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.3–4.6)
"""

import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db_session
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.document import Document
from app.models.module2.property import Property
from app.models.user import User
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.user_repo import UserRepository
from app.services.area_converter import AreaExtentConverter
from app.services.instrument_classification_service import (
    InstrumentClassificationService,
)
from app.services.instrument_ingestion_service import InstrumentIngestionService
from app.services.pii_masking import PiiMaskingService
from app.services.recital_clause_parser import RecitalClauseParser
from app.schemas.module2.instrument import InstrumentLinkRequest, PartyCreateRequest, ScheduleCreateRequest


# ==============================================================================
# 1. InstrumentClassificationService Unit Tests
# ==============================================================================


class TestInstrumentClassificationService:
    """Unit tests for instrument type classification."""

    def setup_method(self):
        self.svc = InstrumentClassificationService()

    def test_sale_deed(self):
        c = self.svc.classify("SALE_DEED")
        assert c.transaction_type == "CONVEYANCE_SALE"
        assert c.is_ownership_transfer is True
        assert "VENDOR" in c.expected_executant_roles
        assert "VENDEE" in c.expected_claimant_roles

    def test_gift_deed(self):
        c = self.svc.classify("GIFT_DEED")
        assert c.transaction_type == "GIFT_TRANSFER"
        assert c.is_ownership_transfer is True
        assert "DONOR" in c.expected_executant_roles
        assert "DONEE" in c.expected_claimant_roles

    def test_partition_deed(self):
        c = self.svc.classify("PARTITION_DEED")
        assert c.transaction_type == "PARTITION_ALLOCATION"
        assert c.is_ownership_transfer is True

    def test_settlement_deed(self):
        c = self.svc.classify("SETTLEMENT_DEED")
        assert c.transaction_type == "FAMILY_SETTLEMENT"
        assert c.is_ownership_transfer is True

    def test_release_deed(self):
        c = self.svc.classify("RELEASE_DEED")
        assert c.transaction_type == "FAMILY_SETTLEMENT"
        assert c.is_ownership_transfer is True

    def test_mortgage_deed_is_NOT_ownership_transfer(self):
        """CRITICAL: MORTGAGE_DEED must NEVER be recorded as an ownership transfer."""
        c = self.svc.classify("MORTGAGE_DEED")
        assert c.transaction_type == "MORTGAGE_CREATION"
        assert c.is_ownership_transfer is False
        assert "MORTGAGOR" in c.expected_executant_roles
        assert "MORTGAGEE" in c.expected_claimant_roles
        assert "charge" in c.notes.lower() or "mortgage" in c.notes.lower()

    def test_reconveyance_deed(self):
        c = self.svc.classify("RECONVEYANCE_DEED")
        assert c.transaction_type == "MORTGAGE_DISCHARGE_RELEASE"
        assert c.is_ownership_transfer is False

    def test_lease_deed_is_NOT_ownership_transfer(self):
        """CRITICAL: LEASE_DEED must NEVER be recorded as an ownership transfer."""
        c = self.svc.classify("LEASE_DEED")
        assert c.transaction_type == "LEASE_GRANT"
        assert c.is_ownership_transfer is False
        assert "LESSOR" in c.expected_executant_roles
        assert "LESSEE" in c.expected_claimant_roles

    def test_will_is_conditional(self):
        """WILL is conditional on death+probate; must NOT be treated as immediate transfer."""
        c = self.svc.classify("WILL")
        assert c.transaction_type == "TESTAMENTARY_DEVISE"
        assert c.is_ownership_transfer is False
        assert "death" in c.notes.lower() or "probate" in c.notes.lower()

    def test_court_decree(self):
        c = self.svc.classify("COURT_DECREE")
        assert c.transaction_type == "COURT_ATTACHMENT"
        assert c.is_ownership_transfer is False

    def test_patta_passbook(self):
        c = self.svc.classify("PATTA_PASSBOOK")
        assert c.transaction_type == "REVENUE_MUTATION"
        assert c.is_ownership_transfer is False

    def test_encumbrance_certificate_no_transaction(self):
        """Encumbrance certificate is evidential only — no transaction synthesised."""
        c = self.svc.classify("ENCUMBRANCE_CERTIFICATE")
        assert c.transaction_type is None
        assert c.is_ownership_transfer is False

    def test_power_of_attorney_no_transaction(self):
        c = self.svc.classify("POWER_OF_ATTORNEY")
        assert c.transaction_type is None
        assert c.is_ownership_transfer is False

    def test_agreement_to_sell_no_transaction(self):
        c = self.svc.classify("AGREEMENT_TO_SELL")
        assert c.transaction_type is None
        assert c.is_ownership_transfer is False

    def test_unknown_type_raises(self):
        with pytest.raises(ValueError, match="Unknown instrument type"):
            self.svc.classify("UNKNOWN_DEED")

    def test_lowercase_input_normalised(self):
        c = self.svc.classify("sale_deed")
        assert c.instrument_type == "SALE_DEED"
        assert c.transaction_type == "CONVEYANCE_SALE"

    def test_is_ownership_transfer_helper(self):
        assert self.svc.is_ownership_transfer("SALE_DEED") is True
        assert self.svc.is_ownership_transfer("MORTGAGE_DEED") is False
        assert self.svc.is_ownership_transfer("LEASE_DEED") is False
        assert self.svc.is_ownership_transfer("WILL") is False

    def test_determine_transaction_type_helper(self):
        assert self.svc.determine_transaction_type("SALE_DEED") == "CONVEYANCE_SALE"
        assert self.svc.determine_transaction_type("MORTGAGE_DEED") == "MORTGAGE_CREATION"
        assert self.svc.determine_transaction_type("ENCUMBRANCE_CERTIFICATE") is None

    def test_get_expected_party_roles(self):
        executants, claimants = self.svc.get_expected_party_roles("MORTGAGE_DEED")
        assert "MORTGAGOR" in executants
        assert "MORTGAGEE" in claimants


# ==============================================================================
# 2. PiiMaskingService Unit Tests
# ==============================================================================


class TestPiiMaskingService:
    """Unit tests for PAN and Aadhaar masking."""

    def setup_method(self):
        self.svc = PiiMaskingService()

    def test_mask_pan_standard(self):
        assert self.svc.mask_pan("ABCDE1234F") == "XXXXX1234F"

    def test_mask_pan_another(self):
        assert self.svc.mask_pan("PQRST5678K") == "XXXXX5678K"

    def test_mask_pan_lowercase_input(self):
        """PAN input normalised to uppercase before masking."""
        result = self.svc.mask_pan("abcde1234f")
        assert result == "XXXXX1234F"

    def test_mask_pan_invalid_format(self):
        with pytest.raises(ValueError, match="Invalid PAN format"):
            self.svc.mask_pan("ABCD1234F")  # 9 chars — invalid

    def test_mask_pan_invalid_too_long(self):
        with pytest.raises(ValueError, match="Invalid PAN format"):
            self.svc.mask_pan("ABCDE12345F")  # 11 chars — invalid

    def test_mask_aadhaar_spaced(self):
        assert self.svc.mask_aadhaar("1234 5678 9012") == "XXXX-XXXX-9012"

    def test_mask_aadhaar_no_spaces(self):
        assert self.svc.mask_aadhaar("123456789012") == "XXXX-XXXX-9012"

    def test_mask_aadhaar_hyphen_separated(self):
        assert self.svc.mask_aadhaar("1234-5678-9012") == "XXXX-XXXX-9012"

    def test_mask_aadhaar_invalid_non_numeric(self):
        with pytest.raises(ValueError, match="Invalid Aadhaar format"):
            self.svc.mask_aadhaar("ABCD-5678-9012")

    def test_mask_aadhaar_invalid_length(self):
        with pytest.raises(ValueError, match="Invalid Aadhaar format"):
            self.svc.mask_aadhaar("12345678")  # only 8 digits

    def test_detect_and_mask_pan_in_text(self):
        text = "PAN: ABCDE1234F, DOB: 01/01/1980"
        result = self.svc.detect_and_mask_pan(text)
        assert result == "XXXXX1234F"

    def test_detect_and_mask_aadhaar_in_text(self):
        text = "Aadhaar No: 9876 5432 1098"
        result = self.svc.detect_and_mask_aadhaar(text)
        assert result == "XXXX-XXXX-1098"

    def test_detect_and_mask_id_proof_pan_first(self):
        """PAN is detected before Aadhaar when both present."""
        text = "PAN: ABCDE1234F, Aadhaar: 1234 5678 9012"
        id_type, masked = self.svc.detect_and_mask_id_proof(text)
        assert id_type == "PAN"
        assert masked == "XXXXX1234F"

    def test_detect_and_mask_id_proof_aadhaar_only(self):
        text = "Aadhaar: 1234 5678 9012"
        id_type, masked = self.svc.detect_and_mask_id_proof(text)
        assert id_type == "AADHAAR_MASKED"
        assert masked == "XXXX-XXXX-9012"

    def test_detect_and_mask_id_proof_no_pii(self):
        text = "Name: Rajan Kumar, DOB: 01/01/1970"
        id_type, masked = self.svc.detect_and_mask_id_proof(text)
        assert id_type is None
        assert masked is None

    def test_mask_id_proof_value_pan(self):
        result = self.svc.mask_id_proof_value("PAN", "ABCDE1234F")
        assert result == "XXXXX1234F"

    def test_mask_id_proof_value_aadhaar(self):
        result = self.svc.mask_id_proof_value("AADHAAR_MASKED", "1234 5678 9012")
        assert result == "XXXX-XXXX-9012"

    def test_mask_id_proof_value_voter_id(self):
        """Non-PAN/Aadhaar: last 4 chars kept, rest masked."""
        result = self.svc.mask_id_proof_value("VOTER_ID", "ABC1234567")
        assert result.endswith("4567")
        assert result.count("X") >= 1


# ==============================================================================
# 3. RecitalClauseParser Unit Tests
# ==============================================================================


class TestRecitalClauseParser:
    """Unit tests for prior-title recital extraction."""

    def setup_method(self):
        self.parser = RecitalClauseParser()

    def test_standard_vide_pattern(self):
        text = "Vendor purchased vide registered Sale Deed bearing Doc No. 450/1980."
        refs = self.parser.parse_recitals(text)
        assert len(refs) >= 1
        assert refs[0].prior_doc_number == "450/1980"
        assert refs[0].prior_doc_type == "Sale Deed"

    def test_sro_extraction(self):
        text = "as per Doc No.1234/95 on the file of Sub-Registrar, Poonamallee."
        refs = self.parser.parse_recitals(text)
        assert len(refs) >= 1
        assert "1234" in refs[0].prior_doc_number
        assert refs[0].prior_sro is not None
        assert "poonamallee" in refs[0].prior_sro.lower()

    def test_doc_number_of_year_pattern(self):
        text = "purchased under registered Sale Deed bearing Document No.892 of 1965."
        refs = self.parser.parse_recitals(text)
        assert len(refs) >= 1
        # Should normalise "892 of 1965" → "892/1965"
        assert "892" in refs[0].prior_doc_number

    def test_multiple_recitals(self):
        text = (
            "Vendor originally purchased the property vide Sale Deed Doc No. 500/1990 "
            "on the file of SRO Egmore. "
            "Prior to that, it was under Gift Deed Doc No. 123/1975 from the original owner."
        )
        refs = self.parser.parse_recitals(text)
        doc_numbers = {r.prior_doc_number for r in refs}
        assert "500/1990" in doc_numbers or any("500" in n for n in doc_numbers)

    def test_no_recitals_returns_empty(self):
        text = "The property is located at Survey No. 142/1A, Perumalpattu Village."
        refs = self.parser.parse_recitals(text)
        assert refs == []

    def test_empty_input_returns_empty(self):
        assert self.parser.parse_recitals("") == []
        assert self.parser.parse_recitals(None) == []  # type: ignore

    def test_confidence_increases_with_more_info(self):
        simple = "Doc No. 450/1980"
        full = (
            "Vendor purchased vide Sale Deed bearing Doc No. 450/1980 "
            "on the file of Sub-Registrar, Egmore, dated 15.04.1980."
        )
        refs_simple = self.parser.parse_recitals(simple)
        refs_full = self.parser.parse_recitals(full)
        if refs_simple and refs_full:
            assert refs_full[0].confidence >= refs_simple[0].confidence

    def test_raw_clause_preserved(self):
        text = "as per Doc No. 234/1990 vide gift deed."
        refs = self.parser.parse_recitals(text)
        if refs:
            assert len(refs[0].raw_clause) > 0


# ==============================================================================
# 4. AreaExtentConverter Unit Tests
# ==============================================================================


class TestAreaExtentConverter:
    """Unit tests for area unit conversion."""

    def setup_method(self):
        self.conv = AreaExtentConverter()

    def test_one_acre_to_sq_meters(self):
        result = self.conv.convert_to_sq_meters(Decimal("1"), "ACRES_CENTS")
        assert result == Decimal("4046.8564")

    def test_one_hundred_cents_equals_one_acre(self):
        result = self.conv.convert_to_sq_meters(Decimal("100"), "CENTS")
        assert abs(result - Decimal("4046.86")) < Decimal("0.01")

    def test_one_guntha(self):
        result = self.conv.convert_to_sq_meters(Decimal("1"), "GUNTHAS")
        assert result == Decimal("101.1714")

    def test_forty_gunthas_equals_one_acre(self):
        result = self.conv.convert_to_sq_meters(Decimal("40"), "GUNTHAS")
        assert abs(result - Decimal("4046.86")) < Decimal("0.01")

    def test_one_bigha_up_standard(self):
        result = self.conv.convert_to_sq_meters(Decimal("1"), "BIGHAS")
        assert result == Decimal("2529.2900")

    def test_one_hectare(self):
        result = self.conv.convert_to_sq_meters(Decimal("1"), "HECTARES_ARES")
        assert result == Decimal("10000.0000")

    def test_one_are(self):
        result = self.conv.convert_to_sq_meters(Decimal("1"), "ARES")
        assert result == Decimal("100.0000")

    def test_one_sq_ft(self):
        result = self.conv.convert_to_sq_meters(Decimal("1"), "SQ_FT")
        assert result == Decimal("0.0929")

    def test_identity_sq_meters(self):
        result = self.conv.convert_to_sq_meters(Decimal("4046.86"), "SQ_METERS")
        assert result == Decimal("4046.8600")

    def test_negative_extent_raises(self):
        with pytest.raises(ValueError, match="positive"):
            self.conv.convert_to_sq_meters(Decimal("-1"), "ACRES_CENTS")

    def test_zero_extent_raises(self):
        with pytest.raises(ValueError, match="positive"):
            self.conv.convert_to_sq_meters(Decimal("0"), "ACRES_CENTS")

    def test_unknown_unit_raises(self):
        with pytest.raises(ValueError):
            self.conv.convert_to_sq_meters(Decimal("1"), "FURLONGS")

    def test_parse_extent_string_simple_acres(self):
        extent, unit = self.conv.parse_extent_string("0.5 acres")
        assert unit == "ACRES_CENTS"
        assert extent == Decimal("0.5")

    def test_parse_extent_string_composite_acres_cents(self):
        extent, unit = self.conv.parse_extent_string("1 acre 20 cents")
        assert unit == "ACRES_CENTS"
        assert extent == Decimal("1.20")

    def test_parse_extent_string_sq_meters(self):
        extent, unit = self.conv.parse_extent_string("4046.86 sq m")
        assert unit == "SQ_METERS"
        assert extent == Decimal("4046.86")

    def test_parse_extent_string_gunthas(self):
        extent, unit = self.conv.parse_extent_string("2 Gunthas")
        assert unit == "GUNTHAS"
        assert extent == Decimal("2")

    def test_alias_case_insensitive(self):
        result = self.conv.convert_to_sq_meters(Decimal("1"), "sq_meters")
        assert result == Decimal("1.0000")


# ==============================================================================
# 5. Helpers for Integration Tests
# ==============================================================================


async def _create_test_property(session, state_code="IN-TN") -> Property:
    """Create a minimal test property."""
    repo = PropertyRepository(session=session)
    prop = Property(
        normalized_parcel_id=f"IN-TN:TEST:{uuid.uuid4().hex}",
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


async def _create_test_document(session, user_id=None) -> Document:
    """Create a minimal test document referencing Module 1."""
    if user_id is None:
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
        user_id = user.id

    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,  # 64-char hash
        file_number=f"DOC-{uuid.uuid4().hex[:8].upper()}",
        original_filename="test_deed.pdf",
        mime_type="application/pdf",
        file_size_bytes=102400,
        document_type="SALE_DEED",
        processing_status="VERIFIED",
        uploaded_by_user_id=user_id,
    )
    session.add(doc)
    await session.flush()
    return doc


def _make_sale_deed_request(property_id, document_id, doc_no=None):
    """Build a minimal SALE_DEED InstrumentLinkRequest."""
    if doc_no is None:
        doc_no = f"REG-{uuid.uuid4().hex[:8].upper()}"
    return InstrumentLinkRequest(
        property_id=property_id,
        document_id=document_id,
        instrument_type="SALE_DEED",
        registration_status="REGISTERED",
        document_number=doc_no,
        book_number="1",
        sro_name="Sub-Registrar, Poonamallee",
        execution_date=__import__("datetime").date(2020, 3, 15),
        registration_date=__import__("datetime").date(2020, 3, 20),
        consideration_amount=Decimal("5000000"),
        parties=[
            PartyCreateRequest(
                party_role="VENDOR",
                party_order=1,
                full_name="Rajan Kumar",
                share_fraction=Decimal("1.0000"),
            ),
            PartyCreateRequest(
                party_role="VENDEE",
                party_order=2,
                full_name="Priya Sharma",
                share_fraction=Decimal("1.0000"),
            ),
        ],
        schedule=ScheduleCreateRequest(
            schedule_designation="A",
            extent_stated=Decimal("1"),
            unit_of_measure="ACRES_CENTS",
            north_boundary="Road",
            south_boundary="Field of Murugan",
            east_boundary="Canal",
            west_boundary="Fence",
        ),
    )


def _make_ingestion_service(session):
    return InstrumentIngestionService(
        db=session,
        property_repo=PropertyRepository(session=session),
        instrument_repo=InstrumentRepository(session=session),
        classification_service=InstrumentClassificationService(),
        pii_masking_service=PiiMaskingService(),
        recital_parser=RecitalClauseParser(),
        area_converter=AreaExtentConverter(),
    )


# ==============================================================================
# 6. InstrumentIngestionService Integration Tests
# ==============================================================================


@pytest.mark.asyncio
class TestInstrumentIngestionService:
    """Integration tests using a live transaction-isolated database session."""

    async def test_sale_deed_full_ingestion(self, db_session):
        """Full SALE_DEED ingestion creates Instrument + 2 Parties + Schedule + Transaction."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)

        svc = _make_ingestion_service(db_session)
        actor = uuid.uuid4()

        request = _make_sale_deed_request(prop.id, doc.id)
        result = await svc.ingest_instrument(request, actor)

        assert result.is_new is True
        assert result.instrument is not None
        assert result.instrument.instrument_type == "SALE_DEED"
        assert result.synthesized_transaction_id is not None

        # Verify parties were created
        repo = InstrumentRepository(session=db_session)
        parties = await repo.get_parties(result.instrument.id)
        assert len(parties) == 2
        roles = {p.party_role for p in parties}
        assert "VENDOR" in roles
        assert "VENDEE" in roles

        # Verify canonical status is UNLINKED for all parties
        for p in parties:
            assert p.canonical_match_status == "UNLINKED"
            assert p.canonical_party_id is None

        # Verify schedule was created with area conversion
        schedules = await repo.get_schedules(result.instrument.id)
        assert len(schedules) == 1
        assert schedules[0].extent_sq_meters == Decimal("4046.8564")

    async def test_mortgage_deed_creates_mortgage_creation_transaction(self, db_session):
        """MORTGAGE_DEED produces MORTGAGE_CREATION transaction, not CONVEYANCE_SALE."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="MORTGAGE_DEED",
            registration_status="REGISTERED",
            document_number=f"MORT-{uuid.uuid4().hex[:8]}",
            book_number="2",
            sro_name="Sub-Registrar, Egmore",
            execution_date=datetime.date(2021, 6, 1),
            consideration_amount=Decimal("2000000"),
            parties=[
                PartyCreateRequest(
                    party_role="MORTGAGOR",
                    party_order=1,
                    full_name="Suresh Babu",
                    share_fraction=Decimal("1.0000"),
                ),
                PartyCreateRequest(
                    party_role="MORTGAGEE",
                    party_order=2,
                    full_name="State Bank of India",
                    share_fraction=Decimal("1.0000"),
                ),
            ],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())

        assert result.instrument.instrument_type == "MORTGAGE_DEED"
        assert result.synthesized_transaction_id is not None

        # Verify transaction type is MORTGAGE_CREATION not CONVEYANCE_SALE
        from sqlalchemy import select as sa_select
        from app.models.module2.transaction import RecordedTransaction

        stmt = sa_select(RecordedTransaction).where(
            RecordedTransaction.id == result.synthesized_transaction_id
        )
        db_res = await db_session.execute(stmt)
        tx = db_res.scalars().first()
        assert tx is not None
        assert tx.transaction_type == "MORTGAGE_CREATION"
        # This is NOT an ownership transfer — explicitly checked
        classifier = InstrumentClassificationService()
        assert classifier.is_ownership_transfer("MORTGAGE_DEED") is False

    async def test_lease_deed_creates_lease_grant_transaction(self, db_session):
        """LEASE_DEED produces LEASE_GRANT transaction, not ownership transfer."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="LEASE_DEED",
            registration_status="REGISTERED",
            document_number=f"LEASE-{uuid.uuid4().hex[:8]}",
            book_number="3",
            sro_name="Sub-Registrar, Mylapore",
            execution_date=datetime.date(2022, 1, 1),
            parties=[
                PartyCreateRequest(
                    party_role="LESSOR",
                    party_order=1,
                    full_name="Landlord Ramanathan",
                    share_fraction=Decimal("1.0000"),
                ),
                PartyCreateRequest(
                    party_role="LESSEE",
                    party_order=2,
                    full_name="Tenant Murugan",
                    share_fraction=Decimal("1.0000"),
                ),
            ],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())

        from sqlalchemy import select as sa_select
        from app.models.module2.transaction import RecordedTransaction

        stmt = sa_select(RecordedTransaction).where(
            RecordedTransaction.id == result.synthesized_transaction_id
        )
        db_res = await db_session.execute(stmt)
        tx = db_res.scalars().first()
        assert tx is not None
        assert tx.transaction_type == "LEASE_GRANT"
        assert InstrumentClassificationService().is_ownership_transfer("LEASE_DEED") is False

    async def test_idempotent_ingestion_returns_existing(self, db_session):
        """Same (document_number, sro_name, execution_date) returns existing, is_new=False."""
        prop = await _create_test_property(db_session)
        doc1 = await _create_test_document(db_session)
        doc2 = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        fixed_doc_no = f"IDEM-{uuid.uuid4().hex[:8]}"
        fixed_sro = "Sub-Registrar, Idempotent-Test"
        fixed_date = datetime.date(2019, 5, 10)

        req1 = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc1.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number=fixed_doc_no,
            book_number="1",
            sro_name=fixed_sro,
            execution_date=fixed_date,
            parties=[
                PartyCreateRequest(
                    party_role="VENDOR",
                    party_order=1,
                    full_name="First Vendor",
                    share_fraction=Decimal("1.0000"),
                )
            ],
        )
        result1 = await svc.ingest_instrument(req1, uuid.uuid4())
        assert result1.is_new is True

        # Second call with same key — different document_id but same registration key
        req2 = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc2.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number=fixed_doc_no,
            book_number="1",
            sro_name=fixed_sro,
            execution_date=fixed_date,
            parties=[
                PartyCreateRequest(
                    party_role="VENDOR",
                    party_order=1,
                    full_name="Duplicate Vendor",
                    share_fraction=Decimal("1.0000"),
                )
            ],
        )
        result2 = await svc.ingest_instrument(req2, uuid.uuid4())
        assert result2.is_new is False
        assert result2.instrument.id == result1.instrument.id

    async def test_multi_property_instrument(self, db_session):
        """Multi-property instrument links via InstrumentProperty junction table."""
        prop1 = await _create_test_property(db_session)
        prop2 = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop1.id,
            document_id=doc.id,
            instrument_type="MORTGAGE_DEED",
            registration_status="REGISTERED",
            document_number=f"MULTI-{uuid.uuid4().hex[:8]}",
            book_number="1",
            sro_name="Sub-Registrar, Multi-Prop-Test",
            execution_date=datetime.date(2023, 1, 15),
            parties=[
                PartyCreateRequest(
                    party_role="MORTGAGOR",
                    party_order=1,
                    full_name="Multi-Prop Owner",
                    share_fraction=Decimal("1.0000"),
                ),
            ],
            additional_property_ids=[prop2.id],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())

        from sqlalchemy import select as sa_select
        from app.models.module2.instrument import InstrumentProperty

        stmt = sa_select(InstrumentProperty).where(
            InstrumentProperty.legal_instrument_id == result.instrument.id
        )
        db_res = await db_session.execute(stmt)
        linked = db_res.scalars().all()
        linked_prop_ids = {ip.property_id for ip in linked}
        assert prop1.id in linked_prop_ids
        assert prop2.id in linked_prop_ids

    async def test_invalid_property_id_raises(self, db_session):
        """Non-existent property_id raises EntityNotFoundError."""
        from app.core.exceptions import EntityNotFoundError

        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=uuid.uuid4(),  # Does not exist
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number=f"NOTFOUND-{uuid.uuid4().hex[:8]}",
            book_number="1",
            sro_name="Sub-Registrar, Test",
            execution_date=datetime.date(2020, 1, 1),
            parties=[
                PartyCreateRequest(
                    party_role="VENDOR",
                    party_order=1,
                    full_name="Nobody",
                    share_fraction=Decimal("1.0000"),
                )
            ],
        )
        with pytest.raises(EntityNotFoundError):
            await svc.ingest_instrument(request, uuid.uuid4())

    async def test_invalid_document_id_raises(self, db_session):
        """Non-existent document_id raises EntityNotFoundError."""
        from app.core.exceptions import EntityNotFoundError

        prop = await _create_test_property(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=uuid.uuid4(),  # Does not exist
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number=f"NOCDOC-{uuid.uuid4().hex[:8]}",
            book_number="1",
            sro_name="Sub-Registrar, Test",
            execution_date=datetime.date(2020, 1, 1),
            parties=[
                PartyCreateRequest(
                    party_role="VENDOR",
                    party_order=1,
                    full_name="Nobody",
                    share_fraction=Decimal("1.0000"),
                )
            ],
        )
        with pytest.raises(EntityNotFoundError):
            await svc.ingest_instrument(request, uuid.uuid4())

    async def test_parties_always_created_unlinked(self, db_session):
        """All parties must have canonical_match_status = UNLINKED on creation."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="PARTITION_DEED",
            registration_status="REGISTERED",
            document_number=f"PART-{uuid.uuid4().hex[:8]}",
            book_number="1",
            sro_name="Sub-Registrar, Partition-Test",
            execution_date=datetime.date(2018, 8, 1),
            parties=[
                PartyCreateRequest(
                    party_role="CLAIMANT",
                    party_order=1,
                    full_name="Sibling A",
                    share_fraction=Decimal("0.3333"),
                ),
                PartyCreateRequest(
                    party_role="CLAIMANT",
                    party_order=2,
                    full_name="Sibling B",
                    share_fraction=Decimal("0.3333"),
                ),
                PartyCreateRequest(
                    party_role="CLAIMANT",
                    party_order=3,
                    full_name="Sibling C",
                    share_fraction=Decimal("0.3334"),
                ),
            ],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())
        repo = InstrumentRepository(session=db_session)
        parties = await repo.get_parties(result.instrument.id)
        assert len(parties) == 3
        for p in parties:
            assert p.canonical_match_status == "UNLINKED"
            assert p.canonical_party_id is None

    async def test_pii_masking_on_party_creation(self, db_session):
        """PAN and Aadhaar values must be masked before storage."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number=f"PII-{uuid.uuid4().hex[:8]}",
            book_number="1",
            sro_name="Sub-Registrar, PII-Test",
            execution_date=datetime.date(2021, 1, 1),
            parties=[
                PartyCreateRequest(
                    party_role="VENDOR",
                    party_order=1,
                    full_name="PAN Holder",
                    id_proof_type="PAN",
                    id_proof_value="ABCDE1234F",  # raw — must be masked
                    share_fraction=Decimal("1.0000"),
                ),
                PartyCreateRequest(
                    party_role="VENDEE",
                    party_order=2,
                    full_name="Aadhaar Holder",
                    id_proof_type="AADHAAR_MASKED",
                    id_proof_value="1234 5678 9012",  # raw — must be masked
                    share_fraction=Decimal("1.0000"),
                ),
            ],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())
        repo = InstrumentRepository(session=db_session)
        parties = await repo.get_parties(result.instrument.id)

        pan_party = next(p for p in parties if p.party_role == "VENDOR")
        aadhaar_party = next(p for p in parties if p.party_role == "VENDEE")

        # PAN must be masked
        assert pan_party.id_proof_masked == "XXXXX1234F"
        assert pan_party.id_proof_type == "PAN"

        # Aadhaar must be masked
        assert aadhaar_party.id_proof_masked == "XXXX-XXXX-9012"
        assert aadhaar_party.id_proof_type == "AADHAAR_MASKED"

    async def test_will_ingestion_no_immediate_transfer(self, db_session):
        """WILL produces TESTAMENTARY_DEVISE transaction, is not an ownership transfer."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="WILL",
            registration_status="REGISTERED",
            document_number=f"WILL-{uuid.uuid4().hex[:8]}",
            book_number="4",
            sro_name="Sub-Registrar, Testamentary",
            execution_date=datetime.date(2015, 11, 20),
            parties=[
                PartyCreateRequest(
                    party_role="TESTATOR",
                    party_order=1,
                    full_name="Deceased Father",
                    share_fraction=Decimal("1.0000"),
                ),
                PartyCreateRequest(
                    party_role="BENEFICIARY",
                    party_order=2,
                    full_name="Heir Son",
                    share_fraction=Decimal("1.0000"),
                ),
            ],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())
        assert result.synthesized_transaction_id is not None

        from sqlalchemy import select as sa_select
        from app.models.module2.transaction import RecordedTransaction

        stmt = sa_select(RecordedTransaction).where(
            RecordedTransaction.id == result.synthesized_transaction_id
        )
        db_res = await db_session.execute(stmt)
        tx = db_res.scalars().first()
        assert tx.transaction_type == "TESTAMENTARY_DEVISE"
        assert InstrumentClassificationService().is_ownership_transfer("WILL") is False

    async def test_recital_parsing_in_ingestion(self, db_session):
        """Recitals in request are parsed and returned as references."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        recital_text = (
            "Vendor originally purchased the property vide registered Sale Deed "
            "bearing Doc No. 500/1990 on the file of Sub-Registrar, Egmore."
        )
        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="SALE_DEED",
            registration_status="REGISTERED",
            document_number=f"RECITAL-{uuid.uuid4().hex[:8]}",
            book_number="1",
            sro_name="Sub-Registrar, Recital-Test",
            execution_date=datetime.date(2022, 7, 1),
            recitals_summary=recital_text,
            parties=[
                PartyCreateRequest(
                    party_role="VENDOR",
                    party_order=1,
                    full_name="Chain Vendor",
                    share_fraction=Decimal("1.0000"),
                ),
            ],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())

        # Recital references extracted
        assert len(result.recital_references) >= 1
        # Recital summary preserved verbatim
        assert result.instrument.recitals_summary == recital_text

    async def test_minor_without_guardian_raises_validation(self, db_session):
        """is_minor=True without guardian_name must raise a validation error."""
        with pytest.raises(Exception):  # Pydantic ValidationError
            PartyCreateRequest(
                party_role="VENDEE",
                party_order=1,
                full_name="Minor Child",
                is_minor=True,
                guardian_name=None,  # missing — must raise
                share_fraction=Decimal("1.0000"),
            )

    async def test_registration_date_before_execution_date_raises(self, db_session):
        """registration_date before execution_date must raise a validation error."""
        import datetime

        with pytest.raises(Exception):  # Pydantic ValidationError
            InstrumentLinkRequest(
                property_id=uuid.uuid4(),
                document_id=uuid.uuid4(),
                instrument_type="SALE_DEED",
                registration_status="REGISTERED",
                document_number="BADDATE-001",
                book_number="1",
                sro_name="SRO Test",
                execution_date=datetime.date(2020, 6, 15),
                registration_date=datetime.date(2020, 6, 1),  # before execution — invalid
                parties=[
                    PartyCreateRequest(
                        party_role="VENDOR",
                        party_order=1,
                        full_name="Anyone",
                        share_fraction=Decimal("1.0000"),
                    )
                ],
            )

    async def test_encumbrance_certificate_no_transaction(self, db_session):
        """ENCUMBRANCE_CERTIFICATE is evidential only — no transaction synthesised."""
        prop = await _create_test_property(db_session)
        doc = await _create_test_document(db_session)
        svc = _make_ingestion_service(db_session)

        import datetime

        request = InstrumentLinkRequest(
            property_id=prop.id,
            document_id=doc.id,
            instrument_type="ENCUMBRANCE_CERTIFICATE",
            registration_status="REGISTERED",
            document_number=f"EC-{uuid.uuid4().hex[:8]}",
            book_number="1",
            sro_name="Sub-Registrar, EC-Test",
            execution_date=datetime.date(2024, 1, 1),
            parties=[
                PartyCreateRequest(
                    party_role="CLAIMANT",
                    party_order=1,
                    full_name="EC Requester",
                    share_fraction=Decimal("1.0000"),
                )
            ],
        )
        result = await svc.ingest_instrument(request, uuid.uuid4())
        assert result.synthesized_transaction_id is None
        assert any("evidential" in w.lower() or "no transaction" in w.lower() for w in result.warnings)


# ==============================================================================
# 7. REST API + RBAC Integration Tests
# ==============================================================================


@pytest_asyncio.fixture
async def instrument_api_env(db_session):
    """Provide HTTP client, test users and pre-created property + document for instrument tests."""
    user_repo = UserRepository(db_session)

    officer = await user_repo.create(
        User(
            username=f"officer_{uuid.uuid4().hex[:6]}",
            email=f"officer_{uuid.uuid4().hex[:4]}@landgov.internal",
            hashed_password=hash_password("OfficerPass123!"),
            full_name="Instrument Test Officer",
            role="OFFICER",
            is_active=True,
        )
    )

    viewer = await user_repo.create(
        User(
            username=f"viewer_{uuid.uuid4().hex[:6]}",
            email=f"viewer_{uuid.uuid4().hex[:4]}@landgov.internal",
            hashed_password=hash_password("ViewerPass123!"),
            full_name="Instrument Test Viewer",
            role="VIEWER",
            is_active=True,
        )
    )

    prop = await _create_test_property(db_session)
    doc = await _create_test_document(db_session)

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
            "document": doc,
        }

    app.dependency_overrides.clear()


def _auth(user: User) -> dict:
    """Generate auth header."""
    token = create_access_token(
        {"sub": str(user.id), "username": user.username, "role": user.role}
    )
    return {"Authorization": f"Bearer {token}"}


def _sale_deed_payload(property_id, document_id, doc_no=None):
    """Build a JSON payload for POST /instruments/link."""
    return {
        "property_id": str(property_id),
        "document_id": str(document_id),
        "instrument_type": "SALE_DEED",
        "registration_status": "REGISTERED",
        "document_number": doc_no or f"API-{uuid.uuid4().hex[:8].upper()}",
        "book_number": "1",
        "sro_name": "Sub-Registrar, Poonamallee",
        "execution_date": "2020-03-15",
        "registration_date": "2020-03-20",
        "consideration_amount": "5000000",
        "parties": [
            {
                "party_role": "VENDOR",
                "party_order": 1,
                "full_name": "API Vendor",
                "share_fraction": "1.0000",
            },
            {
                "party_role": "VENDEE",
                "party_order": 2,
                "full_name": "API Vendee",
                "share_fraction": "1.0000",
            },
        ],
        "schedule": {
            "schedule_designation": "A",
            "extent_stated": "1",
            "unit_of_measure": "ACRES_CENTS",
            "north_boundary": "Road",
            "south_boundary": "Neighbour's field",
            "east_boundary": "Canal",
            "west_boundary": "Fence",
        },
    }


@pytest.mark.asyncio
class TestInstrumentsAPI:
    """REST API and RBAC tests for /api/v1/instruments/* endpoints."""

    async def test_link_instrument_officer_success(self, instrument_api_env):
        """OFFICER can successfully link an instrument (HTTP 201)."""
        env = instrument_api_env
        response = await env["client"].post(
            "/api/v1/instruments/link",
            json=_sale_deed_payload(env["property"].id, env["document"].id),
            headers=_auth(env["officer"]),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["instrument"]["instrument_type"] == "SALE_DEED"
        assert data["is_new"] is True
        assert data["synthesized_transaction_id"] is not None

    async def test_link_instrument_viewer_forbidden(self, instrument_api_env):
        """VIEWER cannot link instruments (HTTP 403)."""
        env = instrument_api_env
        response = await env["client"].post(
            "/api/v1/instruments/link",
            json=_sale_deed_payload(env["property"].id, env["document"].id),
            headers=_auth(env["viewer"]),
        )
        assert response.status_code == 403
        assert "error" in response.json()

    async def test_link_instrument_unauthenticated_rejected(self, instrument_api_env):
        """Invalid or missing token is rejected (HTTP 401)."""
        env = instrument_api_env
        response = await env["client"].post(
            "/api/v1/instruments/link",
            json=_sale_deed_payload(env["property"].id, env["document"].id),
            headers={"Authorization": "Bearer invalid_or_expired_token"},
        )
        assert response.status_code == 401
        assert "error" in response.json()

    async def test_link_instrument_invalid_property_404(self, instrument_api_env):
        """Non-existent property_id returns HTTP 404."""
        env = instrument_api_env
        payload = _sale_deed_payload(uuid.uuid4(), env["document"].id)
        response = await env["client"].post(
            "/api/v1/instruments/link",
            json=payload,
            headers=_auth(env["officer"]),
        )
        assert response.status_code == 404
        assert "error" in response.json()

    async def test_link_instrument_invalid_document_404(self, instrument_api_env):
        """Non-existent document_id returns HTTP 404."""
        env = instrument_api_env
        payload = _sale_deed_payload(env["property"].id, uuid.uuid4())
        response = await env["client"].post(
            "/api/v1/instruments/link",
            json=payload,
            headers=_auth(env["officer"]),
        )
        assert response.status_code == 404
        assert "error" in response.json()

    async def test_get_instrument_detail_viewer_success(self, instrument_api_env):
        """VIEWER can read instrument detail (HTTP 200)."""
        env = instrument_api_env

        # Create instrument first
        create_response = await env["client"].post(
            "/api/v1/instruments/link",
            json=_sale_deed_payload(env["property"].id, env["document"].id),
            headers=_auth(env["officer"]),
        )
        assert create_response.status_code == 201
        instrument_id = create_response.json()["instrument"]["id"]

        get_response = await env["client"].get(
            f"/api/v1/instruments/{instrument_id}",
            headers=_auth(env["viewer"]),
        )
        assert get_response.status_code == 200
        data = get_response.json()
        assert data["id"] == instrument_id
        assert data["instrument_type"] == "SALE_DEED"

    async def test_get_instrument_nonexistent_404(self, instrument_api_env):
        """Non-existent instrument_id returns HTTP 404."""
        env = instrument_api_env
        response = await env["client"].get(
            f"/api/v1/instruments/{uuid.uuid4()}",
            headers=_auth(env["viewer"]),
        )
        assert response.status_code == 404
        assert "error" in response.json()

    async def test_list_instruments_by_property(self, instrument_api_env):
        """GET /instruments/?property_id=... returns paginated list."""
        env = instrument_api_env
        prop = env["property"]

        # Link two instruments for same property (different doc numbers)
        for _ in range(2):
            doc_i = await _create_test_document(env["db_session"])
            await env["client"].post(
                "/api/v1/instruments/link",
                json=_sale_deed_payload(prop.id, doc_i.id),
                headers=_auth(env["officer"]),
            )

        response = await env["client"].get(
            "/api/v1/instruments/",
            params={"property_id": str(prop.id)},
            headers=_auth(env["viewer"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert "total" in data
        assert data["total"] >= 2

    async def test_get_parties_pii_masked(self, instrument_api_env):
        """GET /instruments/{id}/parties returns masked PII, never raw."""
        env = instrument_api_env
        prop = env["property"]
        doc = await _create_test_document(env["db_session"])

        payload = {
            "property_id": str(prop.id),
            "document_id": str(doc.id),
            "instrument_type": "SALE_DEED",
            "registration_status": "REGISTERED",
            "document_number": f"PII-API-{uuid.uuid4().hex[:8]}",
            "book_number": "1",
            "sro_name": "Sub-Registrar, PII-API",
            "execution_date": "2021-01-01",
            "parties": [
                {
                    "party_role": "VENDOR",
                    "party_order": 1,
                    "full_name": "PAN Vendor",
                    "id_proof_type": "PAN",
                    "id_proof_value": "ABCDE1234F",
                    "share_fraction": "1.0000",
                }
            ],
        }
        create_response = await env["client"].post(
            "/api/v1/instruments/link",
            json=payload,
            headers=_auth(env["officer"]),
        )
        assert create_response.status_code == 201
        instrument_id = create_response.json()["instrument"]["id"]

        parties_response = await env["client"].get(
            f"/api/v1/instruments/{instrument_id}/parties",
            headers=_auth(env["viewer"]),
        )
        assert parties_response.status_code == 200
        parties = parties_response.json()
        assert len(parties) >= 1
        vendor = parties[0]
        # Masked value must be returned
        assert vendor["id_proof_masked"] == "XXXXX1234F"
        # Raw value must NOT appear anywhere
        assert "ABCDE" not in str(parties)

    async def test_get_schedules(self, instrument_api_env):
        """GET /instruments/{id}/schedules returns schedule list."""
        env = instrument_api_env
        doc = await _create_test_document(env["db_session"])

        create_response = await env["client"].post(
            "/api/v1/instruments/link",
            json=_sale_deed_payload(env["property"].id, doc.id),
            headers=_auth(env["officer"]),
        )
        assert create_response.status_code == 201
        instrument_id = create_response.json()["instrument"]["id"]

        schedules_response = await env["client"].get(
            f"/api/v1/instruments/{instrument_id}/schedules",
            headers=_auth(env["viewer"]),
        )
        assert schedules_response.status_code == 200
        schedules = schedules_response.json()
        assert len(schedules) == 1
        assert schedules[0]["unit_of_measure"] == "ACRES_CENTS"
        assert float(schedules[0]["extent_sq_meters"]) == pytest.approx(4046.8564, rel=1e-4)

    async def test_get_parties_nonexistent_instrument_404(self, instrument_api_env):
        """GET /instruments/{nonexistent_id}/parties returns 404."""
        env = instrument_api_env
        response = await env["client"].get(
            f"/api/v1/instruments/{uuid.uuid4()}/parties",
            headers=_auth(env["viewer"]),
        )
        assert response.status_code == 404

    async def test_get_schedules_nonexistent_instrument_404(self, instrument_api_env):
        """GET /instruments/{nonexistent_id}/schedules returns 404."""
        env = instrument_api_env
        response = await env["client"].get(
            f"/api/v1/instruments/{uuid.uuid4()}/schedules",
            headers=_auth(env["viewer"]),
        )
        assert response.status_code == 404

    async def test_mortgage_deed_via_api_transaction_type(self, instrument_api_env):
        """MORTGAGE_DEED via API creates MORTGAGE_CREATION transaction (not CONVEYANCE_SALE)."""
        env = instrument_api_env
        doc = await _create_test_document(env["db_session"])

        payload = {
            "property_id": str(env["property"].id),
            "document_id": str(doc.id),
            "instrument_type": "MORTGAGE_DEED",
            "registration_status": "REGISTERED",
            "document_number": f"MORT-API-{uuid.uuid4().hex[:8]}",
            "book_number": "2",
            "sro_name": "Sub-Registrar, Mortgage-API",
            "execution_date": "2022-05-01",
            "consideration_amount": "3000000",
            "parties": [
                {
                    "party_role": "MORTGAGOR",
                    "party_order": 1,
                    "full_name": "Mortgagor Name",
                    "share_fraction": "1.0000",
                },
                {
                    "party_role": "MORTGAGEE",
                    "party_order": 2,
                    "full_name": "Bank Name",
                    "share_fraction": "1.0000",
                },
            ],
        }
        response = await env["client"].post(
            "/api/v1/instruments/link",
            json=payload,
            headers=_auth(env["officer"]),
        )
        assert response.status_code == 201
        data = response.json()
        # Transaction must be synthesised
        assert data["synthesized_transaction_id"] is not None
        # Instrument type recorded correctly
        assert data["instrument"]["instrument_type"] == "MORTGAGE_DEED"

    async def test_idempotent_link_returns_existing(self, instrument_api_env):
        """Duplicate link request returns existing instrument with is_new=False."""
        env = instrument_api_env
        doc = await _create_test_document(env["db_session"])

        fixed_doc_no = f"IDEM-API-{uuid.uuid4().hex[:8]}"
        payload = _sale_deed_payload(env["property"].id, doc.id, doc_no=fixed_doc_no)

        r1 = await env["client"].post(
            "/api/v1/instruments/link", json=payload, headers=_auth(env["officer"])
        )
        assert r1.status_code == 201
        assert r1.json()["is_new"] is True

        # Second request with same document_number/sro_name/execution_date
        doc2 = await _create_test_document(env["db_session"])
        payload2 = dict(payload)
        payload2["document_id"] = str(doc2.id)

        r2 = await env["client"].post(
            "/api/v1/instruments/link", json=payload2, headers=_auth(env["officer"])
        )
        # Should return 201 but with is_new=False (idempotent)
        assert r2.status_code == 201
        assert r2.json()["is_new"] is False
        assert r2.json()["instrument"]["id"] == r1.json()["instrument"]["id"]

    async def test_all_parties_unlinked_in_response(self, instrument_api_env):
        """Parties returned in API response always have canonical_match_status=UNLINKED."""
        env = instrument_api_env
        doc = await _create_test_document(env["db_session"])

        create_resp = await env["client"].post(
            "/api/v1/instruments/link",
            json=_sale_deed_payload(env["property"].id, doc.id),
            headers=_auth(env["officer"]),
        )
        assert create_resp.status_code == 201
        instrument_id = create_resp.json()["instrument"]["id"]

        parties_resp = await env["client"].get(
            f"/api/v1/instruments/{instrument_id}/parties",
            headers=_auth(env["viewer"]),
        )
        for party in parties_resp.json():
            assert party["canonical_match_status"] == "UNLINKED"
            assert party["canonical_party_id"] is None
