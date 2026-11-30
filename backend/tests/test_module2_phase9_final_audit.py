"""
LandGov AI — Module 2 Phase 9 Final Integrity Audit Suite.

Independently verifies:
1. Audit Trail Integrity:
   - Atomic transaction coupling & rollback when AuditLog persistence fails.
   - Zero misleading audit records on failed/unauthorized/conflicting requests (401/403/404/409/422).
   - Application-level append-only immutability on AuditLog (ORM events + repository update/delete blocks).
   - Consistent idempotency and sequential state-transition audit trails on duplicate/repeated calls.
2. IP & Privacy Safety:
   - Trusted-proxy policy for X-Forwarded-For (valid single/multi-hop proxy, header spoof attempts,
     untrusted peers, malformed headers, empty trusted proxy list, IPv6, missing client).
   - Bounded User-Agent (<= 255 chars, control-char stripped) and bounded/redacted JSON audit payloads.
   - Absence of raw PAN, Aadhaar, passwords, and JWTs across persisted audit payloads.
3. Full 7-Role Consequential RBAC Matrix & Contract Integrity:
   - Verifies all 7 roles (ADMIN, SUPERVISOR, REVENUE_OFFICER, OFFICER, REVIEWER, VIEWER, AUDITOR)
     against every consequential Module 2 endpoint, ensuring direct API calls honor strict server RBAC.
   - Verifies backend JSON schemas match Frontend Title Intelligence Workspace API contracts,
     non-guarantee classifications, heuristic notices, and statutory disclaimers.
"""

import datetime
import json
import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Dict

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.audit_helper import (
    MAX_AUDIT_PAYLOAD_BYTES,
    MAX_AUDIT_USER_AGENT_LEN,
    extract_client_ip,
    sanitize_audit_payload,
    sanitize_user_agent,
)
from app.api.deps import get_db_session
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.audit import AuditLog
from app.models.document import Document
from app.models.module2.property import Property
from app.models.module2.reconciliation import ReconciliationRecord
from app.models.module2.transaction import RecordedTransaction
from app.models.user import User
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.user_repo import UserRepository
from app.models.module2.instrument import InstrumentParty, LegalInstrument, PropertySchedule


ALL_SEVEN_ROLES = (
    "ADMIN",
    "SUPERVISOR",
    "REVENUE_OFFICER",
    "OFFICER",
    "REVIEWER",
    "VIEWER",
    "AUDITOR",
)


async def _create_user(db: AsyncSession, role: str) -> User:
    repo = UserRepository(db)
    user = User(
        username=f"aud9_{role.lower()}_{uuid.uuid4().hex[:6]}",
        email=f"aud9_{role.lower()}_{uuid.uuid4().hex[:6]}@landgov.internal",
        hashed_password=hash_password("AuditPass123!"),
        full_name=f"Audit9 {role}",
        role=role,
        is_active=True,
    )
    return await repo.create(user)


def _auth_header(user: User, **extra_headers: str) -> Dict[str, str]:
    token = create_access_token(
        {"sub": str(user.id), "username": user.username, "role": user.role}
    )
    return {"Authorization": f"Bearer {token}", **extra_headers}


async def _create_property(db: AsyncSession, survey_no: str) -> Property:
    repo = PropertyRepository(db)
    prop = Property(
        normalized_parcel_id=f"IN-TN:CHENNAI:MYLAPORE:TRIPLICANE:{survey_no}:{uuid.uuid4().hex[:6]}",
        state_code="IN-TN",
        district_name="Chennai",
        taluk_name="Mylapore",
        village_code="600005",
        village_name="Triplicane",
        survey_number=survey_no,
        subdivision_number="1A",
        current_land_use="AGRICULTURAL",
        total_extent_sq_meters=Decimal("4046.86"),
    )
    return await repo.create_property(prop)


async def _create_document(db: AsyncSession, user: User, doc_type: str = "SALE_DEED") -> Document:
    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,
        file_number=f"DOC-AUD9-{uuid.uuid4().hex[:8].upper()}",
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


async def _create_instrument_tx(
    db: AsyncSession,
    property_id: uuid.UUID,
    document_id: uuid.UUID,
    *,
    inst_type: str = "SALE_DEED",
    tx_type: str = "CONVEYANCE_SALE",
    vendor_name: str = "Ramanathan",
    vendee_name: str = "Lakshmi",
    exec_date: datetime.date = datetime.date(2020, 4, 15),
    doc_no: str | None = None,
) -> LegalInstrument:
    repo = InstrumentRepository(db)
    inst = LegalInstrument(
        document_id=document_id,
        property_id=property_id,
        instrument_type=inst_type,
        registration_status="REGISTERED",
        document_number=doc_no or f"{uuid.uuid4().hex[:4].upper()}/{exec_date.year}",
        sro_code="SRO-TRI-01",
        sro_name="Triplicane SRO",
        book_number="Book I",
        execution_date=exec_date,
        registration_date=exec_date + datetime.timedelta(days=1),
        consideration_amount=Decimal("1000000.00"),
        is_verified=True,
    )
    inst = await repo.create_instrument(inst)
    p1 = await repo.create_party(
        InstrumentParty(legal_instrument_id=inst.id, full_name=vendor_name, party_role="VENDOR")
    )
    p2 = await repo.create_party(
        InstrumentParty(legal_instrument_id=inst.id, full_name=vendee_name, party_role="VENDEE")
    )
    await repo.create_schedule(
        PropertySchedule(
            legal_instrument_id=inst.id,
            schedule_designation="A",
            property_id=property_id,
            extent_stated=Decimal("4046.86"),
            unit_of_measure="SQ_METERS",
            extent_sq_meters=Decimal("4046.86"),
            north_boundary="S.No 100",
            south_boundary="Road",
            east_boundary="Channel",
            west_boundary="S.No 102",
        )
    )
    tx = RecordedTransaction(
        property_id=property_id,
        legal_instrument_id=inst.id,
        transaction_type=tx_type,
        transaction_date=exec_date,
        primary_executant_ids=[str(p1.id)],
        primary_claimant_ids=[str(p2.id)],
        share_affected=Decimal("1.0"),
        consideration_amount=Decimal("1000000.00"),
        transaction_status="EFFECTIVE",
    )
    db.add(tx)
    await db.flush()
    reloaded = await repo.get_by_id(inst.id)
    return reloaded or inst


