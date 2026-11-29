"""create_module_2_title_and_lineage_tables

Revision ID: f363323f43e5
Revises: 8f2c3a1b4d5e
Create Date: 2026-11-30 01:01:17.145378

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f363323f43e5'
down_revision: Union[str, None] = '8f2c3a1b4d5e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # -------------------------------------------------------------------------
    # 1. properties
    # -------------------------------------------------------------------------
    op.create_table(
        'properties',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('state_code', sa.String(length=10), nullable=False),
        sa.Column('district_name', sa.String(length=100), nullable=False),
        sa.Column('taluk_name', sa.String(length=100), nullable=False),
        sa.Column('village_code', sa.String(length=50), nullable=False),
        sa.Column('village_name', sa.String(length=100), nullable=False),
        sa.Column('survey_number', sa.String(length=50), nullable=False),
        sa.Column('subdivision_number', sa.String(length=50), nullable=True),
        sa.Column('normalized_parcel_id', sa.String(length=120), nullable=False, unique=True),
        sa.Column('total_extent_sq_meters', sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column('current_land_use', sa.String(length=50), server_default='AGRICULTURAL', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('total_extent_sq_meters IS NULL OR total_extent_sq_meters > 0', name='ck_properties_extent_positive'),
    )
    op.create_index(
        'idx_properties_location_survey',
        'properties',
        ['state_code', 'district_name', 'taluk_name', 'village_code', 'survey_number'],
    )

    # -------------------------------------------------------------------------
    # 2. property_identifiers
    # -------------------------------------------------------------------------
    op.create_table(
        'property_identifiers',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='CASCADE'), nullable=False),
        sa.Column('identifier_type', sa.String(length=50), nullable=False),
        sa.Column('identifier_value', sa.String(length=100), nullable=False),
        sa.Column('effective_from_year', sa.Integer(), nullable=True),
        sa.Column('effective_to_year', sa.Integer(), nullable=True),
        sa.Column('source_document_id', sa.Uuid(), sa.ForeignKey('documents.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            'effective_from_year IS NULL OR effective_to_year IS NULL OR effective_from_year <= effective_to_year',
            name='ck_prop_id_years',
        ),
    )
    op.create_index(
        'idx_prop_identifiers_value',
        'property_identifiers',
        ['identifier_type', 'identifier_value'],
    )
    op.create_index(
        'idx_prop_identifiers_property_id',
        'property_identifiers',
        ['property_id'],
    )

    # -------------------------------------------------------------------------
    # 3. legal_instruments
    # -------------------------------------------------------------------------
    op.create_table(
        'legal_instruments',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('document_id', sa.Uuid(), sa.ForeignKey('documents.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('instrument_type', sa.String(length=50), nullable=False),
        sa.Column('registration_status', sa.String(length=40), server_default='REGISTERED', nullable=False),
        sa.Column('document_number', sa.String(length=100), nullable=False),
        sa.Column('book_number', sa.String(length=20), server_default='1', nullable=False),
        sa.Column('sro_name', sa.String(length=100), nullable=False),
        sa.Column('sro_code', sa.String(length=50), nullable=True),
        sa.Column('execution_date', sa.Date(), nullable=False),
        sa.Column('registration_date', sa.Date(), nullable=True),
        sa.Column('consideration_amount', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('market_value', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('stamp_duty_paid', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('recitals_summary', sa.Text(), nullable=True),
        sa.Column('is_verified', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            'registration_date IS NULL OR registration_date >= execution_date',
            name='ck_legal_instruments_dates',
        ),
        sa.CheckConstraint(
            'consideration_amount IS NULL OR consideration_amount >= 0',
            name='ck_legal_instruments_consideration',
        ),
        sa.UniqueConstraint('document_number', 'sro_name', 'execution_date', name='uq_legal_instruments_doc_sro'),
    )
    op.create_index(
        'idx_legal_instruments_property',
        'legal_instruments',
        ['property_id', 'execution_date'],
    )
    op.create_index(
        'idx_legal_instruments_document_id',
        'legal_instruments',
        ['document_id'],
    )

    # -------------------------------------------------------------------------
    # 4. instrument_parties
    # -------------------------------------------------------------------------
    op.create_table(
        'instrument_parties',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('legal_instrument_id', sa.Uuid(), sa.ForeignKey('legal_instruments.id', ondelete='CASCADE'), nullable=False),
        sa.Column('party_role', sa.String(length=50), nullable=False),
        sa.Column('party_order', sa.Integer(), server_default='1', nullable=False),
        sa.Column('full_name', sa.String(length=255), nullable=False),
        sa.Column('alias_names', sa.JSON(), server_default='[]', nullable=False),
        sa.Column('relation_type', sa.String(length=20), nullable=True),
        sa.Column('relative_name', sa.String(length=255), nullable=True),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('id_proof_type', sa.String(length=50), nullable=True),
        sa.Column('id_proof_masked', sa.String(length=100), nullable=True),
        sa.Column('is_minor', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('guardian_name', sa.String(length=255), nullable=True),
        sa.Column('share_fraction', sa.Numeric(precision=5, scale=4), server_default='1.0000', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('share_fraction > 0 AND share_fraction <= 1.0', name='ck_party_share_fraction'),
    )
    op.create_index(
        'idx_instrument_parties_role',
        'instrument_parties',
        ['legal_instrument_id', 'party_role'],
    )
    op.create_index(
        'idx_instrument_parties_name',
        'instrument_parties',
        ['full_name'],
    )

    # -------------------------------------------------------------------------
    # 5. property_schedules
    # -------------------------------------------------------------------------
    op.create_table(
        'property_schedules',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('legal_instrument_id', sa.Uuid(), sa.ForeignKey('legal_instruments.id', ondelete='CASCADE'), unique=True, nullable=False),
        sa.Column('extent_stated', sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column('unit_of_measure', sa.String(length=50), nullable=False),
        sa.Column('extent_sq_meters', sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column('north_boundary', sa.Text(), nullable=False),
        sa.Column('south_boundary', sa.Text(), nullable=False),
        sa.Column('east_boundary', sa.Text(), nullable=False),
        sa.Column('west_boundary', sa.Text(), nullable=False),
        sa.Column('linear_measurements', sa.JSON(), server_default='{}', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('extent_stated > 0 AND extent_sq_meters > 0', name='ck_schedule_extent_positive'),
    )

    # -------------------------------------------------------------------------
    # 6. recorded_transactions
    # -------------------------------------------------------------------------
    op.create_table(
        'recorded_transactions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='CASCADE'), nullable=False),
        sa.Column('legal_instrument_id', sa.Uuid(), sa.ForeignKey('legal_instruments.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('transaction_type', sa.String(length=50), nullable=False),
        sa.Column('transaction_date', sa.Date(), nullable=False),
        sa.Column('primary_executant_ids', sa.JSON(), server_default='[]', nullable=False),
        sa.Column('primary_claimant_ids', sa.JSON(), server_default='[]', nullable=False),
        sa.Column('share_affected', sa.Numeric(precision=5, scale=4), server_default='1.0000', nullable=False),
        sa.Column('consideration_amount', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('transaction_status', sa.String(length=30), server_default='EFFECTIVE', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('share_affected > 0 AND share_affected <= 1.0', name='ck_tx_share_affected'),
        sa.CheckConstraint('consideration_amount IS NULL OR consideration_amount >= 0', name='ck_tx_consideration_positive'),
    )
    op.create_index(
        'idx_recorded_tx_property_date',
        'recorded_transactions',
        ['property_id', 'transaction_date'],
    )
    op.create_index(
        'idx_recorded_tx_type',
        'recorded_transactions',
        ['transaction_type'],
    )

    # -------------------------------------------------------------------------
    # 7. lineage_relationships
    # -------------------------------------------------------------------------
    op.create_table(
        'lineage_relationships',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_party_id', sa.Uuid(), sa.ForeignKey('instrument_parties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('target_party_id', sa.Uuid(), sa.ForeignKey('instrument_parties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('transaction_id', sa.Uuid(), sa.ForeignKey('recorded_transactions.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('relationship_type', sa.String(length=50), nullable=False),
        sa.Column('hypothesis_status', sa.String(length=30), server_default='PROPOSED', nullable=False),
        sa.Column('interpretation_branch_id', sa.String(length=50), server_default='MAIN', nullable=False),
        sa.Column('confidence_score', sa.Numeric(precision=3, scale=2), server_default='1.00', nullable=False),
        sa.Column('is_gap_bridge', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('reviewer_user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('reviewer_notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('confidence_score >= 0.0 AND confidence_score <= 1.0', name='ck_rel_confidence_score'),
    )
    op.create_index(
        'idx_lineage_rel_parties',
        'lineage_relationships',
        ['source_party_id', 'target_party_id'],
    )
    op.create_index(
        'idx_lineage_rel_property_status',
        'lineage_relationships',
        ['property_id', 'hypothesis_status'],
    )
    op.create_index(
        'idx_lineage_rel_branch',
        'lineage_relationships',
        ['property_id', 'interpretation_branch_id'],
    )

    # -------------------------------------------------------------------------
    # 8. encumbrance_records
    # -------------------------------------------------------------------------
    op.create_table(
        'encumbrance_records',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='CASCADE'), nullable=False),
        sa.Column('ec_source_document_id', sa.Uuid(), sa.ForeignKey('documents.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('ec_type', sa.String(length=20), nullable=False),
        sa.Column('search_period_start', sa.Date(), nullable=False),
        sa.Column('search_period_end', sa.Date(), nullable=False),
        sa.Column('originating_transaction_id', sa.Uuid(), sa.ForeignKey('recorded_transactions.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('charge_nature', sa.String(length=50), nullable=False),
        sa.Column('charge_status', sa.String(length=30), server_default='ACTIVE', nullable=False),
        sa.Column('claimant_name', sa.String(length=255), nullable=False),
        sa.Column('encumbered_amount', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('discharge_transaction_id', sa.Uuid(), sa.ForeignKey('recorded_transactions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('discharge_date', sa.Date(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('search_period_start <= search_period_end', name='ck_ec_search_period'),
        sa.CheckConstraint('encumbered_amount IS NULL OR encumbered_amount >= 0', name='ck_ec_amount_positive'),
    )
    op.create_index(
        'idx_encumbrance_prop_status',
        'encumbrance_records',
        ['property_id', 'charge_status'],
    )
    op.create_index(
        'idx_encumbrance_period',
        'encumbrance_records',
        ['property_id', 'search_period_start', 'search_period_end'],
    )

    # -------------------------------------------------------------------------
    # 9. reconciliation_records
    # -------------------------------------------------------------------------
    op.create_table(
        'reconciliation_records',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='CASCADE'), nullable=False),
        sa.Column('reconciliation_type', sa.String(length=50), nullable=False),
        sa.Column('discrepancy_category', sa.String(length=50), nullable=False),
        sa.Column('severity', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=30), server_default='UNRESOLVED', nullable=False),
        sa.Column('legal_instrument_id', sa.Uuid(), sa.ForeignKey('legal_instruments.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('revenue_document_id', sa.Uuid(), sa.ForeignKey('documents.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('registered_value', sa.Text(), nullable=True),
        sa.Column('revenue_value', sa.Text(), nullable=True),
        sa.Column('variance_percentage', sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column('legal_implication', sa.Text(), nullable=False),
        sa.Column('explanation', sa.Text(), nullable=True),
        sa.Column('resolved_by_user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        'idx_reconciliation_prop_status',
        'reconciliation_records',
        ['property_id', 'status', 'severity'],
    )

    # -------------------------------------------------------------------------
    # 10. title_examination_reports
    # -------------------------------------------------------------------------
    op.create_table(
        'title_examination_reports',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('report_reference_no', sa.String(length=100), nullable=False, unique=True),
        sa.Column('search_period_years', sa.Integer(), server_default='30', nullable=False),
        sa.Column('search_start_date', sa.Date(), nullable=False),
        sa.Column('search_end_date', sa.Date(), nullable=False),
        sa.Column('analytical_classification', sa.String(length=60), nullable=False),
        sa.Column('title_integrity_index', sa.Integer(), nullable=False),
        sa.Column('examined_records_coverage', sa.JSON(), nullable=False),
        sa.Column('examination_limitations', sa.Text(), nullable=False),
        sa.Column('red_flags', sa.JSON(), server_default='[]', nullable=False),
        sa.Column('current_presumptive_owners', sa.JSON(), server_default='[]', nullable=False),
        sa.Column('active_encumbrances_summary', sa.JSON(), server_default='{}', nullable=False),
        sa.Column('reconciliation_summary', sa.JSON(), server_default='{}', nullable=False),
        sa.Column('statutory_disclaimers', sa.Text(), nullable=False),
        sa.Column('prepared_by_user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('approved_by_user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('title_integrity_index >= 0 AND title_integrity_index <= 100', name='ck_report_integrity_index'),
        sa.CheckConstraint('search_start_date <= search_end_date', name='ck_report_search_period'),
    )
    op.create_index(
        'idx_title_reports_property',
        'title_examination_reports',
        ['property_id', 'created_at'],
    )


def downgrade() -> None:
    # Drop tables in exact reverse dependency order
    op.drop_table('title_examination_reports')
    op.drop_table('reconciliation_records')
    op.drop_table('encumbrance_records')
    op.drop_table('lineage_relationships')
    op.drop_table('recorded_transactions')
    op.drop_table('property_schedules')
    op.drop_table('instrument_parties')
    op.drop_table('legal_instruments')
    op.drop_table('property_identifiers')
    op.drop_table('properties')
