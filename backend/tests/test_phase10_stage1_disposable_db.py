"""
LandGov AI — Phase 10 Stage 1 Disposable PostgreSQL 16 Verification Suite.

Targets ONLY the disposable database `landgov_ai_test_phase10`.
NEVER alters, migrates, or writes to `landgov_ai`.

Covers Gate 1–4 requirements:
- Gate 1 DBA bootstrap, 5 non-superuser roles, pgcrypto, explicit ownership manifest,
  and explicit ALEMBIC_DATABASE_URL enforcement.
- Gate 2 Migration A empty-DB and seeded legacy-DB backfill + all 15 validations.
- Gate 3 Migration B composite FKs, triggers, FORCE RLS on 30 domain + 4 internal tables,
  exact per-role grants/revocations, sequence ACLs, and alembic_version isolation.
- Gate 4 All 8 mandatory PostgreSQL 16 security test groups + downgrade refusal on
  multi-institution data + safe single-institution downgrade and re-upgrade.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

import asyncpg
import pytest

from app.core.config import get_settings
from scripts.dba_bootstrap_phase10 import (
    DISPOSABLE_DB_DEFAULT,
    LEGACY_DOMAIN_AND_ALEMBIC_MANIFEST,
    bootstrap_disposable_database,
    build_role_dsn,
    drop_disposable_database,
    resolve_role_credentials,
    transfer_explicit_legacy_ownership,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_EXE = BACKEND_DIR.parent / ".venv" / "Scripts" / "alembic.exe"

DEFAULT_INSTITUTION_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
JWT_SECRET = "stage1-disposable-jwt-signing-secret-minimum-32-bytes!"
JWT_SECRET_V2 = "stage1-disposable-jwt-rotation-secret-minimum-32-bytes!"
PLAT_SECRET = "stage1-disposable-platform-assertion-secret-min-32b!"
JWT_ISSUER = "landgov-ai-auth"
JWT_AUDIENCE = "landgov-ai-api"
PLAT_AUDIENCE = "landgov-ai-pg-platform"


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _mint_hs256_token(
    *,
    secret: str = JWT_SECRET,
    alg: str = "HS256",
    typ: str = "JWT",
    kid: str = "jwt-v1",
    iss: str = JWT_ISSUER,
    aud: str = JWT_AUDIENCE,
    token_type: str = "access",
    sub: str,
    jti: str | None = None,
    iat: int | None = None,
    nbf: int | None = None,
    exp: int | None = None,
    extra_claims: dict | None = None,
) -> str:
    now = int(time.time())
    default_ttl = 30 if token_type == "platform_assertion" else 600
    header = {"alg": alg, "typ": typ, "kid": kid}
    payload = {
        "iss": iss,
        "aud": aud,
        "token_type": token_type,
        "sub": sub,
        "jti": jti or str(uuid.uuid4()),
        "iat": now if iat is None else iat,
        "nbf": now if nbf is None else nbf,
        "exp": (now + default_ttl) if exp is None else exp,
    }
    if extra_claims:
        payload.update(extra_claims)
    h_b64 = _b64u(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64u(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64u(sig)}"


def _run_alembic(args: list[str], alembic_url: str | None, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    # Explicitly strip DATABASE_URL fallback possibility
    env.pop("ALEMBIC_DATABASE_URL", None)
    if alembic_url is not None:
        env["ALEMBIC_DATABASE_URL"] = alembic_url
    env["ALEMBIC_INITIAL_JWT_SIGNING_SECRET"] = JWT_SECRET
    env["ALEMBIC_INITIAL_PLATFORM_ASSERTION_SECRET"] = PLAT_SECRET
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [str(ALEMBIC_EXE)] + args,
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
    )


def _assert_alembic_ok(args: list[str], alembic_url: str, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    res = _run_alembic(args, alembic_url, extra_env=extra_env)
    if res.returncode != 0:
        raise AssertionError(
            f"Alembic {' '.join(args)} failed (code {res.returncode}):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


@pytest.mark.asyncio
async def test_stage1_complete_disposable_bootstrap_migrations_and_security():
    """End-to-end Gate 1–4 verification strictly against disposable DB `landgov_ai_test_phase10`."""
    settings = get_settings()
    admin_url = settings.DATABASE_URL
    creds = resolve_role_credentials(disposable_ephemeral=True)
    migrator_dsn = build_role_dsn(admin_url, "landgov_migrator", creds.migrator_password, DISPOSABLE_DB_DEFAULT)
    migrator_async_dsn = migrator_dsn.replace("postgresql://", "postgresql+asyncpg://", 1)
    app_dsn = build_role_dsn(admin_url, "landgov_app", creds.app_password, DISPOSABLE_DB_DEFAULT)
    auth_dsn = build_role_dsn(admin_url, "landgov_auth", creds.auth_password, DISPOSABLE_DB_DEFAULT)
    plat_dsn = build_role_dsn(admin_url, "landgov_platform", creds.platform_password, DISPOSABLE_DB_DEFAULT)
    maint_dsn = build_role_dsn(admin_url, "landgov_maintenance", creds.maintenance_password, DISPOSABLE_DB_DEFAULT)
    postgres_async_dsn = admin_url.rsplit("/", 1)[0] + f"/{DISPOSABLE_DB_DEFAULT}"
    postgres_sync_dsn = postgres_async_dsn.replace("+asyncpg", "")

    # Ensure existing `landgov_ai` pre-check baseline row count is untouched at start & end
    prod_conn = await asyncpg.connect(admin_url.replace("+asyncpg", ""))
    try:
        prod_alembic_ver = await prod_conn.fetchval("SELECT version_num FROM alembic_version")
        prod_users_cnt = await prod_conn.fetchval("SELECT COUNT(*) FROM users")
        assert prod_alembic_ver == "b72e189a421f"
    finally:
        await prod_conn.close()

    try:
        # =====================================================================
        # GATE 1: DBA Bootstrap + Alembic URL Isolation + Empty-DB Upgrade
        # =====================================================================
        boot = await bootstrap_disposable_database(
            admin_url, target_db=DISPOSABLE_DB_DEFAULT, creds=creds, recreate_db=True
        )
        ver = boot["verification"]
        assert ver["database"] == DISPOSABLE_DB_DEFAULT
        ext_names = {e["extname"] for e in ver["extensions"]}
        assert {"pgcrypto", "pg_trgm"}.issubset(ext_names)
        for r in ver["roles"]:
            assert not r["rolsuper"]
            assert not r["rolbypassrls"]
            assert not r["rolcreatedb"]
            assert not r["rolcreaterole"]
            assert not r["rolinherit"]
        assert ver["schema_privileges"]["landgov_migrator"]["create_priv"] is True
        for runtime_role in ("landgov_app", "landgov_auth", "landgov_platform", "landgov_maintenance"):
            assert ver["schema_privileges"][runtime_role]["create_priv"] is False
            assert ver["database_privileges"][runtime_role]["connect_priv"] is True
            assert ver["database_privileges"][runtime_role]["create_priv"] is False

        # Gate 1 #7: Alembic MUST refuse running without ALEMBIC_DATABASE_URL
        no_url_res = _run_alembic(["current"], alembic_url=None)
        assert no_url_res.returncode != 0
        assert "ALEMBIC_DATABASE_URL" in (no_url_res.stdout + no_url_res.stderr)

        # Empty DB upgrade as landgov_migrator
        _assert_alembic_ok(["upgrade", "head"], migrator_async_dsn)

        m_conn = await asyncpg.connect(migrator_dsn)
        try:
            tables = await m_conn.fetch(
                "SELECT tablename, tableowner, rowsecurity FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
            )
            tbl_map = {t["tablename"]: t for t in tables}
            assert len(tbl_map) == 35, f"Expected 35 tables, got {len(tbl_map)}: {sorted(tbl_map)}"
            for tname, info in tbl_map.items():
                assert info["tableowner"] == "landgov_migrator", f"{tname} owned by {info['tableowner']}"
                if tname != "alembic_version":
                    assert info["rowsecurity"] is True, f"{tname} missing RLS"
                    forced = await m_conn.fetchval(
                        "SELECT relforcerowsecurity FROM pg_class WHERE oid = ('public.' || $1)::regclass",
                        tname,
                    )
                    assert forced is True, f"{tname} missing FORCE RLS"
        finally:
            await m_conn.close()

        # =====================================================================
        # GATE 2 & 3: Legacy Schema Seed -> Explicit Ownership Transfer ->
        # Upgrade -> All 15 Validations -> Downgrade Guard -> Safe Downgrade -> Re-upgrade
        # =====================================================================
        await bootstrap_disposable_database(
            admin_url, target_db=DISPOSABLE_DB_DEFAULT, creds=creds, recreate_db=True
        )
        # Simulate legacy DB at b72e189a421f owned by postgres
        _assert_alembic_ok(["upgrade", "b72e189a421f"], postgres_async_dsn)

        pg_conn = await asyncpg.connect(postgres_sync_dsn)
        try:
            # Transfer explicit 29-table manifest ownership to landgov_migrator
            transfer_res = await transfer_explicit_legacy_ownership(pg_conn, DISPOSABLE_DB_DEFAULT)
            assert set(transfer_res["transferred_tables"]) == set(LEGACY_DOMAIN_AND_ALEMBIC_MANIFEST)

            # Seed legacy Module 1 + Module 2 rows prior to Phase 10 migrations
            legacy_user_id = uuid.uuid4()
            legacy_reviewer_id = uuid.uuid4()
            legacy_source_id = uuid.uuid4()
            legacy_doc_id = uuid.uuid4()
            legacy_rev_doc_id = uuid.uuid4()
            legacy_page_id = uuid.uuid4()
            legacy_ef_id = uuid.uuid4()
            legacy_rev_rec_id = uuid.uuid4()
            legacy_vf_id = uuid.uuid4()
            legacy_prop_id = uuid.uuid4()
            legacy_inst_id = uuid.uuid4()
            legacy_party1_id = uuid.uuid4()
            legacy_party2_id = uuid.uuid4()
            legacy_tx_id = uuid.uuid4()

            await pg_conn.execute(
                """
                INSERT INTO users (id, username, email, hashed_password, full_name, role, is_active, must_change_password)
                VALUES
                    ($1, 'legacy_officer', 'legacy_off@gov.in', 'pbkdf2_sha256$100000$00$00', 'Legacy Officer', 'REVENUE_OFFICER', true, false),
                    ($2, 'legacy_reviewer', 'legacy_rev@gov.in', 'pbkdf2_sha256$100000$00$00', 'Legacy Reviewer', 'REVIEWER', true, false);
                """,
                legacy_user_id,
                legacy_reviewer_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO document_sources (id, source_name, source_type, organization_name, license_type, is_active)
                VALUES ($1, 'Legacy Registry', 'OFFICIAL_GAZETTE', 'TN Revenue', 'GODL_INDIA', true);
                """,
                legacy_source_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO documents (id, file_number, original_filename, mime_type, file_size_bytes, sha256_hash, document_type, processing_status, total_pages, source_id, uploaded_by_user_id)
                VALUES
                    ($1, 'FN-LEGACY-1', 'deed_legacy.pdf', 'application/pdf', 2048, repeat('a', 64), 'SALE_DEED', 'VERIFIED', 1, $3, $4),
                    ($2, 'FN-LEGACY-2', 'patta_legacy.pdf', 'application/pdf', 1024, repeat('b', 64), 'PATTA_CHITTA', 'VERIFIED', 1, $3, $4);
                """,
                legacy_doc_id,
                legacy_rev_doc_id,
                legacy_source_id,
                legacy_user_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO document_pages (id, document_id, page_number, width_pixels, height_pixels, dpi, quality_flag, raw_page_image_path)
                VALUES ($1, $2, 1, 1000, 1400, 300, 'ACCEPTABLE', 'decomposed/legacy_p1.png');
                """,
                legacy_page_id,
                legacy_doc_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO extracted_fields (id, document_id, page_id, field_key, raw_field_value, confidence_score, bounding_box, extractor_version)
                VALUES ($1, $2, $3, 'SURVEY_NUMBER', '142/1A', 96.5, '{"x":0,"y":0,"w":10,"h":10}'::json, 'v1');
                """,
                legacy_ef_id,
                legacy_doc_id,
                legacy_page_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO review_records (id, document_id, reviewer_user_id, review_decision)
                VALUES ($1, $2, $3, 'ACCEPTED');
                """,
                legacy_rev_rec_id,
                legacy_doc_id,
                legacy_reviewer_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO verified_fields (id, document_id, extracted_field_id, review_record_id, field_key, verified_value, is_altered_by_human)
                VALUES ($1, $2, $3, $4, 'SURVEY_NUMBER', '142/1A', false);
                """,
                legacy_vf_id,
                legacy_doc_id,
                legacy_ef_id,
                legacy_rev_rec_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO audit_logs (id, actor_user_id, action, target_entity, target_entity_id, payload_after)
                VALUES ($1, $2, 'DOCUMENT_UPLOADED', 'documents', $3, '{"legacy": true}'::json);
                """,
                uuid.uuid4(),
                legacy_user_id,
                legacy_doc_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO properties (id, state_code, district_name, taluk_name, village_code, village_name, survey_number, normalized_parcel_id, current_land_use)
                VALUES ($1, 'IN-TN', 'Chennai', 'Guindy', 'V001', 'Guindy', '142/1A', 'IN-TN:CHN:GND:V001:142:1A', 'RESIDENTIAL');
                """,
                legacy_prop_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO legal_instruments (id, property_id, document_id, instrument_type, document_number, sro_name, execution_date)
                VALUES ($1, $2, $3, 'SALE_DEED', 'DOC-1995-001', 'Guindy SRO', '1995-05-10');
                """,
                legacy_inst_id,
                legacy_prop_id,
                legacy_doc_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO instrument_parties (id, legal_instrument_id, party_role, party_order, full_name)
                VALUES
                    ($1, $3, 'VENDOR', 1, 'Ramasamy'),
                    ($2, $3, 'VENDEE', 2, 'Arjun Kumar');
                """,
                legacy_party1_id,
                legacy_party2_id,
                legacy_inst_id,
            )
            await pg_conn.execute(
                """
                INSERT INTO recorded_transactions (id, property_id, legal_instrument_id, transaction_type, transaction_date)
                VALUES ($1, $2, $3, 'CONVEYANCE_SALE', '1995-05-10');
                """,
                legacy_tx_id,
                legacy_prop_id,
                legacy_inst_id,
            )
        finally:
            await pg_conn.close()

        # Upgrade legacy seeded DB to head strictly as landgov_migrator
        _assert_alembic_ok(["upgrade", "head"], migrator_async_dsn)

        # Verify all 15 validations report 0 + verify backfill + privileges
        import importlib
        mig_a = importlib.import_module(
            "migrations.versions.a10b01e00001_phase10_gate2_expand_and_backfill_tenant_isolation"
        )
        m_conn = await asyncpg.connect(migrator_dsn)
        try:
            for qname, sql in mig_a.VALIDATION_QUERIES:
                cnt = await m_conn.fetchval(sql)
                assert cnt == 0, f"Validation {qname} returned {cnt}"

            assert await m_conn.fetchval("SELECT institution_id FROM users WHERE id = $1", legacy_user_id) == DEFAULT_INSTITUTION_ID
            assert await m_conn.fetchval("SELECT institution_id FROM documents WHERE id = $1", legacy_doc_id) == DEFAULT_INSTITUTION_ID
            assert await m_conn.fetchval("SELECT is_global_catalog FROM document_sources WHERE id = $1", legacy_source_id) is False
            assert await m_conn.fetchval("SELECT institution_id FROM properties WHERE id = $1", legacy_prop_id) == DEFAULT_INSTITUTION_ID

            # Verify privilege comparison: alembic_version & audit_logs & role attributes
            for role in ("landgov_app", "landgov_auth", "landgov_platform", "landgov_maintenance"):
                assert await m_conn.fetchval("SELECT has_table_privilege($1, 'public.alembic_version', 'SELECT')", role) is False
                assert await m_conn.fetchval("SELECT has_table_privilege($1, 'public.internal_security_keys', 'SELECT')", role) is False
                assert await m_conn.fetchval("SELECT has_table_privilege($1, 'public.audit_logs', 'UPDATE')", role) is False
                assert await m_conn.fetchval("SELECT has_table_privilege($1, 'public.audit_logs', 'DELETE')", role) is False
                assert await m_conn.fetchval("SELECT has_table_privilege($1, 'public.audit_logs', 'TRUNCATE')", role) is False

            assert await m_conn.fetchval("SELECT has_table_privilege('landgov_platform', 'public.institutions', 'DELETE')") is False

            # Check default ACLs & sequences
            def_acls = await m_conn.fetchval(
                "SELECT COUNT(*) FROM pg_default_acl WHERE defaclrole = (SELECT oid FROM pg_roles WHERE rolname = 'landgov_migrator')"
            )
            assert def_acls >= 2

            # Verify sequence ACLs if any sequences exist in public
            seq_rows = await m_conn.fetch(
                "SELECT c.relname, pg_get_userbyid(c.relowner) AS owner FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'S'"
            )
            for sr in seq_rows:
                assert sr["owner"] == "landgov_migrator"
                assert await m_conn.fetchval("SELECT has_sequence_privilege('landgov_app', ('public.' || $1)::regclass, 'USAGE')", sr["relname"]) is True
                for rname in ("landgov_auth", "landgov_platform", "landgov_maintenance"):
                    assert await m_conn.fetchval("SELECT has_sequence_privilege($1, ('public.' || $2)::regclass, 'USAGE')", rname, sr["relname"]) is False

            # Downgrade Refusal Test on Multi-Institution Data
            inst_b_id = uuid.UUID("00000000-0000-0000-0000-000000000002")
            await m_conn.execute(
                "INSERT INTO institutions (id, name, code, is_active) VALUES ($1, 'Institution B', 'INST_B', true)",
                inst_b_id,
            )
            bad_downgrade = _run_alembic(["downgrade", "b72e189a421f"], migrator_async_dsn)
            assert bad_downgrade.returncode != 0
            assert "REFUSING DOWNGRADE" in (bad_downgrade.stdout + bad_downgrade.stderr)

            # Remove Inst B and test clean single-institution downgrade + re-upgrade
            await m_conn.execute("DELETE FROM institutions WHERE id = $1", inst_b_id)
        finally:
            await m_conn.close()

        _assert_alembic_ok(["downgrade", "b72e189a421f"], migrator_async_dsn)
        m_conn = await asyncpg.connect(migrator_dsn)
        try:
            # Domain rows preserved across safe single-institution downgrade
            assert await m_conn.fetchval("SELECT COUNT(*) FROM documents") == 2
            assert await m_conn.fetchval("SELECT COUNT(*) FROM properties") == 1
        finally:
            await m_conn.close()

        # Re-upgrade back to head cleanly for security tests
        _assert_alembic_ok(["upgrade", "head"], migrator_async_dsn)

        # Verify atomic Migration A validation abort on injected mismatch:
        # Downgrade to legacy b72e189a421f, inject a verified_fields row referencing a review_record
        # from a different document, run upgrade -> must abort cleanly with institutions rolled back!
        _assert_alembic_ok(["downgrade", "b72e189a421f"], migrator_async_dsn)
        m_abort_conn = await asyncpg.connect(migrator_dsn)
        bad_vf_id = uuid.uuid4()
        try:
            await m_abort_conn.execute(
                """
                INSERT INTO verified_fields (id, document_id, review_record_id, field_key, verified_value, is_altered_by_human)
                VALUES ($1, $2, $3, 'MISMATCH_KEY', 'BAD', false);
                """,
                bad_vf_id,
                legacy_rev_doc_id,
                legacy_rev_rec_id,
            )
        finally:
            await m_abort_conn.close()

        abort_res = _run_alembic(["upgrade", "a10b01e00001"], migrator_async_dsn)
        assert abort_res.returncode != 0
        assert "5_extracted_and_verified_fields_doc_consistency" in (abort_res.stdout + abort_res.stderr)
        m_abort_conn = await asyncpg.connect(migrator_dsn)
        try:
            # Verify Migration A rolled back atomically: `institutions` does not exist and version stays b72e189a421f
            assert await m_abort_conn.fetchval("SELECT version_num FROM alembic_version") == "b72e189a421f"
            assert await m_abort_conn.fetchval("SELECT COUNT(*) FROM pg_tables WHERE schemaname='public' AND tablename='institutions'") == 0
            await m_abort_conn.execute("DELETE FROM verified_fields WHERE id = $1", bad_vf_id)
        finally:
            await m_abort_conn.close()

        # Now cleanly re-upgrade to head
        _assert_alembic_ok(["upgrade", "head"], migrator_async_dsn)

        # =====================================================================
        # GATE 4: Seed Two Institutions + Users Across Institutions for Security Tests
        # =====================================================================
        inst_b_id = uuid.UUID("00000000-0000-0000-0000-000000000002")
        user_a1 = legacy_user_id
        user_a2 = legacy_reviewer_id
        user_b1 = uuid.uuid4()
        plat_admin_id = uuid.uuid4()
        user_must_chg_id = uuid.uuid4()
        user_deletable_id = uuid.uuid4()

        m_conn = await asyncpg.connect(migrator_dsn)
        try:
            await m_conn.execute(
                "INSERT INTO institutions (id, name, code, is_active) VALUES ($1, 'Institution B', 'INST_B', true)",
                inst_b_id,
            )
            await m_conn.execute(
                """
                INSERT INTO users (id, institution_id, username, email, hashed_password, full_name, role, is_active, must_change_password)
                VALUES
                    ($1, $5, 'user_b1', 'b1@instb.in', 'pbkdf2_sha256$100000$00$00', 'Tenant B Officer', 'REVENUE_OFFICER', true, false),
                    ($2, NULL, 'plat_admin', 'pa@platform.in', 'pbkdf2_sha256$100000$00$00', 'Platform Admin', 'PLATFORM_ADMIN', true, false),
                    ($3, $6, 'must_chg', 'mc@insta.in', 'pbkdf2_sha256$100000$00$00', 'Rotate Pw User', 'REVIEWER', true, true),
                    ($4, $6, 'deletable_u', 'del@insta.in', 'pbkdf2_sha256$100000$00$00', 'Deletable User', 'VIEWER', true, false);
                """,
                user_b1,
                plat_admin_id,
                user_must_chg_id,
                user_deletable_id,
                inst_b_id,
                DEFAULT_INSTITUTION_ID,
            )
            # Also seed Inst B private document_source & document & review_record for cross-tenant tests
            src_b = uuid.uuid4()
            doc_b = uuid.uuid4()
            prop_b = uuid.uuid4()
            await m_conn.execute(
                """
                INSERT INTO document_sources (
                    id, institution_id, is_global_catalog, source_name, source_type,
                    organization_name, license_type, is_active
                )
                VALUES ($1, $2, false, 'Inst B Private', 'OFFICIAL_GAZETTE', 'Inst B', 'GODL_INDIA', true);
                """,
                src_b,
                inst_b_id,
            )
            await m_conn.execute(
                """
                INSERT INTO documents (id, institution_id, file_number, original_filename, mime_type, file_size_bytes, sha256_hash, document_type, processing_status, total_pages, source_id, uploaded_by_user_id)
                VALUES ($1, $2, 'FN-B-1', 'b_deed.pdf', 'application/pdf', 900, repeat('c', 64), 'SALE_DEED', 'VERIFIED', 1, $3, $4);
                """,
                doc_b,
                inst_b_id,
                src_b,
                user_b1,
            )
            await m_conn.execute(
                """
                INSERT INTO properties (id, institution_id, state_code, district_name, taluk_name, village_code, village_name, survey_number, normalized_parcel_id)
                VALUES ($1, $2, 'IN-KA', 'Bengaluru', 'South', 'V99', 'Jayanagar', '99/1', 'IN-KA:BLR:STH:V99:99:1');
                """,
                prop_b,
                inst_b_id,
            )
            # Seed key v2 (VERIFY_ONLY) and revoked key for Group 6 tests
            await m_conn.execute(
                """
                INSERT INTO internal_security_keys (kid, purpose, secret_bytes, status, expected_issuer, expected_audience)
                VALUES
                    ('jwt-v2-old', 'jwt_signing', convert_to($1, 'UTF8'), 'VERIFY_ONLY', $3, $4),
                    ('jwt-revoked', 'jwt_signing', convert_to($2, 'UTF8'), 'REVOKED', $3, $4);
                """,
                JWT_SECRET_V2,
                JWT_SECRET,
                JWT_ISSUER,
                JWT_AUDIENCE,
            )
        finally:
            await m_conn.close()

        jwt_a1 = _mint_hs256_token(sub=str(user_a1))
        jwt_b1 = _mint_hs256_token(sub=str(user_b1))
        jwt_pa = _mint_hs256_token(sub=str(plat_admin_id))
        jwt_must_chg = _mint_hs256_token(sub=str(user_must_chg_id))
        jwt_del = _mint_hs256_token(sub=str(user_deletable_id))

        # ---------------------------------------------------------------------
        # GROUP 1 & GROUP 2: Trigger Execution Under Revoked Context Privs +
        # Forged Same-Tenant Actor + Unbound/Reserved Audit + VerifiedFields FK
        # ---------------------------------------------------------------------
        c_app = await asyncpg.connect(app_dsn)
        try:
            # Verify runtime role has NO direct read on internal security tables
            for tbl in (
                "internal_tx_tenant_contexts",
                "internal_security_keys",
                "revoked_jwt_tokens",
                "internal_assertion_nonces",
            ):
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    await c_app.fetchval(f"SELECT COUNT(*) FROM public.{tbl}")

            # Verify landgov_app CANNOT invoke any landgov_auth/landgov_platform/maintenance functions
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_app.fetch("SELECT * FROM public.app_auth_resolve_login('legacy_officer')")
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_app.fetchval(
                    "SELECT public.app_platform_write_audit_log('fake', 'INSTITUTION_CREATED', 'institutions', $1)",
                    DEFAULT_INSTITUTION_ID,
                )
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_app.fetch("SELECT * FROM public.app_maintenance_cleanup_stale_tx_contexts(10)")

            # Group 2: Unbound audit insert fails with 28000 / 42501
            async with c_app.transaction():
                with pytest.raises(asyncpg.PostgresError):
                    await c_app.execute(
                        """
                        INSERT INTO audit_logs (id, institution_id, actor_user_id, action, target_entity, target_entity_id)
                        VALUES ($1, $2, $3, 'DOCUMENT_VIEWED', 'documents', $4);
                        """,
                        uuid.uuid4(),
                        DEFAULT_INSTITUTION_ID,
                        user_a1,
                        legacy_doc_id,
                    )

            # Group 1 Positive + Group 2 Negative inside bound TX as user_a1
            new_doc_id = uuid.uuid4()
            async with c_app.transaction():
                bound = await c_app.fetchrow(
                    "SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_a1
                )
                assert bound["institution_id"] == DEFAULT_INSTITUTION_ID
                assert bound["actor_user_id"] == user_a1

                # Valid document + same-transaction atomic audit insert via SECURITY DEFINER trigger
                await c_app.execute(
                    """
                    INSERT INTO documents (id, institution_id, original_filename, mime_type, file_size_bytes, sha256_hash, document_type, processing_status, total_pages, uploaded_by_user_id)
                    VALUES ($1, $2, 'a1_new.pdf', 'application/pdf', 1200, repeat('d', 64), 'PATTA_CHITTA', 'UPLOADED', 1, $3);
                    """,
                    new_doc_id,
                    DEFAULT_INSTITUTION_ID,
                    user_a1,
                )
                await c_app.execute(
                    """
                    INSERT INTO audit_logs (id, institution_id, actor_user_id, action, target_entity, target_entity_id)
                    VALUES ($1, $2, $3, 'DOCUMENT_UPLOADED', 'documents', $4);
                    """,
                    uuid.uuid4(),
                    DEFAULT_INSTITUTION_ID,
                    user_a1,
                    new_doc_id,
                )

            # Confirm committed row exists and is visible cleanly to Tenant A
            async with c_app.transaction():
                await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_a1)
                assert await c_app.fetchval("SELECT COUNT(*) FROM documents WHERE id = $1", new_doc_id) == 1

                # Forged same-tenant actor UUID (User A1 trying to blame User A2!)
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    async with c_app.transaction():
                        await c_app.execute(
                            """
                            INSERT INTO audit_logs (id, institution_id, actor_user_id, action, target_entity, target_entity_id)
                            VALUES ($1, $2, $3, 'DOCUMENT_UPLOADED', 'documents', $4);
                            """,
                            uuid.uuid4(),
                            DEFAULT_INSTITUTION_ID,
                            user_a2,
                            new_doc_id,
                        )

                # NULL actor_user_id in tenant session
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    async with c_app.transaction():
                        await c_app.execute(
                            """
                            INSERT INTO audit_logs (id, institution_id, actor_user_id, action, target_entity, target_entity_id)
                            VALUES ($1, $2, NULL, 'DOCUMENT_UPLOADED', 'documents', $3);
                            """,
                            uuid.uuid4(),
                            DEFAULT_INSTITUTION_ID,
                            new_doc_id,
                        )

                # Reserved platform/system audit action from tenant session
                for bad_action in ("SYSTEM_MIGRATION_CHECK", "AUTH_LOGIN_FAILED", "INSTITUTION_CREATED"):
                    with pytest.raises(asyncpg.InsufficientPrivilegeError):
                        async with c_app.transaction():
                            await c_app.execute(
                                """
                                INSERT INTO audit_logs (id, institution_id, actor_user_id, action, target_entity, target_entity_id)
                                VALUES ($1, $2, $3, $4, 'documents', $5);
                                """,
                                uuid.uuid4(),
                                DEFAULT_INSTITUTION_ID,
                                user_a1,
                                bad_action,
                                new_doc_id,
                            )

                # verified_fields composite FK negative test: Doc2 referencing ReviewRecord of Doc1
                with pytest.raises(asyncpg.ForeignKeyViolationError):
                    async with c_app.transaction():
                        await c_app.execute(
                            """
                            INSERT INTO verified_fields (id, document_id, review_record_id, field_key, verified_value, is_altered_by_human)
                            VALUES ($1, $2, $3, 'SURVEY_NUMBER', '999', false);
                            """,
                            uuid.uuid4(),
                            legacy_rev_doc_id,
                            legacy_rev_rec_id,
                        )

                # documents.source_id trigger test: Inst A doc cannot reference Inst B private source
                with pytest.raises(asyncpg.CheckViolationError):
                    async with c_app.transaction():
                        await c_app.execute(
                            """
                            INSERT INTO documents (id, institution_id, original_filename, mime_type, file_size_bytes, sha256_hash, document_type, processing_status, total_pages, source_id, uploaded_by_user_id)
                            VALUES ($1, $2, 'bad_src.pdf', 'application/pdf', 100, repeat('e', 64), 'UNCLASSIFIED', 'UPLOADED', 1, $3, $4);
                            """,
                            uuid.uuid4(),
                            DEFAULT_INSTITUTION_ID,
                            src_b,
                            user_a1,
                        )

                # audit_logs immutability under landgov_app
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    async with c_app.transaction():
                        await c_app.execute("UPDATE audit_logs SET action = 'TAMPERED'")
        finally:
            await c_app.close()

        # ---------------------------------------------------------------------
        # GROUP 3: Auth, Platform & Migrator Audit Separation + RI SET NULL Cascade
        # ---------------------------------------------------------------------
        c_auth = await asyncpg.connect(auth_dsn)
        try:
            # Direct table access denied to landgov_auth
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_auth.fetch("SELECT * FROM users")
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_auth.execute(
                    "INSERT INTO audit_logs (id, action, target_entity, target_entity_id) VALUES ($1, 'AUTH_LOGIN_FAILED', 'users', $2)",
                    uuid.uuid4(),
                    user_a1,
                )

            # Allowed AUTH_* write succeeds
            aud_id = await c_auth.fetchval(
                "SELECT public.app_system_write_security_audit('AUTH_LOGIN_FAILED', 'users', $1, $2)",
                user_a1,
                DEFAULT_INSTITUTION_ID,
            )
            assert aud_id is not None

            # Disallowed SYSTEM_* action from landgov_auth fails
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_auth.fetchval(
                    "SELECT public.app_system_write_security_audit('SYSTEM_TEST', 'users', $1)",
                    user_a1,
                )
        finally:
            await c_auth.close()

        c_plat = await asyncpg.connect(plat_dsn)
        try:
            # Direct tenant & audit table access denied to landgov_platform
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_plat.fetch("SELECT * FROM documents")
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_plat.fetch("SELECT * FROM audit_logs")

            global_src_id = uuid.uuid4()
            a_upsert = _mint_hs256_token(
                secret=PLAT_SECRET,
                kid="plat-v1",
                aud=PLAT_AUDIENCE,
                token_type="platform_assertion",
                sub=str(plat_admin_id),
                extra_claims={"role": "PLATFORM_ADMIN", "scope": "GLOBAL_CATALOG_WRITE"},
            )
            res_src = await c_plat.fetchval(
                """
                SELECT public.app_platform_upsert_global_document_source(
                    $1, $2, 'eGazette Global', 'OFFICIAL_GAZETTE', 'MoHUA'
                )
                """,
                a_upsert,
                global_src_id,
            )
            assert res_src == global_src_id

            # Provision new Inst B ADMIN
            a_prov = _mint_hs256_token(
                secret=PLAT_SECRET,
                kid="plat-v1",
                aud=PLAT_AUDIENCE,
                token_type="platform_assertion",
                sub=str(plat_admin_id),
                extra_claims={"role": "PLATFORM_ADMIN", "scope": "INSTITUTION_ADMIN_PROVISION"},
            )
            created_u = await c_plat.fetchval(
                """
                SELECT public.app_platform_provision_institution_admin(
                    $1, $2, 'inst_b_admin', 'admin@instb.in', 'pbkdf2_sha256$100000$00$00', 'Inst B Admin'
                )
                """,
                a_prov,
                inst_b_id,
            )
            assert created_u is not None

            # List platform audit logs succeeds & hides tenant DOCUMENT_UPLOADED events
            a_list = _mint_hs256_token(
                secret=PLAT_SECRET,
                kid="plat-v1",
                aud=PLAT_AUDIENCE,
                token_type="platform_assertion",
                sub=str(plat_admin_id),
                extra_claims={"role": "PLATFORM_ADMIN", "scope": "PLATFORM_AUDIT_READ"},
            )
            plat_auds = await c_plat.fetch(
                "SELECT * FROM public.app_platform_list_audit_logs($1, 50, 0)", a_list
            )
            assert any(r["action"] == "GLOBAL_CATALOG_UPSERTED" for r in plat_auds)
            assert not any(r["action"] == "DOCUMENT_UPLOADED" for r in plat_auds)
        finally:
            await c_plat.close()

        # Verify tenant landgov_app CANNOT modify/delete newly created global catalog source
        c_app = await asyncpg.connect(app_dsn)
        try:
            async with c_app.transaction():
                await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_a1)
                assert await c_app.fetchval("SELECT COUNT(*) FROM document_sources WHERE id = $1", global_src_id) == 1
                status_upd = await c_app.execute(
                    "UPDATE document_sources SET source_name = 'HACKED' WHERE id = $1", global_src_id
                )
                assert status_upd == "UPDATE 0"
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    async with c_app.transaction():
                        await c_app.execute(
                            """
                            INSERT INTO document_sources (
                                id, institution_id, is_global_catalog, source_name, source_type,
                                organization_name, license_type, is_active
                            )
                            VALUES ($1, NULL, true, 'Tenant Fake Global', 'OGD_PORTAL', 'Bad', 'GODL_INDIA', true);
                            """,
                            uuid.uuid4(),
                        )
        finally:
            await c_app.close()

        # Verify deletable user's audit row survives parent user deletion via RI SET NULL while direct UPDATE fails
        c_app = await asyncpg.connect(app_dsn)
        try:
            async with c_app.transaction():
                await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_del)
                del_aud_id = uuid.uuid4()
                await c_app.execute(
                    """
                    INSERT INTO audit_logs (id, institution_id, actor_user_id, action, target_entity, target_entity_id)
                    VALUES ($1, $2, $3, 'DOCUMENT_VIEWED', 'documents', $4);
                    """,
                    del_aud_id,
                    DEFAULT_INSTITUTION_ID,
                    user_deletable_id,
                    legacy_doc_id,
                )
        finally:
            await c_app.close()

        m_conn = await asyncpg.connect(migrator_dsn)
        try:
            await m_conn.execute("DELETE FROM users WHERE id = $1", user_deletable_id)
            row = await m_conn.fetchrow(
                "SELECT actor_user_id, institution_id FROM audit_logs WHERE id = $1", del_aud_id
            )
            assert row["actor_user_id"] is None
            assert row["institution_id"] == DEFAULT_INSTITUTION_ID
            # Direct UPDATE or TRUNCATE still rejected even for migrator!
            with pytest.raises(asyncpg.IntegrityConstraintViolationError):
                await m_conn.execute("UPDATE audit_logs SET action = 'X' WHERE id = $1", del_aud_id)
            with pytest.raises(asyncpg.IntegrityConstraintViolationError):
                await m_conn.execute("TRUNCATE audit_logs")
            # Migrator valid SYSTEM_* audit
            await m_conn.fetchval(
                "SELECT public.app_system_write_security_audit('SYSTEM_VERIFIED', 'institutions', $1)",
                DEFAULT_INSTITUTION_ID,
            )
        finally:
            await m_conn.close()

        # ---------------------------------------------------------------------
        # GROUP 4: Concurrent Stale-Context Cleanup While Active Tenant TX Runs
        # ---------------------------------------------------------------------
        c_active = await asyncpg.connect(app_dsn)
        c_maint = await asyncpg.connect(maint_dsn)
        try:
            # Verify landgov_maintenance has ZERO direct table access
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_maint.fetch("SELECT * FROM users")
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_maint.fetch("SELECT * FROM internal_tx_tenant_contexts")

            async with c_active.transaction():
                await c_active.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_a1)
                active_txid = await c_active.fetchval("SELECT pg_current_xact_id()::text")

                async def _worker_bind(tok: str):
                    wc = await asyncpg.connect(app_dsn)
                    try:
                        async with wc.transaction():
                            await wc.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", tok)
                    finally:
                        await wc.close()

                await asyncio.gather(
                    _worker_bind(jwt_a1),
                    _worker_bind(jwt_b1),
                    c_maint.fetchrow("SELECT * FROM public.app_maintenance_cleanup_stale_tx_contexts(1000)"),
                )

                # Active TX must still hold its context and see Tenant A documents
                assert await c_active.fetchval("SELECT public.current_verified_institution_id()") == DEFAULT_INSTITUTION_ID
                assert await c_active.fetchval("SELECT COUNT(*) FROM documents") == 3

            # Once committed, verify concurrent cleanup did not delete active_txid prematurely
            m_check = await asyncpg.connect(migrator_dsn)
            try:
                still_there = await m_check.fetchval(
                    "SELECT COUNT(*) FROM internal_tx_tenant_contexts WHERE txid::text = $1",
                    active_txid,
                )
                assert still_there == 1
            finally:
                await m_check.close()
        finally:
            await c_active.close()
            await c_maint.close()

        # ---------------------------------------------------------------------
        # GROUP 5: Terminated Pooled Backend Cleanup (Commit -> Terminate -> Cleanup)
        # ---------------------------------------------------------------------
        c_term = await asyncpg.connect(app_dsn)
        async with c_term.transaction():
            await c_term.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_b1)
            term_txid = await c_term.fetchval("SELECT pg_current_xact_id()::text")
            term_pid = await c_term.fetchval("SELECT pg_backend_pid()")
        # Terminate now-idle backend abruptly
        c_term.terminate()
        await asyncio.sleep(0.1)

        c_maint = await asyncpg.connect(maint_dsn)
        m_conn = await asyncpg.connect(migrator_dsn)
        try:
            pid_alive = await m_conn.fetchval(
                "SELECT COUNT(*) FROM pg_stat_activity WHERE pid = $1", term_pid
            )
            assert pid_alive == 0
            # Committed context from terminated backend is purged cleanly once xmin advances
            await c_maint.fetchrow("SELECT * FROM public.app_maintenance_cleanup_stale_tx_contexts(1000)")
            leftover = await m_conn.fetchval(
                "SELECT COUNT(*) FROM internal_tx_tenant_contexts WHERE txid::text = $1",
                term_txid,
            )
            assert leftover == 0
        finally:
            await c_maint.close()
            await m_conn.close()

        # ---------------------------------------------------------------------
        # GROUP 6 & GROUP 7: Complete JWT Contract + JTI Revocation + Replay
        # ---------------------------------------------------------------------
        now_ep = int(time.time())
        invalid_jwts = [
            _mint_hs256_token(sub=str(user_a1), alg="none"),
            _mint_hs256_token(sub=str(user_a1), alg="RS256"),
            _mint_hs256_token(sub=str(user_a1), alg="HS512"),
            _mint_hs256_token(sub=str(user_a1), iss="wrong-issuer"),
            _mint_hs256_token(sub=str(user_a1), aud="wrong-audience"),
            _mint_hs256_token(sub=str(user_a1), token_type="refresh"),
            _mint_hs256_token(sub=str(user_a1), nbf=now_ep + 35),
            _mint_hs256_token(sub=str(user_a1), iat=now_ep + 35),
            _mint_hs256_token(sub=str(user_a1), iat=now_ep + 100, exp=now_ep + 50),
            _mint_hs256_token(sub=str(user_a1), iat=now_ep - 120, nbf=now_ep - 120, exp=now_ep - 35),
            _mint_hs256_token(sub=str(user_a1), kid="unknown-kid"),
            _mint_hs256_token(sub=str(user_a1), kid="jwt-revoked"),
            _mint_hs256_token(sub=str(user_a1), secret="wrong-secret-32-chars-minimum-xxxxx!"),
        ]
        c_auth = await asyncpg.connect(auth_dsn)
        c_app = await asyncpg.connect(app_dsn)
        try:
            for bad_tok in invalid_jwts:
                assert await c_auth.fetch("SELECT * FROM public.app_auth_resolve_user_from_jwt($1)", bad_tok) == []
                assert await c_auth.fetch("SELECT * FROM public.app_auth_resolve_platform_admin_from_jwt($1)", bad_tok) == []
                with pytest.raises(asyncpg.PostgresError):
                    async with c_app.transaction():
                        await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", bad_tok)

            # Tenant user JWT must NOT resolve as PLATFORM_ADMIN; PLATFORM_ADMIN JWT must NOT bind tenant TX
            assert await c_auth.fetch("SELECT * FROM public.app_auth_resolve_platform_admin_from_jwt($1)", jwt_a1) == []
            assert len(await c_auth.fetch("SELECT * FROM public.app_auth_resolve_platform_admin_from_jwt($1)", jwt_pa)) == 1
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                async with c_app.transaction():
                    await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_pa)
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                async with c_app.transaction():
                    await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_must_chg)

            # Positive: VERIFY_ONLY rotated key + 25s expired within 30s skew accepted
            tok_v2 = _mint_hs256_token(
                sub=str(user_a1),
                secret=JWT_SECRET_V2,
                kid="jwt-v2-old",
                iat=now_ep - 120,
                nbf=now_ep - 120,
                exp=now_ep - 25,
            )
            assert len(await c_auth.fetch("SELECT * FROM public.app_auth_resolve_user_from_jwt($1)", tok_v2)) == 1

            # Group 7: JTI revocation & password rotation revoke
            tok_rev = _mint_hs256_token(sub=str(user_a1))
            await c_auth.fetchval("SELECT public.app_auth_revoke_jwt($1, 'LOGOUT')", tok_rev)
            assert await c_auth.fetch("SELECT * FROM public.app_auth_resolve_user_from_jwt($1)", tok_rev) == []
            with pytest.raises(asyncpg.PostgresError):
                async with c_app.transaction():
                    await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", tok_rev)

            # Password rotation clears must_change_password and revokes old JTI
            await c_auth.fetchval(
                "SELECT public.app_auth_rotate_password_from_jwt($1, 'pbkdf2_sha256$100000$new$hash')",
                jwt_must_chg,
            )
            assert await c_auth.fetch("SELECT * FROM public.app_auth_resolve_user_from_jwt($1)", jwt_must_chg) == []
            jwt_rotated_new = _mint_hs256_token(sub=str(user_must_chg_id))
            async with c_app.transaction():
                b_rot = await c_app.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_rotated_new)
                assert b_rot["actor_user_id"] == user_must_chg_id
        finally:
            await c_auth.close()
            await c_app.close()

        # Platform assertion replay + wrong scope + expired
        c_plat = await asyncpg.connect(plat_dsn)
        try:
            replay_tok = _mint_hs256_token(
                secret=PLAT_SECRET,
                kid="plat-v1",
                aud=PLAT_AUDIENCE,
                token_type="platform_assertion",
                sub=str(plat_admin_id),
                extra_claims={"role": "PLATFORM_ADMIN", "scope": "PLATFORM_AUDIT_READ"},
            )
            await c_plat.fetch("SELECT * FROM public.app_platform_list_audit_logs($1, 10, 0)", replay_tok)
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_plat.fetch("SELECT * FROM public.app_platform_list_audit_logs($1, 10, 0)", replay_tok)
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c_plat.fetchval(
                    "SELECT public.app_platform_write_audit_log($1, 'INSTITUTION_CREATED', 'institutions', $2)",
                    _mint_hs256_token(
                        secret=PLAT_SECRET,
                        kid="plat-v1",
                        aud=PLAT_AUDIENCE,
                        token_type="platform_assertion",
                        sub=str(plat_admin_id),
                        extra_claims={"role": "PLATFORM_ADMIN", "scope": "PLATFORM_AUDIT_READ"},
                    ),
                    DEFAULT_INSTITUTION_ID,
                )
            with pytest.raises(asyncpg.InvalidAuthorizationSpecificationError):
                await c_plat.fetch(
                    "SELECT * FROM public.app_platform_list_audit_logs($1, 10, 0)",
                    _mint_hs256_token(
                        secret=PLAT_SECRET,
                        kid="plat-v1",
                        aud=PLAT_AUDIENCE,
                        token_type="platform_assertion",
                        sub=str(plat_admin_id),
                        exp=int(time.time()) + 600,
                        extra_claims={"role": "PLATFORM_ADMIN", "scope": "PLATFORM_AUDIT_READ"},
                    ),
                )
        finally:
            await c_plat.close()

        # ---------------------------------------------------------------------
        # GROUP 8: Forged GUC, Mid-TX Switch, Cross-Tenant SQL, Rollback & Pool Reuse
        # ---------------------------------------------------------------------
        pool = await asyncpg.create_pool(app_dsn, min_size=1, max_size=1)
        try:
            # Step A: Forged GUC on unbound connection fails closed
            async with pool.acquire() as conn1:
                pid_1 = await conn1.fetchval("SELECT pg_backend_pid()")
                async with conn1.transaction():
                    await conn1.execute(f"SET LOCAL app.current_institution_id = '{inst_b_id}'")
                    await conn1.execute("SET LOCAL app.is_platform_admin = 'true'")
                    assert await conn1.fetchval("SELECT COUNT(*) FROM documents") == 0
                    assert await conn1.fetchval("SELECT COUNT(*) FROM properties") == 0

            # Step B: Tenant A binds, tests mid-TX switch (blocked), cross-tenant SQL (0 rows / blocked), savepoint + rollback
            async with pool.acquire() as conn2:
                assert await conn2.fetchval("SELECT pg_backend_pid()") == pid_1
                async with conn2.transaction():
                    await conn2.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_a1)
                    # Mid-transaction tenant switch attempt (within same TX and inside savepoint)
                    with pytest.raises(asyncpg.InsufficientPrivilegeError):
                        async with conn2.transaction():
                            await conn2.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_b1)

                    # Tenant B rows completely invisible; direct UPDATE/DELETE affect 0 rows
                    assert await conn2.fetchval("SELECT COUNT(*) FROM documents WHERE id = $1", doc_b) == 0
                    assert await conn2.fetchval("SELECT COUNT(*) FROM properties WHERE id = $1", prop_b) == 0
                    assert await conn2.execute("DELETE FROM documents WHERE id = $1", doc_b) == "DELETE 0"

                    # Savepoint rollback inside bound TX keeps outer binding intact for retry
                    with pytest.raises(asyncpg.InsufficientPrivilegeError):
                        async with conn2.transaction():
                            await conn2.execute(
                                """
                                INSERT INTO properties (id, institution_id, state_code, district_name, taluk_name, village_code, village_name, survey_number, normalized_parcel_id)
                                VALUES ($1, $2, 'IN-KA', 'X', 'Y', 'Z', 'W', '1', 'IN-KA:X:Y:Z:1');
                                """,
                                uuid.uuid4(),
                                inst_b_id,
                            )
                    assert await conn2.fetchval("SELECT COUNT(*) FROM documents") == 3

                # Full TX rollback test: bind, insert, raise -> verify doc and context rolled back
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    async with conn2.transaction():
                        await conn2.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_a1)
                        await conn2.execute(
                            """
                            INSERT INTO properties (id, institution_id, state_code, district_name, taluk_name, village_code, village_name, survey_number, normalized_parcel_id)
                            VALUES ($1, $2, 'IN-TN', 'X', 'Y', 'V1', 'V1', '777', 'IN-TN:X:Y:V1:777');
                            """,
                            uuid.uuid4(),
                            DEFAULT_INSTITUTION_ID,
                        )
                        # Trigger rollback via forged actor
                        await conn2.execute(
                            """
                            INSERT INTO audit_logs (id, institution_id, actor_user_id, action, target_entity, target_entity_id)
                            VALUES ($1, $2, $3, 'DOCUMENT_UPLOADED', 'properties', $4);
                            """,
                            uuid.uuid4(),
                            DEFAULT_INSTITUTION_ID,
                            user_a2,
                            legacy_prop_id,
                        )

            # Step C: Connection reuse check on exact same pid_1
            async with pool.acquire() as conn3:
                assert await conn3.fetchval("SELECT pg_backend_pid()") == pid_1
                # Without binding -> 0 rows!
                assert await conn3.fetchval("SELECT COUNT(*) FROM documents") == 0
                assert await conn3.fetchval("SELECT COUNT(*) FROM properties") == 0
                # Rolled-back property 777 never persisted
                async with conn3.transaction():
                    await conn3.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_a1)
                    assert await conn3.fetchval("SELECT COUNT(*) FROM properties WHERE survey_number = '777'") == 0

            # Step D: Switch same pooled backend to Tenant B in fresh TX
            async with pool.acquire() as conn4:
                assert await conn4.fetchval("SELECT pg_backend_pid()") == pid_1
                async with conn4.transaction():
                    await conn4.fetchrow("SELECT * FROM public.app_bind_tenant_context_from_jwt($1)", jwt_b1)
                    assert await conn4.fetchval("SELECT COUNT(*) FROM documents") == 1
                    assert await conn4.fetchval("SELECT id FROM documents LIMIT 1") == doc_b
                    assert await conn4.fetchval("SELECT COUNT(*) FROM documents WHERE id = $1", legacy_doc_id) == 0
        finally:
            await pool.close()

    finally:
        await drop_disposable_database(admin_url, target_db=DISPOSABLE_DB_DEFAULT)

    # Confirm existing `landgov_ai` database remained 100% untouched
    prod_conn2 = await asyncpg.connect(admin_url.replace("+asyncpg", ""))
    try:
        assert await prod_conn2.fetchval("SELECT version_num FROM alembic_version") == prod_alembic_ver
        assert await prod_conn2.fetchval("SELECT COUNT(*) FROM users") == prod_users_cnt
    finally:
        await prod_conn2.close()