# ==============================================================================
# 1. Audit Trail Transactional Rollback & Atomicity
# ==============================================================================


@pytest.mark.asyncio
async def test_audit_write_failure_rolls_back_business_mutation(monkeypatch):
    """
    If AuditLog persistence raises an exception inside a real transactional HTTP
    request, get_db_session must roll back the entire transaction so zero orphaned
    business rows commit without matching audit logs.
    """
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    created_user_id = None
    unique_survey = f"ROLLBACK-{uuid.uuid4().hex[:6]}"

    async def _real_tx_session():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    try:
        # Provision real committed officer for standalone HTTP request
        async with session_factory() as seed_sess:
            officer = await _create_user(seed_sess, "OFFICER")
            created_user_id = officer.id
            await seed_sess.commit()

        app.dependency_overrides[get_db_session] = _real_tx_session

        async def _failing_log_event(self, **_kwargs):
            raise RuntimeError("SIMULATED_AUDIT_STORAGE_FAILURE")

        monkeypatch.setattr(AuditLogRepository, "log_event", _failing_log_event)

        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post(
                "/api/v1/properties/",
                json={
                    "state_code": "IN-TN",
                    "district_name": "Chennai",
                    "taluk_name": "Mylapore",
                    "village_code": "600005",
                    "village_name": "Triplicane",
                    "survey_number": unique_survey,
                    "subdivision_number": "99",
                    "total_extent_sq_meters": 2500.0,
                    "current_land_use": "AGRICULTURAL",
                },
                headers=_auth_header(officer),
            )
            assert res.status_code == 500
            assert res.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"

        # Independent DB session verification: business row MUST have been rolled back!
        async with session_factory() as check_sess:
            prop_row = (
                await check_sess.execute(select(Property).where(Property.survey_number == unique_survey))
            ).scalar_one_or_none()
            assert prop_row is None, "Property persisted despite AuditLog failure!"

            audit_rows = (
                await check_sess.execute(
                    select(AuditLog).where(AuditLog.actor_user_id == created_user_id)
                )
            ).scalars().all()
            assert len(audit_rows) == 0
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        if created_user_id is not None:
            async with session_factory() as clean_sess:
                await clean_sess.execute(delete(User).where(User.id == created_user_id))
                await clean_sess.commit()
        await engine.dispose()


# ==============================================================================
# 2. Failed / Unauthorized Operations Record Zero Misleading Audit Events
# ==============================================================================


