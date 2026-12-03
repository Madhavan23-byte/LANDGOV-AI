"""
LandGov AI — Phase 10 Gate 1 DBA Bootstrap & Explicit Ownership Manifest.

Strictly targets a disposable PostgreSQL 16 database (default: `landgov_ai_test_phase10`).
Stage 1 safety guard explicitly blocks running against `landgov_ai`.

Responsibilities:
1. Provision five isolated non-superuser PostgreSQL roles:
   - `landgov_migrator` (schema/DDL owner; migration environment only)
   - `landgov_app` (tenant runtime DML; FORCE RLS enforced)
   - `landgov_auth` (authentication resolver & auth-audit caller only)
   - `landgov_platform` (platform-admin API caller only)
   - `landgov_maintenance` (stale-context cleanup worker caller only)
2. Create/recreate the disposable PostgreSQL database and install `pgcrypto`.
3. Harden database, schema, and default privilege boundaries.
4. Transfer legacy object ownership to `landgov_migrator` via an explicit
   29-table manifest (never cluster/database-wide REASSIGN OWNED).
5. Verify resulting role attributes, extensions, ownership, and ACLs.
"""

import argparse
import asyncio
from dataclasses import dataclass
import os
from pathlib import Path
import secrets
import sys
from typing import Dict, List, Optional
from urllib.parse import quote, urlsplit, urlunsplit

import asyncpg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402

DISPOSABLE_DB_DEFAULT = "landgov_ai_test_phase10"
FORBIDDEN_DBS = {"landgov_ai", "postgres", "template0", "template1"}

LEGACY_DOMAIN_AND_ALEMBIC_MANIFEST: List[str] = [
    "alembic_version",
    "audit_logs",
    "canonical_parties",
    "canonical_party_merges",
    "document_files",
    "document_pages",
    "document_sources",
    "document_tags",
    "document_versions",
    "documents",
    "encumbrance_properties",
    "encumbrance_records",
    "extracted_fields",
    "instrument_parties",
    "instrument_properties",
    "legal_instruments",
    "lineage_relationships",
    "ocr_results",
    "processing_jobs",
    "properties",
    "property_identifiers",
    "property_lineage_transitions",
    "property_schedules",
    "reconciliation_records",
    "recorded_transactions",
    "review_records",
    "title_examination_reports",
    "users",
    "verified_fields",
]

PHASE10_ROLES: List[str] = [
    "landgov_migrator",
    "landgov_app",
    "landgov_auth",
    "landgov_platform",
    "landgov_maintenance",
]


@dataclass(frozen=True)
class RoleCredentials:
    """Generated or configured credentials for the five Phase 10 roles."""

    migrator_password: str
    app_password: str
    auth_password: str
    platform_password: str
    maintenance_password: str

    def as_map(self) -> Dict[str, str]:
        return {
            "landgov_migrator": self.migrator_password,
            "landgov_app": self.app_password,
            "landgov_auth": self.auth_password,
            "landgov_platform": self.platform_password,
            "landgov_maintenance": self.maintenance_password,
        }


def build_role_dsn(base_dsn: str, role: str, password: str, db_name: str) -> str:
    """Construct a PostgreSQL connection URL for a specific role and database."""
    raw = base_dsn.replace("+asyncpg", "")
    parsed = urlsplit(raw)
    host_port = parsed.hostname or "localhost"
    if parsed.port:
        host_port = f"{host_port}:{parsed.port}"
    return urlunsplit(
        ("postgresql", f"{quote(role, safe='')}:{quote(password, safe='')}@{host_port}", f"/{db_name}", "", "")
    )


def resolve_role_credentials(disposable_ephemeral: bool = True) -> RoleCredentials:
    """Resolve role passwords from environment variables or generate disposable secrets."""

    def _get(env_name: str) -> str:
        val = (os.getenv(env_name) or "").strip()
        if val:
            return val
        if not disposable_ephemeral:
            raise RuntimeError(f"Missing required environment variable '{env_name}'.")
        return secrets.token_urlsafe(24)

    return RoleCredentials(
        migrator_password=_get("PHASE10_MIGRATOR_PASSWORD"),
        app_password=_get("PHASE10_APP_PASSWORD"),
        auth_password=_get("PHASE10_AUTH_PASSWORD"),
        platform_password=_get("PHASE10_PLATFORM_PASSWORD"),
        maintenance_password=_get("PHASE10_MAINTENANCE_PASSWORD"),
    )


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _quote_literal(val: str) -> str:
    return "'" + val.replace("'", "''") + "'"


