"""phase10_gate2_expand_and_backfill_tenant_isolation

Revision ID: a10b01e00001
Revises: b72e189a421f
Create Date: 2026-12-03 07:35:00.000000

Phase 10 Gate 2 (Migration A):
- Create `institutions` root entity and deterministic `DEFAULT_INSTITUTION`.
- Create 4 internal security tables (`internal_tx_tenant_contexts`,
  `internal_security_keys`, `revoked_jwt_tokens`, `internal_assertion_nonces`).
- Add `institution_id` across all 22 existing direct-scoped tables (7 Module 1 +
  15 Module 2) and `is_global_catalog` on `document_sources`.
- Create new `ec_certificate_ingestions` table (23rd direct-scoped table).
- Execute idempotent legacy backfill into `DEFAULT_INSTITUTION`.
- Execute all 15 cross-entity integrity validations; abort transaction on any mismatch.
- Guard `downgrade()` against destroying non-default tenant attribution.
"""

import os
from typing import Dict, List, Sequence, Tuple, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a10b01e00001"
down_revision: Union[str, None] = "b72e189a421f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_INSTITUTION_ID = "00000000-0000-0000-0000-000000000001"

# Exact 22 existing tables receiving `institution_id`:
# 7 Module 1 direct-scoped tables + 15 existing Module 2 tables
DIRECT_TENANT_TABLES_MODULE1: List[str] = [
    "users",
    "document_sources",
    "documents",
    "review_records",
    "document_versions",
    "document_tags",
    "audit_logs",
]

DIRECT_TENANT_TABLES_MODULE2: List[str] = [
    "properties",
    "property_identifiers",
    "property_lineage_transitions",
    "legal_instruments",
    "instrument_properties",
    "property_schedules",
    "canonical_parties",
    "canonical_party_merges",
    "instrument_parties",
    "recorded_transactions",
    "lineage_relationships",
    "encumbrance_records",
    "encumbrance_properties",
    "reconciliation_records",
    "title_examination_reports",
]

ALL_EXISTING_DIRECT_TABLES: List[str] = (
    DIRECT_TENANT_TABLES_MODULE1 + DIRECT_TENANT_TABLES_MODULE2
)

# Inherited single-parent Module 1 tables (6 tables; NO `institution_id` column):
# document_files, document_pages, ocr_results, extracted_fields, verified_fields, processing_jobs


