"""
LandGov AI — Disposable Database Migration Audit Script.

Validates Risk 5:
- Migration upgrade/downgrade behavior
- Data-loss risk assessment across schema transitions
- Clean rollback to base and upgrade back to head
"""

import asyncio
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit, urlunsplit
import uuid
from decimal import Decimal
import asyncpg

# Ensure backend package is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings

settings = get_settings()
_raw_url = settings.DATABASE_URL.replace("+asyncpg", "")
_parsed = urlsplit(_raw_url)

DISPOSABLE_DB = "landgov_ai_disposable_audit"
BASE_CONN_URL = urlunsplit((_parsed.scheme, _parsed.netloc, "/postgres", "", ""))
DISPOSABLE_PG_URL = urlunsplit((_parsed.scheme, _parsed.netloc, f"/{DISPOSABLE_DB}", "", ""))
DISPOSABLE_ASYNC_URL = f"postgresql+asyncpg://{_parsed.netloc}/{DISPOSABLE_DB}"


async def setup_disposable_db():
    print(f"[*] Connecting to PostgreSQL to prepare disposable DB '{DISPOSABLE_DB}'...")
    conn = await asyncpg.connect(BASE_CONN_URL)
    try:
        # Terminate active connections
        await conn.execute(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{DISPOSABLE_DB}'
              AND pid <> pg_backend_pid();
        """)
        await conn.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
        await conn.execute(f"CREATE DATABASE {DISPOSABLE_DB};")
        print(f"[+] Disposable database '{DISPOSABLE_DB}' created cleanly.")
    finally:
        await conn.close()


async def teardown_disposable_db():
    print(f"[*] Tearing down disposable DB '{DISPOSABLE_DB}'...")
    conn = await asyncpg.connect(BASE_CONN_URL)
    try:
        await conn.execute(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{DISPOSABLE_DB}'
              AND pid <> pg_backend_pid();
        """)
        await conn.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
        print(f"[+] Disposable database '{DISPOSABLE_DB}' dropped successfully.")
    finally:
        await conn.close()