def _validate_target_db(db_name: str) -> None:
    clean = (db_name or "").strip().lower()
    if not clean or clean in FORBIDDEN_DBS:
        raise RuntimeError(
            f"SAFETY REFUSAL: Target database '{db_name}' is prohibited in Stage 1. "
            f"Stage 1 may only touch a disposable database such as '{DISPOSABLE_DB_DEFAULT}'."
        )


async def provision_cluster_roles(admin_conn: asyncpg.Connection, creds: RoleCredentials) -> None:
    """Idempotently provision the 5 restricted Phase 10 roles with NOSUPERUSER NOBYPASSRLS."""
    role_map = creds.as_map()
    for role_name, password in role_map.items():
        exists = await admin_conn.fetchval(
            "SELECT 1 FROM pg_roles WHERE rolname = $1",
            role_name,
        )
        ident = _quote_ident(role_name)
        pw_lit = _quote_literal(password)
        if not exists:
            await admin_conn.execute(
                f"CREATE ROLE {ident} NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT LOGIN PASSWORD {pw_lit};"
            )
        else:
            await admin_conn.execute(
                f"ALTER ROLE {ident} NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT LOGIN PASSWORD {pw_lit};"
            )

    # Guardrail: prevent hung tenant transactions from pinning pg_snapshot_xmin
    await admin_conn.execute(
        "ALTER ROLE landgov_app SET idle_in_transaction_session_timeout = '60s';"
    )


async def recreate_disposable_database(admin_conn: asyncpg.Connection, db_name: str) -> None:
    """Drop and recreate the disposable PostgreSQL database cleanly."""
    _validate_target_db(db_name)
    await admin_conn.execute(
        """
        SELECT pg_terminate_backend(pid)
        FROM pg_stat_activity
        WHERE datname = $1
          AND pid <> pg_backend_pid();
        """,
        db_name,
    )
    db_ident = _quote_ident(db_name)
    await admin_conn.execute(f"DROP DATABASE IF EXISTS {db_ident};")
    await admin_conn.execute(f"CREATE DATABASE {db_ident} OWNER postgres;")