VALIDATION_QUERIES: List[Tuple[str, str]] = [
    (
        "1_users_role_institution_invariant",
        """
        SELECT COUNT(*) FROM public.users
        WHERE (role <> 'PLATFORM_ADMIN' AND institution_id IS NULL)
           OR (role = 'PLATFORM_ADMIN' AND institution_id IS NOT NULL);
        """,
    ),
    (
        "2_document_sources_catalog_invariant",
        """
        SELECT COUNT(*) FROM public.document_sources
        WHERE (is_global_catalog = true AND institution_id IS NOT NULL)
           OR (is_global_catalog = false AND institution_id IS NULL);
        """,
    ),
    (
        "3_documents_uploader_and_source_consistency",
        """
        SELECT COUNT(*) FROM public.documents d
        JOIN public.users u ON d.uploaded_by_user_id = u.id
        LEFT JOIN public.document_sources s ON d.source_id = s.id
        WHERE d.institution_id IS NULL
           OR u.institution_id IS DISTINCT FROM d.institution_id
           OR (d.source_id IS NOT NULL AND s.is_global_catalog = false AND s.institution_id IS DISTINCT FROM d.institution_id);
        """,
    ),
    (
        "4_review_versions_tags_consistency",
        """
        SELECT (
            SELECT COUNT(*) FROM public.review_records rr
            JOIN public.documents d ON rr.document_id = d.id
            JOIN public.users u ON rr.reviewer_user_id = u.id
            WHERE rr.institution_id IS NULL
               OR rr.institution_id IS DISTINCT FROM d.institution_id
               OR rr.institution_id IS DISTINCT FROM u.institution_id
        ) + (
            SELECT COUNT(*) FROM public.document_versions dv
            JOIN public.documents d ON dv.document_id = d.id
            JOIN public.users u ON dv.created_by_user_id = u.id
            WHERE dv.institution_id IS NULL
               OR dv.institution_id IS DISTINCT FROM d.institution_id
               OR dv.institution_id IS DISTINCT FROM u.institution_id
        ) + (
            SELECT COUNT(*) FROM public.document_tags dt
            JOIN public.documents d ON dt.document_id = d.id
            LEFT JOIN public.users u ON dt.created_by_user_id = u.id
            WHERE dt.institution_id IS NULL
               OR dt.institution_id IS DISTINCT FROM d.institution_id
               OR (dt.created_by_user_id IS NOT NULL AND dt.institution_id IS DISTINCT FROM u.institution_id)
        );
        """,
    ),
    (
        "5_extracted_and_verified_fields_doc_consistency",
        """
        SELECT (
            SELECT COUNT(*) FROM public.extracted_fields ef
            JOIN public.document_pages dp ON ef.page_id = dp.id
            WHERE ef.document_id IS DISTINCT FROM dp.document_id
        ) + (
            SELECT COUNT(*) FROM public.verified_fields vf
            JOIN public.review_records rr ON vf.review_record_id = rr.id
            LEFT JOIN public.extracted_fields ef ON vf.extracted_field_id = ef.id
            WHERE vf.document_id IS DISTINCT FROM rr.document_id
               OR (vf.extracted_field_id IS NOT NULL AND vf.document_id IS DISTINCT FROM ef.document_id)
        );
        """,
    ),
    (
        "6_properties_self_lineage_consistency",
        """
        SELECT COUNT(*) FROM public.properties p
        LEFT JOIN public.properties parent ON p.parent_property_id = parent.id
        WHERE p.institution_id IS NULL
           OR (p.parent_property_id IS NOT NULL AND p.institution_id IS DISTINCT FROM parent.institution_id);
        """,
    ),
    (
        "7_property_identifiers_consistency",
        """
        SELECT COUNT(*) FROM public.property_identifiers pi
        JOIN public.properties p ON pi.property_id = p.id
        LEFT JOIN public.documents d ON pi.source_document_id = d.id
        WHERE pi.institution_id IS NULL
           OR pi.institution_id IS DISTINCT FROM p.institution_id
           OR (pi.source_document_id IS NOT NULL AND pi.institution_id IS DISTINCT FROM d.institution_id);
        """,
    ),
    (
        "8_property_lineage_transitions_consistency",
        """
        SELECT COUNT(*) FROM public.property_lineage_transitions plt
        JOIN public.properties pp ON plt.parent_property_id = pp.id
        JOIN public.properties cp ON plt.child_property_id = cp.id
        LEFT JOIN public.documents d ON plt.source_document_id = d.id
        WHERE plt.institution_id IS NULL
           OR plt.institution_id IS DISTINCT FROM pp.institution_id
           OR plt.institution_id IS DISTINCT FROM cp.institution_id
           OR (plt.source_document_id IS NOT NULL AND plt.institution_id IS DISTINCT FROM d.institution_id);
        """,
    ),
    (
        "9_instruments_junctions_schedules_consistency",
        """
        SELECT (
            SELECT COUNT(*) FROM public.legal_instruments li
            JOIN public.documents d ON li.document_id = d.id
            LEFT JOIN public.properties p ON li.property_id = p.id
            WHERE li.institution_id IS NULL
               OR li.institution_id IS DISTINCT FROM d.institution_id
               OR (li.property_id IS NOT NULL AND li.institution_id IS DISTINCT FROM p.institution_id)
        ) + (
            SELECT COUNT(*) FROM public.instrument_properties ip
            JOIN public.legal_instruments li ON ip.legal_instrument_id = li.id
            JOIN public.properties p ON ip.property_id = p.id
            WHERE ip.institution_id IS NULL
               OR ip.institution_id IS DISTINCT FROM li.institution_id
               OR ip.institution_id IS DISTINCT FROM p.institution_id
        ) + (
            SELECT COUNT(*) FROM public.property_schedules ps
            JOIN public.legal_instruments li ON ps.legal_instrument_id = li.id
            LEFT JOIN public.properties p ON ps.property_id = p.id
            WHERE ps.institution_id IS NULL
               OR ps.institution_id IS DISTINCT FROM li.institution_id
               OR (ps.property_id IS NOT NULL AND ps.institution_id IS DISTINCT FROM p.institution_id)
        );
        """,
    ),
    (
        "10_canonical_merges_and_instrument_parties_consistency",
        """
        SELECT (
            SELECT COUNT(*) FROM public.canonical_parties WHERE institution_id IS NULL
        ) + (
            SELECT COUNT(*) FROM public.canonical_party_merges cpm
            JOIN public.canonical_parties sp ON cpm.surviving_party_id = sp.id
            JOIN public.canonical_parties ap ON cpm.absorbed_party_id = ap.id
            LEFT JOIN public.users pu ON cpm.proposed_by_user_id = pu.id
            LEFT JOIN public.users au ON cpm.approved_by_user_id = au.id
            WHERE cpm.institution_id IS NULL
               OR cpm.institution_id IS DISTINCT FROM sp.institution_id
               OR cpm.institution_id IS DISTINCT FROM ap.institution_id
               OR (cpm.proposed_by_user_id IS NOT NULL AND cpm.institution_id IS DISTINCT FROM pu.institution_id)
               OR (cpm.approved_by_user_id IS NOT NULL AND cpm.institution_id IS DISTINCT FROM au.institution_id)
        ) + (
            SELECT COUNT(*) FROM public.instrument_parties ip
            JOIN public.legal_instruments li ON ip.legal_instrument_id = li.id
            LEFT JOIN public.canonical_parties cp ON ip.canonical_party_id = cp.id
            LEFT JOIN public.users ru ON ip.canonical_reviewed_by_user_id = ru.id
            WHERE ip.institution_id IS NULL
               OR ip.institution_id IS DISTINCT FROM li.institution_id
               OR (ip.canonical_party_id IS NOT NULL AND ip.institution_id IS DISTINCT FROM cp.institution_id)
               OR (ip.canonical_reviewed_by_user_id IS NOT NULL AND ip.institution_id IS DISTINCT FROM ru.institution_id)
        );
        """,
    ),
    (
        "11_recorded_transactions_consistency",
        """
        SELECT COUNT(*) FROM public.recorded_transactions rt
        JOIN public.legal_instruments li ON rt.legal_instrument_id = li.id
        JOIN public.properties p ON rt.property_id = p.id
        WHERE rt.institution_id IS NULL
           OR rt.institution_id IS DISTINCT FROM li.institution_id
           OR rt.institution_id IS DISTINCT FROM p.institution_id;
        """,
    ),
    (
        "12_lineage_relationships_consistency",
        """
        SELECT COUNT(*) FROM public.lineage_relationships lr
        JOIN public.properties p ON lr.property_id = p.id
        JOIN public.instrument_parties sp ON lr.source_party_id = sp.id
        JOIN public.instrument_parties tp ON lr.target_party_id = tp.id
        JOIN public.recorded_transactions rt ON lr.transaction_id = rt.id
        LEFT JOIN public.users ru ON lr.reviewer_user_id = ru.id
        WHERE lr.institution_id IS NULL
           OR lr.institution_id IS DISTINCT FROM p.institution_id
           OR lr.institution_id IS DISTINCT FROM sp.institution_id
           OR lr.institution_id IS DISTINCT FROM tp.institution_id
           OR lr.institution_id IS DISTINCT FROM rt.institution_id
           OR (lr.reviewer_user_id IS NOT NULL AND lr.institution_id IS DISTINCT FROM ru.institution_id);
        """,
    ),
    (
        "13_encumbrances_and_encumbrance_properties_consistency",
        """
        SELECT (
            SELECT COUNT(*) FROM public.encumbrance_records er
            JOIN public.documents d ON er.ec_source_document_id = d.id
            LEFT JOIN public.properties p ON er.property_id = p.id
            LEFT JOIN public.recorded_transactions ot ON er.originating_transaction_id = ot.id
            LEFT JOIN public.recorded_transactions dt ON er.discharge_transaction_id = dt.id
            WHERE er.institution_id IS NULL
               OR er.institution_id IS DISTINCT FROM d.institution_id
               OR (er.property_id IS NOT NULL AND er.institution_id IS DISTINCT FROM p.institution_id)
               OR (er.originating_transaction_id IS NOT NULL AND er.institution_id IS DISTINCT FROM ot.institution_id)
               OR (er.discharge_transaction_id IS NOT NULL AND er.institution_id IS DISTINCT FROM dt.institution_id)
        ) + (
            SELECT COUNT(*) FROM public.encumbrance_properties ep
            JOIN public.encumbrance_records er ON ep.encumbrance_record_id = er.id
            JOIN public.properties p ON ep.property_id = p.id
            LEFT JOIN public.recorded_transactions rt ON ep.release_transaction_id = rt.id
            WHERE ep.institution_id IS NULL
               OR ep.institution_id IS DISTINCT FROM er.institution_id
               OR ep.institution_id IS DISTINCT FROM p.institution_id
               OR (ep.release_transaction_id IS NOT NULL AND ep.institution_id IS DISTINCT FROM rt.institution_id)
        );
        """,
    ),
    (
        "14_reconciliation_and_title_reports_consistency",
        """
        SELECT (
            SELECT COUNT(*) FROM public.reconciliation_records rr
            JOIN public.properties p ON rr.property_id = p.id
            LEFT JOIN public.legal_instruments li ON rr.legal_instrument_id = li.id
            LEFT JOIN public.documents rd ON rr.revenue_document_id = rd.id
            LEFT JOIN public.users ru ON rr.resolved_by_user_id = ru.id
            WHERE rr.institution_id IS NULL
               OR rr.institution_id IS DISTINCT FROM p.institution_id
               OR (rr.legal_instrument_id IS NOT NULL AND rr.institution_id IS DISTINCT FROM li.institution_id)
               OR (rr.revenue_document_id IS NOT NULL AND rr.institution_id IS DISTINCT FROM rd.institution_id)
               OR (rr.resolved_by_user_id IS NOT NULL AND rr.institution_id IS DISTINCT FROM ru.institution_id)
        ) + (
            SELECT COUNT(*) FROM public.title_examination_reports tr
            JOIN public.properties p ON tr.property_id = p.id
            JOIN public.users pu ON tr.prepared_by_user_id = pu.id
            LEFT JOIN public.users au ON tr.approved_by_user_id = au.id
            WHERE tr.institution_id IS NULL
               OR tr.institution_id IS DISTINCT FROM p.institution_id
               OR tr.institution_id IS DISTINCT FROM pu.institution_id
               OR (tr.approved_by_user_id IS NOT NULL AND tr.institution_id IS DISTINCT FROM au.institution_id)
        );
        """,
    ),
    (
        "15_ec_ingestions_and_audit_logs_consistency",
        """
        SELECT (
            SELECT COUNT(*) FROM public.ec_certificate_ingestions ec
            JOIN public.properties p ON ec.property_id = p.id
            JOIN public.documents d ON ec.ec_source_document_id = d.id
            JOIN public.users u ON ec.ingested_by_user_id = u.id
            WHERE ec.institution_id IS DISTINCT FROM p.institution_id
               OR ec.institution_id IS DISTINCT FROM d.institution_id
               OR ec.institution_id IS DISTINCT FROM u.institution_id
        ) + (
            SELECT COUNT(*) FROM public.audit_logs a
            LEFT JOIN public.users u ON a.actor_user_id = u.id
            LEFT JOIN public.institutions i ON a.institution_id = i.id
            WHERE (a.actor_user_id IS NOT NULL AND u.role <> 'PLATFORM_ADMIN' AND a.institution_id IS DISTINCT FROM u.institution_id)
               OR (a.institution_id IS NOT NULL AND i.id IS NULL)
        );
        """,
    ),
]


