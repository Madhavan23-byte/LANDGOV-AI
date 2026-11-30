"""
LandGov AI — Module 2 Phase 9 Audit Trail & Security Hardening Tests.

Verifies:
1. Immutable AuditLog recording across all 12 Module 2 mutation, synthesis,
   adjudication, reconciliation resolution, and supervisory approval endpoints.
2. Before/after state snapshots, actor attribution, User-Agent propagation,
   and PostgreSQL INET-safe client IP extraction (`extract_client_ip`).
3. Production security fallback hardening (`ALLOW_INSECURE_TEST_FALLBACK=True`
   rejected in `staging` and `production` environments).
4. Forced password change (`must_change_password=True`) and expired JWT rejection
   across Module 2 endpoints.
"""

import datetime
import uuid
from types import SimpleNamespace
from typing import Dict

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.audit_helper import extract_client_ip
from app.api.deps import get_db_session
from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.audit import AuditLog
from app.models.document import Document
from app.models.module2.reconciliation import ReconciliationRecord
from app.models.user import User
from app.repositories.user_repo import UserRepository


async def _create_user(
    db: AsyncSession,
    role: str,
    *,
    is_active: bool = True,
    must_change_password: bool = False,
) -> User:
    repo = UserRepository(db)
    user = User(
        username=f"p9_{role.lower()}_{uuid.uuid4().hex[:6]}",
        email=f"p9_{role.lower()}_{uuid.uuid4().hex[:6]}@landgov.internal",
        hashed_password=hash_password("Pass123!"),
        full_name=f"Phase9 {role} User",
        role=role,
        is_active=is_active,
        must_change_password=must_change_password,
    )
    return await repo.create(user)


def _auth_header(
    user: User,
    *,
    expires_delta: datetime.timedelta | None = None,
    user_agent: str = "LandGov-Phase9-AuditTest/1.0",
) -> Dict[str, str]:
    token = create_access_token(
        {"sub": str(user.id), "username": user.username, "role": user.role},
        expires_delta=expires_delta,
    )
    return {
        "Authorization": f"Bearer {token}",
        "User-Agent": user_agent,
        "X-Forwarded-For": "203.0.113.45",
    }


async def _create_document(db: AsyncSession, user: User, doc_type: str = "SALE_DEED") -> Document:
    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,
        file_number=f"DOC-P9-{uuid.uuid4().hex[:8].upper()}",
        original_filename=f"{doc_type.lower()}_{uuid.uuid4().hex[:4]}.pdf",
        mime_type="application/pdf",
        file_size_bytes=2048,
        document_type=doc_type,
        processing_status="VERIFIED",
        uploaded_by_user_id=user.id,
    )
    db.add(doc)
    await db.flush()
    return doc