async def bootstrap_disposable_database(
    admin_db_url: str,
    target_db: str = DISPOSABLE_DB_DEFAULT,
    creds: Optional[RoleCredentials] = None,
    recreate_db: bool = True,
) -> Dict[str, object]:
    """Execute complete Gate 1 DBA bootstrap strictly against the disposable database."""
    _validate_target_db(target_db)
    role_creds = creds or resolve_role_credentials(disposable_ephemeral=True)

    raw = admin_db_url.replace("+asyncpg", "")
    parsed = urlsplit(raw)
    maintenance_url = urlunsplit((parsed.scheme, parsed.netloc, "/postgres", "", ""))

    admin_conn = await asyncpg.connect(maintenance_url)
    try:
        current_user, is_super = await admin_conn.fetchrow(
            "SELECT current_user, rolsuper FROM pg_roles WHERE rolname = current_user"
        )
        if not is_super:
            raise RuntimeError(
                f"DBA bootstrap requires superuser connection; connected as '{current_user}'."
            )

        await provision_cluster_roles(admin_conn, role_creds)
        if recreate_db:
            await recreate_disposable_database(admin_conn, target_db)

        # Configure database-level CONNECT privileges strictly on target_db
        db_ident = _quote_ident(target_db)
        await admin_conn.execute(f"REVOKE ALL ON DATABASE {db_ident} FROM PUBLIC;")
        await admin_conn.execute(
            f"GRANT CONNECT, TEMP ON DATABASE {db_ident} TO "
            + ", ".join(_quote_ident(r) for r in PHASE10_ROLES)
            + ";"
        )
    finally:
        await admin_conn.close()

    # Connect specifically inside target_db to configure extension, schema, and defaults
    target_url = urlunsplit((parsed.scheme, parsed.netloc, f"/{target_db}", "", ""))
    db_conn = await asyncpg.connect(target_url)
    try:
        actual_db = await db_conn.fetchval("SELECT current_database()")
        if actual_db != target_db:
            raise RuntimeError(f"Expected connection to '{target_db}', got '{actual_db}'.")

        await db_conn.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto SCHEMA public;")
        await db_conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;")

        # Harden schema `public`: only landgov_migrator (plus superuser postgres) may CREATE
        await db_conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC;")
        await db_conn.execute("GRANT USAGE, CREATE ON SCHEMA public TO landgov_migrator;")
        await db_conn.execute(
            "GRANT USAGE ON SCHEMA public TO landgov_app, landgov_auth, landgov_platform, landgov_maintenance;"
        )

        # Restrict default privileges for objects created by landgov_migrator:
        # Functions are revoked from PUBLIC/all runtime roles by default so only explicit GRANT EXECUTE works.
        await db_conn.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE landgov_migrator IN SCHEMA public "
            "REVOKE ALL ON FUNCTIONS FROM PUBLIC;"
        )
        await db_conn.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE landgov_migrator IN SCHEMA public "
            "REVOKE ALL ON TABLES FROM PUBLIC, landgov_auth, landgov_platform, landgov_maintenance;"
        )
        await db_conn.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE landgov_migrator IN SCHEMA public "
            "REVOKE ALL ON SEQUENCES FROM PUBLIC, landgov_auth, landgov_platform, landgov_maintenance;"
        )
        # Domain table/sequence defaults for landgov_app (sensitive/internal/audit tables explicitly revoked in Migration B)
        await db_conn.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE landgov_migrator IN SCHEMA public "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO landgov_app;"
        )
        await db_conn.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE landgov_migrator IN SCHEMA public "
            "GRANT USAGE, SELECT ON SEQUENCES TO landgov_app;"
        )

        # Grant initial bootstrap ownership manifest if any legacy tables already exist
        manifest_report = await transfer_explicit_legacy_ownership(db_conn, target_db)
        priv_report = await verify_bootstrap_privileges(db_conn, target_db)
    finally:
        await db_conn.close()

    return {
        "target_db": target_db,
        "credentials": role_creds,
        "ownership_transfer": manifest_report,
        "verification": priv_report,
    }


async def transfer_explicit_legacy_ownership(
    db_conn: asyncpg.Connection, target_db: str
) -> Dict[str, List[str]]:
    """Transfer ONLY manifest-listed legacy tables & their sequences to landgov_migrator.

    Never executes global REASSIGN OWNED BY postgres.
    """
    _validate_target_db(target_db)
    actual_db = await db_conn.fetchval("SELECT current_database()")
    if actual_db != target_db:
        raise RuntimeError(f"Refusing ownership transfer on unexpected DB '{actual_db}'.")

    existing_tables = {
        r["tablename"]
        for r in await db_conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
    }

    transferred_tables: List[str] = []
    transferred_sequences: List[str] = []
    skipped_missing: List[str] = []

    for tbl in LEGACY_DOMAIN_AND_ALEMBIC_MANIFEST:
        if tbl not in existing_tables:
            skipped_missing.append(tbl)
            continue

        tbl_ident = _quote_ident(tbl)
        await db_conn.execute(f"ALTER TABLE public.{tbl_ident} OWNER TO landgov_migrator;")
        transferred_tables.append(tbl)

        # Transfer sequences owned by columns of this manifest table
        seq_rows = await db_conn.fetch(
            """
            SELECT s.relname AS seq_name
            FROM pg_class s
            JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i')
            JOIN pg_class t ON t.oid = d.refobjid
            JOIN pg_namespace n ON n.oid = s.relnamespace
            WHERE s.relkind = 'S'
              AND n.nspname = 'public'
              AND t.relname = $1;
            """,
            tbl,
        )
        for sr in seq_rows:
            seq_name = sr["seq_name"]
            await db_conn.execute(
                f"ALTER SEQUENCE public.{_quote_ident(seq_name)} OWNER TO landgov_migrator;"
            )
            transferred_sequences.append(seq_name)

    return {
        "transferred_tables": transferred_tables,
        "transferred_sequences": transferred_sequences,
        "skipped_missing": skipped_missing,
    }


