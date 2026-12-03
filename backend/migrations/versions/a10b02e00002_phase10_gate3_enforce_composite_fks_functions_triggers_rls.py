"""phase10_gate3_enforce_composite_fks_functions_triggers_rls

Revision ID: a10b02e00002
Revises: a10b01e00001
Create Date: 2026-12-03 07:45:00.000000

Phase 10 Gate 3 (Migration B):
- Enforce NOT NULL and CHECK constraints on tenant attribution columns.
- Add composite UNIQUE targets and replace cross-entity FKs with composite
  tenant-aware foreign keys (using PostgreSQL 16 column-scoped
  `ON DELETE SET NULL (fk_column)` on all nullable SET NULL composite FKs
  plus `verified_fields(document_id, review_record_id/extracted_field_id)`).
- Scope 5 global business-key unique constraints per institution + add EC uniqueness.
- Create shared HS256 JWT / platform assertion crypto verifiers, transaction-context
  binder, RLS STABLE helpers, auth resolvers, platform ops, and maintenance cleanup
  under `SECURITY DEFINER SET search_path = pg_catalog, public` owned by `landgov_migrator`.
- Create `SECURITY DEFINER` triggers on `audit_logs` and `documents`.
- Enable + FORCE ROW LEVEL SECURITY across all 30 domain tables + 4 internal tables.
- Apply exact least-privilege grants & revocations across the 5 Phase 10 roles.
"""

from typing import List, Sequence, Union

from alembic import op