@pytest.mark.asyncio
async def test_unsuccessful_and_unauthorized_requests_emit_zero_audit_events(
    db_session: AsyncSession,
    async_client: AsyncClient,
):
    """401, 403, 404, 409, and 422 responses must not emit success audit entries."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        viewer = await _create_user(db_session, "VIEWER")
        officer = await _create_user(db_session, "OFFICER")
        supervisor = await _create_user(db_session, "SUPERVISOR")

        prop = await _create_property(db_session, f"FAIL-{uuid.uuid4().hex[:4]}")
        doc = await _create_document(db_session, officer)
        await _create_instrument_tx(db_session, prop.id, doc.id)

        # Report generated legitimately by supervisor (creates 1 audit row for supervisor)
        r_gen = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30},
            headers=_auth_header(supervisor),
        )
        assert r_gen.status_code == 201
        report_id = uuid.UUID(r_gen.json()["id"])

        # Unauthorized & failed attempts by viewer / officer / supervisor
        assert (
            await async_client.post(
                "/api/v1/properties/",
                json={
                    "state_code": "IN-TN",
                    "district_name": "Chennai",
                    "taluk_name": "Mylapore",
                    "village_code": "600005",
                    "village_name": "Triplicane",
                    "survey_number": "UNAUTH-1",
                },
                headers=_auth_header(viewer),
            )
        ).status_code == 403

        assert (
            await async_client.post(
                f"/api/v1/properties/{uuid.uuid4()}/aliases",
                json={"identifier_type": "OLD_SURVEY_NO", "identifier_value": "X"},
                headers=_auth_header(officer),
            )
        ).status_code == 404

        assert (
            await async_client.post(
                f"/api/v1/title-reports/{report_id}/approve",
                json={"notes": "Self-approval should fail with 403"},
                headers=_auth_header(supervisor),
            )
        ).status_code == 403

        assert (
            await async_client.post(
                "/api/v1/title-reports/generate",
                json={"property_id": "not-a-uuid"},
                headers=_auth_header(officer),
            )
        ).status_code == 422

        # Viewer & Officer triggered 0 Module 2 mutations successfully -> 0 audit rows
        viewer_logs = await AuditLogRepository(db_session).get_by_actor(viewer.id)
        officer_logs = await AuditLogRepository(db_session).get_by_actor(officer.id)
        supervisor_logs = await AuditLogRepository(db_session).get_by_actor(supervisor.id)

        assert viewer_logs == []
        assert officer_logs == []
        assert [row.action for row in supervisor_logs] == ["TITLE_REPORT_GENERATED"]
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 3. Application-Level Append-Only Immutability Verification
# ==============================================================================


@pytest.mark.asyncio
async def test_audit_log_application_level_immutability_enforced():
    """Repository and SQLAlchemy ORM event guards must block updates and deletes on AuditLog."""
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    created_user_id = None
    created_audit_id = None

    try:
        async with session_factory() as seed_sess:
            user = await _create_user(seed_sess, "ADMIN")
            created_user_id = user.id
            repo = AuditLogRepository(seed_sess)
            entry = await repo.log_event(
                action="PROPERTY_REGISTERED",
                target_entity="properties",
                target_entity_id=uuid.uuid4(),
                actor_user_id=user.id,
                payload_after={"status": "created"},
            )
            created_audit_id = entry.id
            await seed_sess.commit()

        # 1. Repository delete() & update() blocked
        async with session_factory() as s1:
            row1 = (await s1.execute(select(AuditLog).where(AuditLog.id == created_audit_id))).scalar_one()
            r1 = AuditLogRepository(s1)
            with pytest.raises(PermissionError, match="append-only"):
                await r1.delete(row1)
            with pytest.raises(PermissionError, match="append-only"):
                await r1.update(row1, action="MODIFIED")

        # 2. Direct ORM attribute mutation blocked by before_update listener
        async with session_factory() as s2:
            row2 = (await s2.execute(select(AuditLog).where(AuditLog.id == created_audit_id))).scalar_one()
            row2.action = "TAMPERED_ACTION"
            with pytest.raises(PermissionError, match="append-only"):
                await s2.flush()
            await s2.rollback()

        # 3. Direct ORM session.delete() blocked by before_delete listener
        async with session_factory() as s3:
            row3 = (await s3.execute(select(AuditLog).where(AuditLog.id == created_audit_id))).scalar_one()
            await s3.delete(row3)
            with pytest.raises(PermissionError, match="append-only"):
                await s3.flush()
            await s3.rollback()

        # Confirm original audit record remains untouched in DB
        async with session_factory() as s4:
            preserved = (await s4.execute(select(AuditLog).where(AuditLog.id == created_audit_id))).scalar_one()
            assert preserved.action == "PROPERTY_REGISTERED"
    finally:
        async with session_factory() as clean_sess:
            if created_audit_id is not None:
                await clean_sess.execute(delete(AuditLog).where(AuditLog.id == created_audit_id))
            if created_user_id is not None:
                await clean_sess.execute(delete(User).where(User.id == created_user_id))
            await clean_sess.commit()
        await engine.dispose()


# ==============================================================================
# 4. Duplicate / Idempotent Request Audit Consistency
# ==============================================================================


@pytest.mark.asyncio
async def test_duplicate_and_idempotent_requests_audit_history(
    db_session: AsyncSession,
    async_client: AsyncClient,
):
    """Duplicate property registration / instrument linking / approval must not duplicate success logs."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        officer = await _create_user(db_session, "OFFICER")
        supervisor = await _create_user(db_session, "SUPERVISOR")
        headers = _auth_header(officer)

        prop_payload = {
            "state_code": "IN-TN",
            "district_name": "Chennai",
            "taluk_name": "Mylapore",
            "village_code": "600005",
            "village_name": "Triplicane",
            "survey_number": f"IDEMP-{uuid.uuid4().hex[:5]}",
            "subdivision_number": "1",
            "total_extent_sq_meters": 4046.86,
        }
        r1 = await async_client.post("/api/v1/properties/", json=prop_payload, headers=headers)
        r2 = await async_client.post("/api/v1/properties/", json=prop_payload, headers=headers)
        assert r1.status_code == 201 and r2.status_code == 201
        assert r1.json()["id"] == r2.json()["id"]
        prop_id = uuid.UUID(r1.json()["id"])

        doc = await _create_document(db_session, officer)
        inst_payload = {
            "property_id": str(prop_id),
            "document_id": str(doc.id),
            "instrument_type": "SALE_DEED",
            "registration_status": "REGISTERED",
            "document_number": f"IDM-{uuid.uuid4().hex[:4]}/2021",
            "sro_name": "Triplicane SRO",
            "execution_date": "2021-02-10",
            "parties": [
                {"party_role": "VENDOR", "party_order": 1, "full_name": "A", "share_fraction": 1.0},
                {"party_role": "VENDEE", "party_order": 2, "full_name": "B", "share_fraction": 1.0},
            ],
        }
        i1 = await async_client.post("/api/v1/instruments/link", json=inst_payload, headers=headers)
        i2 = await async_client.post("/api/v1/instruments/link", json=inst_payload, headers=headers)
        assert i1.status_code == 201 and i2.status_code == 201
        assert i1.json()["is_new"] is True and i2.json()["is_new"] is False
        inst_id = uuid.UUID(i1.json()["instrument"]["id"])

        # Repeated discrepancy status transitions -> accurate historical audit sequence
        disc = ReconciliationRecord(
            property_id=prop_id,
            reconciliation_type="DEED_VS_REVENUE_PATTA",
            discrepancy_category="OWNER_MISMATCH",
            severity="MEDIUM",
            status="UNRESOLVED",
            registered_value="B",
            revenue_value="A",
            legal_implication="Mutation pending.",
        )
        db_session.add(disc)
        await db_session.flush()

        assert (
            await async_client.post(
                f"/api/v1/reconciliation/{disc.id}/resolve",
                json={"status": "EXPLAINED", "explanation": "Mutation filed vide M-101."},
                headers=headers,
            )
        ).status_code == 200
        assert (
            await async_client.post(
                f"/api/v1/reconciliation/{disc.id}/resolve",
                json={"status": "RESOLVED", "explanation": "Patta mutation order approved."},
                headers=headers,
            )
        ).status_code == 200

        # Duplicate report approval -> second rejected with 409 and single audit log
        r_rep = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop_id), "search_period_years": 30},
            headers=headers,
        )
        rep_id = uuid.UUID(r_rep.json()["id"])
        assert (
            await async_client.post(
                f"/api/v1/title-reports/{rep_id}/approve",
                json={"notes": "First supervisory sign-off."},
                headers=_auth_header(supervisor),
            )
        ).status_code == 200
        assert (
            await async_client.post(
                f"/api/v1/title-reports/{rep_id}/approve",
                json={"notes": "Duplicate supervisory sign-off attempt."},
                headers=_auth_header(supervisor),
            )
        ).status_code == 409

        prop_logs = await AuditLogRepository(db_session).get_by_target("properties", prop_id)
        assert [row.action for row in prop_logs].count("PROPERTY_REGISTERED") == 1

        inst_logs = await AuditLogRepository(db_session).get_by_target("legal_instruments", inst_id)
        assert len(inst_logs) == 1

        disc_logs = await AuditLogRepository(db_session).get_by_target("reconciliation_records", disc.id)
        assert len(disc_logs) == 2
        assert disc_logs[0].payload_before["status"] == "UNRESOLVED"
        assert disc_logs[0].payload_after["status"] == "EXPLAINED"
        assert disc_logs[1].payload_before["status"] == "EXPLAINED"
        assert disc_logs[1].payload_after["status"] == "RESOLVED"

        rep_logs = await AuditLogRepository(db_session).get_by_target("title_examination_reports", rep_id)
        assert [row.action for row in rep_logs] == [
            "TITLE_REPORT_GENERATED",
            "TITLE_REPORT_APPROVED",
        ]
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 5. Trusted-Proxy IP Policy & Privacy / Bounded Fields Audit
# ==============================================================================