async def drop_disposable_database(admin_db_url: str, target_db: str = DISPOSABLE_DB_DEFAULT) -> None:
    """Tear down disposable database without affecting `landgov_ai` or cluster roles."""
    _validate_target_db(target_db)
    raw = admin_db_url.replace("+asyncpg", "")
    parsed = urlsplit(raw)
    maintenance_url = urlunsplit((parsed.scheme, parsed.netloc, "/postgres", "", ""))
    admin_conn = await asyncpg.connect(maintenance_url)
    try:
        await admin_conn.execute(
            """
            SELECT pg_terminate_backend(pid)
            FROM pg_stat_activity
            WHERE datname = $1 AND pid <> pg_backend_pid();
            """,
            target_db,
        )
        await admin_conn.execute(f"DROP DATABASE IF EXISTS {_quote_ident(target_db)};")
    finally:
        await admin_conn.close()


async def verify_bootstrap_privileges(
    db_conn: asyncpg.Connection, target_db: str
) -> Dict[str, object]:
    """Inspect role attributes, installed extensions, object ownership, and privileges."""
    _validate_target_db(target_db)

    roles = [
        dict(r)
        for r in await db_conn.fetch(
            """
            SELECT rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolinherit, rolcanlogin
            FROM pg_roles
            WHERE rolname = ANY($1::text[])
            ORDER BY rolname;
            """,
            PHASE10_ROLES,
        )
    ]

    extensions = [
        dict(e)
        for e in await db_conn.fetch(
            """
            SELECT e.extname, e.extversion, n.nspname
            FROM pg_extension e
            JOIN pg_namespace n ON n.oid = e.extnamespace
            WHERE e.extname IN ('pgcrypto', 'pg_trgm', 'plpgsql')
            ORDER BY e.extname;
            """
        )
    ]

    schema_privs = {
        role: await db_conn.fetchrow(
            """
            SELECT has_schema_privilege($1, 'public', 'USAGE') AS usage_priv,
                   has_schema_privilege($1, 'public', 'CREATE') AS create_priv
            """,
            role,
        )
        for role in PHASE10_ROLES
    }

    db_privs = {
        role: await db_conn.fetchrow(
            """
            SELECT has_database_privilege($1, $2, 'CONNECT') AS connect_priv,
                   has_database_privilege($1, $2, 'CREATE') AS create_priv
            """,
            role,
            target_db,
        )
        for role in PHASE10_ROLES
    }

    table_owners = [
        dict(t)
        for t in await db_conn.fetch(
            "SELECT tablename, tableowner, rowsecurity FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
        )
    ]

    return {
        "database": await db_conn.fetchval("SELECT current_database()"),
        "roles": roles,
        "extensions": extensions,
        "schema_privileges": {k: dict(v) for k, v in schema_privs.items()},
        "database_privileges": {k: dict(v) for k, v in db_privs.items()},
        "table_owners": table_owners,
    }


def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Stage 1 DBA bootstrap strictly targeting disposable PostgreSQL DB."
    )
    parser.add_argument("--target-db", default=DISPOSABLE_DB_DEFAULT)
    parser.add_argument("--no-recreate", action="store_true")
    parser.add_argument("--transfer-ownership-only", action="store_true")
    args = parser.parse_args()

    _validate_target_db(args.target_db)
    admin_url = (os.getenv("DBA_ADMIN_DATABASE_URL") or get_settings().DATABASE_URL).strip()

    async def _run() -> None:
        if args.transfer_ownership_only:
            raw = admin_url.replace("+asyncpg", "")
            parsed = urlsplit(raw)
            target_url = urlunsplit((parsed.scheme, parsed.netloc, f"/{args.target_db}", "", ""))
            conn = await asyncpg.connect(target_url)
            try:
                res = await transfer_explicit_legacy_ownership(conn, args.target_db)
                print("Ownership transfer:", res)
            finally:
                await conn.close()
        else:
            report = await bootstrap_disposable_database(
                admin_url, target_db=args.target_db, recreate_db=not args.no_recreate
            )
            print("Bootstrap complete for:", report["target_db"])
            print("Roles verified:", len(report["verification"]["roles"]))
            print("Extensions:", report["verification"]["extensions"])

    asyncio.run(_run())


if __name__ == "__main__":
    _cli()