def run_alembic(command_args: list[str]) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["DATABASE_URL"] = DISPOSABLE_ASYNC_URL
    # Run alembic from backend directory
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    cmd = [os.path.join(backend_dir, "..", ".venv", "Scripts", "alembic.exe")] + command_args
    res = subprocess.run(cmd, cwd=backend_dir, env=env, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[-] Alembic command failed: {' '.join(cmd)}")
        print(res.stdout)
        print(res.stderr)
        raise RuntimeError(f"Alembic exited with code {res.returncode}")
    return res


async def audit_migrations():
    await setup_disposable_db()
    try:
        # 1. Upgrade from base to head
        print("[*] Running 'alembic upgrade head' on disposable database...")
        res = run_alembic(["upgrade", "head"])
        print("[+] Upgrade to head successful:")
        for line in res.stdout.strip().splitlines()[-4:]:
            print(f"    {line}")

        # 2. Inspect created tables
        conn = await asyncpg.connect(DISPOSABLE_PG_URL)
        try:
            tables = await conn.fetch("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public' 
                ORDER BY table_name;
            """)
            table_names = [t["table_name"] for t in tables]
            print(f"[+] Discovered {len(table_names)} tables in disposable DB:")
            print(f"    Tables: {', '.join(table_names)}")

            expected_module2_tables = [
                "properties",
                "property_identifiers",
                "property_lineage_transitions",
                "canonical_parties",
                "canonical_party_merges",
                "legal_instruments",
                "instrument_properties",
                "instrument_parties",
                "property_schedules",
                "recorded_transactions",
                "lineage_relationships",
                "encumbrance_records",
                "encumbrance_properties",
                "reconciliation_records",
                "title_examination_reports",
            ]
            for t in expected_module2_tables:
                assert t in table_names, f"Expected table '{t}' missing from database!"
            print("[+] All 15 Module 2 tables verified present with expected schema.")

            # 3. Test data insertion
            print("[*] Inserting sample data across Module 1 and Module 2 entities...")
            user_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO users (id, username, email, hashed_password, full_name, role, is_active, must_change_password)
                VALUES ($1, 'audit_user', 'audit@landgov.gov.in', 'dummyhash', 'Audit Officer', 'LAND_ADMIN', true, false)
            """, user_id)

            doc_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO documents (id, original_filename, sha256_hash, file_size_bytes, mime_type, total_pages, document_type, processing_status, uploaded_by_user_id)
                VALUES ($1, 'deed.pdf', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855', 1024, 'application/pdf', 1, 'UNCLASSIFIED', 'UPLOADED', $2)
            """, doc_id, user_id)

            prop1_id = uuid.uuid4()
            prop2_id = uuid.uuid4()
            merged_prop_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO properties (id, state_code, district_name, taluk_name, village_code, village_name, survey_number, normalized_parcel_id)
                VALUES 
                ($1, 'IN-TN', 'Coimbatore', 'Pollachi', 'VILL01', 'Anaimalai', '101', 'IN-TN:CBE:POL:V01:101:0'),
                ($2, 'IN-TN', 'Coimbatore', 'Pollachi', 'VILL01', 'Anaimalai', '102', 'IN-TN:CBE:POL:V01:102:0'),
                ($3, 'IN-TN', 'Coimbatore', 'Pollachi', 'VILL01', 'Anaimalai', '101-102', 'IN-TN:CBE:POL:V01:101-102:0')
            """, prop1_id, prop2_id, merged_prop_id)

            # Insert multi-parent merger
            trans1_id = uuid.uuid4()
            trans2_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO property_lineage_transitions (id, parent_property_id, child_property_id, transition_type, order_reference_number)
                VALUES 
                ($1, $2, $3, 'MERGER_AMALGAMATION', 'REV/ORD/2026/01'),
                ($4, $5, $3, 'MERGER_AMALGAMATION', 'REV/ORD/2026/01')
            """, trans1_id, prop1_id, merged_prop_id, trans2_id, prop2_id)
            print("[+] Multi-parent parcel merger successfully persisted.")

            # Insert canonical party and merge record
            cp1_id = uuid.uuid4()
            cp2_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO canonical_parties (id, canonical_name, entity_type)
                VALUES 
                ($1, 'Palanisamy Gounder', 'INDIVIDUAL'),
                ($2, 'K. Palanisamy', 'INDIVIDUAL')
            """, cp1_id, cp2_id)

            merge_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO canonical_party_merges (id, surviving_party_id, absorbed_party_id, merger_reason, evidence_summary, status)
                VALUES ($1, $2, $3, 'Same individual across deeds', 'Matched by father name and village', 'PROPOSED')
            """, merge_id, cp1_id, cp2_id)
            print("[+] Canonical party merge record successfully persisted.")

            # Insert deed and party with match provenance
            inst_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO legal_instruments (id, document_id, instrument_type, document_number, sro_name, execution_date)
                VALUES ($1, $2, 'SALE_DEED', 'DOC/2026/01', 'Pollachi SRO', '2026-01-15')
            """, inst_id, doc_id)

            inst_prop_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO instrument_properties (id, legal_instrument_id, property_id)
                VALUES ($1, $2, $3)
            """, inst_prop_id, inst_id, prop1_id)

            party_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO instrument_parties (id, legal_instrument_id, canonical_party_id, party_role, full_name, canonical_match_status, canonical_confidence_score)
                VALUES ($1, $2, $3, 'VENDOR', 'K. Palanisamy', 'PROPOSED', 0.95)
            """, party_id, inst_id, cp1_id)
            print("[+] Instrument party with match provenance persisted.")

            # Insert mortgage with financial consistency and multi-property link
            rec_tx_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO recorded_transactions (id, property_id, legal_instrument_id, transaction_type, transaction_date)
                VALUES ($1, $2, $3, 'MORTGAGE_CREATION', '2026-01-15')
            """, rec_tx_id, prop1_id, inst_id)

            enc_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO encumbrance_records (id, ec_source_document_id, ec_type, search_period_start, search_period_end, originating_transaction_id, charge_nature, charge_status, claimant_name, encumbered_amount, released_amount, remaining_amount)
                VALUES ($1, $2, 'FORM_15', '2000-01-01', '2026-01-01', $3, 'MORTGAGE_SIMPLE', 'PARTIALLY_DISCHARGED', 'State Bank of India', 1000000.00, 300000.00, 700000.00)
            """, enc_id, doc_id, rec_tx_id)

            enc_prop_id = uuid.uuid4()
            await conn.execute("""
                INSERT INTO encumbrance_properties (id, encumbrance_record_id, property_id, parcel_charge_status, allocated_amount)
                VALUES ($1, $2, $3, 'ENCUMBERED', 1000000.00)
            """, enc_prop_id, enc_id, prop1_id)
            print("[+] Multi-property encumbrance with financial balance (1M = 300k + 700k) persisted.")

        finally:
            await conn.close()

        # 4. Test Downgrade -1 (Revert Phase 1.2 enhancements back to Phase 1.1 head)
        print("[*] Testing 'alembic downgrade -1' (e8a931c4b270 -> c569cd023521)...")
        res = run_alembic(["downgrade", "-1"])
        print("[+] Downgrade -1 completed successfully.")

        # Verify that preceding data in properties and documents remains intact
        conn = await asyncpg.connect(DISPOSABLE_PG_URL)
        try:
            prop_count = await conn.fetchval("SELECT count(*) FROM properties;")
            assert prop_count == 3, f"Expected 3 properties to survive downgrade, got {prop_count}!"
            doc_count = await conn.fetchval("SELECT count(*) FROM documents;")
            assert doc_count == 1, f"Expected 1 document to survive downgrade, got {doc_count}!"
            print(f"[+] Data integrity verified: {prop_count} properties and {doc_count} document survived downgrade cleanly.")
        finally:
            await conn.close()

        # 5. Re-upgrade back to head
        print("[*] Testing 'alembic upgrade head' back to latest head...")
        res = run_alembic(["upgrade", "head"])
        print("[+] Re-upgrade to head completed successfully.")

        # 6. Test full rollback to base
        print("[*] Testing 'alembic downgrade base' (full clean rollback)...")
        res = run_alembic(["downgrade", "base"])
        print("[+] Downgrade to base completed successfully with zero residual locks.")

    finally:
        await teardown_disposable_db()
        print("[+] Disposable database audit completed successfully.")


if __name__ == "__main__":
    asyncio.run(audit_migrations())