def test_trusted_proxy_ip_extraction_policy_and_config_validation():
    """Verify spoofed, malformed, missing, untrusted-peer, and valid X-Forwarded-For cases."""
    # 1. Valid single hop behind trusted loopback proxy
    assert (
        extract_client_ip(
            SimpleNamespace(headers={"X-Forwarded-For": "203.0.113.10"}, client=SimpleNamespace(host="127.0.0.1")),
            trusted_proxy_cidrs=["127.0.0.1/32"],
        )
        == "203.0.113.10"
    )

    # 2. Client spoofs prepended X-Forwarded-For behind single trusted proxy -> stops at rightmost untrusted hop!
    assert (
        extract_client_ip(
            SimpleNamespace(
                headers={"X-Forwarded-For": "8.8.8.8, 198.51.100.44"},
                client=SimpleNamespace(host="127.0.0.1"),
            ),
            trusted_proxy_cidrs=["127.0.0.1/32"],
        )
        == "198.51.100.44"
    )

    # 3. Multi-tier trusted proxy chain (e.g. CDN -> ALB 10.1.0.2 -> Loopback 127.0.0.1)
    assert (
        extract_client_ip(
            SimpleNamespace(
                headers={"X-Forwarded-For": "198.51.100.77, 10.1.0.2"},
                client=SimpleNamespace(host="127.0.0.1"),
            ),
            trusted_proxy_cidrs=["127.0.0.1/32", "10.0.0.0/8"],
        )
        == "198.51.100.77"
    )

    # 4. Direct untrusted client spoofing X-Forwarded-For -> header IGNORED, direct peer IP recorded!
    assert (
        extract_client_ip(
            SimpleNamespace(
                headers={"X-Forwarded-For": "203.0.113.1"},
                client=SimpleNamespace(host="198.51.100.99"),
            ),
            trusted_proxy_cidrs=["127.0.0.1/32"],
        )
        == "198.51.100.99"
    )

    # 5. Malformed / SQLi-like X-Forwarded-For behind trusted proxy -> falls back safely to peer IP
    assert (
        extract_client_ip(
            SimpleNamespace(
                headers={"X-Forwarded-For": "invalid<ip>, 198.51.100.1"},
                client=SimpleNamespace(host="127.0.0.1"),
            ),
            trusted_proxy_cidrs=["127.0.0.1/32"],
        )
        == "127.0.0.1"
    )

    # 6. Empty TRUSTED_PROXY_CIDRS -> X-Forwarded-For always ignored
    assert (
        extract_client_ip(
            SimpleNamespace(
                headers={"X-Forwarded-For": "203.0.113.1"},
                client=SimpleNamespace(host="127.0.0.1"),
            ),
            trusted_proxy_cidrs=[],
        )
        == "127.0.0.1"
    )

    # 7. Missing client / unparseable hostname
    assert extract_client_ip(SimpleNamespace(headers={}, client=None)) is None
    assert extract_client_ip(SimpleNamespace(headers={"X-Forwarded-For": "1.2.3.4"}, client=SimpleNamespace(host="testclient"))) is None

    # 8. Settings validator rejects malformed CIDR entries
    with pytest.raises(ValueError):
        Settings(TRUSTED_PROXY_CIDRS=["not-a-valid-cidr"])