def test_extract_client_ip_sanitizes_non_ip_and_forwarded_headers():
    """Verify PostgreSQL INET-safe IP extraction with trusted-proxy X-Forwarded-For validation."""
    req_forwarded = SimpleNamespace(
        headers={"X-Forwarded-For": "198.51.100.12, 10.0.0.1"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    assert (
        extract_client_ip(
            req_forwarded, trusted_proxy_cidrs=["127.0.0.1/32", "10.0.0.0/8"]
        )
        == "198.51.100.12"
    )

    req_testclient = SimpleNamespace(
        headers={},
        client=SimpleNamespace(host="testclient"),
    )
    assert extract_client_ip(req_testclient) is None

    req_ipv6 = SimpleNamespace(
        headers={},
        client=SimpleNamespace(host="2001:db8::1"),
    )
    assert extract_client_ip(req_ipv6) == "2001:db8::1"
    assert extract_client_ip(None) is None


def test_production_security_blocks_insecure_fallback():
    """Settings must reject ALLOW_INSECURE_TEST_FALLBACK=True in staging/production."""
    for env_name in ("staging", "production"):
        with pytest.raises(ValueError, match="ALLOW_INSECURE_TEST_FALLBACK"):
            Settings(
                APP_ENV=env_name,
                DEBUG=False,
                SECRET_KEY="a-sufficiently-long-production-secret-key-for-testing-only",
                DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/landgov_ai_test",
                ALLOW_INSECURE_TEST_FALLBACK=True,
            )


@pytest.mark.asyncio
async def test_expired_jwt_and_forced_password_change_blocked(
    db_session: AsyncSession,
    async_client: AsyncClient,
):
    """Expired JWT returns 401 and must_change_password=True returns 403 across Module 2."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        officer = await _create_user(db_session, "OFFICER")
        expired_headers = _auth_header(
            officer,
            expires_delta=datetime.timedelta(minutes=-5),
        )
        r_exp = await async_client.get("/api/v1/properties/", headers=expired_headers)
        assert r_exp.status_code == 401
        assert r_exp.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"

        pwd_user = await _create_user(
            db_session,
            "SUPERVISOR",
            must_change_password=True,
        )
        pwd_headers = _auth_header(pwd_user)
        for url in (
            "/api/v1/properties/",
            f"/api/v1/lineage/{uuid.uuid4()}",
            f"/api/v1/title-reports/{uuid.uuid4()}",
        ):
            res = await async_client.get(url, headers=pwd_headers)
            assert res.status_code == 403
            assert res.json()["error"]["code"] == "PERMISSION_DENIED"
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_all_12_module2_mutations_record_immutable_audit_logs(
    db_session: AsyncSession,
    async_client: AsyncClient,
):
    """
    End-to-end verification that every Module 2 state-changing endpoint records
    an append-only AuditLog row with actor_user_id, target entity, IP, User-Agent,
    and before/after state snapshots where applicable.
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        officer = await _create_user(db_session, "OFFICER")
        supervisor = await _create_user(db_session, "SUPERVISOR")
        off_headers = _auth_header(officer)
        sup_headers = _auth_header(supervisor, user_agent="LandGov-Supervisor/2.0")

        # 1. POST /api/v1/properties/ -> PROPERTY_REGISTERED
        r_prop = await async_client.post(
            "/api/v1/properties/",
            json={
                "state_code": "IN-TN",
                "district_name": "Chennai",
                "taluk_name": "Mylapore",
                "village_code": "600005",
                "village_name": "Triplicane",
                "survey_number": f"AUD9-{uuid.uuid4().hex[:4]}",
                "subdivision_number": "2B",
                "total_extent_sq_meters": 4046.86,
                "current_land_use": "AGRICULTURAL",
            },
            headers=off_headers,
        )
        assert r_prop.status_code == 201
        prop_id = uuid.UUID(r_prop.json()["id"])

        # 2. POST /api/v1/properties/{id}/aliases -> PROPERTY_ALIAS_ADDED
        r_alias = await async_client.post(
            f"/api/v1/properties/{prop_id}/aliases",
            json={
                "identifier_type": "OLD_SURVEY_NO",
                "identifier_value": "77/1",
                "notes": "Phase 9 historical resurvey alias.",
            },
            headers=off_headers,
        )
        assert r_alias.status_code == 201
        alias_id = uuid.UUID(r_alias.json()["id"])

        # 3. POST /api/v1/instruments/link (SALE_DEED + MORTGAGE_DEED + RELEASE_DEED) -> INSTRUMENT_LINKED
        doc_sale = await _create_document(db_session, officer, doc_type="SALE_DEED")
        r_sale = await async_client.post(
            "/api/v1/instruments/link",
            json={
                "property_id": str(prop_id),
                "document_id": str(doc_sale.id),
                "instrument_type": "SALE_DEED",
                "registration_status": "REGISTERED",
                "document_number": "101/2018",
                "sro_name": "Triplicane SRO",
                "execution_date": "2018-04-10",
                "consideration_amount": 1200000.0,
                "parties": [
                    {"party_role": "VENDOR", "party_order": 1, "full_name": "Sundaram", "share_fraction": 1.0},
                    {"party_role": "VENDEE", "party_order": 2, "full_name": "Meenakshi", "share_fraction": 1.0},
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
            },
            headers=off_headers,
        )
        assert r_sale.status_code == 201
        sale_inst_id = uuid.UUID(r_sale.json()["instrument"]["id"])

        doc_mort = await _create_document(db_session, officer, doc_type="MORTGAGE_DEED")
        r_mort = await async_client.post(
            "/api/v1/instruments/link",
            json={
                "property_id": str(prop_id),
                "document_id": str(doc_mort.id),
                "instrument_type": "MORTGAGE_DEED",
                "registration_status": "REGISTERED",
                "document_number": "555/2019",
                "sro_name": "Triplicane SRO",
                "execution_date": "2019-07-12",
                "consideration_amount": 500000.0,
                "parties": [
                    {"party_role": "MORTGAGOR", "party_order": 1, "full_name": "Meenakshi", "share_fraction": 1.0},
                    {"party_role": "MORTGAGEE", "party_order": 2, "full_name": "Indian Bank", "share_fraction": 1.0},
                ],
            },
            headers=off_headers,
        )
        assert r_mort.status_code == 201

        doc_rel = await _create_document(db_session, officer, doc_type="RELEASE_DEED")
        r_rel = await async_client.post(
            "/api/v1/instruments/link",
            json={
                "property_id": str(prop_id),
                "document_id": str(doc_rel.id),
                "instrument_type": "RELEASE_DEED",
                "registration_status": "REGISTERED",
                "document_number": "777/2023",
                "sro_name": "Triplicane SRO",
                "execution_date": "2023-09-18",
                "consideration_amount": 500000.0,
                "parties": [
                    {"party_role": "RELEASOR", "party_order": 1, "full_name": "Indian Bank", "share_fraction": 1.0},
                    {"party_role": "RELEASEE", "party_order": 2, "full_name": "Meenakshi", "share_fraction": 1.0},
                ],
            },
            headers=off_headers,
        )
        assert r_rel.status_code == 201
        discharge_tx_id = r_rel.json()["synthesized_transaction_id"]

        # 4. POST /api/v1/lineage/{id}/synthesize -> LINEAGE_SYNTHESIZED
        r_synth = await async_client.post(
            f"/api/v1/lineage/{prop_id}/synthesize",
            headers=off_headers,
        )
        assert r_synth.status_code == 200
        r_graph = await async_client.get(f"/api/v1/lineage/{prop_id}", headers=off_headers)
        rel_id = uuid.UUID(r_graph.json()["relationships"][0]["id"])

        # 5. POST /api/v1/lineage/{id}/adjudicate-relationship -> LINEAGE_RELATIONSHIP_ADJUDICATED
        r_adj_rel = await async_client.post(
            f"/api/v1/lineage/{prop_id}/adjudicate-relationship",
            json={
                "relationship_id": str(rel_id),
                "decision": "ACCEPTED",
                "reviewer_notes": "Phase 9 audit check: confirmed vendor-vendee chain.",
            },
            headers=off_headers,
        )
        assert r_adj_rel.status_code == 200

        # 6. POST /api/v1/encumbrances/link-ec -> EC_LINKED
        doc_ec = await _create_document(db_session, officer, doc_type="ENCUMBRANCE_CERTIFICATE")
        r_ec = await async_client.post(
            "/api/v1/encumbrances/link-ec",
            json={
                "property_id": str(prop_id),
                "ec_source_document_id": str(doc_ec.id),
                "ec_type": "FORM_15",
                "search_period_start": "2015-01-01",
                "search_period_end": "2026-01-01",
                "entries": [
                    {
                        "entry_date": "2019-07-12",
                        "charge_nature": "MORTGAGE_SIMPLE",
                        "claimant_name": "Indian Bank",
                        "encumbered_amount": 500000.0,
                        "originating_doc_ref": "555/2019",
                    }
                ],
            },
            headers=off_headers,
        )
        assert r_ec.status_code == 201
        charge_id = uuid.UUID(r_ec.json()["charges"][0]["id"])

        # 7. POST /api/v1/encumbrances/{charge_id}/correlate-discharge -> DISCHARGE_CORRELATED
        r_dis = await async_client.post(
            f"/api/v1/encumbrances/{charge_id}/correlate-discharge",
            json={
                "discharge_transaction_id": discharge_tx_id,
                "is_full_discharge": True,
                "released_amount": 500000.0,
                "notes": "Phase 9 audit correlation with 777/2023.",
            },
            headers=off_headers,
        )
        assert r_dis.status_code == 200

        # 8. POST /api/v1/encumbrances/{charge_id}/adjudicate -> ENCUMBRANCE_ADJUDICATED
        r_adj_enc = await async_client.post(
            f"/api/v1/encumbrances/{charge_id}/adjudicate",
            json={
                "decision": "DISPUTED",
                "reviewer_notes": "Phase 9 manual charge audit flag.",
            },
            headers=off_headers,
        )
        assert r_adj_enc.status_code == 200

        # 9. POST /api/v1/reconciliation/{prop_id}/cross-verify -> RECONCILIATION_EXECUTED
        r_cv = await async_client.post(
            f"/api/v1/reconciliation/{prop_id}/cross-verify",
            headers=off_headers,
        )
        assert r_cv.status_code == 200

        discrepancy = ReconciliationRecord(
            property_id=prop_id,
            reconciliation_type="DEED_VS_REVENUE_PATTA",
            discrepancy_category="OWNER_MISMATCH",
            severity="MEDIUM",
            status="UNRESOLVED",
            registered_value="Meenakshi",
            revenue_value="Sundaram",
            legal_implication="Patta mutation pending SRO extract sync.",
        )
        db_session.add(discrepancy)
        await db_session.flush()

        # 10. POST /api/v1/reconciliation/{discrepancy.id}/resolve -> DISCREPANCY_RESOLVED
        r_res = await async_client.post(
            f"/api/v1/reconciliation/{discrepancy.id}/resolve",
            json={
                "status": "EXPLAINED",
                "explanation": "Mutation petition filed under online Patta portal ref 2026-11.",
            },
            headers=off_headers,
        )
        assert r_res.status_code == 200

        # 11. POST /api/v1/title-reports/generate -> TITLE_REPORT_GENERATED
        r_gen = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop_id), "search_period_years": 30},
            headers=off_headers,
        )
        assert r_gen.status_code == 201
        report_id = uuid.UUID(r_gen.json()["id"])

        # 12. POST /api/v1/title-reports/{report_id}/approve -> TITLE_REPORT_APPROVED
        r_app = await async_client.post(
            f"/api/v1/title-reports/{report_id}/approve",
            json={"notes": "Supervisor dual-custody sign-off verified in Phase 9."},
            headers=sup_headers,
        )
        assert r_app.status_code == 200

        # Verify all 12 audit events persisted in AuditLog
        stmt = (
            select(AuditLog)
            .where(AuditLog.actor_user_id.in_([officer.id, supervisor.id]))
            .order_by(AuditLog.created_at.asc())
        )
        rows = (await db_session.execute(stmt)).scalars().all()
        by_action = {}
        for row in rows:
            by_action.setdefault(row.action, []).append(row)

        expected_single_targets = {
            "PROPERTY_REGISTERED": ("properties", prop_id, officer.id),
            "PROPERTY_ALIAS_ADDED": ("property_identifiers", alias_id, officer.id),
            "LINEAGE_SYNTHESIZED": ("properties", prop_id, officer.id),
            "LINEAGE_RELATIONSHIP_ADJUDICATED": ("lineage_relationships", rel_id, officer.id),
            "EC_LINKED": ("properties", prop_id, officer.id),
            "DISCHARGE_CORRELATED": ("encumbrance_records", charge_id, officer.id),
            "ENCUMBRANCE_ADJUDICATED": ("encumbrance_records", charge_id, officer.id),
            "RECONCILIATION_EXECUTED": ("properties", prop_id, officer.id),
            "DISCREPANCY_RESOLVED": ("reconciliation_records", discrepancy.id, officer.id),
            "TITLE_REPORT_GENERATED": ("title_examination_reports", report_id, officer.id),
            "TITLE_REPORT_APPROVED": ("title_examination_reports", report_id, supervisor.id),
        }

        for action, (entity, target_id, actor_id) in expected_single_targets.items():
            assert action in by_action, f"Missing audit action {action}"
            matched = [r for r in by_action[action] if r.target_entity_id == target_id]
            assert len(matched) >= 1, f"Audit entry {action} missing target_entity_id={target_id}"
            entry = matched[-1]
            assert entry.target_entity == entity
            assert entry.actor_user_id == actor_id
            assert str(entry.ip_address) == "203.0.113.45"

        assert "INSTRUMENT_LINKED" in by_action
        assert any(r.target_entity_id == sale_inst_id for r in by_action["INSTRUMENT_LINKED"])

        # Assert before/after state transitions on adjudication, resolution, approval
        rel_entry = by_action["LINEAGE_RELATIONSHIP_ADJUDICATED"][-1]
        assert rel_entry.payload_before["hypothesis_status"] == "PROPOSED"
        assert rel_entry.payload_after["hypothesis_status"] == "ACCEPTED"

        enc_entry = by_action["ENCUMBRANCE_ADJUDICATED"][-1]
        assert enc_entry.payload_before["charge_status"] in ("ACTIVE", "DISCHARGED")
        assert enc_entry.payload_after["charge_status"] == "DISPUTED"

        dis_entry = by_action["DISCREPANCY_RESOLVED"][-1]
        assert dis_entry.payload_before["status"] == "UNRESOLVED"
        assert dis_entry.payload_after["status"] == "EXPLAINED"

        app_entry = by_action["TITLE_REPORT_APPROVED"][-1]
        assert app_entry.payload_before == {"approved_by_user_id": None}
        assert app_entry.payload_after["approved_by_user_id"] == str(supervisor.id)
        assert app_entry.user_agent == "LandGov-Supervisor/2.0"
    finally:
        app.dependency_overrides.pop(get_db_session, None)
