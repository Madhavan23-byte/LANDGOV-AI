"""reconcile_phase_1_2_integrity_enhancements

Revision ID: e8a931c4b270
Revises: c569cd023521
Create Date: 2026-11-30 01:38:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e8a931c4b270'
down_revision: Union[str, None] = 'c569cd023521'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # -------------------------------------------------------------------------
    # 1. property_lineage_transitions: Cadastral splits, mergers & resurveys
    # -------------------------------------------------------------------------
    op.create_table(
        'property_lineage_transitions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('parent_property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('child_property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('transition_type', sa.String(length=50), nullable=False),
        sa.Column('effective_date', sa.Date(), nullable=True),
        sa.Column('order_reference_number', sa.String(length=100), nullable=True),
        sa.Column('source_document_id', sa.Uuid(), sa.ForeignKey('documents.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.UniqueConstraint('parent_property_id', 'child_property_id', 'transition_type', name='uq_prop_lineage_transition'),
        sa.CheckConstraint('parent_property_id != child_property_id', name='ck_lineage_no_self_parent'),
    )
    op.create_index('idx_lineage_trans_parent', 'property_lineage_transitions', ['parent_property_id'])
    op.create_index('idx_lineage_trans_child', 'property_lineage_transitions', ['child_property_id'])

    # -------------------------------------------------------------------------
    # 2. instrument_parties: Canonical match provenance, confidence & approval
    # -------------------------------------------------------------------------
    op.add_column('instrument_parties', sa.Column('canonical_match_status', sa.String(length=30), server_default='UNLINKED', nullable=False))
    op.add_column('instrument_parties', sa.Column('canonical_match_basis', sa.String(length=100), nullable=True))
    op.add_column('instrument_parties', sa.Column('canonical_confidence_score', sa.Numeric(precision=3, scale=2), nullable=True))
    op.add_column('instrument_parties', sa.Column('canonical_reviewed_by_user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True))
    op.add_column('instrument_parties', sa.Column('canonical_reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('instrument_parties', sa.Column('canonical_review_notes', sa.Text(), nullable=True))
    op.create_check_constraint(
        'ck_party_canonical_confidence',
        'instrument_parties',
        'canonical_confidence_score IS NULL OR (canonical_confidence_score >= 0.0 AND canonical_confidence_score <= 1.0)',
    )
    op.create_index('idx_instrument_parties_canonical_match', 'instrument_parties', ['canonical_party_id', 'canonical_match_status'])

    # -------------------------------------------------------------------------
    # 3. canonical_party_merges: Identity merger audit & human authorization
    # -------------------------------------------------------------------------
    op.create_table(
        'canonical_party_merges',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('surviving_party_id', sa.Uuid(), sa.ForeignKey('canonical_parties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('absorbed_party_id', sa.Uuid(), sa.ForeignKey('canonical_parties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('merger_reason', sa.Text(), nullable=False),
        sa.Column('evidence_summary', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=30), server_default='PROPOSED', nullable=False),
        sa.Column('proposed_by_user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_by_user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('surviving_party_id != absorbed_party_id', name='ck_party_merge_distinct'),
    )
    op.create_index('idx_party_merge_parties', 'canonical_party_merges', ['surviving_party_id', 'absorbed_party_id'])
    op.create_index('idx_party_merge_status', 'canonical_party_merges', ['status'])

    # -------------------------------------------------------------------------
    # 4. encumbrance_records: Nullable property_id & Financial consistency checks
    # -------------------------------------------------------------------------
    op.alter_column('encumbrance_records', 'property_id', nullable=True)
    op.create_check_constraint(
        'ck_ec_amounts_positive',
        'encumbrance_records',
        '(released_amount IS NULL OR released_amount >= 0) AND (remaining_amount IS NULL OR remaining_amount >= 0)',
    )
    op.create_check_constraint(
        'ck_ec_released_le_total',
        'encumbrance_records',
        'released_amount IS NULL OR encumbered_amount IS NULL OR released_amount <= encumbered_amount',
    )
    op.create_check_constraint(
        'ck_ec_amount_balance',
        'encumbrance_records',
        'encumbered_amount IS NULL OR released_amount IS NULL OR remaining_amount IS NULL OR (encumbered_amount = released_amount + remaining_amount)',
    )

    # -------------------------------------------------------------------------
    # 5. encumbrance_properties: Multi-property mortgages & parcel release tracking
    # -------------------------------------------------------------------------
    op.create_table(
        'encumbrance_properties',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('encumbrance_record_id', sa.Uuid(), sa.ForeignKey('encumbrance_records.id', ondelete='CASCADE'), nullable=False),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('parcel_charge_status', sa.String(length=30), server_default='ENCUMBERED', nullable=False),
        sa.Column('allocated_amount', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('release_transaction_id', sa.Uuid(), sa.ForeignKey('recorded_transactions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('release_date', sa.Date(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.UniqueConstraint('encumbrance_record_id', 'property_id', name='uq_encumbrance_properties_enc_prop'),
        sa.CheckConstraint('allocated_amount IS NULL OR allocated_amount >= 0', name='ck_enc_prop_allocated_amount'),
    )
    op.create_index('idx_enc_prop_encumbrance', 'encumbrance_properties', ['encumbrance_record_id'])
    op.create_index('idx_enc_prop_property', 'encumbrance_properties', ['property_id'])
    op.create_index('idx_enc_prop_status', 'encumbrance_properties', ['property_id', 'parcel_charge_status'])

    # -------------------------------------------------------------------------
    # 6. lineage_relationships: RESTRICT property_id & edge concurrency constraint
    # -------------------------------------------------------------------------
    op.drop_constraint('lineage_relationships_property_id_fkey', 'lineage_relationships', type_='foreignkey')
    op.create_foreign_key(
        'lineage_relationships_property_id_fkey',
        'lineage_relationships',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='RESTRICT',
    )
    op.create_unique_constraint(
        'uq_lineage_rel_edge',
        'lineage_relationships',
        ['property_id', 'source_party_id', 'target_party_id', 'transaction_id', 'relationship_type', 'interpretation_branch_id'],
    )


def downgrade() -> None:
    # 6. Revert lineage_relationships
    op.drop_constraint('uq_lineage_rel_edge', 'lineage_relationships', type_='unique')
    op.drop_constraint('lineage_relationships_property_id_fkey', 'lineage_relationships', type_='foreignkey')
    op.create_foreign_key(
        'lineage_relationships_property_id_fkey',
        'lineage_relationships',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='CASCADE',
    )

    # 4. Revert encumbrance_records & 5. encumbrance_properties
    op.drop_constraint('ck_ec_amount_balance', 'encumbrance_records', type_='check')
    op.drop_constraint('ck_ec_released_le_total', 'encumbrance_records', type_='check')
    op.drop_constraint('ck_ec_amounts_positive', 'encumbrance_records', type_='check')

    # Backfill property_id from encumbrance_properties before dropping encumbrance_properties
    op.execute("""
        UPDATE encumbrance_records er
        SET property_id = ep.property_id
        FROM encumbrance_properties ep
        WHERE er.id = ep.encumbrance_record_id AND er.property_id IS NULL;
    """)
    # Remove any unlinked multi-property encumbrances that cannot satisfy NOT NULL on downgrade
    op.execute("DELETE FROM encumbrance_records WHERE property_id IS NULL;")
    op.alter_column('encumbrance_records', 'property_id', nullable=False)

    op.drop_index('idx_enc_prop_status', table_name='encumbrance_properties')
    op.drop_index('idx_enc_prop_property', table_name='encumbrance_properties')
    op.drop_index('idx_enc_prop_encumbrance', table_name='encumbrance_properties')
    op.drop_table('encumbrance_properties')

    # 3. Drop canonical_party_merges
    op.drop_index('idx_party_merge_status', table_name='canonical_party_merges')
    op.drop_index('idx_party_merge_parties', table_name='canonical_party_merges')
    op.drop_table('canonical_party_merges')

    # 2. Revert instrument_parties
    op.drop_index('idx_instrument_parties_canonical_match', table_name='instrument_parties')
    op.drop_constraint('ck_party_canonical_confidence', 'instrument_parties', type_='check')
    op.drop_column('instrument_parties', 'canonical_review_notes')
    op.drop_column('instrument_parties', 'canonical_reviewed_at')
    op.drop_column('instrument_parties', 'canonical_reviewed_by_user_id')
    op.drop_column('instrument_parties', 'canonical_confidence_score')
    op.drop_column('instrument_parties', 'canonical_match_basis')
    op.drop_column('instrument_parties', 'canonical_match_status')

    # 1. Drop property_lineage_transitions
    op.drop_index('idx_lineage_trans_child', table_name='property_lineage_transitions')
    op.drop_index('idx_lineage_trans_parent', table_name='property_lineage_transitions')
    op.drop_table('property_lineage_transitions')