def _seed_security_key_if_env(bind) -> None:
    """Optionally seed initial HMAC verification keys from migration env (no hardcoded secrets)."""
    jwt_secret = (os.getenv("ALEMBIC_INITIAL_JWT_SIGNING_SECRET") or "").strip()
    jwt_kid = (os.getenv("ALEMBIC_INITIAL_JWT_KID") or "jwt-v1").strip()
    jwt_iss = (os.getenv("ALEMBIC_JWT_ISSUER") or "landgov-ai-auth").strip()
    jwt_aud = (os.getenv("ALEMBIC_JWT_AUDIENCE") or "landgov-ai-api").strip()
    if jwt_secret:
        bind.execute(
            sa.text(
                """
                INSERT INTO public.internal_security_keys
                    (kid, purpose, secret_bytes, status, expected_issuer, expected_audience)
                VALUES
                    (:kid, 'jwt_signing', convert_to(:sec, 'UTF8'), 'ACTIVE', :iss, :aud)
                ON CONFLICT (kid) DO NOTHING;
                """
            ),
            {"kid": jwt_kid, "sec": jwt_secret, "iss": jwt_iss, "aud": jwt_aud},
        )

    plat_secret = (os.getenv("ALEMBIC_INITIAL_PLATFORM_ASSERTION_SECRET") or "").strip()
    plat_kid = (os.getenv("ALEMBIC_INITIAL_PLATFORM_KID") or "plat-v1").strip()
    plat_aud = (
        os.getenv("ALEMBIC_PLATFORM_ASSERTION_AUDIENCE") or "landgov-ai-pg-platform"
    ).strip()
    if plat_secret:
        bind.execute(
            sa.text(
                """
                INSERT INTO public.internal_security_keys
                    (kid, purpose, secret_bytes, status, expected_issuer, expected_audience)
                VALUES
                    (:kid, 'platform_assertion', convert_to(:sec, 'UTF8'), 'ACTIVE', :iss, :aud)
                ON CONFLICT (kid) DO NOTHING;
                """
            ),
            {"kid": plat_kid, "sec": plat_secret, "iss": jwt_iss, "aud": plat_aud},
        )


