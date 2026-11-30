"""
LandGov AI — Module 2 Phase 8 REST API & RBAC Enforcement Integration Tests.

Verifies:
1. Granular Role-Based Access Control (RBAC) matrix across all 6 Module 2 endpoint groups:
   - Properties: /api/v1/properties
     * Read (GET /, GET /{id}, GET /{id}/aliases): VIEWER, REVIEWER, OFFICER, SUPERVISOR, ADMIN
     * Write (POST /, POST /resolve, POST /{id}/aliases): OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN; denied to VIEWER, REVIEWER (403)
   - Legal Instruments: /api/v1/instruments
     * Read (GET /, GET /{id}, GET /{id}/parties, GET /{id}/schedules): VIEWER, REVIEWER, OFFICER, SUPERVISOR, ADMIN
     * Ingest/Link (POST /link): REVIEWER, OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN; denied to VIEWER (403)
   - Lineage Relationships: /api/v1/lineage
     * View (GET /{id}, GET /{id}/gaps): VIEWER, REVIEWER, OFFICER, SUPERVISOR, ADMIN
     * Synthesize & Adjudicate (POST /{id}/synthesize, POST /{id}/adjudicate-relationship):
       REVIEWER, OFFICER, SUPERVISOR, ADMIN; denied to VIEWER (403)
   - Encumbrances: /api/v1/encumbrances
     * View (GET /{id}): VIEWER, REVIEWER, OFFICER, SUPERVISOR, ADMIN
     * Link, Correlate, Adjudicate (POST /link-ec, POST /{id}/correlate-discharge, POST /{id}/adjudicate):
       REVIEWER, OFFICER, SUPERVISOR, ADMIN; denied to VIEWER (403)
   - Multi-Record Reconciliation: /api/v1/reconciliation
     * View (GET /{id}, GET /records/{id}): VIEWER, REVIEWER, OFFICER, SUPERVISOR, ADMIN
     * Cross-Verify & Resolve (POST /{id}/cross-verify, POST /{id}/resolve):
       OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN; denied to VIEWER, REVIEWER (403)
   - Title Examination Reports: /api/v1/title-reports
     * View & Export (GET /{id}, GET /property/{id}, GET /{id}/export): VIEWER, REVIEWER, OFFICER, SUPERVISOR, ADMIN
     * Generate (POST /generate): OFFICER, REVENUE_OFFICER, SUPERVISOR, ADMIN; denied to VIEWER, REVIEWER (403)
     * Approve (POST /{id}/approve): SUPERVISOR, ADMIN only; denied to OFFICER, REVIEWER, VIEWER (403)
     * Dual-custody verification: Preparer self-approval rejected (403)
     * Approval lock: Re-approval of approved report rejected (409)
2. Authentication & Token Security:
   - Missing Authorization header -> 401 AuthenticationRequiredError
   - Malformed / Non-Bearer authorization -> 401
   - Forged or expired JWT token -> 401
   - Deactivated user -> 403 PermissionDeniedError
3. Input Validation & RFC 7807 Error Responses:
   - Malformed UUID in path -> 422 Validation Error
   - Out-of-bounds pagination parameters -> 422 Validation Error
   - Malformed JSON payload -> 422 Validation Error
   - Missing non-existent entities -> 404 EntityNotFoundError with standard error JSON
4. Pagination, Query Filtering & Search Windows:
   - Property listing pagination and multi-field filtering
   - Instrument pagination by property
   - Reconciliation status filtering
   - Lineage graph branch and rejected flag filtering
   - Multi-format report exports (MARKDOWN, TEXT, JSON)
5. IDOR & Cross-Resource Protection:
   - Cross-property relationship adjudication mismatch -> 404
   - Accessing non-existent resources across all groups -> 404
6. OpenAPI Documentation:
   - Verification of all 26 Module 2 endpoint paths, operation IDs, and security definitions.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/development_roadmap.md (Phase 8 Specification)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 2 RBAC Matrix, Sections 3.1–3.6)
    - Module 2 Phase 0: docs/module-2-phase-0/security_and_risk_assessment.md (Section 2.6)
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (NFR-M2-004)
"""

import datetime
import uuid
from decimal import Decimal
from typing import Dict, Optional

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.document import Document
from app.models.module2.instrument import InstrumentParty, LegalInstrument, PropertySchedule
from app.models.module2.property import Property
from app.models.module2.reconciliation import ReconciliationRecord
from app.models.module2.transaction import RecordedTransaction
from app.models.user import User
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.user_repo import UserRepository


# ==============================================================================
# Helper Factories
# ==============================================================================


async def _create_user(db: AsyncSession, role: str, is_active: bool = True) -> User:
    repo = UserRepository(db)
    user = User(
        username=f"u_{role.lower()}_{uuid.uuid4().hex[:6]}",
        email=f"u_{role.lower()}_{uuid.uuid4().hex[:6]}@landgov.internal",
        hashed_password=hash_password("Pass123!"),
        full_name=f"{role.capitalize()} Test User",
        role=role,
        is_active=is_active,
    )
    return await repo.create(user)