def test_user_agent_and_payload_privacy_size_bounds():
    """Verify User-Agent stripping/truncation, secret/PII redaction, and 16KB cap."""
    cleaned_ua = sanitize_user_agent("Mozilla/5.0\r\nX-Injected: evil " + ("A" * 400))
    assert cleaned_ua is not None
    assert len(cleaned_ua) == MAX_AUDIT_USER_AGENT_LEN
    assert "\r" not in cleaned_ua and "\n" not in cleaned_ua

    redacted = sanitize_audit_payload(
        {
            "document_number": "101/2020",
            "raw_pan": "ABCDE1234F",
            "id_proof_value": "987654321098",
            "password": "SecretPassword!",
            "nested": {"access_token": "jwt.xyz.abc"},
        }
    )
    assert redacted["document_number"] == "101/2020"
    assert redacted["raw_pan"] == "[REDACTED]"
    assert redacted["id_proof_value"] == "[REDACTED]"
    assert redacted["password"] == "[REDACTED]"
    assert redacted["nested"]["access_token"] == "[REDACTED]"

    huge = {f"k_{i}": "V" * 900 for i in range(40)}
    bounded = sanitize_audit_payload(huge)
    assert bounded["_truncated"] is True
    assert bounded["_max_bytes"] == MAX_AUDIT_PAYLOAD_BYTES
    assert len(json.dumps(bounded).encode("utf-8")) < MAX_AUDIT_PAYLOAD_BYTES