def run_all_validations(bind) -> Dict[str, int]:
    """Execute all 15 integrity validation queries; raise RuntimeError on any violation."""
    results: Dict[str, int] = {}
    violations: List[str] = []
    for name, sql in VALIDATION_QUERIES:
        count = int(bind.execute(sa.text(sql)).scalar_one())
        results[name] = count
        if count > 0:
            violations.append(f"{name}={count}")
    if violations:
        raise RuntimeError(
            "Migration A aborted: cross-entity tenant integrity validation failed: "
            + ", ".join(violations)
        )
    return results


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Create institutions root table + deterministic DEFAULT_INSTITUTION
    op.create_table(
        "institutions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False, unique=True),
        sa.Column("code", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.execute(
        f"""
        INSERT INTO public.institutions (id, name, code, is_active)
        VALUES ('{DEFAULT_INSTITUTION_ID}', 'Default Institution', 'DEFAULT', true)
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 2. Create 4 internal security tables
    op.execute(
        """
        CREATE TABLE public.internal_tx_tenant_contexts (
            txid            xid8 PRIMARY KEY DEFAULT pg_current_xact_id(),
            backend_pid     INTEGER NOT NULL,
            xact_start_at   TIMESTAMPTZ NOT NULL,
            actor_user_id   UUID NOT NULL,
            institution_id  UUID NOT NULL,
            actor_role      VARCHAR(32) NOT NULL,
            token_jti       UUID NOT NULL,
            expires_at      TIMESTAMPTZ NOT NULL,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        ) WITH (
            fillfactor = 50,
            autovacuum_vacuum_scale_factor = 0.05,
            autovacuum_analyze_scale_factor = 0.05
        );
        """
    )
    op.execute(
        """
        CREATE INDEX idx_internal_tx_ctx_pid_txid
            ON public.internal_tx_tenant_contexts (backend_pid, txid);
        """
    )
    op.execute(
        """
        CREATE INDEX idx_internal_tx_ctx_expires_at
            ON public.internal_tx_tenant_contexts (expires_at);
        """
    )

    op.create_table(
        "internal_security_keys",
        sa.Column("kid", sa.String(length=64), primary_key=True),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("secret_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "expected_issuer",
            sa.String(length=128),
            nullable=False,
            server_default="landgov-ai-auth",
        ),
        sa.Column(
            "expected_audience",
            sa.String(length=128),
            nullable=False,
            server_default="landgov-ai-api",
        ),
        sa.Column(
            "activated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('jwt_signing', 'platform_assertion')",
            name="ck_internal_sec_keys_purpose",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'VERIFY_ONLY', 'REVOKED')",
            name="ck_internal_sec_keys_status",
        ),
    )

    op.create_table(
        "revoked_jwt_tokens",
        sa.Column("jti", sa.Uuid(), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("reason", sa.String(length=64), nullable=False),
    )
    op.create_index(
        "idx_revoked_jwt_expires_at", "revoked_jwt_tokens", ["expires_at"]
    )

    op.create_table(
        "internal_assertion_nonces",
        sa.Column("nonce", sa.Uuid(), primary_key=True),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "consumed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
    )
    op.create_index(
        "idx_internal_nonces_expires_at", "internal_assertion_nonces", ["expires_at"]
    )

    # Immediately lock down internal security tables from PUBLIC / runtime roles if present
    for internal_tbl in (
        "internal_tx_tenant_contexts",
        "internal_security_keys",
        "revoked_jwt_tokens",
        "internal_assertion_nonces",
    ):
        op.execute(f"REVOKE ALL ON TABLE public.{internal_tbl} FROM PUBLIC;")

    _seed_security_key_if_env(bind)

    # 3. Expand all 22 existing direct-scoped tables + document_sources.is_global_catalog
    for table_name in ALL_EXISTING_DIRECT_TABLES:
        op.add_column(table_name, sa.Column("institution_id", sa.Uuid(), nullable=True))

    op.add_column(
        "document_sources",
        sa.Column(
            "is_global_catalog",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # 4. Create new Module 2 EC idempotency table (23rd direct-scoped table)
    op.create_table(
        "ec_certificate_ingestions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("institution_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("ec_source_document_id", sa.Uuid(), nullable=False),
        sa.Column("ingested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("ec_type", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("search_period_start", sa.Date(), nullable=False),
        sa.Column("search_period_end", sa.Date(), nullable=False),
        sa.Column(
            "records_ingested_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "ec_type IN ('FORM_15', 'FORM_16')",
            name="ck_ec_ingestion_type",
        ),
        sa.CheckConstraint(
            "records_ingested_count >= 0",
            name="ck_ec_ingestion_count_nonneg",
        ),
        sa.CheckConstraint(
            "search_period_start <= search_period_end",
            name="ck_ec_ingestion_search_period",
        ),
    )

    # 5. Deterministic idempotent backfill to DEFAULT_INSTITUTION
    op.execute(
        f"""
        UPDATE public.users
        SET institution_id = '{DEFAULT_INSTITUTION_ID}'
        WHERE institution_id IS NULL
          AND role <> 'PLATFORM_ADMIN';
        """
    )
    op.execute(
        f"""
        UPDATE public.document_sources
        SET institution_id = '{DEFAULT_INSTITUTION_ID}'
        WHERE institution_id IS NULL
          AND is_global_catalog = false;
        """
    )
    for table_name in ALL_EXISTING_DIRECT_TABLES:
        if table_name in ("users", "document_sources"):
            continue
        op.execute(
            f"""
            UPDATE public.{table_name}
            SET institution_id = '{DEFAULT_INSTITUTION_ID}'
            WHERE institution_id IS NULL;
            """
        )

    # 6. Execute all 15 cross-entity integrity validations
    run_all_validations(bind)


def downgrade() -> None:
    bind = op.get_bind()
    allow_destructive = os.getenv("ALLOW_DESTRUCTIVE_TENANT_DOWNGRADE") == "1"

    if not allow_destructive:
        non_default_insts = int(
            bind.execute(
                sa.text(
                    f"SELECT COUNT(*) FROM public.institutions WHERE id <> '{DEFAULT_INSTITUTION_ID}';"
                )
            ).scalar_one()
        )
        if non_default_insts > 0:
            raise RuntimeError(
                "REFUSING DOWNGRADE: Non-default institutions exist and downgrading would destroy tenant attribution. "
                "Use verified pg_dump/pg_restore in production."
            )

        for tbl in ALL_EXISTING_DIRECT_TABLES:
            cnt = int(
                bind.execute(
                    sa.text(
                        f"SELECT COUNT(*) FROM public.{tbl} "
                        f"WHERE institution_id IS NOT NULL AND institution_id <> '{DEFAULT_INSTITUTION_ID}';"
                    )
                ).scalar_one()
            )
            if cnt > 0:
                raise RuntimeError(
                    f"REFUSING DOWNGRADE: Table '{tbl}' contains {cnt} rows with non-default institution_id."
                )

        global_sources = int(
            bind.execute(
                sa.text(
                    "SELECT COUNT(*) FROM public.document_sources WHERE is_global_catalog = true;"
                )
            ).scalar_one()
        )
        ec_rows = int(
            bind.execute(
                sa.text("SELECT COUNT(*) FROM public.ec_certificate_ingestions;")
            ).scalar_one()
        )
        if global_sources > 0 or ec_rows > 0:
            raise RuntimeError(
                "REFUSING DOWNGRADE: Dropping global document_sources or ec_certificate_ingestions would destroy tenant/platform metadata."
            )

    op.drop_table("ec_certificate_ingestions")
    op.drop_column("document_sources", "is_global_catalog")

    for table_name in reversed(ALL_EXISTING_DIRECT_TABLES):
        op.drop_column(table_name, "institution_id")

    op.drop_index(
        "idx_internal_nonces_expires_at", table_name="internal_assertion_nonces"
    )
    op.drop_table("internal_assertion_nonces")
    op.drop_index("idx_revoked_jwt_expires_at", table_name="revoked_jwt_tokens")
    op.drop_table("revoked_jwt_tokens")
    op.drop_table("internal_security_keys")
    op.drop_index(
        "idx_internal_tx_ctx_expires_at", table_name="internal_tx_tenant_contexts"
    )
    op.drop_index("idx_internal_tx_ctx_pid_txid", table_name="internal_tx_tenant_contexts")
    op.drop_table("internal_tx_tenant_contexts")
    op.drop_table("institutions")