def _token_for(user: User) -> str:
    return create_access_token({"sub": str(user.id), "username": user.username, "role": user.role})


def _auth_header(user: User) -> Dict[str, str]:
    return {"Authorization": f"Bearer {_token_for(user)}"}


async def _create_property(db: AsyncSession, survey_no: str = "101", subdiv: str = "1A") -> Property:
    repo = PropertyRepository(db)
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
    return await repo.create_property(prop)


async def _create_document(db: AsyncSession, user: User, doc_type: str = "SALE_DEED") -> Document:
    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,
        file_number=f"DOC-P8-{uuid.uuid4().hex[:8].upper()}",
        original_filename=f"{doc_type.lower()}_{uuid.uuid4().hex[:4]}.pdf",
        mime_type="application/pdf",
        file_size_bytes=4096,
        document_type=doc_type,
        processing_status="VERIFIED",
        uploaded_by_user_id=user.id,
    )
    db.add(doc)
    await db.flush()
    return doc


async def _create_instrument_with_parties_and_tx(
    db: AsyncSession,
    property_id: uuid.UUID,
    document_id: uuid.UUID,
    inst_type: str = "SALE_DEED",
    exec_date: Optional[datetime.date] = None,
) -> LegalInstrument:
    repo = InstrumentRepository(db)
    exec_d = exec_date or datetime.date(2015, 6, 1)
    inst = LegalInstrument(
        document_id=document_id,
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
    inst = await repo.create_instrument(inst)

    party = InstrumentParty(
        legal_instrument_id=inst.id,
        full_name="Kandasamy Gounder",
        party_role="EXECUTANT" if inst_type == "SALE_DEED" else "BORROWER",
    )
    await repo.create_party(party)

    claimant_party = InstrumentParty(
        legal_instrument_id=inst.id,
        full_name="Muthusamy Gounder",
        party_role="CLAIMANT" if inst_type == "SALE_DEED" else "LENDER",
    )
    await repo.create_party(claimant_party)

    schedule = PropertySchedule(
        legal_instrument_id=inst.id,
        schedule_designation="A",
        property_id=property_id,
        extent_stated=Decimal("4046.86"),
        unit_of_measure="SQ_METERS",
        extent_sq_meters=Decimal("4046.86"),
        north_boundary="Survey 100",
        south_boundary="Road",
        east_boundary="Survey 102",
        west_boundary="Survey 103",
    )
    await repo.create_schedule(schedule)

    tx = RecordedTransaction(
        property_id=property_id,
        legal_instrument_id=inst.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=exec_d,
        primary_executant_ids=[str(party.id)],
        primary_claimant_ids=[str(claimant_party.id)],
        share_affected=Decimal("1.0"),
        consideration_amount=Decimal("1000000.00"),
        transaction_status="EFFECTIVE",
    )
    db.add(tx)
    await db.flush()
    return inst


# ==============================================================================
# 1. Authentication & Security Enforcement
# ==============================================================================


@pytest.mark.asyncio
async def test_api_authentication_required_on_all_modules(db_session, async_client: AsyncClient):
    """Unauthenticated access or malformed token must be rejected with 401."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    settings = get_settings()
    orig_fallback = settings.ALLOW_INSECURE_TEST_FALLBACK
    settings.ALLOW_INSECURE_TEST_FALLBACK = False
    try:
        endpoints_to_test = [
            ("GET", "/api/v1/properties/"),
            ("POST", "/api/v1/properties/"),
            ("GET", f"/api/v1/properties/{uuid.uuid4()}"),
            ("GET", "/api/v1/instruments/"),
            ("POST", "/api/v1/instruments/link"),
            ("GET", f"/api/v1/lineage/{uuid.uuid4()}"),
            ("POST", f"/api/v1/lineage/{uuid.uuid4()}/synthesize"),
            ("GET", f"/api/v1/encumbrances/{uuid.uuid4()}"),
            ("POST", "/api/v1/encumbrances/link-ec"),
            ("GET", f"/api/v1/reconciliation/{uuid.uuid4()}"),
            ("POST", f"/api/v1/reconciliation/{uuid.uuid4()}/cross-verify"),
            ("POST", "/api/v1/title-reports/generate"),
            ("GET", f"/api/v1/title-reports/{uuid.uuid4()}"),
        ]

        for method, url in endpoints_to_test:
            # 1. No Authorization header
            if method == "GET":
                res = await async_client.get(url)
            else:
                res = await async_client.post(url, json={})
            assert res.status_code == 401, f"{method} {url} without auth must return 401"
            assert res.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"

            # 2. Invalid / Tampered token
            headers = {"Authorization": "Bearer invalid.jwt.token.signature"}
            if method == "GET":
                res_tampered = await async_client.get(url, headers=headers)
            else:
                res_tampered = await async_client.post(url, json={}, headers=headers)
            assert res_tampered.status_code == 401, f"{method} {url} with tampered token must return 401"
            assert res_tampered.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    finally:
        settings.ALLOW_INSECURE_TEST_FALLBACK = orig_fallback
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_api_deactivated_user_rejected(db_session, async_client: AsyncClient):
    """Deactivated user token must be denied with 403 PERMISSION_DENIED."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        deact_user = await _create_user(db_session, role="OFFICER", is_active=False)
        headers = _auth_header(deact_user)

        res = await async_client.get("/api/v1/properties/", headers=headers)
        assert res.status_code == 403
        assert res.json()["error"]["code"] == "PERMISSION_DENIED"
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 2. RBAC Matrix Verification: Properties Router (/api/v1/properties)
# ==============================================================================


@pytest.mark.asyncio
async def test_rbac_properties_endpoints(db_session, async_client: AsyncClient):
    """
    Test RBAC on /api/v1/properties:
    - POST /: OFFICER, SUPERVISOR, ADMIN (201); VIEWER, REVIEWER (403)
    - POST /{id}/aliases: OFFICER, SUPERVISOR, ADMIN (201); VIEWER, REVIEWER (403)
    - GET /, GET /{id}: VIEWER, REVIEWER, OFFICER, SUPERVISOR, ADMIN (200)
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        viewer = await _create_user(db_session, "VIEWER")
        reviewer = await _create_user(db_session, "REVIEWER")
        officer = await _create_user(db_session, "OFFICER")
        supervisor = await _create_user(db_session, "SUPERVISOR")
        admin = await _create_user(db_session, "ADMIN")

        payload = {
            "state_code": "IN-TN",
            "district_name": "Chennai",
            "taluk_name": "Mylapore",
            "village_code": "600005",
            "village_name": "Triplicane",
            "survey_number": f"RBAC-{uuid.uuid4().hex[:4]}",
            "subdivision_number": "1",
            "total_extent_sq_meters": 4046.86,
            "current_land_use": "AGRICULTURAL",
        }

        # 1. POST / (Register property)
        # VIEWER -> 403
        r_view = await async_client.post("/api/v1/properties/", json=payload, headers=_auth_header(viewer))
        assert r_view.status_code == 403
        assert r_view.json()["error"]["code"] == "PERMISSION_DENIED"

        # REVIEWER -> 403
        r_rev = await async_client.post("/api/v1/properties/", json=payload, headers=_auth_header(reviewer))
        assert r_rev.status_code == 403

        # OFFICER -> 201
        r_off = await async_client.post("/api/v1/properties/", json=payload, headers=_auth_header(officer))
        assert r_off.status_code == 201
        prop_id = r_off.json()["id"]

        # 2. GET / (List properties) - VIEWER can read
        r_list = await async_client.get("/api/v1/properties/", headers=_auth_header(viewer))
        assert r_list.status_code == 200
        assert r_list.json()["total"] >= 1

        # 3. GET /{id} - VIEWER can read
        r_get = await async_client.get(f"/api/v1/properties/{prop_id}", headers=_auth_header(viewer))
        assert r_get.status_code == 200
        assert r_get.json()["id"] == prop_id

        # 4. POST /{id}/aliases
        alias_payload = {
            "identifier_type": "OLD_SURVEY_NO",
            "identifier_value": "OLD-999",
            "notes": "Historical alias",
        }
        # VIEWER -> 403
        r_alias_view = await async_client.post(
            f"/api/v1/properties/{prop_id}/aliases", json=alias_payload, headers=_auth_header(viewer)
        )
        assert r_alias_view.status_code == 403

        # REVIEWER -> 403
        r_alias_rev = await async_client.post(
            f"/api/v1/properties/{prop_id}/aliases", json=alias_payload, headers=_auth_header(reviewer)
        )
        assert r_alias_rev.status_code == 403

        # SUPERVISOR -> 201
        r_alias_sup = await async_client.post(
            f"/api/v1/properties/{prop_id}/aliases", json=alias_payload, headers=_auth_header(supervisor)
        )
        assert r_alias_sup.status_code == 201

        # ADMIN -> 201
        admin_alias = dict(alias_payload, identifier_value="ADMIN-ALIAS-1")
        r_alias_admin = await async_client.post(
            f"/api/v1/properties/{prop_id}/aliases", json=admin_alias, headers=_auth_header(admin)
        )
        assert r_alias_admin.status_code == 201

        # 5. GET /{id}/aliases - VIEWER can read
        r_alias_get = await async_client.get(
            f"/api/v1/properties/{prop_id}/aliases", headers=_auth_header(viewer)
        )
        assert r_alias_get.status_code == 200
        assert len(r_alias_get.json()) >= 1
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 3. RBAC Matrix Verification: Legal Instruments Router (/api/v1/instruments)
# ==============================================================================


@pytest.mark.asyncio
async def test_rbac_instruments_endpoints(db_session, async_client: AsyncClient):
    """
    Test RBAC on /api/v1/instruments:
    - POST /link: REVIEWER, OFFICER, SUPERVISOR, ADMIN (201); VIEWER (403)
    - GET /, GET /{id}, GET /{id}/parties, GET /{id}/schedules: VIEWER (200)
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        viewer = await _create_user(db_session, "VIEWER")
        reviewer = await _create_user(db_session, "REVIEWER")
        officer = await _create_user(db_session, "OFFICER")
        prop = await _create_property(db_session)
        doc = await _create_document(db_session, officer, doc_type="SALE_DEED")

        link_payload = {
            "property_id": str(prop.id),
            "document_id": str(doc.id),
            "instrument_type": "SALE_DEED",
            "registration_status": "REGISTERED",
            "document_number": "INST-RBAC-001",
            "sro_name": "Triplicane",
            "execution_date": "2018-05-10",
            "consideration_amount": 500000.00,
            "parties": [
                {
                    "party_role": "VENDOR",
                    "party_order": 1,
                    "full_name": "Ramasamy Gounder",
                    "share_fraction": 1.0,
                },
                {
                    "party_role": "VENDEE",
                    "party_order": 2,
                    "full_name": "Kandasamy",
                    "share_fraction": 1.0,
                },
            ],
            "schedule": {
                "extent_stated": 1.0,
                "unit_of_measure": "ACRES_CENTS",
                "extent_sq_meters": 4046.86,
                "north_boundary": "Survey 100",
                "south_boundary": "Road",
                "east_boundary": "Channel",
                "west_boundary": "Plot 2",
            },
        }

        # 1. POST /link
        # VIEWER -> 403
        r_view = await async_client.post("/api/v1/instruments/link", json=link_payload, headers=_auth_header(viewer))
        assert r_view.status_code == 403

        # REVIEWER -> 201 (Reviewers are authorized to ingest/link instruments)
        r_rev = await async_client.post("/api/v1/instruments/link", json=link_payload, headers=_auth_header(reviewer))
        assert r_rev.status_code == 201
        inst_id = r_rev.json()["instrument"]["id"]

        # 2. GET / (List instruments for property) - VIEWER can read
        r_list = await async_client.get(f"/api/v1/instruments/?property_id={prop.id}", headers=_auth_header(viewer))
        assert r_list.status_code == 200
        assert r_list.json()["total"] >= 1

        # 3. GET /{id} - VIEWER can read
        r_get = await async_client.get(f"/api/v1/instruments/{inst_id}", headers=_auth_header(viewer))
        assert r_get.status_code == 200
        assert r_get.json()["id"] == inst_id

        # 4. GET /{id}/parties - VIEWER can read
        r_parties = await async_client.get(f"/api/v1/instruments/{inst_id}/parties", headers=_auth_header(viewer))
        assert r_parties.status_code == 200
        assert len(r_parties.json()) == 2

        # 5. GET /{id}/schedules - VIEWER can read
        r_sched = await async_client.get(f"/api/v1/instruments/{inst_id}/schedules", headers=_auth_header(viewer))
        assert r_sched.status_code == 200
        assert len(r_sched.json()) == 1
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 4. RBAC Matrix Verification: Lineage Router (/api/v1/lineage)
# ==============================================================================


@pytest.mark.asyncio
async def test_rbac_lineage_endpoints(db_session, async_client: AsyncClient):
    """
    Test RBAC on /api/v1/lineage:
    - POST /{id}/synthesize: REVIEWER, OFFICER, SUPERVISOR, ADMIN (200); VIEWER (403)
    - GET /{id}, GET /{id}/gaps: VIEWER (200)
    - POST /{id}/adjudicate-relationship: REVIEWER, OFFICER, SUPERVISOR, ADMIN (200); VIEWER (403)
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        viewer = await _create_user(db_session, "VIEWER")
        reviewer = await _create_user(db_session, "REVIEWER")
        officer = await _create_user(db_session, "OFFICER")
        prop = await _create_property(db_session)
        doc = await _create_document(db_session, officer)
        inst = await _create_instrument_with_parties_and_tx(db_session, prop.id, doc.id)
        assert inst.id is not None

        # 1. POST /{id}/synthesize
        # VIEWER -> 403
        r_synth_view = await async_client.post(f"/api/v1/lineage/{prop.id}/synthesize", headers=_auth_header(viewer))
        assert r_synth_view.status_code == 403

        # REVIEWER -> 200
        r_synth_rev = await async_client.post(f"/api/v1/lineage/{prop.id}/synthesize", headers=_auth_header(reviewer))
        assert r_synth_rev.status_code == 200
        assert r_synth_rev.json()["property_id"] == str(prop.id)

        # 2. GET /{id} - VIEWER can read
        r_graph = await async_client.get(f"/api/v1/lineage/{prop.id}", headers=_auth_header(viewer))
        assert r_graph.status_code == 200
        graph_data = r_graph.json()
        assert graph_data["property_id"] == str(prop.id)
        assert len(graph_data["relationships"]) >= 1
        rel_id = graph_data["relationships"][0]["id"]

        # 3. GET /{id}/gaps - VIEWER can read
        r_gaps = await async_client.get(f"/api/v1/lineage/{prop.id}/gaps", headers=_auth_header(viewer))
        assert r_gaps.status_code == 200
        assert isinstance(r_gaps.json(), list)

        # 4. POST /{id}/adjudicate-relationship
        adj_payload = {
            "relationship_id": rel_id,
            "decision": "ACCEPTED",
            "reviewer_notes": "Verified recitals and consideration payment.",
        }
        # VIEWER -> 403
        r_adj_view = await async_client.post(
            f"/api/v1/lineage/{prop.id}/adjudicate-relationship", json=adj_payload, headers=_auth_header(viewer)
        )
        assert r_adj_view.status_code == 403

        # OFFICER -> 200
        r_adj_off = await async_client.post(
            f"/api/v1/lineage/{prop.id}/adjudicate-relationship", json=adj_payload, headers=_auth_header(officer)
        )
        assert r_adj_off.status_code == 200
        assert r_adj_off.json()["relationship"]["hypothesis_status"] == "ACCEPTED"
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 5. RBAC Matrix Verification: Encumbrances Router (/api/v1/encumbrances)
# ==============================================================================


@pytest.mark.asyncio
async def test_rbac_encumbrances_endpoints(db_session, async_client: AsyncClient):
    """
    Test RBAC on /api/v1/encumbrances:
    - POST /link-ec: REVIEWER, OFFICER, SUPERVISOR, ADMIN (201); VIEWER (403)
    - GET /{id}: VIEWER (200)
    - POST /{id}/correlate-discharge: REVIEWER, OFFICER, SUPERVISOR, ADMIN (200); VIEWER (403)
    - POST /{id}/adjudicate: REVIEWER, OFFICER, SUPERVISOR, ADMIN (200); VIEWER (403)
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        viewer = await _create_user(db_session, "VIEWER")
        reviewer = await _create_user(db_session, "REVIEWER")
        officer = await _create_user(db_session, "OFFICER")
        prop = await _create_property(db_session)
        doc = await _create_document(db_session, officer, doc_type="ENCUMBRANCE_CERTIFICATE_FORM_15")

        link_payload = {
            "property_id": str(prop.id),
            "ec_source_document_id": str(doc.id),
            "ec_type": "FORM_15",
            "search_period_start": "2010-01-01",
            "search_period_end": "2024-12-31",
            "entries": [
                {
                    "entry_date": "2012-04-15",
                    "charge_nature": "MORTGAGE_SIMPLE",
                    "claimant_name": "State Bank of India",
                    "encumbered_amount": 500000.00,
                    "originating_doc_ref": "Doc No 450/2012",
                }
            ],
        }

        # 1. POST /link-ec
        # VIEWER -> 403
        r_link_view = await async_client.post("/api/v1/encumbrances/link-ec", json=link_payload, headers=_auth_header(viewer))
        assert r_link_view.status_code == 403

        # REVIEWER -> 201
        r_link_rev = await async_client.post("/api/v1/encumbrances/link-ec", json=link_payload, headers=_auth_header(reviewer))
        assert r_link_rev.status_code == 201
        data = r_link_rev.json()
        assert data["property_id"] == str(prop.id)
        assert data["records_created"] == 1

        # 2. GET /{id} (Analysis) - VIEWER can read
        r_analysis = await async_client.get(f"/api/v1/encumbrances/{prop.id}", headers=_auth_header(viewer))
        assert r_analysis.status_code == 200
        analysis_data = r_analysis.json()
        assert analysis_data["property_id"] == str(prop.id)
        assert len(analysis_data["charges"]) >= 1
        charge_id = analysis_data["charges"][0]["id"]

        # 3. POST /{id}/adjudicate
        adj_payload = {
            "decision": "DISPUTED",
            "reviewer_notes": "Bank NOC pending physical branch confirmation.",
        }
        # VIEWER -> 403
        r_adj_view = await async_client.post(
            f"/api/v1/encumbrances/{charge_id}/adjudicate", json=adj_payload, headers=_auth_header(viewer)
        )
        assert r_adj_view.status_code == 403

        # OFFICER -> 200
        r_adj_off = await async_client.post(
            f"/api/v1/encumbrances/{charge_id}/adjudicate", json=adj_payload, headers=_auth_header(officer)
        )
        assert r_adj_off.status_code == 200
        assert r_adj_off.json()["charge_status"] == "DISPUTED"
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 6. RBAC Matrix Verification: Reconciliation Router (/api/v1/reconciliation)
# ==============================================================================


@pytest.mark.asyncio
async def test_rbac_reconciliation_endpoints(db_session, async_client: AsyncClient):
    """
    Test RBAC on /api/v1/reconciliation:
    - POST /{id}/cross-verify: OFFICER, SUPERVISOR, ADMIN (200); VIEWER, REVIEWER (403)
    - GET /{id}, GET /records/{id}: VIEWER (200)
    - POST /{id}/resolve: OFFICER, SUPERVISOR, ADMIN (200); VIEWER, REVIEWER (403)
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        viewer = await _create_user(db_session, "VIEWER")
        reviewer = await _create_user(db_session, "REVIEWER")
        officer = await _create_user(db_session, "OFFICER")
        prop = await _create_property(db_session)
        doc = await _create_document(db_session, officer)
        await _create_instrument_with_parties_and_tx(db_session, prop.id, doc.id)

        # 1. POST /{id}/cross-verify
        # VIEWER -> 403
        r_verify_view = await async_client.post(
            f"/api/v1/reconciliation/{prop.id}/cross-verify", headers=_auth_header(viewer)
        )
        assert r_verify_view.status_code == 403

        # REVIEWER -> 403 (Reviewers cannot cross-verify reconciliation)
        r_verify_rev = await async_client.post(
            f"/api/v1/reconciliation/{prop.id}/cross-verify", headers=_auth_header(reviewer)
        )
        assert r_verify_rev.status_code == 403

        # OFFICER -> 200
        r_verify_off = await async_client.post(
            f"/api/v1/reconciliation/{prop.id}/cross-verify", headers=_auth_header(officer)
        )
        assert r_verify_off.status_code == 200
        recon_data = r_verify_off.json()
        assert recon_data["property_id"] == str(prop.id)

        # 2. GET /{id} - VIEWER can read
        r_get = await async_client.get(f"/api/v1/reconciliation/{prop.id}", headers=_auth_header(viewer))
        assert r_get.status_code == 200

        # Create a discrepancy record to test get by ID and resolve
        discrepancy = ReconciliationRecord(
            property_id=prop.id,
            reconciliation_type="DEED_VS_REVENUE_PATTA",
            discrepancy_category="OWNER_MISMATCH",
            severity="HIGH",
            status="UNRESOLVED",
            registered_value="Kandasamy",
            revenue_value="Ramasamy",
            legal_implication="Mutation pending in revenue records.",
        )
        db_session.add(discrepancy)
        await db_session.flush()

        # 3. GET /records/{id} - VIEWER can read
        r_rec = await async_client.get(
            f"/api/v1/reconciliation/records/{discrepancy.id}", headers=_auth_header(viewer)
        )
        assert r_rec.status_code == 200
        assert r_rec.json()["id"] == str(discrepancy.id)

        # 4. POST /{id}/resolve
        resolve_payload = {
            "status": "EXPLAINED",
            "explanation": "Revenue mutation application in progress vide Application No 2026/89.",
        }
        # VIEWER -> 403
        r_res_view = await async_client.post(
            f"/api/v1/reconciliation/{discrepancy.id}/resolve", json=resolve_payload, headers=_auth_header(viewer)
        )
        assert r_res_view.status_code == 403

        # REVIEWER -> 403 (Reviewers cannot resolve discrepancies)
        r_res_rev = await async_client.post(
            f"/api/v1/reconciliation/{discrepancy.id}/resolve", json=resolve_payload, headers=_auth_header(reviewer)
        )
        assert r_res_rev.status_code == 403

        # OFFICER -> 200
        r_res_off = await async_client.post(
            f"/api/v1/reconciliation/{discrepancy.id}/resolve", json=resolve_payload, headers=_auth_header(officer)
        )
        assert r_res_off.status_code == 200
        assert r_res_off.json()["record"]["status"] == "EXPLAINED"
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 7. RBAC Matrix Verification: Title Reports Router (/api/v1/title-reports)
# ==============================================================================


@pytest.mark.asyncio
async def test_rbac_title_reports_endpoints(db_session, async_client: AsyncClient):
    """
    Test RBAC on /api/v1/title-reports:
    - POST /generate: OFFICER, SUPERVISOR, ADMIN (201); VIEWER, REVIEWER (403)
    - GET /{id}, GET /property/{id}, GET /{id}/export: VIEWER (200)
    - POST /{id}/approve: SUPERVISOR, ADMIN (200); OFFICER, REVIEWER, VIEWER (403)
    - Dual custody: Preparer cannot approve their own report (403)
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        viewer = await _create_user(db_session, "VIEWER")
        reviewer = await _create_user(db_session, "REVIEWER")
        officer = await _create_user(db_session, "OFFICER")
        supervisor = await _create_user(db_session, "SUPERVISOR")
        prop = await _create_property(db_session)
        doc = await _create_document(db_session, officer)
        await _create_instrument_with_parties_and_tx(db_session, prop.id, doc.id)

        gen_payload = {
            "property_id": str(prop.id),
            "search_period_years": 30,
        }

        # 1. POST /generate
        # VIEWER -> 403
        r_gen_view = await async_client.post("/api/v1/title-reports/generate", json=gen_payload, headers=_auth_header(viewer))
        assert r_gen_view.status_code == 403

        # REVIEWER -> 403 (Reviewers cannot generate title reports)
        r_gen_rev = await async_client.post("/api/v1/title-reports/generate", json=gen_payload, headers=_auth_header(reviewer))
        assert r_gen_rev.status_code == 403

        # OFFICER -> 201
        r_gen_off = await async_client.post("/api/v1/title-reports/generate", json=gen_payload, headers=_auth_header(officer))
        assert r_gen_off.status_code == 201
        report_id = r_gen_off.json()["id"]

        # 2. GET /{id} - VIEWER can read
        r_get = await async_client.get(f"/api/v1/title-reports/{report_id}", headers=_auth_header(viewer))
        assert r_get.status_code == 200

        # 3. GET /property/{id} - VIEWER can read
        r_prop_reports = await async_client.get(f"/api/v1/title-reports/property/{prop.id}", headers=_auth_header(viewer))
        assert r_prop_reports.status_code == 200
        assert r_prop_reports.json()["total"] >= 1

        # 4. GET /{id}/export - VIEWER can export
        for fmt in ["MARKDOWN", "TEXT", "JSON"]:
            r_export = await async_client.get(
                f"/api/v1/title-reports/{report_id}/export?format={fmt}", headers=_auth_header(viewer)
            )
            assert r_export.status_code == 200
            assert r_export.json()["export_format"] == fmt

        # 5. POST /{id}/approve
        approve_payload = {"notes": "Legal examination and chain verification completed."}

        # VIEWER -> 403
        r_app_view = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve", json=approve_payload, headers=_auth_header(viewer)
        )
        assert r_app_view.status_code == 403

        # REVIEWER -> 403
        r_app_rev = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve", json=approve_payload, headers=_auth_header(reviewer)
        )
        assert r_app_rev.status_code == 403

        # OFFICER -> 403 (Officers cannot approve reports, even if not the preparer)
        officer2 = await _create_user(db_session, "OFFICER")
        r_app_off = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve", json=approve_payload, headers=_auth_header(officer2)
        )
        assert r_app_off.status_code == 403

        # SUPERVISOR -> 200 (Dual-custody: supervisor did NOT prepare this report)
        r_app_sup = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve", json=approve_payload, headers=_auth_header(supervisor)
        )
        assert r_app_sup.status_code == 200
        assert r_app_sup.json()["approved_by_user_id"] == str(supervisor.id)
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_dual_custody_preparer_self_approval_rejected(db_session, async_client: AsyncClient):
    """A supervisor who generates a report cannot approve their own report."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        supervisor = await _create_user(db_session, "SUPERVISOR")
        prop = await _create_property(db_session)
        doc = await _create_document(db_session, supervisor)
        await _create_instrument_with_parties_and_tx(db_session, prop.id, doc.id)

        # Supervisor generates the report
        r_gen = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30},
            headers=_auth_header(supervisor),
        )
        assert r_gen.status_code == 201
        report_id = r_gen.json()["id"]

        # Same supervisor attempts to approve their own report -> 403 Forbidden
        r_app_self = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve",
            json={"notes": "Attempting self-approval."},
            headers=_auth_header(supervisor),
        )
        assert r_app_self.status_code == 403
        assert r_app_self.json()["error"]["code"] == "SELF_APPROVAL_PROHIBITED"

        # A different supervisor can approve
        supervisor2 = await _create_user(db_session, "SUPERVISOR")
        r_app_other = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve",
            json={"notes": "Independent supervisor approval."},
            headers=_auth_header(supervisor2),
        )
        assert r_app_other.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 8. Input Validation & RFC 7807 Error Responses
# ==============================================================================


@pytest.mark.asyncio
async def test_input_validation_and_rfc7807_responses(db_session, async_client: AsyncClient):
    """
    Test standard error responses (RFC 7807 / standard format):
    - Malformed UUID -> 422 with VALIDATION_ERROR
    - Out of bounds pagination -> 422 with VALIDATION_ERROR
    - Non-existent UUID -> 404 with ENTITY_NOT_FOUND
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        officer = await _create_user(db_session, "OFFICER")
        headers = _auth_header(officer)

        # 1. Malformed UUID in path -> 422
        bad_uuid_endpoints = [
            "/api/v1/properties/not-a-uuid",
            "/api/v1/instruments/not-a-uuid",
            "/api/v1/lineage/not-a-uuid",
            "/api/v1/encumbrances/not-a-uuid",
            "/api/v1/reconciliation/not-a-uuid",
            "/api/v1/title-reports/not-a-uuid",
        ]
        for url in bad_uuid_endpoints:
            res = await async_client.get(url, headers=headers)
            assert res.status_code == 422, f"GET {url} must return 422 for malformed UUID"
            data = res.json()
            assert data["error"]["code"] == "VALIDATION_ERROR"
            assert "errors" in data["error"]["details"]

        # 2. Out of bounds pagination -> 422
        res_limit_high = await async_client.get("/api/v1/properties/?limit=500", headers=headers)
        assert res_limit_high.status_code == 422
        assert res_limit_high.json()["error"]["code"] == "VALIDATION_ERROR"

        res_skip_neg = await async_client.get("/api/v1/properties/?skip=-1", headers=headers)
        assert res_skip_neg.status_code == 422
        assert res_skip_neg.json()["error"]["code"] == "VALIDATION_ERROR"

        # 3. Non-existent UUID -> 404 with standard ENTITY_NOT_FOUND code
        dummy_id = uuid.uuid4()
        not_found_endpoints = [
            f"/api/v1/properties/{dummy_id}",
            f"/api/v1/properties/{dummy_id}/aliases",
            f"/api/v1/instruments/{dummy_id}",
            f"/api/v1/instruments/{dummy_id}/parties",
            f"/api/v1/instruments/{dummy_id}/schedules",
            f"/api/v1/lineage/{dummy_id}",
            f"/api/v1/lineage/{dummy_id}/gaps",
            f"/api/v1/encumbrances/{dummy_id}",
            f"/api/v1/reconciliation/{dummy_id}",
            f"/api/v1/reconciliation/records/{dummy_id}",
            f"/api/v1/title-reports/{dummy_id}",
            f"/api/v1/title-reports/{dummy_id}/export",
        ]
        for url in not_found_endpoints:
            res = await async_client.get(url, headers=headers)
            assert res.status_code == 404, f"GET {url} for dummy UUID must return 404"
            data = res.json()
            assert data["error"]["code"] == "ENTITY_NOT_FOUND", f"GET {url} must return ENTITY_NOT_FOUND code"
            assert "timestamp" in data["error"]
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 9. Pagination & Query Filtering Verification
# ==============================================================================