@pytest.mark.asyncio
async def test_persisted_audit_logs_overflow_ua_safely_and_omit_pii(
    db_session: AsyncSession,
    async_client: AsyncClient,
):
    """Long User-Agent headers must not trigger PostgreSQL 500s, and PII must stay absent."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        officer = await _create_user(db_session, "OFFICER")
        long_ua = "LandGovAuditUA/" + ("Z" * 500)
        headers = _auth_header(officer, **{"User-Agent": long_ua})

        r_prop = await async_client.post(
            "/api/v1/properties/",
            json={
                "state_code": "IN-TN",
                "district_name": "Chennai",
                "taluk_name": "Mylapore",
                "village_code": "600005",
                "village_name": "Triplicane",
                "survey_number": f"UA-{uuid.uuid4().hex[:5]}",
                "total_extent_sq_meters": 3000.0,
            },
            headers=headers,
        )
        assert r_prop.status_code == 201
        prop_id = uuid.UUID(r_prop.json()["id"])

        raw_pan = "ZZZPK9999Q"
        raw_aadhaar = "554433221100"
        doc = await _create_document(db_session, officer, doc_type="SALE_DEED")
        r_link = await async_client.post(
            "/api/v1/instruments/link",
            json={
                "property_id": str(prop_id),
                "document_id": str(doc.id),
                "instrument_type": "SALE_DEED",
                "registration_status": "REGISTERED",
                "document_number": f"PII9-{uuid.uuid4().hex[:4]}/2022",
                "sro_name": "Triplicane SRO",
                "execution_date": "2022-03-01",
                "parties": [
                    {
                        "party_role": "VENDOR",
                        "party_order": 1,
                        "full_name": "Vendor Privacy Test",
                        "id_proof_type": "PAN",
                        "id_proof_value": raw_pan,
                        "share_fraction": 1.0,
                    },
                    {
                        "party_role": "VENDEE",
                        "party_order": 2,
                        "full_name": "Vendee Privacy Test",
                        "id_proof_type": "AADHAAR_MASKED",
                        "id_proof_value": raw_aadhaar,
                        "share_fraction": 1.0,
                    },
                ],
            },
            headers=headers,
        )
        assert r_link.status_code == 201

        audit_rows = await AuditLogRepository(db_session).get_by_actor(officer.id)
        assert len(audit_rows) >= 2
        for row in audit_rows:
            assert row.user_agent is not None
            assert len(row.user_agent) == MAX_AUDIT_USER_AGENT_LEN
            serialized = json.dumps({"before": row.payload_before, "after": row.payload_after})
            for secret in (raw_pan, raw_aadhaar, officer.hashed_password, "Bearer"):
                assert secret not in serialized
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# 6. Full 7-Role RBAC Matrix & Frontend-Aligned End-to-End API Contract Check
# ==============================================================================


@pytest.mark.asyncio
async def test_all_seven_roles_consequential_module2_rbac_matrix(
    db_session: AsyncSession,
    async_client: AsyncClient,
):
    """
    Exercise all 7 institutional roles against EVERY consequential Module 2 write/
    adjudication/approval operation and verify exact alignment with Frontend AuthContext.
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        users = {role: await _create_user(db_session, role) for role in ALL_SEVEN_ROLES}
        prop = await _create_property(db_session, f"RBAC7-{uuid.uuid4().hex[:4]}")
        doc_sale = await _create_document(db_session, users["ADMIN"], doc_type="SALE_DEED")
        inst = await _create_instrument_tx(db_session, prop.id, doc_sale.id)

        # Synthesize relationship once so adjudicate can be tested across all 7 roles
        await async_client.post(f"/api/v1/lineage/{prop.id}/synthesize", headers=_auth_header(users["ADMIN"]))
        rel_id = (
            await async_client.get(f"/api/v1/lineage/{prop.id}", headers=_auth_header(users["ADMIN"]))
        ).json()["relationships"][0]["id"]

        # Create EC charge & discharge transaction so correlate-discharge & adjudicate work
        doc_rel = await _create_document(db_session, users["ADMIN"], doc_type="RELEASE_DEED")
        inst_rel = await _create_instrument_tx(
            db_session,
            prop.id,
            doc_rel.id,
            inst_type="RELEASE_DEED",
            tx_type="MORTGAGE_DISCHARGE_RELEASE",
            exec_date=datetime.date(2022, 6, 1),
        )
        discharge_tx_id = str(inst_rel.recorded_transactions[0].id)

        doc_ec = await _create_document(db_session, users["ADMIN"], doc_type="ENCUMBRANCE_CERTIFICATE")
        ec_resp = await async_client.post(
            "/api/v1/encumbrances/link-ec",
            json={
                "property_id": str(prop.id),
                "ec_source_document_id": str(doc_ec.id),
                "ec_type": "FORM_15",
                "search_period_start": "2018-01-01",
                "search_period_end": "2026-01-01",
                "entries": [
                    {
                        "entry_date": "2020-04-15",
                        "charge_nature": "MORTGAGE_SIMPLE",
                        "claimant_name": "Indian Bank",
                        "encumbered_amount": 250000.0,
                        "originating_doc_ref": "MODT-1/2020",
                    }
                ],
            },
            headers=_auth_header(users["ADMIN"]),
        )
        charge_id = ec_resp.json()["charges"][0]["id"]

        disc = ReconciliationRecord(
            property_id=prop.id,
            reconciliation_type="DEED_VS_REVENUE_PATTA",
            discrepancy_category="OWNER_MISMATCH",
            severity="MEDIUM",
            status="UNRESOLVED",
            registered_value="Lakshmi",
            revenue_value="Ramanathan",
            legal_implication="Mutation pending.",
        )
        db_session.add(disc)
        await db_session.flush()

        # Report generated by OFFICER so both ADMIN and SUPERVISOR can test approve separately
        rep1 = (
            await async_client.post(
                "/api/v1/title-reports/generate",
                json={"property_id": str(prop.id), "search_period_years": 30},
                headers=_auth_header(users["OFFICER"]),
            )
        ).json()["id"]
        rep2 = (
            await async_client.post(
                "/api/v1/title-reports/generate",
                json={"property_id": str(prop.id), "search_period_years": 30},
                headers=_auth_header(users["REVENUE_OFFICER"]),
            )
        ).json()["id"]

        prop_write_roles = {"ADMIN", "SUPERVISOR", "REVENUE_OFFICER", "OFFICER"}
        lineage_ec_write_roles = {"ADMIN", "SUPERVISOR", "REVENUE_OFFICER", "OFFICER", "REVIEWER"}
        recon_report_gen_roles = {"ADMIN", "SUPERVISOR", "REVENUE_OFFICER", "OFFICER"}
        approve_roles = {"ADMIN", "SUPERVISOR"}

        for role in ALL_SEVEN_ROLES:
            hdrs = _auth_header(users[role])

            # 1. Property Register
            r_prop = await async_client.post(
                "/api/v1/properties/",
                json={
                    "state_code": "IN-TN",
                    "district_name": "Chennai",
                    "taluk_name": "Mylapore",
                    "village_code": "600005",
                    "village_name": "Triplicane",
                    "survey_number": f"M7-{role}-{uuid.uuid4().hex[:4]}",
                    "total_extent_sq_meters": 1000.0,
                },
                headers=hdrs,
            )
            assert r_prop.status_code == (201 if role in prop_write_roles else 403)

            # 2. Property Resolve
            r_resv = await async_client.post(
                "/api/v1/properties/resolve",
                json={
                    "state_code": "IN-TN",
                    "district_name": "Chennai",
                    "taluk_name": "Mylapore",
                    "village_code": "600005",
                    "survey_number": prop.survey_number,
                },
                headers=hdrs,
            )
            assert r_resv.status_code == (200 if role in prop_write_roles else 403)

            # 3. Property Alias
            r_alias = await async_client.post(
                f"/api/v1/properties/{prop.id}/aliases",
                json={"identifier_type": "OLD_SURVEY_NO", "identifier_value": f"OLD-{role}"},
                headers=hdrs,
            )
            assert r_alias.status_code == (201 if role in prop_write_roles else 403)

            # 4. Instrument Link
            d_role = await _create_document(db_session, users["ADMIN"], doc_type="SALE_DEED")
            r_inst = await async_client.post(
                "/api/v1/instruments/link",
                json={
                    "property_id": str(prop.id),
                    "document_id": str(d_role.id),
                    "instrument_type": "SALE_DEED",
                    "registration_status": "REGISTERED",
                    "document_number": f"L-{role}-{uuid.uuid4().hex[:4]}/2023",
                    "sro_name": "Triplicane SRO",
                    "execution_date": "2023-01-15",
                    "parties": [
                        {"party_role": "VENDOR", "party_order": 1, "full_name": "X", "share_fraction": 1.0},
                        {"party_role": "VENDEE", "party_order": 2, "full_name": "Y", "share_fraction": 1.0},
                    ],
                },
                headers=hdrs,
            )
            assert r_inst.status_code == (201 if role in lineage_ec_write_roles else 403)

            # 5. Lineage Synthesize & Adjudicate
            r_syn = await async_client.post(f"/api/v1/lineage/{prop.id}/synthesize", headers=hdrs)
            assert r_syn.status_code == (200 if role in lineage_ec_write_roles else 403)
            r_ladj = await async_client.post(
                f"/api/v1/lineage/{prop.id}/adjudicate-relationship",
                json={"relationship_id": rel_id, "decision": "ACCEPTED", "reviewer_notes": f"Checked by {role}"},
                headers=hdrs,
            )
            assert r_ladj.status_code == (200 if role in lineage_ec_write_roles else 403)

            # 6. Encumbrance Link / Correlate / Adjudicate
            d_ec_role = await _create_document(db_session, users["ADMIN"], doc_type="ENCUMBRANCE_CERTIFICATE")
            r_ec_link = await async_client.post(
                "/api/v1/encumbrances/link-ec",
                json={
                    "property_id": str(prop.id),
                    "ec_source_document_id": str(d_ec_role.id),
                    "ec_type": "FORM_16",
                    "search_period_start": "2024-01-01",
                    "search_period_end": "2025-01-01",
                    "entries": [],
                },
                headers=hdrs,
            )
            assert r_ec_link.status_code == (201 if role in lineage_ec_write_roles else 403)

            r_dis = await async_client.post(
                f"/api/v1/encumbrances/{charge_id}/correlate-discharge",
                json={"discharge_transaction_id": discharge_tx_id, "is_full_discharge": True, "notes": f"Correlated by {role}"},
                headers=hdrs,
            )
            assert r_dis.status_code == (200 if role in lineage_ec_write_roles else 403)

            r_eadj = await async_client.post(
                f"/api/v1/encumbrances/{charge_id}/adjudicate",
                json={
                    "decision": "DISPUTED",
                    "reviewer_notes": f"Court order stay and dispute grounds cited by {role}.",
                },
                headers=hdrs,
            )
            assert r_eadj.status_code == (200 if role in lineage_ec_write_roles else 403)

            # 7. Reconciliation Cross-Verify & Resolve
            r_cv = await async_client.post(f"/api/v1/reconciliation/{prop.id}/cross-verify", headers=hdrs)
            assert r_cv.status_code == (200 if role in recon_report_gen_roles else 403)
            r_rres = await async_client.post(
                f"/api/v1/reconciliation/{disc.id}/resolve",
                json={"status": "EXPLAINED", "explanation": f"Verified by {role} officer."},
                headers=hdrs,
            )
            assert r_rres.status_code == (200 if role in recon_report_gen_roles else 403)

            # 8. Title Report Generate
            r_tgen = await async_client.post(
                "/api/v1/title-reports/generate",
                json={"property_id": str(prop.id), "search_period_years": 30},
                headers=hdrs,
            )
            assert r_tgen.status_code == (201 if role in recon_report_gen_roles else 403)

            # 9. Title Report Approve
            target_rep = rep1 if role == "SUPERVISOR" else rep2
            r_tapp = await async_client.post(
                f"/api/v1/title-reports/{target_rep}/approve",
                json={"notes": f"Approval attempt by {role}."},
                headers=hdrs,
            )
            assert r_tapp.status_code == (200 if role in approve_roles else 403)

            # 10. Read/Export access allowed across all 7 roles
            assert (await async_client.get(f"/api/v1/title-reports/{rep1}/export?format=MARKDOWN", headers=hdrs)).status_code == 200

        assert inst.id is not None
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_frontend_workspace_real_backend_contract_end_to_end(
    db_session: AsyncSession,
    async_client: AsyncClient,
):
    """
    Exercise real backend responses consumed by TitleIntelligenceWorkspace and assert
    schema keys, cycle/branch flags, BALANCE_UNVERIFIED, heuristic notice, and exports.
    """
    app.dependency_overrides[get_db_session] = lambda: db_session
    try:
        officer = await _create_user(db_session, "REVENUE_OFFICER")
        supervisor = await _create_user(db_session, "SUPERVISOR")
        hdrs = _auth_header(officer)

        prop = await _create_property(db_session, f"CONT9-{uuid.uuid4().hex[:4]}")
        doc1 = await _create_document(db_session, officer, doc_type="SALE_DEED")
        doc2 = await _create_document(db_session, officer, doc_type="SALE_DEED")
        # Create A -> B then B -> A cycle!
        await _create_instrument_tx(
            db_session, prop.id, doc1.id, vendor_name="Arjun", vendee_name="Bhavna", exec_date=datetime.date(2016, 1, 10)
        )
        await _create_instrument_tx(
            db_session, prop.id, doc2.id, vendor_name="Bhavna", vendee_name="Arjun", exec_date=datetime.date(2019, 5, 20)
        )

        # Lineage synthesize + inspect contract
        s_res = await async_client.post(f"/api/v1/lineage/{prop.id}/synthesize", headers=hdrs)
        assert s_res.status_code == 200
        assert s_res.json()["cycles_detected"] is True
        g_res = await async_client.get(
            f"/api/v1/lineage/{prop.id}?branch_id=ALL&include_rejected=false&search_window_years=30",
            headers=hdrs,
        )
        assert g_res.status_code == 200
        g_json = g_res.json()
        for key in (
            "property_id",
            "search_window_years",
            "parties",
            "relationships",
            "presumptive_current_owners",
            "branches",
            "has_cycles",
            "disclaimer",
            "evidence_coverage_notes",
        ):
            assert key in g_json
        assert isinstance(g_json["has_cycles"], bool)
        assert "not constitute" in g_json["disclaimer"].lower()

        gaps_res = await async_client.get(f"/api/v1/lineage/{prop.id}/gaps?search_window_years=30", headers=hdrs)
        assert gaps_res.status_code == 200 and isinstance(gaps_res.json(), list)
        assert any(g.get("gap_type") == "TEMPORAL_CYCLE" for g in gaps_res.json())

        # Encumbrance contract -> BALANCE_UNVERIFIED
        doc_ec = await _create_document(db_session, officer, doc_type="ENCUMBRANCE_CERTIFICATE")
        await async_client.post(
            "/api/v1/encumbrances/link-ec",
            json={
                "property_id": str(prop.id),
                "ec_source_document_id": str(doc_ec.id),
                "ec_type": "FORM_15",
                "search_period_start": "2015-01-01",
                "search_period_end": "2026-01-01",
                "entries": [
                    {
                        "entry_date": "2020-02-02",
                        "charge_nature": "MODTD",
                        "claimant_name": "Canara Bank",
                        "encumbered_amount": 750000.0,
                        "originating_doc_ref": "MODT-2020-55",
                    }
                ],
            },
            headers=hdrs,
        )
        enc_res = await async_client.get(f"/api/v1/encumbrances/{prop.id}", headers=hdrs)
        assert enc_res.status_code == 200
        enc_json = enc_res.json()
        assert enc_json["financial_liability_summary"]["balance_status"] == "BALANCE_UNVERIFIED"
        assert "disclaimer" in enc_json

        # Reconciliation contract
        recon_res = await async_client.post(
            f"/api/v1/reconciliation/{prop.id}/cross-verify",
            json={"search_window_years": 30},
            headers=hdrs,
        )
        assert recon_res.status_code == 200
        recon_json = recon_res.json()
        for key in (
            "property_id",
            "total_discrepancies",
            "unresolved_count",
            "resolved_count",
            "waived_count",
            "discrepancies",
            "discrepancy_summary",
            "coverage_summary",
            "statutory_disclaimers",
        ):
            assert key in recon_json

        # Report generation, approval & all 3 exports preserve disclaimers & heuristic framing
        rep_gen = await async_client.post(
            "/api/v1/title-reports/generate",
            json={"property_id": str(prop.id), "search_period_years": 30, "include_disputed": True, "extent_variance_threshold": 5.0},
            headers=hdrs,
        )
        assert rep_gen.status_code == 201
        rep_json = rep_gen.json()
        assert "heuristic" in rep_json["score_methodology_notice"].lower()
        assert rep_json["analytical_classification"] in {
            "NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS",
            "POTENTIAL_ISSUES_REQUIRING_REVIEW",
            "SIGNIFICANT_DOCUMENTARY_DISCREPANCIES",
            "INSUFFICIENT_EVIDENCE",
            "UNRESOLVED_CONFLICTS",
        }
        rep_id = rep_json["id"]

        rep_app = await async_client.post(
            f"/api/v1/title-reports/{rep_id}/approve",
            json={"notes": "Supervisor verified real contract report."},
            headers=_auth_header(supervisor),
        )
        assert rep_app.status_code == 200
        assert rep_app.json()["approved_by_user_id"] == str(supervisor.id)

        for fmt in ("MARKDOWN", "TEXT", "JSON"):
            exp_res = await async_client.get(
                f"/api/v1/title-reports/{rep_id}/export?format={fmt}", headers=hdrs
            )
            assert exp_res.status_code == 200
            exp_json = exp_res.json()
            assert exp_json["export_format"] == fmt
            assert "Registration Act" in exp_json["content"] or "not constitute" in exp_json["content"].lower()
            if fmt == "JSON":
                parsed = json.loads(exp_json["content"])
                assert "statutory_disclaimers" in parsed
                assert "score_methodology_notice" in parsed
    finally:
        app.dependency_overrides.pop(get_db_session, None)