revision: str = "a10b02e00002"
down_revision: Union[str, None] = "a10b01e00001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 19 existing tables where institution_id becomes strictly NOT NULL
# (Excludes users, document_sources, audit_logs which allow conditional NULLs)
STRICT_NOT_NULL_EXISTING_TABLES: List[str] = [
    "documents",
    "review_records",
    "document_versions",
    "document_tags",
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

# All 22 tables referencing institutions(id) ON DELETE RESTRICT (21 existing non-audit + ec_certificate_ingestions)
INSTITUTION_FK_TABLES: List[str] = (
    ["users", "document_sources", "ec_certificate_ingestions"]
    + STRICT_NOT_NULL_EXISTING_TABLES
)

# Standard direct-scoped tenant tables with uniform FORCE RLS predicate
UNIFORM_TENANT_RLS_TABLES: List[str] = [
    "documents",
    "review_records",
    "document_versions",
    "document_tags",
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
    "ec_certificate_ingestions",
]

DOC_INHERITED_RLS_TABLES: List[str] = [
    "document_files",
    "document_pages",
    "extracted_fields",
    "verified_fields",
    "processing_jobs",
]

INTERNAL_SECURITY_TABLES: List[str] = [
    "internal_tx_tenant_contexts",
    "internal_security_keys",
    "revoked_jwt_tokens",
    "internal_assertion_nonces",
]

ALL_30_DOMAIN_TABLES: List[str] = (
    ["institutions", "users", "document_sources", "audit_logs", "ocr_results"]
    + UNIFORM_TENANT_RLS_TABLES
    + DOC_INHERITED_RLS_TABLES
)


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Enforce NOT NULL + CHECK invariants + institution FKs
    # ------------------------------------------------------------------
    for tbl in STRICT_NOT_NULL_EXISTING_TABLES:
        op.alter_column(tbl, "institution_id", nullable=False)

    op.create_check_constraint(
        "ck_users_role_institution_invariant",
        "users",
        "(role = 'PLATFORM_ADMIN' AND institution_id IS NULL) "
        "OR (role <> 'PLATFORM_ADMIN' AND institution_id IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_document_sources_catalog_isolation",
        "document_sources",
        "(is_global_catalog = true AND institution_id IS NULL) "
        "OR (is_global_catalog = false AND institution_id IS NOT NULL)",
    )

    for tbl in INSTITUTION_FK_TABLES:
        op.create_foreign_key(
            f"fk_{tbl}_institution_id",
            tbl,
            "institutions",
            ["institution_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    # ------------------------------------------------------------------
    # 2. Composite UNIQUE target constraints (parent side of composite FKs)
    # ------------------------------------------------------------------
    composite_targets = [
        ("uq_users_inst_id", "users", ["institution_id", "id"]),
        ("uq_documents_inst_id", "documents", ["institution_id", "id"]),
        ("uq_review_records_inst_id", "review_records", ["institution_id", "id"]),
        ("uq_review_records_doc_id", "review_records", ["document_id", "id"]),
        ("uq_document_pages_doc_id", "document_pages", ["document_id", "id"]),
        ("uq_extracted_fields_doc_id", "extracted_fields", ["document_id", "id"]),
        ("uq_properties_inst_id", "properties", ["institution_id", "id"]),
        ("uq_legal_instruments_inst_id", "legal_instruments", ["institution_id", "id"]),
        ("uq_canonical_parties_inst_id", "canonical_parties", ["institution_id", "id"]),
        ("uq_instrument_parties_inst_id", "instrument_parties", ["institution_id", "id"]),
        ("uq_recorded_transactions_inst_id", "recorded_transactions", ["institution_id", "id"]),
        ("uq_encumbrance_records_inst_id", "encumbrance_records", ["institution_id", "id"]),
    ]
    for name, table_name, cols in composite_targets:
        op.create_unique_constraint(name, table_name, cols)

    # ------------------------------------------------------------------
    # 3. Replace single-col FKs with composite tenant-aware & doc-aware FKs
    # ------------------------------------------------------------------
    # Note: PostgreSQL 16 column-scoped `ON DELETE SET NULL (fk_col)` prevents
    # nulling `institution_id` or `document_id` when optional parent is deleted.

    # extracted_fields -> document_pages (same document)
    op.drop_constraint(
        "extracted_fields_page_id_fkey", "extracted_fields", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_extracted_fields_doc_page",
        "extracted_fields",
        "document_pages",
        ["document_id", "page_id"],
        ["document_id", "id"],
        ondelete="CASCADE",
    )

    # verified_fields -> review_records & extracted_fields (same document)
    op.drop_constraint(
        "verified_fields_review_record_id_fkey", "verified_fields", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_verified_fields_doc_review",
        "verified_fields",
        "review_records",
        ["document_id", "review_record_id"],
        ["document_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "verified_fields_extracted_field_id_fkey", "verified_fields", type_="foreignkey"
    )
    op.execute(
        """
        ALTER TABLE public.verified_fields
        ADD CONSTRAINT fk_verified_fields_doc_extracted
        FOREIGN KEY (document_id, extracted_field_id)
        REFERENCES public.extracted_fields (document_id, id)
        ON DELETE SET NULL (extracted_field_id);
        """
    )

    # documents -> users
    op.drop_constraint(
        "documents_uploaded_by_user_id_fkey", "documents", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_documents_inst_uploader",
        "documents",
        "users",
        ["institution_id", "uploaded_by_user_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # review_records -> documents, users
    op.drop_constraint(
        "review_records_document_id_fkey", "review_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_review_records_inst_doc",
        "review_records",
        "documents",
        ["institution_id", "document_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "review_records_reviewer_user_id_fkey", "review_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_review_records_inst_reviewer",
        "review_records",
        "users",
        ["institution_id", "reviewer_user_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # document_versions -> documents, users
    op.drop_constraint(
        "document_versions_document_id_fkey", "document_versions", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_document_versions_inst_doc",
        "document_versions",
        "documents",
        ["institution_id", "document_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "document_versions_created_by_user_id_fkey",
        "document_versions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_document_versions_inst_creator",
        "document_versions",
        "users",
        ["institution_id", "created_by_user_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # document_tags -> documents, users (nullable SET NULL)
    op.drop_constraint(
        "document_tags_document_id_fkey", "document_tags", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_document_tags_inst_doc",
        "document_tags",
        "documents",
        ["institution_id", "document_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "document_tags_created_by_user_id_fkey", "document_tags", type_="foreignkey"
    )
    op.execute(
        """
        ALTER TABLE public.document_tags
        ADD CONSTRAINT fk_document_tags_inst_creator
        FOREIGN KEY (institution_id, created_by_user_id)
        REFERENCES public.users (institution_id, id)
        ON DELETE SET NULL (created_by_user_id);
        """
    )

    # properties self-FK (nullable SET NULL)
    op.drop_constraint(
        "properties_parent_property_id_fkey", "properties", type_="foreignkey"
    )
    op.execute(
        """
        ALTER TABLE public.properties
        ADD CONSTRAINT fk_properties_inst_parent
        FOREIGN KEY (institution_id, parent_property_id)
        REFERENCES public.properties (institution_id, id)
        ON DELETE SET NULL (parent_property_id);
        """
    )

    # property_identifiers -> properties, documents
    op.drop_constraint(
        "property_identifiers_property_id_fkey",
        "property_identifiers",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_prop_identifiers_inst_prop",
        "property_identifiers",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "property_identifiers_source_document_id_fkey",
        "property_identifiers",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_prop_identifiers_inst_doc",
        "property_identifiers",
        "documents",
        ["institution_id", "source_document_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # property_lineage_transitions -> properties (x2), documents
    op.drop_constraint(
        "property_lineage_transitions_parent_property_id_fkey",
        "property_lineage_transitions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_prop_lineage_inst_parent",
        "property_lineage_transitions",
        "properties",
        ["institution_id", "parent_property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "property_lineage_transitions_child_property_id_fkey",
        "property_lineage_transitions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_prop_lineage_inst_child",
        "property_lineage_transitions",
        "properties",
        ["institution_id", "child_property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "property_lineage_transitions_source_document_id_fkey",
        "property_lineage_transitions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_prop_lineage_inst_doc",
        "property_lineage_transitions",
        "documents",
        ["institution_id", "source_document_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # legal_instruments -> documents, properties
    op.drop_constraint(
        "legal_instruments_document_id_fkey", "legal_instruments", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_legal_instruments_inst_doc",
        "legal_instruments",
        "documents",
        ["institution_id", "document_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "legal_instruments_property_id_fkey", "legal_instruments", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_legal_instruments_inst_prop",
        "legal_instruments",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # instrument_properties -> legal_instruments, properties
    op.drop_constraint(
        "instrument_properties_legal_instrument_id_fkey",
        "instrument_properties",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_inst_props_inst_li",
        "instrument_properties",
        "legal_instruments",
        ["institution_id", "legal_instrument_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "instrument_properties_property_id_fkey",
        "instrument_properties",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_inst_props_inst_prop",
        "instrument_properties",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # property_schedules -> legal_instruments, properties (nullable SET NULL)
    op.drop_constraint(
        "property_schedules_legal_instrument_id_fkey",
        "property_schedules",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_prop_schedules_inst_li",
        "property_schedules",
        "legal_instruments",
        ["institution_id", "legal_instrument_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "property_schedules_property_id_fkey",
        "property_schedules",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.property_schedules
        ADD CONSTRAINT fk_prop_schedules_inst_prop
        FOREIGN KEY (institution_id, property_id)
        REFERENCES public.properties (institution_id, id)
        ON DELETE SET NULL (property_id);
        """
    )

    # canonical_party_merges -> canonical_parties (x2), users (x2 nullable SET NULL)
    op.drop_constraint(
        "canonical_party_merges_surviving_party_id_fkey",
        "canonical_party_merges",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_cp_merges_inst_survivor",
        "canonical_party_merges",
        "canonical_parties",
        ["institution_id", "surviving_party_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "canonical_party_merges_absorbed_party_id_fkey",
        "canonical_party_merges",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_cp_merges_inst_absorbed",
        "canonical_party_merges",
        "canonical_parties",
        ["institution_id", "absorbed_party_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "canonical_party_merges_proposed_by_user_id_fkey",
        "canonical_party_merges",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.canonical_party_merges
        ADD CONSTRAINT fk_cp_merges_inst_proposer
        FOREIGN KEY (institution_id, proposed_by_user_id)
        REFERENCES public.users (institution_id, id)
        ON DELETE SET NULL (proposed_by_user_id);
        """
    )
    op.drop_constraint(
        "canonical_party_merges_approved_by_user_id_fkey",
        "canonical_party_merges",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.canonical_party_merges
        ADD CONSTRAINT fk_cp_merges_inst_approver
        FOREIGN KEY (institution_id, approved_by_user_id)
        REFERENCES public.users (institution_id, id)
        ON DELETE SET NULL (approved_by_user_id);
        """
    )

    # instrument_parties -> legal_instruments, canonical_parties (SET NULL), users (SET NULL)
    op.drop_constraint(
        "instrument_parties_legal_instrument_id_fkey",
        "instrument_parties",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_inst_parties_inst_li",
        "instrument_parties",
        "legal_instruments",
        ["institution_id", "legal_instrument_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "instrument_parties_canonical_party_id_fkey",
        "instrument_parties",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.instrument_parties
        ADD CONSTRAINT fk_inst_parties_inst_cp
        FOREIGN KEY (institution_id, canonical_party_id)
        REFERENCES public.canonical_parties (institution_id, id)
        ON DELETE SET NULL (canonical_party_id);
        """
    )
    op.drop_constraint(
        "instrument_parties_canonical_reviewed_by_user_id_fkey",
        "instrument_parties",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.instrument_parties
        ADD CONSTRAINT fk_inst_parties_inst_reviewer
        FOREIGN KEY (institution_id, canonical_reviewed_by_user_id)
        REFERENCES public.users (institution_id, id)
        ON DELETE SET NULL (canonical_reviewed_by_user_id);
        """
    )

    # recorded_transactions -> legal_instruments, properties
    op.drop_constraint(
        "recorded_transactions_legal_instrument_id_fkey",
        "recorded_transactions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_recorded_tx_inst_li",
        "recorded_transactions",
        "legal_instruments",
        ["institution_id", "legal_instrument_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "recorded_transactions_property_id_fkey",
        "recorded_transactions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_recorded_tx_inst_prop",
        "recorded_transactions",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # lineage_relationships -> properties, instrument_parties (x2), recorded_transactions, users (SET NULL)
    op.drop_constraint(
        "lineage_relationships_property_id_fkey",
        "lineage_relationships",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_lineage_rel_inst_prop",
        "lineage_relationships",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "lineage_relationships_source_party_id_fkey",
        "lineage_relationships",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_lineage_rel_inst_src_party",
        "lineage_relationships",
        "instrument_parties",
        ["institution_id", "source_party_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "lineage_relationships_target_party_id_fkey",
        "lineage_relationships",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_lineage_rel_inst_tgt_party",
        "lineage_relationships",
        "instrument_parties",
        ["institution_id", "target_party_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "lineage_relationships_transaction_id_fkey",
        "lineage_relationships",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_lineage_rel_inst_tx",
        "lineage_relationships",
        "recorded_transactions",
        ["institution_id", "transaction_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "lineage_relationships_reviewer_user_id_fkey",
        "lineage_relationships",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.lineage_relationships
        ADD CONSTRAINT fk_lineage_rel_inst_reviewer
        FOREIGN KEY (institution_id, reviewer_user_id)
        REFERENCES public.users (institution_id, id)
        ON DELETE SET NULL (reviewer_user_id);
        """
    )

    # encumbrance_records -> properties, documents, recorded_transactions (x2)
    op.drop_constraint(
        "encumbrance_records_property_id_fkey", "encumbrance_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_enc_records_inst_prop",
        "encumbrance_records",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "encumbrance_records_ec_source_document_id_fkey",
        "encumbrance_records",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_enc_records_inst_ec_doc",
        "encumbrance_records",
        "documents",
        ["institution_id", "ec_source_document_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "encumbrance_records_originating_transaction_id_fkey",
        "encumbrance_records",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_enc_records_inst_orig_tx",
        "encumbrance_records",
        "recorded_transactions",
        ["institution_id", "originating_transaction_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "encumbrance_records_discharge_transaction_id_fkey",
        "encumbrance_records",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.encumbrance_records
        ADD CONSTRAINT fk_enc_records_inst_disch_tx
        FOREIGN KEY (institution_id, discharge_transaction_id)
        REFERENCES public.recorded_transactions (institution_id, id)
        ON DELETE SET NULL (discharge_transaction_id);
        """
    )

    # encumbrance_properties -> encumbrance_records, properties, recorded_transactions (SET NULL)
    op.drop_constraint(
        "encumbrance_properties_encumbrance_record_id_fkey",
        "encumbrance_properties",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_enc_props_inst_enc",
        "encumbrance_properties",
        "encumbrance_records",
        ["institution_id", "encumbrance_record_id"],
        ["institution_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "encumbrance_properties_property_id_fkey",
        "encumbrance_properties",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_enc_props_inst_prop",
        "encumbrance_properties",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "encumbrance_properties_release_transaction_id_fkey",
        "encumbrance_properties",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.encumbrance_properties
        ADD CONSTRAINT fk_enc_props_inst_rel_tx
        FOREIGN KEY (institution_id, release_transaction_id)
        REFERENCES public.recorded_transactions (institution_id, id)
        ON DELETE SET NULL (release_transaction_id);
        """
    )

    # reconciliation_records -> properties, legal_instruments, documents, users (SET NULL)
    op.drop_constraint(
        "reconciliation_records_property_id_fkey",
        "reconciliation_records",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_recon_records_inst_prop",
        "reconciliation_records",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "reconciliation_records_legal_instrument_id_fkey",
        "reconciliation_records",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_recon_records_inst_li",
        "reconciliation_records",
        "legal_instruments",
        ["institution_id", "legal_instrument_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "reconciliation_records_revenue_document_id_fkey",
        "reconciliation_records",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_recon_records_inst_doc",
        "reconciliation_records",
        "documents",
        ["institution_id", "revenue_document_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "reconciliation_records_resolved_by_user_id_fkey",
        "reconciliation_records",
        type_="foreignkey",
    )
    op.execute(
        """
        ALTER TABLE public.reconciliation_records
        ADD CONSTRAINT fk_recon_records_inst_resolver
        FOREIGN KEY (institution_id, resolved_by_user_id)
        REFERENCES public.users (institution_id, id)
        ON DELETE SET NULL (resolved_by_user_id);
        """
    )

    # title_examination_reports -> properties, users (x2)
    op.drop_constraint(
        "title_examination_reports_property_id_fkey",
        "title_examination_reports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_title_reports_inst_prop",
        "title_examination_reports",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "title_examination_reports_prepared_by_user_id_fkey",
        "title_examination_reports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_title_reports_inst_preparer",
        "title_examination_reports",
        "users",
        ["institution_id", "prepared_by_user_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "title_examination_reports_approved_by_user_id_fkey",
        "title_examination_reports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_title_reports_inst_approver",
        "title_examination_reports",
        "users",
        ["institution_id", "approved_by_user_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # ec_certificate_ingestions -> properties, documents, users
    op.create_foreign_key(
        "fk_ec_ingestions_inst_prop",
        "ec_certificate_ingestions",
        "properties",
        ["institution_id", "property_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_ec_ingestions_inst_doc",
        "ec_certificate_ingestions",
        "documents",
        ["institution_id", "ec_source_document_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_ec_ingestions_inst_user",
        "ec_certificate_ingestions",
        "users",
        ["institution_id", "ingested_by_user_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )

    # ------------------------------------------------------------------
    # 4. Scope global business-key unique constraints per institution + indexes
    # ------------------------------------------------------------------
    op.drop_constraint("documents_file_number_key", "documents", type_="unique")
    op.create_unique_constraint(
        "uq_documents_inst_file_number", "documents", ["institution_id", "file_number"]
    )
    op.drop_constraint("documents_sha256_hash_key", "documents", type_="unique")
    op.create_unique_constraint(
        "uq_documents_inst_sha256", "documents", ["institution_id", "sha256_hash"]
    )
    op.drop_constraint(
        "properties_normalized_parcel_id_key", "properties", type_="unique"
    )
    op.create_unique_constraint(
        "uq_properties_inst_parcel_id",
        "properties",
        ["institution_id", "normalized_parcel_id"],
    )
    op.drop_constraint(
        "uq_legal_instruments_doc_sro", "legal_instruments", type_="unique"
    )
    op.create_unique_constraint(
        "uq_legal_instruments_inst_doc_sro",
        "legal_instruments",
        ["institution_id", "document_number", "sro_name", "execution_date"],
    )
    op.drop_constraint(
        "title_examination_reports_report_reference_no_key",
        "title_examination_reports",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_title_reports_inst_ref_no",
        "title_examination_reports",
        ["institution_id", "report_reference_no"],
    )

    op.create_unique_constraint(
        "uq_ec_ingestions_inst_prop_doc",
        "ec_certificate_ingestions",
        ["institution_id", "property_id", "ec_source_document_id"],
    )
    op.create_unique_constraint(
        "uq_ec_ingestions_inst_idemp_key",
        "ec_certificate_ingestions",
        ["institution_id", "idempotency_key"],
    )
    op.execute(
        """
        CREATE INDEX idx_audit_logs_institution_created
            ON public.audit_logs (institution_id, created_at DESC)
            WHERE institution_id IS NOT NULL;
        """
    )

    # ------------------------------------------------------------------
    # 5. Internal crypto verifiers & security-definer functions
    # ------------------------------------------------------------------
    for _stmt in (
        """
        -- Internal Base64URL decoder (no padding, '-' -> '+', '_' -> '/')
        CREATE OR REPLACE FUNCTION public.internal_base64url_decode(p_input TEXT)
        RETURNS BYTEA
        LANGUAGE plpgsql
        IMMUTABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_mod INTEGER;
            v_b64 TEXT;
        BEGIN
            IF p_input IS NULL OR p_input = '' OR p_input !~ '^[A-Za-z0-9_-]+$' THEN
                RETURN NULL;
            END IF;
            v_mod := length(p_input) % 4;
            IF v_mod = 1 THEN
                RETURN NULL;
            ELSIF v_mod = 2 THEN
                v_b64 := p_input || '==';
            ELSIF v_mod = 3 THEN
                v_b64 := p_input || '=';
            ELSE
                v_b64 := p_input;
            END IF;
            v_b64 := translate(v_b64, '-_', '+/');
            RETURN decode(v_b64, 'base64');
        EXCEPTION
            WHEN OTHERS THEN
                RETURN NULL;
        END;
        $$;
        """,
        """
        -- Shared internal HS256 verifier used by both user JWTs and platform assertions
        CREATE OR REPLACE FUNCTION public.internal_verify_signed_hs256_token(
            p_token TEXT,
            p_purpose TEXT,
            p_expected_aud TEXT,
            p_expected_token_type TEXT,
            p_skew_seconds INTEGER,
            p_max_ttl_seconds INTEGER
        )
        RETURNS JSONB
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_parts        TEXT[];
            v_hdr_bytes    BYTEA;
            v_pay_bytes    BYTEA;
            v_sig_bytes    BYTEA;
            v_hdr          JSONB;
            v_payload      JSONB;
            v_kid          TEXT;
            v_secret       BYTEA;
            v_key_iss      TEXT;
            v_key_aud      TEXT;
            v_expected_sig BYTEA;
            v_diff         INTEGER := 0;
            v_now_epoch    DOUBLE PRECISION;
            v_iat          DOUBLE PRECISION;
            v_nbf          DOUBLE PRECISION;
            v_exp          DOUBLE PRECISION;
            v_sub_uuid     UUID;
            v_jti_uuid     UUID;
            v_aud_ok       BOOLEAN := false;
            i              INTEGER;
        BEGIN
            IF p_token IS NULL OR length(p_token) < 20 THEN
                RETURN NULL;
            END IF;

            v_parts := string_to_array(p_token, '.');
            IF array_length(v_parts, 1) <> 3 THEN
                RETURN NULL;
            END IF;

            v_hdr_bytes := public.internal_base64url_decode(v_parts[1]);
            v_pay_bytes := public.internal_base64url_decode(v_parts[2]);
            v_sig_bytes := public.internal_base64url_decode(v_parts[3]);
            IF v_hdr_bytes IS NULL OR v_pay_bytes IS NULL OR v_sig_bytes IS NULL THEN
                RETURN NULL;
            END IF;

            BEGIN
                v_hdr := convert_from(v_hdr_bytes, 'UTF8')::jsonb;
                v_payload := convert_from(v_pay_bytes, 'UTF8')::jsonb;
            EXCEPTION
                WHEN OTHERS THEN
                    RETURN NULL;
            END;

            IF jsonb_typeof(v_hdr) <> 'object' OR jsonb_typeof(v_payload) <> 'object' THEN
                RETURN NULL;
            END IF;

            -- Strict HS256 + typ='JWT' + non-empty kid enforcement
            IF (v_hdr->>'alg') IS DISTINCT FROM 'HS256'
               OR (v_hdr->>'typ') IS DISTINCT FROM 'JWT' THEN
                RETURN NULL;
            END IF;

            v_kid := NULLIF(btrim(COALESCE(v_hdr->>'kid', '')), '');
            IF v_kid IS NULL THEN
                RETURN NULL;
            END IF;

            SELECT k.secret_bytes, k.expected_issuer, k.expected_audience
              INTO v_secret, v_key_iss, v_key_aud
              FROM public.internal_security_keys k
             WHERE k.kid = v_kid
               AND k.purpose = p_purpose
               AND k.status IN ('ACTIVE', 'VERIFY_ONLY')
               AND (k.expires_at IS NULL OR k.expires_at > statement_timestamp());

            IF NOT FOUND OR v_secret IS NULL THEN
                RETURN NULL;
            END IF;

            v_expected_sig := public.hmac(
                convert_to(v_parts[1] || '.' || v_parts[2], 'UTF8'),
                v_secret,
                'sha256'
            );

            IF octet_length(v_expected_sig) <> 32 OR octet_length(v_sig_bytes) <> 32 THEN
                RETURN NULL;
            END IF;
            FOR i IN 0..31 LOOP
                v_diff := v_diff | (get_byte(v_expected_sig, i) # get_byte(v_sig_bytes, i));
            END LOOP;
            IF v_diff <> 0 THEN
                RETURN NULL;
            END IF;

            -- Issuer & Audience validation
            IF (v_payload->>'iss') IS DISTINCT FROM v_key_iss THEN
                RETURN NULL;
            END IF;

            IF jsonb_typeof(v_payload->'aud') = 'string' THEN
                v_aud_ok := ((v_payload->>'aud') = COALESCE(p_expected_aud, v_key_aud));
            ELSIF jsonb_typeof(v_payload->'aud') = 'array' THEN
                v_aud_ok := (v_payload->'aud') ? COALESCE(p_expected_aud, v_key_aud);
            ELSE
                v_aud_ok := false;
            END IF;
            IF NOT v_aud_ok THEN
                RETURN NULL;
            END IF;

            -- Token type validation
            IF (v_payload->>'token_type') IS DISTINCT FROM p_expected_token_type THEN
                RETURN NULL;
            END IF;

            -- Subject and JTI UUID validation
            BEGIN
                v_sub_uuid := (v_payload->>'sub')::uuid;
                v_jti_uuid := (v_payload->>'jti')::uuid;
            EXCEPTION
                WHEN OTHERS THEN
                    RETURN NULL;
            END;
            IF v_sub_uuid IS NULL
               OR v_jti_uuid IS NULL
               OR v_sub_uuid = '00000000-0000-0000-0000-000000000000'::uuid
               OR v_jti_uuid = '00000000-0000-0000-0000-000000000000'::uuid THEN
                RETURN NULL;
            END IF;

            -- Timestamp claims (iat, nbf, exp) + skew policy
            IF jsonb_typeof(v_payload->'iat') <> 'number'
               OR jsonb_typeof(v_payload->'nbf') <> 'number'
               OR jsonb_typeof(v_payload->'exp') <> 'number' THEN
                RETURN NULL;
            END IF;

            BEGIN
                v_iat := (v_payload->>'iat')::double precision;
                v_nbf := (v_payload->>'nbf')::double precision;
                v_exp := (v_payload->>'exp')::double precision;
            EXCEPTION
                WHEN OTHERS THEN
                    RETURN NULL;
            END;

            IF v_iat > v_exp OR (v_exp - v_iat) > p_max_ttl_seconds THEN
                RETURN NULL;
            END IF;

            v_now_epoch := extract(epoch FROM statement_timestamp());
            IF v_iat > (v_now_epoch + p_skew_seconds) THEN
                RETURN NULL;
            END IF;
            IF (v_now_epoch + p_skew_seconds) < v_nbf THEN
                RETURN NULL;
            END IF;
            IF (v_now_epoch - p_skew_seconds) >= v_exp THEN
                RETURN NULL;
            END IF;

            RETURN v_payload;
        END;
        $$;
        """,
        """
        -- Access JWT verifier (30s skew, checks JTI revocation table)
        CREATE OR REPLACE FUNCTION public.internal_verify_jwt_hs256(p_jwt_token TEXT)
        RETURNS JSONB
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_payload JSONB;
            v_jti     UUID;
        BEGIN
            v_payload := public.internal_verify_signed_hs256_token(
                p_jwt_token,
                'jwt_signing',
                NULL,
                'access',
                30,
                14400
            );
            IF v_payload IS NULL THEN
                RETURN NULL;
            END IF;
            v_jti := (v_payload->>'jti')::uuid;
            IF EXISTS (SELECT 1 FROM public.revoked_jwt_tokens r WHERE r.jti = v_jti) THEN
                RETURN NULL;
            END IF;
            RETURN v_payload;
        END;
        $$;
        """,
        """
        -- Platform assertion verifier (<=60s TTL, 5s skew, scope-bound, single-use nonce, active PLATFORM_ADMIN)
        CREATE OR REPLACE FUNCTION public.internal_verify_platform_assertion(
            p_assertion TEXT,
            p_required_scope TEXT
        )
        RETURNS UUID
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_payload  JSONB;
            v_admin_id UUID;
            v_nonce    UUID;
            v_exp      TIMESTAMPTZ;
            v_active   BOOLEAN;
            v_role     TEXT;
            v_inst     UUID;
        BEGIN
            v_payload := public.internal_verify_signed_hs256_token(
                p_assertion,
                'platform_assertion',
                NULL,
                'platform_assertion',
                5,
                60
            );
            IF v_payload IS NULL THEN
                RAISE EXCEPTION 'Invalid or expired platform authorization assertion'
                    USING ERRCODE = '28000';
            END IF;

            IF (v_payload->>'role') IS DISTINCT FROM 'PLATFORM_ADMIN'
               OR (v_payload->>'scope') IS DISTINCT FROM p_required_scope THEN
                RAISE EXCEPTION 'Platform assertion scope or role mismatch (expected scope %)', p_required_scope
                    USING ERRCODE = '42501';
            END IF;

            v_admin_id := (v_payload->>'sub')::uuid;
            v_nonce := (v_payload->>'jti')::uuid;
            v_exp := to_timestamp((v_payload->>'exp')::double precision);

            SELECT u.role, u.institution_id, u.is_active
              INTO v_role, v_inst, v_active
              FROM public.users u
             WHERE u.id = v_admin_id;

            IF NOT FOUND OR NOT v_active OR v_role <> 'PLATFORM_ADMIN' OR v_inst IS NOT NULL THEN
                RAISE EXCEPTION 'Assertion subject % is not an active PLATFORM_ADMIN', v_admin_id
                    USING ERRCODE = '42501';
            END IF;

            -- Enforce single-use replay protection via primary key insert
            BEGIN
                INSERT INTO public.internal_assertion_nonces (nonce, scope, actor_user_id, expires_at)
                VALUES (v_nonce, p_required_scope, v_admin_id, v_exp);
            EXCEPTION
                WHEN unique_violation THEN
                    RAISE EXCEPTION 'Platform assertion nonce replay rejected'
                        USING ERRCODE = '42501';
            END;

            RETURN v_admin_id;
        END;
        $$;
        """,

        """
        -- Tenant runtime context binder (landgov_app ONLY; top-level TX PK lock + SKIP LOCKED cleanup)
        CREATE OR REPLACE FUNCTION public.app_bind_tenant_context_from_jwt(p_jwt_token TEXT)
        RETURNS TABLE(institution_id UUID, actor_user_id UUID, actor_role VARCHAR)
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_payload  JSONB;
            v_user_id  UUID;
            v_jti      UUID;
            v_exp      TIMESTAMPTZ;
            v_inst_id  UUID;
            v_role     VARCHAR(32);
            v_active   BOOLEAN;
            v_must_chg BOOLEAN;
            v_txid     xid8;
        BEGIN
            IF session_user NOT IN ('landgov_app', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user % for tenant context bind', session_user
                    USING ERRCODE = '42501';
            END IF;

            v_payload := public.internal_verify_jwt_hs256(p_jwt_token);
            IF v_payload IS NULL THEN
                RAISE EXCEPTION 'Invalid, expired, or revoked authentication JWT'
                    USING ERRCODE = '28000';
            END IF;

            v_user_id := (v_payload->>'sub')::uuid;
            v_jti := (v_payload->>'jti')::uuid;
            v_exp := to_timestamp((v_payload->>'exp')::double precision);

            SELECT u.institution_id, u.role, u.is_active, u.must_change_password
              INTO v_inst_id, v_role, v_active, v_must_chg
              FROM public.users u
             WHERE u.id = v_user_id;

            IF NOT FOUND OR NOT v_active THEN
                RAISE EXCEPTION 'User account not found or deactivated'
                    USING ERRCODE = '28000';
            END IF;
            IF v_must_chg THEN
                RAISE EXCEPTION 'Password change required before binding tenant context'
                    USING ERRCODE = '42501';
            END IF;
            IF v_role = 'PLATFORM_ADMIN' OR v_inst_id IS NULL THEN
                RAISE EXCEPTION 'PLATFORM_ADMIN or un-attributed user cannot bind tenant context'
                    USING ERRCODE = '42501';
            END IF;

            v_txid := pg_current_xact_id();
            IF EXISTS (SELECT 1 FROM public.internal_tx_tenant_contexts c WHERE c.txid = v_txid) THEN
                RAISE EXCEPTION 'Tenant context already bound for this transaction; identity switching prohibited'
                    USING ERRCODE = '42501';
            END IF;

            DELETE FROM public.internal_tx_tenant_contexts
             WHERE txid IN (
                 SELECT c.txid
                   FROM public.internal_tx_tenant_contexts c
                  WHERE (c.backend_pid = pg_backend_pid() AND c.txid <> v_txid)
                     OR c.txid < pg_snapshot_xmin(pg_current_snapshot())
                  ORDER BY c.txid
                  LIMIT 100
                  FOR UPDATE SKIP LOCKED
             );

            INSERT INTO public.internal_tx_tenant_contexts (
                txid, backend_pid, xact_start_at, actor_user_id, institution_id, actor_role, token_jti, expires_at
            )
            VALUES (
                v_txid, pg_backend_pid(), transaction_timestamp(), v_user_id, v_inst_id, v_role, v_jti, v_exp
            );

            RETURN QUERY SELECT v_inst_id, v_user_id, v_role;
        END;
        $$;
        """,
        """
        -- Fail-closed GUC-free RLS helpers
        CREATE OR REPLACE FUNCTION public.current_verified_institution_id()
        RETURNS UUID
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT c.institution_id
              FROM public.internal_tx_tenant_contexts c
             WHERE c.txid = pg_current_xact_id_if_assigned()
               AND c.backend_pid = pg_backend_pid()
               AND c.xact_start_at = transaction_timestamp()
               AND c.expires_at > statement_timestamp()
             LIMIT 1;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.current_verified_actor_user_id()
        RETURNS UUID
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT c.actor_user_id
              FROM public.internal_tx_tenant_contexts c
             WHERE c.txid = pg_current_xact_id_if_assigned()
               AND c.backend_pid = pg_backend_pid()
               AND c.xact_start_at = transaction_timestamp()
               AND c.expires_at > statement_timestamp()
             LIMIT 1;
        $$;
        """,
        """
        -- Auth resolvers (landgov_auth ONLY)
        CREATE OR REPLACE FUNCTION public.app_auth_resolve_user_from_jwt(p_jwt_token TEXT)
        RETURNS TABLE(
            id UUID,
            institution_id UUID,
            role VARCHAR,
            is_active BOOLEAN,
            must_change_password BOOLEAN
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_payload JSONB;
            v_user_id UUID;
        BEGIN
            IF session_user NOT IN ('landgov_auth', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user % for app_auth_resolve_user_from_jwt', session_user
                    USING ERRCODE = '42501';
            END IF;
            v_payload := public.internal_verify_jwt_hs256(p_jwt_token);
            IF v_payload IS NULL THEN
                RETURN;
            END IF;
            v_user_id := (v_payload->>'sub')::uuid;
            RETURN QUERY
            SELECT u.id, u.institution_id, u.role, u.is_active, u.must_change_password
              FROM public.users u
             WHERE u.id = v_user_id;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.app_auth_resolve_platform_admin_from_jwt(p_jwt_token TEXT)
        RETURNS TABLE(
            id UUID,
            role VARCHAR,
            is_active BOOLEAN,
            must_change_password BOOLEAN
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_payload JSONB;
            v_user_id UUID;
        BEGIN
            IF session_user NOT IN ('landgov_auth', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user % for app_auth_resolve_platform_admin_from_jwt', session_user
                    USING ERRCODE = '42501';
            END IF;
            v_payload := public.internal_verify_jwt_hs256(p_jwt_token);
            IF v_payload IS NULL THEN
                RETURN;
            END IF;
            v_user_id := (v_payload->>'sub')::uuid;
            RETURN QUERY
            SELECT u.id, u.role, u.is_active, u.must_change_password
              FROM public.users u
             WHERE u.id = v_user_id
               AND u.role = 'PLATFORM_ADMIN'
               AND u.institution_id IS NULL
               AND u.is_active = true;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.app_auth_resolve_login(p_identifier TEXT)
        RETURNS TABLE(
            id UUID,
            institution_id UUID,
            role VARCHAR,
            hashed_password VARCHAR,
            is_active BOOLEAN,
            must_change_password BOOLEAN
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_ident TEXT;
        BEGIN
            IF session_user NOT IN ('landgov_auth', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user % for app_auth_resolve_login', session_user
                    USING ERRCODE = '42501';
            END IF;
            v_ident := lower(btrim(COALESCE(p_identifier, '')));
            IF v_ident = '' THEN
                RETURN;
            END IF;
            RETURN QUERY
            SELECT u.id, u.institution_id, u.role, u.hashed_password, u.is_active, u.must_change_password
              FROM public.users u
             WHERE lower(u.username) = v_ident
                OR lower(u.email) = v_ident
             LIMIT 1;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.app_auth_rotate_password_from_jwt(
            p_jwt_token TEXT,
            p_new_hashed_password TEXT,
            p_ip_address INET DEFAULT NULL,
            p_user_agent TEXT DEFAULT NULL
        )
        RETURNS UUID
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_payload JSONB;
            v_user_id UUID;
            v_jti     UUID;
            v_exp     TIMESTAMPTZ;
            v_inst_id UUID;
            v_active  BOOLEAN;
        BEGIN
            IF session_user NOT IN ('landgov_auth', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user % for password rotation', session_user
                    USING ERRCODE = '42501';
            END IF;
            v_payload := public.internal_verify_jwt_hs256(p_jwt_token);
            IF v_payload IS NULL THEN
                RAISE EXCEPTION 'Invalid or revoked JWT for password change' USING ERRCODE = '28000';
            END IF;
            v_user_id := (v_payload->>'sub')::uuid;
            v_jti := (v_payload->>'jti')::uuid;
            v_exp := to_timestamp((v_payload->>'exp')::double precision);

            SELECT u.institution_id, u.is_active INTO v_inst_id, v_active
              FROM public.users u WHERE u.id = v_user_id;
            IF NOT FOUND OR NOT v_active THEN
                RAISE EXCEPTION 'User not found or deactivated' USING ERRCODE = '28000';
            END IF;

            UPDATE public.users
               SET hashed_password = p_new_hashed_password,
                   must_change_password = false
             WHERE id = v_user_id;

            INSERT INTO public.revoked_jwt_tokens (jti, expires_at, reason)
            VALUES (v_jti, v_exp, 'PASSWORD_ROTATED')
            ON CONFLICT (jti) DO NOTHING;

            INSERT INTO public.audit_logs (
                id, institution_id, actor_user_id, action, target_entity, target_entity_id,
                ip_address, user_agent, payload_after
            )
            VALUES (
                gen_random_uuid(), v_inst_id, v_user_id, 'AUTH_PASSWORD_CHANGED', 'users', v_user_id,
                p_ip_address, left(p_user_agent, 255), jsonb_build_object('must_change_password', false)
            );
            RETURN v_user_id;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.app_auth_revoke_jwt(
            p_jwt_token TEXT,
            p_reason TEXT DEFAULT 'LOGOUT',
            p_ip_address INET DEFAULT NULL,
            p_user_agent TEXT DEFAULT NULL
        )
        RETURNS UUID
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_payload JSONB;
            v_jti     UUID;
            v_user_id UUID;
            v_exp     TIMESTAMPTZ;
            v_inst_id UUID;
        BEGIN
            IF session_user NOT IN ('landgov_auth', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user % for JWT revocation', session_user
                    USING ERRCODE = '42501';
            END IF;
            v_payload := public.internal_verify_signed_hs256_token(
                p_jwt_token, 'jwt_signing', NULL, 'access', 30, 14400
            );
            IF v_payload IS NULL THEN
                RAISE EXCEPTION 'Invalid JWT for revocation' USING ERRCODE = '28000';
            END IF;
            v_jti := (v_payload->>'jti')::uuid;
            v_user_id := (v_payload->>'sub')::uuid;
            v_exp := to_timestamp((v_payload->>'exp')::double precision);

            SELECT institution_id INTO v_inst_id FROM public.users WHERE id = v_user_id;

            INSERT INTO public.revoked_jwt_tokens (jti, expires_at, reason)
            VALUES (v_jti, v_exp, left(COALESCE(NULLIF(btrim(p_reason), ''), 'LOGOUT'), 64))
            ON CONFLICT (jti) DO NOTHING;

            INSERT INTO public.audit_logs (
                id, institution_id, actor_user_id, action, target_entity, target_entity_id,
                ip_address, user_agent, payload_after
            )
            VALUES (
                gen_random_uuid(), v_inst_id, v_user_id, 'AUTH_TOKEN_REVOKED', 'users', v_user_id,
                p_ip_address, left(p_user_agent, 255),
                jsonb_build_object('jti', v_jti::text, 'reason', left(COALESCE(p_reason, 'LOGOUT'), 64))
            );
            RETURN v_jti;
        END;
        $$;
        """,

        """
        -- System / Auth security audit writer (landgov_auth & landgov_migrator ONLY)
        CREATE OR REPLACE FUNCTION public.app_system_write_security_audit(
            p_action TEXT,
            p_target_entity TEXT,
            p_target_entity_id UUID,
            p_institution_id UUID DEFAULT NULL,
            p_actor_user_id UUID DEFAULT NULL,
            p_ip_address INET DEFAULT NULL,
            p_user_agent TEXT DEFAULT NULL,
            p_payload_after JSONB DEFAULT NULL
        )
        RETURNS UUID
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_id UUID := gen_random_uuid();
        BEGIN
            IF session_user = 'landgov_auth' THEN
                IF p_action NOT IN ('AUTH_LOGIN_SUCCESS', 'AUTH_LOGIN_FAILED', 'AUTH_RATE_LIMITED', 'AUTH_TOKEN_REJECTED') THEN
                    RAISE EXCEPTION 'Action % not permitted for landgov_auth', p_action USING ERRCODE = '42501';
                END IF;
            ELSIF session_user = 'landgov_migrator' THEN
                IF p_action NOT LIKE 'SYSTEM_%' THEN
                    RAISE EXCEPTION 'Action % requires SYSTEM_ prefix for landgov_migrator', p_action USING ERRCODE = '42501';
                END IF;
            ELSE
                RAISE EXCEPTION 'Unauthorized session_user % for app_system_write_security_audit', session_user
                    USING ERRCODE = '42501';
            END IF;

            INSERT INTO public.audit_logs (
                id, institution_id, actor_user_id, action, target_entity, target_entity_id,
                ip_address, user_agent, payload_after
            )
            VALUES (
                v_id, p_institution_id, p_actor_user_id, left(p_action, 64), left(p_target_entity, 64),
                p_target_entity_id, p_ip_address, left(p_user_agent, 255), p_payload_after
            );
            RETURN v_id;
        END;
        $$;
        """,
        """
        -- Platform Admin operations (landgov_platform ONLY, bound by signed assertion + single-use nonce)
        CREATE OR REPLACE FUNCTION public.app_platform_upsert_global_document_source(
            p_platform_assertion TEXT,
            p_source_id UUID,
            p_source_name TEXT,
            p_source_type TEXT,
            p_organization_name TEXT,
            p_portal_url TEXT DEFAULT NULL,
            p_license_type TEXT DEFAULT 'GODL_INDIA',
            p_is_active BOOLEAN DEFAULT true,
            p_ip_address INET DEFAULT NULL,
            p_user_agent TEXT DEFAULT NULL
        )
        RETURNS UUID
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_admin_id UUID;
            v_id       UUID := COALESCE(p_source_id, gen_random_uuid());
        BEGIN
            IF session_user NOT IN ('landgov_platform', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user %', session_user USING ERRCODE = '42501';
            END IF;
            v_admin_id := public.internal_verify_platform_assertion(p_platform_assertion, 'GLOBAL_CATALOG_WRITE');

            INSERT INTO public.document_sources (
                id, institution_id, is_global_catalog, source_name, source_type,
                organization_name, portal_url, license_type, is_active
            )
            VALUES (
                v_id, NULL, true, p_source_name, p_source_type,
                p_organization_name, p_portal_url, COALESCE(p_license_type, 'GODL_INDIA'), COALESCE(p_is_active, true)
            )
            ON CONFLICT (id) DO UPDATE
               SET source_name = EXCLUDED.source_name,
                   source_type = EXCLUDED.source_type,
                   organization_name = EXCLUDED.organization_name,
                   portal_url = EXCLUDED.portal_url,
                   license_type = EXCLUDED.license_type,
                   is_active = EXCLUDED.is_active,
                   is_global_catalog = true,
                   institution_id = NULL
             WHERE public.document_sources.is_global_catalog = true;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Target document_source % is private and cannot be converted to global catalog', v_id
                    USING ERRCODE = '42501';
            END IF;

            INSERT INTO public.audit_logs (
                id, institution_id, actor_user_id, action, target_entity, target_entity_id,
                ip_address, user_agent, payload_after
            )
            VALUES (
                gen_random_uuid(), NULL, v_admin_id, 'GLOBAL_CATALOG_UPSERTED', 'document_sources', v_id,
                p_ip_address, left(p_user_agent, 255),
                jsonb_build_object('source_name', p_source_name, 'is_global_catalog', true)
            );
            RETURN v_id;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.app_platform_provision_institution_admin(
            p_platform_assertion TEXT,
            p_institution_id UUID,
            p_username TEXT,
            p_email TEXT,
            p_hashed_password TEXT,
            p_full_name TEXT,
            p_department TEXT DEFAULT NULL,
            p_ip_address INET DEFAULT NULL,
            p_user_agent TEXT DEFAULT NULL
        )
        RETURNS UUID
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_admin_id UUID;
            v_new_id   UUID := gen_random_uuid();
            v_active   BOOLEAN;
        BEGIN
            IF session_user NOT IN ('landgov_platform', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user %', session_user USING ERRCODE = '42501';
            END IF;
            v_admin_id := public.internal_verify_platform_assertion(p_platform_assertion, 'INSTITUTION_ADMIN_PROVISION');

            SELECT i.is_active INTO v_active FROM public.institutions i WHERE i.id = p_institution_id;
            IF NOT FOUND OR NOT v_active THEN
                RAISE EXCEPTION 'Target institution % not found or inactive', p_institution_id
                    USING ERRCODE = '23503';
            END IF;

            INSERT INTO public.users (
                id, institution_id, username, email, hashed_password, full_name,
                role, department, is_active, must_change_password
            )
            VALUES (
                v_new_id, p_institution_id, p_username, p_email, p_hashed_password, p_full_name,
                'ADMIN', p_department, true, true
            );

            INSERT INTO public.audit_logs (
                id, institution_id, actor_user_id, action, target_entity, target_entity_id,
                ip_address, user_agent, payload_after
            )
            VALUES (
                gen_random_uuid(), p_institution_id, v_admin_id, 'INSTITUTION_ADMIN_PROVISIONED', 'users', v_new_id,
                p_ip_address, left(p_user_agent, 255),
                jsonb_build_object('username', p_username, 'role', 'ADMIN', 'must_change_password', true)
            );
            RETURN v_new_id;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.app_platform_write_audit_log(
            p_platform_assertion TEXT,
            p_action TEXT,
            p_target_entity TEXT,
            p_target_entity_id UUID,
            p_target_institution_id UUID DEFAULT NULL,
            p_ip_address INET DEFAULT NULL,
            p_user_agent TEXT DEFAULT NULL,
            p_payload_before JSONB DEFAULT NULL,
            p_payload_after JSONB DEFAULT NULL
        )
        RETURNS UUID
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_admin_id UUID;
            v_audit_id UUID := gen_random_uuid();
        BEGIN
            IF session_user NOT IN ('landgov_platform', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user %', session_user USING ERRCODE = '42501';
            END IF;
            v_admin_id := public.internal_verify_platform_assertion(p_platform_assertion, 'PLATFORM_AUDIT_WRITE');

            IF p_action NOT IN (
                'INSTITUTION_CREATED', 'INSTITUTION_UPDATED', 'INSTITUTION_STATUS_CHANGED',
                'GLOBAL_CATALOG_UPSERTED', 'INSTITUTION_ADMIN_PROVISIONED'
            ) OR p_target_entity NOT IN ('institutions', 'document_sources', 'users') THEN
                RAISE EXCEPTION 'Disallowed platform audit action/entity (%, %)', p_action, p_target_entity
                    USING ERRCODE = '42501';
            END IF;

            INSERT INTO public.audit_logs (
                id, institution_id, actor_user_id, action, target_entity, target_entity_id,
                ip_address, user_agent, payload_before, payload_after
            )
            VALUES (
                v_audit_id, p_target_institution_id, v_admin_id, p_action, p_target_entity,
                p_target_entity_id, p_ip_address, left(p_user_agent, 255), p_payload_before, p_payload_after
            );
            RETURN v_audit_id;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.app_platform_list_audit_logs(
            p_platform_assertion TEXT,
            p_limit INTEGER DEFAULT 50,
            p_offset INTEGER DEFAULT 0
        )
        RETURNS TABLE(
            id UUID,
            institution_id UUID,
            actor_user_id UUID,
            action VARCHAR,
            target_entity VARCHAR,
            target_entity_id UUID,
            created_at TIMESTAMPTZ
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_limit INTEGER := LEAST(GREATEST(COALESCE(p_limit, 50), 1), 200);
            v_offset INTEGER := GREATEST(COALESCE(p_offset, 0), 0);
        BEGIN
            IF session_user NOT IN ('landgov_platform', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user %', session_user USING ERRCODE = '42501';
            END IF;
            PERFORM public.internal_verify_platform_assertion(p_platform_assertion, 'PLATFORM_AUDIT_READ');

            RETURN QUERY
            SELECT a.id, a.institution_id, a.actor_user_id, a.action, a.target_entity, a.target_entity_id, a.created_at
              FROM public.audit_logs a
             WHERE a.target_entity IN ('institutions', 'document_sources')
                OR a.action IN (
                    'INSTITUTION_CREATED', 'INSTITUTION_UPDATED', 'INSTITUTION_STATUS_CHANGED',
                    'GLOBAL_CATALOG_UPSERTED', 'INSTITUTION_ADMIN_PROVISIONED'
                )
             ORDER BY a.created_at DESC
             LIMIT v_limit OFFSET v_offset;
        END;
        $$;
        """,
        """
        -- Restricted stale-context cleanup function (landgov_maintenance & landgov_migrator ONLY)
        CREATE OR REPLACE FUNCTION public.app_maintenance_cleanup_stale_tx_contexts(
            p_batch_limit INTEGER DEFAULT 1000
        )
        RETURNS TABLE(
            deleted_tx_contexts BIGINT,
            deleted_revoked_jtis BIGINT,
            deleted_expired_nonces BIGINT
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_limit   INTEGER := LEAST(GREATEST(COALESCE(p_batch_limit, 1000), 1), 10000);
            v_tx_del  BIGINT := 0;
            v_jti_del BIGINT := 0;
            v_non_del BIGINT := 0;
        BEGIN
            IF session_user NOT IN ('landgov_maintenance', 'landgov_migrator') THEN
                RAISE EXCEPTION 'Unauthorized session_user % for maintenance cleanup', session_user
                    USING ERRCODE = '42501';
            END IF;

            DELETE FROM public.internal_tx_tenant_contexts
             WHERE txid IN (
                 SELECT c.txid
                   FROM public.internal_tx_tenant_contexts c
                  WHERE c.txid < pg_snapshot_xmin(pg_current_snapshot())
                  ORDER BY c.txid
                  LIMIT v_limit
                  FOR UPDATE SKIP LOCKED
             );
            GET DIAGNOSTICS v_tx_del = ROW_COUNT;

            DELETE FROM public.revoked_jwt_tokens
             WHERE jti IN (
                 SELECT r.jti
                   FROM public.revoked_jwt_tokens r
                  WHERE r.expires_at < statement_timestamp() - interval '1 hour'
                  LIMIT v_limit
                  FOR UPDATE SKIP LOCKED
             );
            GET DIAGNOSTICS v_jti_del = ROW_COUNT;

            DELETE FROM public.internal_assertion_nonces
             WHERE nonce IN (
                 SELECT n.nonce
                   FROM public.internal_assertion_nonces n
                  WHERE n.expires_at < statement_timestamp() - interval '1 hour'
                  LIMIT v_limit
                  FOR UPDATE SKIP LOCKED
             );
            GET DIAGNOSTICS v_non_del = ROW_COUNT;

            RETURN QUERY SELECT v_tx_del, v_jti_del, v_non_del;
        END;
        $$;
        """,
    ):
        op.execute(_stmt)

    # ------------------------------------------------------------------
    # 6. SECURITY DEFINER Triggers on `audit_logs` & `documents`
    # ------------------------------------------------------------------
    for _stmt in (
        """
        CREATE OR REPLACE FUNCTION public.audit_log_validate_and_bind_actor()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_inst  UUID;
            v_actor UUID;
            v_role  TEXT;
        BEGIN
            IF current_user <> 'landgov_migrator' THEN
                RAISE EXCEPTION 'Audit trigger must execute as security definer owner'
                    USING ERRCODE = '42501';
            END IF;

            IF session_user = 'landgov_app' THEN
                SELECT c.institution_id, c.actor_user_id, c.actor_role
                  INTO v_inst, v_actor, v_role
                  FROM public.internal_tx_tenant_contexts c
                 WHERE c.txid = pg_current_xact_id_if_assigned()
                   AND c.backend_pid = pg_backend_pid()
                   AND c.xact_start_at = transaction_timestamp()
                   AND c.expires_at > statement_timestamp();

                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Tenant audit write rejected: missing or expired transaction context'
                        USING ERRCODE = '28000';
                END IF;
                IF v_role = 'PLATFORM_ADMIN' THEN
                    RAISE EXCEPTION 'PLATFORM_ADMIN cannot emit tenant audit records'
                        USING ERRCODE = '42501';
                END IF;
                IF NEW.actor_user_id IS NULL OR NEW.actor_user_id <> v_actor THEN
                    RAISE EXCEPTION 'Forged audit actor_user_id: expected %, got %', v_actor, NEW.actor_user_id
                        USING ERRCODE = '42501';
                END IF;
                IF NEW.institution_id IS NULL OR NEW.institution_id <> v_inst THEN
                    RAISE EXCEPTION 'Forged audit institution_id: expected %, got %', v_inst, NEW.institution_id
                        USING ERRCODE = '42501';
                END IF;
                IF NEW.action LIKE 'SYSTEM_%' OR NEW.action LIKE 'AUTH_%' OR NEW.action IN (
                    'INSTITUTION_CREATED', 'INSTITUTION_UPDATED', 'INSTITUTION_STATUS_CHANGED',
                    'GLOBAL_CATALOG_UPSERTED', 'INSTITUTION_ADMIN_PROVISIONED'
                ) THEN
                    RAISE EXCEPTION 'Reserved audit action % prohibited for tenant sessions', NEW.action
                        USING ERRCODE = '42501';
                END IF;
                RETURN NEW;

            ELSIF session_user = 'landgov_auth' THEN
                IF NEW.action NOT IN (
                    'AUTH_LOGIN_SUCCESS', 'AUTH_LOGIN_FAILED', 'AUTH_RATE_LIMITED',
                    'AUTH_TOKEN_REJECTED', 'AUTH_PASSWORD_CHANGED', 'AUTH_TOKEN_REVOKED'
                ) THEN
                    RAISE EXCEPTION 'Unauthorized audit action % for landgov_auth', NEW.action
                        USING ERRCODE = '42501';
                END IF;

            ELSIF session_user = 'landgov_platform' THEN
                IF NEW.actor_user_id IS NULL THEN
                    RAISE EXCEPTION 'Platform audit write requires verified actor_user_id'
                        USING ERRCODE = '42501';
                END IF;
                PERFORM 1 FROM public.users u
                 WHERE u.id = NEW.actor_user_id AND u.role = 'PLATFORM_ADMIN' AND u.is_active = true;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Platform audit actor % is not an active PLATFORM_ADMIN', NEW.actor_user_id
                        USING ERRCODE = '42501';
                END IF;
                IF NEW.action NOT IN (
                    'INSTITUTION_CREATED', 'INSTITUTION_UPDATED', 'INSTITUTION_STATUS_CHANGED',
                    'GLOBAL_CATALOG_UPSERTED', 'INSTITUTION_ADMIN_PROVISIONED'
                ) OR NEW.target_entity NOT IN ('institutions', 'document_sources', 'users') THEN
                    RAISE EXCEPTION 'Unauthorized platform audit action/entity (%, %)', NEW.action, NEW.target_entity
                        USING ERRCODE = '42501';
                END IF;

            ELSIF session_user = 'landgov_migrator' THEN
                IF NEW.action NOT LIKE 'SYSTEM_%' THEN
                    RAISE EXCEPTION 'Unauthorized direct audit action % for landgov_migrator', NEW.action
                        USING ERRCODE = '42501';
                END IF;

            ELSE
                RAISE EXCEPTION 'Unauthorized session_user % for audit_logs insert', session_user
                    USING ERRCODE = '42501';
            END IF;

            IF NEW.institution_id IS NOT NULL THEN
                PERFORM 1 FROM public.institutions i WHERE i.id = NEW.institution_id;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Audit institution_id % does not exist', NEW.institution_id
                        USING ERRCODE = '23503';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.prevent_audit_log_mutation()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            -- Permit ONLY PostgreSQL internal ON DELETE SET NULL cascade when a parent users row is deleted
            IF TG_OP = 'UPDATE'
               AND pg_trigger_depth() > 0
               AND OLD.actor_user_id IS NOT NULL
               AND NEW.actor_user_id IS NULL
               AND NEW.id = OLD.id
               AND NEW.institution_id IS NOT DISTINCT FROM OLD.institution_id
               AND NEW.action = OLD.action
               AND NEW.target_entity = OLD.target_entity
               AND NEW.target_entity_id = OLD.target_entity_id
               AND NEW.ip_address IS NOT DISTINCT FROM OLD.ip_address
               AND NEW.user_agent IS NOT DISTINCT FROM OLD.user_agent
               AND NEW.payload_before::text IS NOT DISTINCT FROM OLD.payload_before::text
               AND NEW.payload_after::text IS NOT DISTINCT FROM OLD.payload_after::text
               AND NEW.created_at = OLD.created_at
               AND NOT EXISTS (SELECT 1 FROM public.users u WHERE u.id = OLD.actor_user_id) THEN
                RETURN NEW;
            END IF;

            RAISE EXCEPTION 'audit_logs records are append-only and immutable'
                USING ERRCODE = '23000';
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.prevent_audit_log_truncate()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs records are append-only and TRUNCATE is prohibited'
                USING ERRCODE = '23000';
        END;
        $$;
        """,
        """
        CREATE OR REPLACE FUNCTION public.documents_validate_source_scope()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_is_global BOOLEAN;
            v_src_inst  UUID;
        BEGIN
            IF NEW.source_id IS NULL THEN
                RETURN NEW;
            END IF;
            SELECT s.is_global_catalog, s.institution_id
              INTO v_is_global, v_src_inst
              FROM public.document_sources s
             WHERE s.id = NEW.source_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Referenced document_source % does not exist', NEW.source_id
                    USING ERRCODE = '23503';
            END IF;
            IF NOT v_is_global AND v_src_inst IS DISTINCT FROM NEW.institution_id THEN
                RAISE EXCEPTION 'Document cannot link private document_source from another institution'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        """,
        """
        CREATE TRIGGER trg_audit_log_validate_actor
            BEFORE INSERT ON public.audit_logs
            FOR EACH ROW
            EXECUTE FUNCTION public.audit_log_validate_and_bind_actor();
        """,
        """
        CREATE TRIGGER trg_audit_log_immutable
            BEFORE UPDATE OR DELETE ON public.audit_logs
            FOR EACH ROW
            EXECUTE FUNCTION public.prevent_audit_log_mutation();
        """,
        """
        CREATE TRIGGER trg_audit_log_no_truncate
            BEFORE TRUNCATE ON public.audit_logs
            FOR EACH STATEMENT
            EXECUTE FUNCTION public.prevent_audit_log_truncate();
        """,
        """
        CREATE TRIGGER trg_documents_validate_source_scope
            BEFORE INSERT OR UPDATE OF source_id, institution_id ON public.documents
            FOR EACH ROW
            EXECUTE FUNCTION public.documents_validate_source_scope();
        """,
    ):
        op.execute(_stmt)

    # ------------------------------------------------------------------
    # 7. Enable & FORCE ROW LEVEL SECURITY across all 30 domain + 4 internal tables
    # ------------------------------------------------------------------
    for tbl in ALL_30_DOMAIN_TABLES + INTERNAL_SECURITY_TABLES:
        op.execute(f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE public.{tbl} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY migrator_full_access_{tbl} ON public.{tbl}
                FOR ALL TO landgov_migrator
                USING (true)
                WITH CHECK (true);
            """
        )

    # Uniform tenant tables (20 tables)
    for tbl in UNIFORM_TENANT_RLS_TABLES:
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{tbl} ON public.{tbl}
                FOR ALL TO landgov_app
                USING (institution_id = public.current_verified_institution_id())
                WITH CHECK (institution_id = public.current_verified_institution_id());
            """
        )

    # Inherited documents children (5 tables) + ocr_results (grandchild)
    for tbl in DOC_INHERITED_RLS_TABLES:
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{tbl} ON public.{tbl}
                FOR ALL TO landgov_app
                USING (
                    EXISTS (
                        SELECT 1 FROM public.documents d
                        WHERE d.id = {tbl}.document_id
                          AND d.institution_id = public.current_verified_institution_id()
                    )
                )
                WITH CHECK (
                    EXISTS (
                        SELECT 1 FROM public.documents d
                        WHERE d.id = {tbl}.document_id
                          AND d.institution_id = public.current_verified_institution_id()
                    )
                );
            """
        )

    op.execute(
        """
        CREATE POLICY tenant_isolation_ocr_results ON public.ocr_results
            FOR ALL TO landgov_app
            USING (
                EXISTS (
                    SELECT 1
                      FROM public.document_pages p
                      JOIN public.documents d ON d.id = p.document_id
                     WHERE p.id = ocr_results.page_id
                       AND d.institution_id = public.current_verified_institution_id()
                )
            )
            WITH CHECK (
                EXISTS (
                    SELECT 1
                      FROM public.document_pages p
                      JOIN public.documents d ON d.id = p.document_id
                     WHERE p.id = ocr_results.page_id
                       AND d.institution_id = public.current_verified_institution_id()
                )
            );
        """
    )

    # users RLS (tenant SELECT/DML only own institution & non-PLATFORM_ADMIN)
    op.execute(
        """
        CREATE POLICY tenant_isolation_users ON public.users
            FOR ALL TO landgov_app
            USING (
                institution_id IS NOT NULL
                AND institution_id = public.current_verified_institution_id()
            )
            WITH CHECK (
                institution_id IS NOT NULL
                AND role <> 'PLATFORM_ADMIN'
                AND institution_id = public.current_verified_institution_id()
            );
        """
    )

    # institutions RLS
    for _stmt in (
        """
        CREATE POLICY tenant_select_own_institution ON public.institutions
            FOR SELECT TO landgov_app
            USING (id = public.current_verified_institution_id());
        """,
        """
        CREATE POLICY platform_manage_institutions ON public.institutions
            FOR ALL TO landgov_platform
            USING (true)
            WITH CHECK (true);
        """,
    ):
        op.execute(_stmt)

    # document_sources command-specific RLS
    for _stmt in (
        """
        CREATE POLICY doc_sources_select_tenant ON public.document_sources
            FOR SELECT TO landgov_app
            USING (
                is_global_catalog = true
                OR (institution_id IS NOT NULL AND institution_id = public.current_verified_institution_id())
            );
        """,
        """
        CREATE POLICY doc_sources_insert_tenant ON public.document_sources
            FOR INSERT TO landgov_app
            WITH CHECK (
                is_global_catalog = false
                AND institution_id IS NOT NULL
                AND institution_id = public.current_verified_institution_id()
            );
        """,
        """
        CREATE POLICY doc_sources_update_tenant ON public.document_sources
            FOR UPDATE TO landgov_app
            USING (
                is_global_catalog = false
                AND institution_id IS NOT NULL
                AND institution_id = public.current_verified_institution_id()
            )
            WITH CHECK (
                is_global_catalog = false
                AND institution_id IS NOT NULL
                AND institution_id = public.current_verified_institution_id()
            );
        """,
        """
        CREATE POLICY doc_sources_delete_tenant ON public.document_sources
            FOR DELETE TO landgov_app
            USING (
                is_global_catalog = false
                AND institution_id IS NOT NULL
                AND institution_id = public.current_verified_institution_id()
            );
        """,
        """
        CREATE POLICY doc_sources_select_platform ON public.document_sources
            FOR SELECT TO landgov_platform
            USING (is_global_catalog = true);
        """,
    ):
        op.execute(_stmt)

    # audit_logs tenant SELECT/INSERT policies (no UPDATE/DELETE for runtime roles)
    for _stmt in (
        """
        CREATE POLICY audit_logs_select_tenant ON public.audit_logs
            FOR SELECT TO landgov_app
            USING (
                institution_id IS NOT NULL
                AND institution_id = public.current_verified_institution_id()
            );
        """,
        """
        CREATE POLICY audit_logs_insert_tenant ON public.audit_logs
            FOR INSERT TO landgov_app
            WITH CHECK (
                institution_id IS NOT NULL
                AND actor_user_id IS NOT NULL
                AND institution_id = public.current_verified_institution_id()
                AND actor_user_id = public.current_verified_actor_user_id()
            );
        """,
    ):
        op.execute(_stmt)

    # ------------------------------------------------------------------
    # 8. Explicit Role-Specific Table, Sequence & Function Grants/Revocations
    # ------------------------------------------------------------------
    for _stmt in (
        # Revoke everything from PUBLIC on all tables and sequences first
        "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, landgov_auth, landgov_platform, landgov_maintenance;",
        "REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, landgov_auth, landgov_platform, landgov_maintenance;",
        # Protect internal security tables and alembic_version from ALL non-migrator roles
        """
        REVOKE ALL ON TABLE
            public.internal_tx_tenant_contexts,
            public.internal_security_keys,
            public.revoked_jwt_tokens,
            public.internal_assertion_nonces,
            public.alembic_version
            FROM PUBLIC, landgov_app, landgov_auth, landgov_platform, landgov_maintenance;
        """,
        "GRANT ALL ON TABLE public.alembic_version TO landgov_migrator;",
        # Grant domain DML explicitly to landgov_app (never internal tables, never alembic_version)
        """
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
            public.users,
            public.document_sources,
            public.documents,
            public.document_files,
            public.document_pages,
            public.ocr_results,
            public.extracted_fields,
            public.review_records,
            public.verified_fields,
            public.document_versions,
            public.document_tags,
            public.processing_jobs,
            public.properties,
            public.property_identifiers,
            public.property_lineage_transitions,
            public.legal_instruments,
            public.instrument_properties,
            public.property_schedules,
            public.canonical_parties,
            public.canonical_party_merges,
            public.instrument_parties,
            public.recorded_transactions,
            public.lineage_relationships,
            public.encumbrance_records,
            public.encumbrance_properties,
            public.reconciliation_records,
            public.title_examination_reports,
            public.ec_certificate_ingestions
            TO landgov_app;
        """,
        # institutions: landgov_app gets SELECT own only; landgov_platform gets SELECT/INSERT/UPDATE (no DELETE)
        "REVOKE ALL ON TABLE public.institutions FROM landgov_app;",
        "GRANT SELECT ON TABLE public.institutions TO landgov_app;",
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.institutions TO landgov_platform;",
        # document_sources: landgov_platform gets SELECT global only (writes via SECURITY DEFINER function)
        "GRANT SELECT ON TABLE public.document_sources TO landgov_platform;",
        # audit_logs: landgov_app gets SELECT + INSERT only (NO UPDATE/DELETE/TRUNCATE)
        "REVOKE ALL ON TABLE public.audit_logs FROM landgov_app;",
        "GRANT SELECT, INSERT ON TABLE public.audit_logs TO landgov_app;",
        # Sequences: runtime tenant gets USAGE, SELECT on public sequences (if any exist)
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO landgov_app;",
        # Functions: revoke ALL from PUBLIC and all runtime roles, then grant explicitly
        """
        REVOKE ALL ON FUNCTION
            public.internal_base64url_decode(TEXT),
            public.internal_verify_signed_hs256_token(TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER),
            public.internal_verify_jwt_hs256(TEXT),
            public.internal_verify_platform_assertion(TEXT, TEXT),
            public.app_bind_tenant_context_from_jwt(TEXT),
            public.current_verified_institution_id(),
            public.current_verified_actor_user_id(),
            public.app_auth_resolve_user_from_jwt(TEXT),
            public.app_auth_resolve_platform_admin_from_jwt(TEXT),
            public.app_auth_resolve_login(TEXT),
            public.app_auth_rotate_password_from_jwt(TEXT, TEXT, INET, TEXT),
            public.app_auth_revoke_jwt(TEXT, TEXT, INET, TEXT),
            public.app_system_write_security_audit(TEXT, TEXT, UUID, UUID, UUID, INET, TEXT, JSONB),
            public.app_platform_upsert_global_document_source(TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, BOOLEAN, INET, TEXT),
            public.app_platform_provision_institution_admin(TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, INET, TEXT),
            public.app_platform_write_audit_log(TEXT, TEXT, TEXT, UUID, UUID, INET, TEXT, JSONB, JSONB),
            public.app_platform_list_audit_logs(TEXT, INTEGER, INTEGER),
            public.app_maintenance_cleanup_stale_tx_contexts(INTEGER),
            public.audit_log_validate_and_bind_actor(),
            public.prevent_audit_log_mutation(),
            public.prevent_audit_log_truncate(),
            public.documents_validate_source_scope()
            FROM PUBLIC, landgov_app, landgov_auth, landgov_platform, landgov_maintenance;
        """,
        # Explicit per-role EXECUTE grants
        """
        GRANT EXECUTE ON FUNCTION
            public.app_bind_tenant_context_from_jwt(TEXT),
            public.current_verified_institution_id(),
            public.current_verified_actor_user_id()
            TO landgov_app;
        """,
        """
        GRANT EXECUTE ON FUNCTION
            public.app_auth_resolve_user_from_jwt(TEXT),
            public.app_auth_resolve_platform_admin_from_jwt(TEXT),
            public.app_auth_resolve_login(TEXT),
            public.app_auth_rotate_password_from_jwt(TEXT, TEXT, INET, TEXT),
            public.app_auth_revoke_jwt(TEXT, TEXT, INET, TEXT),
            public.app_system_write_security_audit(TEXT, TEXT, UUID, UUID, UUID, INET, TEXT, JSONB)
            TO landgov_auth;
        """,
        """
        GRANT EXECUTE ON FUNCTION
            public.app_platform_upsert_global_document_source(TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, BOOLEAN, INET, TEXT),
            public.app_platform_provision_institution_admin(TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, INET, TEXT),
            public.app_platform_write_audit_log(TEXT, TEXT, TEXT, UUID, UUID, INET, TEXT, JSONB, JSONB),
            public.app_platform_list_audit_logs(TEXT, INTEGER, INTEGER)
            TO landgov_platform;
        """,
        """
        GRANT EXECUTE ON FUNCTION
            public.app_maintenance_cleanup_stale_tx_contexts(INTEGER)
            TO landgov_maintenance, landgov_migrator;
        """,
        """
        GRANT EXECUTE ON FUNCTION
            public.app_system_write_security_audit(TEXT, TEXT, UUID, UUID, UUID, INET, TEXT, JSONB)
            TO landgov_migrator;
        """,
    ):
        op.execute(_stmt)


def downgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Disable & drop all RLS policies
    # ------------------------------------------------------------------
    op.execute("DROP POLICY IF EXISTS audit_logs_insert_tenant ON public.audit_logs;")
    op.execute("DROP POLICY IF EXISTS audit_logs_select_tenant ON public.audit_logs;")
    op.execute("DROP POLICY IF EXISTS doc_sources_select_platform ON public.document_sources;")
    op.execute("DROP POLICY IF EXISTS doc_sources_delete_tenant ON public.document_sources;")
    op.execute("DROP POLICY IF EXISTS doc_sources_update_tenant ON public.document_sources;")
    op.execute("DROP POLICY IF EXISTS doc_sources_insert_tenant ON public.document_sources;")
    op.execute("DROP POLICY IF EXISTS doc_sources_select_tenant ON public.document_sources;")
    op.execute("DROP POLICY IF EXISTS platform_manage_institutions ON public.institutions;")
    op.execute("DROP POLICY IF EXISTS tenant_select_own_institution ON public.institutions;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_users ON public.users;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_ocr_results ON public.ocr_results;")

    for tbl in DOC_INHERITED_RLS_TABLES + UNIFORM_TENANT_RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON public.{tbl};")

    for tbl in ALL_30_DOMAIN_TABLES + INTERNAL_SECURITY_TABLES:
        op.execute(f"DROP POLICY IF EXISTS migrator_full_access_{tbl} ON public.{tbl};")
        op.execute(f"ALTER TABLE public.{tbl} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE public.{tbl} DISABLE ROW LEVEL SECURITY;")

    # ------------------------------------------------------------------
    # 2. Drop triggers and functions
    # ------------------------------------------------------------------
    op.execute("DROP TRIGGER IF EXISTS trg_documents_validate_source_scope ON public.documents;")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_log_no_truncate ON public.audit_logs;")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_log_immutable ON public.audit_logs;")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_log_validate_actor ON public.audit_logs;")

    op.execute(
        """
        DROP FUNCTION IF EXISTS
            public.documents_validate_source_scope(),
            public.prevent_audit_log_truncate(),
            public.prevent_audit_log_mutation(),
            public.audit_log_validate_and_bind_actor(),
            public.app_maintenance_cleanup_stale_tx_contexts(INTEGER),
            public.app_platform_list_audit_logs(TEXT, INTEGER, INTEGER),
            public.app_platform_write_audit_log(TEXT, TEXT, TEXT, UUID, UUID, INET, TEXT, JSONB, JSONB),
            public.app_platform_provision_institution_admin(TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, INET, TEXT),
            public.app_platform_upsert_global_document_source(TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, BOOLEAN, INET, TEXT),
            public.app_system_write_security_audit(TEXT, TEXT, UUID, UUID, UUID, INET, TEXT, JSONB),
            public.app_auth_revoke_jwt(TEXT, TEXT, INET, TEXT),
            public.app_auth_rotate_password_from_jwt(TEXT, TEXT, INET, TEXT),
            public.app_auth_resolve_login(TEXT),
            public.app_auth_resolve_platform_admin_from_jwt(TEXT),
            public.app_auth_resolve_user_from_jwt(TEXT),
            public.current_verified_actor_user_id(),
            public.current_verified_institution_id(),
            public.app_bind_tenant_context_from_jwt(TEXT),
            public.internal_verify_platform_assertion(TEXT, TEXT),
            public.internal_verify_jwt_hs256(TEXT),
            public.internal_verify_signed_hs256_token(TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER),
            public.internal_base64url_decode(TEXT);
        """
    )

    # ------------------------------------------------------------------
    # 3. Restore original business-key constraints & drop scoped/EC uniques
    # ------------------------------------------------------------------
    op.execute("DROP INDEX IF EXISTS public.idx_audit_logs_institution_created;")
    op.drop_constraint(
        "uq_ec_ingestions_inst_idemp_key", "ec_certificate_ingestions", type_="unique"
    )
    op.drop_constraint(
        "uq_ec_ingestions_inst_prop_doc", "ec_certificate_ingestions", type_="unique"
    )

    op.drop_constraint(
        "uq_title_reports_inst_ref_no", "title_examination_reports", type_="unique"
    )
    op.create_unique_constraint(
        "title_examination_reports_report_reference_no_key",
        "title_examination_reports",
        ["report_reference_no"],
    )
    op.drop_constraint(
        "uq_legal_instruments_inst_doc_sro", "legal_instruments", type_="unique"
    )
    op.create_unique_constraint(
        "uq_legal_instruments_doc_sro",
        "legal_instruments",
        ["document_number", "sro_name", "execution_date"],
    )
    op.drop_constraint("uq_properties_inst_parcel_id", "properties", type_="unique")
    op.create_unique_constraint(
        "properties_normalized_parcel_id_key", "properties", ["normalized_parcel_id"]
    )
    op.drop_constraint("uq_documents_inst_sha256", "documents", type_="unique")
    op.create_unique_constraint("documents_sha256_hash_key", "documents", ["sha256_hash"])
    op.drop_constraint("uq_documents_inst_file_number", "documents", type_="unique")
    op.create_unique_constraint("documents_file_number_key", "documents", ["file_number"])

    # ------------------------------------------------------------------
    # 4. Restore original single-column FKs
    # ------------------------------------------------------------------
    op.drop_constraint(
        "fk_ec_ingestions_inst_user", "ec_certificate_ingestions", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_ec_ingestions_inst_doc", "ec_certificate_ingestions", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_ec_ingestions_inst_prop", "ec_certificate_ingestions", type_="foreignkey"
    )

    op.drop_constraint(
        "fk_title_reports_inst_approver",
        "title_examination_reports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "title_examination_reports_approved_by_user_id_fkey",
        "title_examination_reports",
        "users",
        ["approved_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_title_reports_inst_preparer",
        "title_examination_reports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "title_examination_reports_prepared_by_user_id_fkey",
        "title_examination_reports",
        "users",
        ["prepared_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_title_reports_inst_prop",
        "title_examination_reports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "title_examination_reports_property_id_fkey",
        "title_examination_reports",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_recon_records_inst_resolver", "reconciliation_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "reconciliation_records_resolved_by_user_id_fkey",
        "reconciliation_records",
        "users",
        ["resolved_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_recon_records_inst_doc", "reconciliation_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "reconciliation_records_revenue_document_id_fkey",
        "reconciliation_records",
        "documents",
        ["revenue_document_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_recon_records_inst_li", "reconciliation_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "reconciliation_records_legal_instrument_id_fkey",
        "reconciliation_records",
        "legal_instruments",
        ["legal_instrument_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_recon_records_inst_prop", "reconciliation_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "reconciliation_records_property_id_fkey",
        "reconciliation_records",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_enc_props_inst_rel_tx", "encumbrance_properties", type_="foreignkey"
    )
    op.create_foreign_key(
        "encumbrance_properties_release_transaction_id_fkey",
        "encumbrance_properties",
        "recorded_transactions",
        ["release_transaction_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_enc_props_inst_prop", "encumbrance_properties", type_="foreignkey"
    )
    op.create_foreign_key(
        "encumbrance_properties_property_id_fkey",
        "encumbrance_properties",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_enc_props_inst_enc", "encumbrance_properties", type_="foreignkey"
    )
    op.create_foreign_key(
        "encumbrance_properties_encumbrance_record_id_fkey",
        "encumbrance_properties",
        "encumbrance_records",
        ["encumbrance_record_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "fk_enc_records_inst_disch_tx", "encumbrance_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "encumbrance_records_discharge_transaction_id_fkey",
        "encumbrance_records",
        "recorded_transactions",
        ["discharge_transaction_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_enc_records_inst_orig_tx", "encumbrance_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "encumbrance_records_originating_transaction_id_fkey",
        "encumbrance_records",
        "recorded_transactions",
        ["originating_transaction_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_enc_records_inst_ec_doc", "encumbrance_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "encumbrance_records_ec_source_document_id_fkey",
        "encumbrance_records",
        "documents",
        ["ec_source_document_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_enc_records_inst_prop", "encumbrance_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "encumbrance_records_property_id_fkey",
        "encumbrance_records",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_lineage_rel_inst_reviewer", "lineage_relationships", type_="foreignkey"
    )
    op.create_foreign_key(
        "lineage_relationships_reviewer_user_id_fkey",
        "lineage_relationships",
        "users",
        ["reviewer_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_lineage_rel_inst_tx", "lineage_relationships", type_="foreignkey"
    )
    op.create_foreign_key(
        "lineage_relationships_transaction_id_fkey",
        "lineage_relationships",
        "recorded_transactions",
        ["transaction_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_lineage_rel_inst_tgt_party", "lineage_relationships", type_="foreignkey"
    )
    op.create_foreign_key(
        "lineage_relationships_target_party_id_fkey",
        "lineage_relationships",
        "instrument_parties",
        ["target_party_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_lineage_rel_inst_src_party", "lineage_relationships", type_="foreignkey"
    )
    op.create_foreign_key(
        "lineage_relationships_source_party_id_fkey",
        "lineage_relationships",
        "instrument_parties",
        ["source_party_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_lineage_rel_inst_prop", "lineage_relationships", type_="foreignkey"
    )
    op.create_foreign_key(
        "lineage_relationships_property_id_fkey",
        "lineage_relationships",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_recorded_tx_inst_prop", "recorded_transactions", type_="foreignkey"
    )
    op.create_foreign_key(
        "recorded_transactions_property_id_fkey",
        "recorded_transactions",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_recorded_tx_inst_li", "recorded_transactions", type_="foreignkey"
    )
    op.create_foreign_key(
        "recorded_transactions_legal_instrument_id_fkey",
        "recorded_transactions",
        "legal_instruments",
        ["legal_instrument_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_inst_parties_inst_reviewer", "instrument_parties", type_="foreignkey"
    )
    op.create_foreign_key(
        "instrument_parties_canonical_reviewed_by_user_id_fkey",
        "instrument_parties",
        "users",
        ["canonical_reviewed_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_inst_parties_inst_cp", "instrument_parties", type_="foreignkey"
    )
    op.create_foreign_key(
        "instrument_parties_canonical_party_id_fkey",
        "instrument_parties",
        "canonical_parties",
        ["canonical_party_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_inst_parties_inst_li", "instrument_parties", type_="foreignkey"
    )
    op.create_foreign_key(
        "instrument_parties_legal_instrument_id_fkey",
        "instrument_parties",
        "legal_instruments",
        ["legal_instrument_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "fk_cp_merges_inst_approver", "canonical_party_merges", type_="foreignkey"
    )
    op.create_foreign_key(
        "canonical_party_merges_approved_by_user_id_fkey",
        "canonical_party_merges",
        "users",
        ["approved_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_cp_merges_inst_proposer", "canonical_party_merges", type_="foreignkey"
    )
    op.create_foreign_key(
        "canonical_party_merges_proposed_by_user_id_fkey",
        "canonical_party_merges",
        "users",
        ["proposed_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_cp_merges_inst_absorbed", "canonical_party_merges", type_="foreignkey"
    )
    op.create_foreign_key(
        "canonical_party_merges_absorbed_party_id_fkey",
        "canonical_party_merges",
        "canonical_parties",
        ["absorbed_party_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_cp_merges_inst_survivor", "canonical_party_merges", type_="foreignkey"
    )
    op.create_foreign_key(
        "canonical_party_merges_surviving_party_id_fkey",
        "canonical_party_merges",
        "canonical_parties",
        ["surviving_party_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_prop_schedules_inst_prop", "property_schedules", type_="foreignkey"
    )
    op.create_foreign_key(
        "property_schedules_property_id_fkey",
        "property_schedules",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_prop_schedules_inst_li", "property_schedules", type_="foreignkey"
    )
    op.create_foreign_key(
        "property_schedules_legal_instrument_id_fkey",
        "property_schedules",
        "legal_instruments",
        ["legal_instrument_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "fk_inst_props_inst_prop", "instrument_properties", type_="foreignkey"
    )
    op.create_foreign_key(
        "instrument_properties_property_id_fkey",
        "instrument_properties",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_inst_props_inst_li", "instrument_properties", type_="foreignkey"
    )
    op.create_foreign_key(
        "instrument_properties_legal_instrument_id_fkey",
        "instrument_properties",
        "legal_instruments",
        ["legal_instrument_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "fk_legal_instruments_inst_prop", "legal_instruments", type_="foreignkey"
    )
    op.create_foreign_key(
        "legal_instruments_property_id_fkey",
        "legal_instruments",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_legal_instruments_inst_doc", "legal_instruments", type_="foreignkey"
    )
    op.create_foreign_key(
        "legal_instruments_document_id_fkey",
        "legal_instruments",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_prop_lineage_inst_doc",
        "property_lineage_transitions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "property_lineage_transitions_source_document_id_fkey",
        "property_lineage_transitions",
        "documents",
        ["source_document_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_prop_lineage_inst_child",
        "property_lineage_transitions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "property_lineage_transitions_child_property_id_fkey",
        "property_lineage_transitions",
        "properties",
        ["child_property_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_prop_lineage_inst_parent",
        "property_lineage_transitions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "property_lineage_transitions_parent_property_id_fkey",
        "property_lineage_transitions",
        "properties",
        ["parent_property_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_prop_identifiers_inst_doc", "property_identifiers", type_="foreignkey"
    )
    op.create_foreign_key(
        "property_identifiers_source_document_id_fkey",
        "property_identifiers",
        "documents",
        ["source_document_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_prop_identifiers_inst_prop", "property_identifiers", type_="foreignkey"
    )
    op.create_foreign_key(
        "property_identifiers_property_id_fkey",
        "property_identifiers",
        "properties",
        ["property_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("fk_properties_inst_parent", "properties", type_="foreignkey")
    op.create_foreign_key(
        "properties_parent_property_id_fkey",
        "properties",
        "properties",
        ["parent_property_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.drop_constraint("fk_document_tags_inst_creator", "document_tags", type_="foreignkey")
    op.create_foreign_key(
        "document_tags_created_by_user_id_fkey",
        "document_tags",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("fk_document_tags_inst_doc", "document_tags", type_="foreignkey")
    op.create_foreign_key(
        "document_tags_document_id_fkey",
        "document_tags",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "fk_document_versions_inst_creator", "document_versions", type_="foreignkey"
    )
    op.create_foreign_key(
        "document_versions_created_by_user_id_fkey",
        "document_versions",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_document_versions_inst_doc", "document_versions", type_="foreignkey"
    )
    op.create_foreign_key(
        "document_versions_document_id_fkey",
        "document_versions",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "fk_review_records_inst_reviewer", "review_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "review_records_reviewer_user_id_fkey",
        "review_records",
        "users",
        ["reviewer_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_review_records_inst_doc", "review_records", type_="foreignkey"
    )
    op.create_foreign_key(
        "review_records_document_id_fkey",
        "review_records",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("fk_documents_inst_uploader", "documents", type_="foreignkey")
    op.create_foreign_key(
        "documents_uploaded_by_user_id_fkey",
        "documents",
        "users",
        ["uploaded_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "fk_verified_fields_doc_extracted", "verified_fields", type_="foreignkey"
    )
    op.create_foreign_key(
        "verified_fields_extracted_field_id_fkey",
        "verified_fields",
        "extracted_fields",
        ["extracted_field_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_verified_fields_doc_review", "verified_fields", type_="foreignkey"
    )
    op.create_foreign_key(
        "verified_fields_review_record_id_fkey",
        "verified_fields",
        "review_records",
        ["review_record_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "fk_extracted_fields_doc_page", "extracted_fields", type_="foreignkey"
    )
    op.create_foreign_key(
        "extracted_fields_page_id_fkey",
        "extracted_fields",
        "document_pages",
        ["page_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # ------------------------------------------------------------------
    # 5. Drop composite UNIQUE targets, institution FKs, CHECKs, NOT NULLs
    # ------------------------------------------------------------------
    for name, table_name in reversed(
        [
            ("uq_users_inst_id", "users"),
            ("uq_documents_inst_id", "documents"),
            ("uq_review_records_inst_id", "review_records"),
            ("uq_review_records_doc_id", "review_records"),
            ("uq_document_pages_doc_id", "document_pages"),
            ("uq_extracted_fields_doc_id", "extracted_fields"),
            ("uq_properties_inst_id", "properties"),
            ("uq_legal_instruments_inst_id", "legal_instruments"),
            ("uq_canonical_parties_inst_id", "canonical_parties"),
            ("uq_instrument_parties_inst_id", "instrument_parties"),
            ("uq_recorded_transactions_inst_id", "recorded_transactions"),
            ("uq_encumbrance_records_inst_id", "encumbrance_records"),
        ]
    ):
        op.drop_constraint(name, table_name, type_="unique")

    for tbl in reversed(INSTITUTION_FK_TABLES):
        op.drop_constraint(f"fk_{tbl}_institution_id", tbl, type_="foreignkey")

    op.drop_constraint(
        "ck_document_sources_catalog_isolation", "document_sources", type_="check"
    )
    op.drop_constraint("ck_users_role_institution_invariant", "users", type_="check")

    for tbl in reversed(STRICT_NOT_NULL_EXISTING_TABLES):
        op.alter_column(tbl, "institution_id", nullable=True)