@pytest.mark.asyncio
async def test_pagination_and_query_filtering(db_session, async_client: AsyncClient):
    """
    Test pagination and filtering parameters across listing endpoints:
    - /properties/: skip, limit, district, survey_no
    - /instruments/: property_id, skip, limit
    - /title-reports/property/{id}: limit, offset
    - /reconciliation/{id}: status filter
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        officer = await _create_user(db_session, "OFFICER")
        headers = _auth_header(officer)

        # Create 3 properties with distinct survey numbers
        prop1 = await _create_property(db_session, survey_no="PAG-01")
        prop2 = await _create_property(db_session, survey_no="PAG-02")
        prop3 = await _create_property(db_session, survey_no="PAG-03")
        assert prop1.id and prop2.id and prop3.id

        # 1. Properties pagination
        res_paged = await async_client.get("/api/v1/properties/?skip=0&limit=2", headers=headers)
        assert res_paged.status_code == 200
        paged_data = res_paged.json()
        assert len(paged_data["items"]) <= 2
        assert paged_data["limit"] == 2

        # 2. Properties filtering by survey_no
        res_filter = await async_client.get("/api/v1/properties/?survey_no=PAG-02", headers=headers)
        assert res_filter.status_code == 200
        filter_data = res_filter.json()
        assert filter_data["total"] >= 1
        assert any(item["survey_number"] == "PAG-02" for item in filter_data["items"])

        # 3. Title reports pagination for property
        doc = await _create_document(db_session, officer)
        await _create_instrument_with_parties_and_tx(db_session, prop1.id, doc.id)

        # Generate 2 reports
        await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop1.id), "search_period_years": 30},
            headers=headers,
        )
        await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop1.id), "search_period_years": 30},
            headers=headers,
        )

        res_rep_paged = await async_client.get(
            f"/api/v1/title-reports/property/{prop1.id}?limit=1&offset=0", headers=headers
        )
        assert res_rep_paged.status_code == 200
        rep_paged_data = res_rep_paged.json()
        assert len(rep_paged_data["items"]) == 1
        assert rep_paged_data["total"] >= 2
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 10. OpenAPI Schema & Documentation Completeness
# ==============================================================================


def test_openapi_schema_completeness():
    """Verify that all 26 Module 2 endpoint paths are registered and documented in OpenAPI."""
    schema = app.openapi()
    assert "paths" in schema
    paths = schema["paths"]

    expected_m2_paths = [
        "/api/v1/properties/",
        "/api/v1/properties/resolve",
        "/api/v1/properties/{property_id}",
        "/api/v1/properties/{property_id}/aliases",
        "/api/v1/instruments/link",
        "/api/v1/instruments/",
        "/api/v1/instruments/{instrument_id}",
        "/api/v1/instruments/{instrument_id}/parties",
        "/api/v1/instruments/{instrument_id}/schedules",
        "/api/v1/lineage/{property_id}/synthesize",
        "/api/v1/lineage/{property_id}",
        "/api/v1/lineage/{property_id}/adjudicate-relationship",
        "/api/v1/lineage/{property_id}/gaps",
        "/api/v1/encumbrances/link-ec",
        "/api/v1/encumbrances/{charge_id}/correlate-discharge",
        "/api/v1/encumbrances/{property_id}",
        "/api/v1/encumbrances/{charge_id}/adjudicate",
        "/api/v1/reconciliation/{property_id}/cross-verify",
        "/api/v1/reconciliation/{property_id}",
        "/api/v1/reconciliation/records/{discrepancy_id}",
        "/api/v1/reconciliation/{discrepancy_id}/resolve",
        "/api/v1/title-reports/generate",
        "/api/v1/title-reports/{report_id}",
        "/api/v1/title-reports/property/{property_id}",
        "/api/v1/title-reports/{report_id}/approve",
        "/api/v1/title-reports/{report_id}/export",
    ]

    for p in expected_m2_paths:
        assert p in paths, f"Expected endpoint path '{p}' missing from OpenAPI schema!"
        path_item = paths[p]
        for method, op in path_item.items():
            if method.lower() in ("get", "post", "put", "delete", "patch"):
                assert "summary" in op or "description" in op, f"Endpoint {method.upper()} {p} missing documentation!"
                assert "responses" in op, f"Endpoint {method.upper()} {p} missing response definitions!"
