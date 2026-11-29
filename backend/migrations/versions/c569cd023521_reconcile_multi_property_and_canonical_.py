"""reconcile_multi_property_and_canonical_party_schema

Revision ID: c569cd023521
Revises: f363323f43e5
Create Date: 2026-11-30 01:18:29.830942

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c569cd023521'
down_revision: Union[str, None] = 'f363323f43e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # -------------------------------------------------------------------------
    # 1. canonical_parties
    # -------------------------------------------------------------------------
    op.create_table(
        'canonical_parties',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('canonical_name', sa.String(length=255), nullable=False),
        sa.Column('entity_type', sa.String(length=50), server_default='INDIVIDUAL', nullable=False),
        sa.Column('pan_masked', sa.String(length=50), nullable=True),
        sa.Column('aadhaar_masked', sa.String(length=50), nullable=True),
        sa.Column('primary_address', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        'idx_canonical_parties_name',
        'canonical_parties',
        ['canonical_name'],
    )

    # -------------------------------------------------------------------------
    # 2. instrument_properties
    # -------------------------------------------------------------------------
    op.create_table(
        'instrument_properties',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('legal_instrument_id', sa.Uuid(), sa.ForeignKey('legal_instruments.id', ondelete='CASCADE'), nullable=False),
        sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('legal_instrument_id', 'property_id', name='uq_instrument_properties_inst_prop'),
    )
    op.create_index(
        'idx_instrument_properties_pair',
        'instrument_properties',
        ['legal_instrument_id', 'property_id'],
    )

    # -------------------------------------------------------------------------
    # 3. legal_instruments: alter property_id to nullable
    # -------------------------------------------------------------------------
    op.alter_column('legal_instruments', 'property_id', nullable=True)

    # -------------------------------------------------------------------------
    # 4. property_schedules: drop single-schedule unique, add designation & property_id
    # -------------------------------------------------------------------------
    op.drop_constraint('property_schedules_legal_instrument_id_key', 'property_schedules', type_='unique')
    op.add_column('property_schedules', sa.Column('schedule_designation', sa.String(length=20), server_default='A', nullable=False))
    op.add_column('property_schedules', sa.Column('property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='SET NULL'), nullable=True))
    op.create_unique_constraint(
        'uq_schedule_instrument_designation',
        'property_schedules',
        ['legal_instrument_id', 'schedule_designation'],
    )
    op.create_index('idx_property_schedules_property_id', 'property_schedules', ['property_id'])

    # -------------------------------------------------------------------------
    # 5. instrument_parties: add canonical_party_id
    # -------------------------------------------------------------------------
    op.add_column('instrument_parties', sa.Column('canonical_party_id', sa.Uuid(), sa.ForeignKey('canonical_parties.id', ondelete='SET NULL'), nullable=True))
    op.create_index('idx_instrument_parties_canonical', 'instrument_parties', ['canonical_party_id'])

    # -------------------------------------------------------------------------
    # 6. properties: add parent_property_id
    # -------------------------------------------------------------------------
    op.add_column('properties', sa.Column('parent_property_id', sa.Uuid(), sa.ForeignKey('properties.id', ondelete='SET NULL'), nullable=True))
    op.create_index('idx_properties_parent_id', 'properties', ['parent_property_id'])

    # -------------------------------------------------------------------------
    # 7. encumbrance_records: add partial discharge amounts
    # -------------------------------------------------------------------------
    op.add_column('encumbrance_records', sa.Column('released_amount', sa.Numeric(precision=14, scale=2), nullable=True))
    op.add_column('encumbrance_records', sa.Column('remaining_amount', sa.Numeric(precision=14, scale=2), nullable=True))

    # -------------------------------------------------------------------------
    # 8. Evidence retention: Change property_id ondelete from CASCADE to RESTRICT
    # -------------------------------------------------------------------------
    # recorded_transactions
    op.drop_constraint('recorded_transactions_property_id_fkey', 'recorded_transactions', type_='foreignkey')
    op.create_foreign_key(
        'recorded_transactions_property_id_fkey',
        'recorded_transactions',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='RESTRICT',
    )
    # encumbrance_records
    op.drop_constraint('encumbrance_records_property_id_fkey', 'encumbrance_records', type_='foreignkey')
    op.create_foreign_key(
        'encumbrance_records_property_id_fkey',
        'encumbrance_records',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='RESTRICT',
    )
    # reconciliation_records
    op.drop_constraint('reconciliation_records_property_id_fkey', 'reconciliation_records', type_='foreignkey')
    op.create_foreign_key(
        'reconciliation_records_property_id_fkey',
        'reconciliation_records',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='RESTRICT',
    )


def downgrade() -> None:
    # -------------------------------------------------------------------------
    # Revert foreign key constraints back to CASCADE
    # -------------------------------------------------------------------------
    op.drop_constraint('reconciliation_records_property_id_fkey', 'reconciliation_records', type_='foreignkey')
    op.create_foreign_key(
        'reconciliation_records_property_id_fkey',
        'reconciliation_records',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='CASCADE',
    )
    op.drop_constraint('encumbrance_records_property_id_fkey', 'encumbrance_records', type_='foreignkey')
    op.create_foreign_key(
        'encumbrance_records_property_id_fkey',
        'encumbrance_records',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='CASCADE',
    )
    op.drop_constraint('recorded_transactions_property_id_fkey', 'recorded_transactions', type_='foreignkey')
    op.create_foreign_key(
        'recorded_transactions_property_id_fkey',
        'recorded_transactions',
        'properties',
        ['property_id'],
        ['id'],
        ondelete='CASCADE',
    )

    # Revert encumbrance columns
    op.drop_column('encumbrance_records', 'remaining_amount')
    op.drop_column('encumbrance_records', 'released_amount')

    # Revert properties parent_property_id
    op.drop_index('idx_properties_parent_id', table_name='properties')
    op.drop_column('properties', 'parent_property_id')

    # Revert instrument_parties canonical_party_id
    op.drop_index('idx_instrument_parties_canonical', table_name='instrument_parties')
    op.drop_column('instrument_parties', 'canonical_party_id')

    # Revert property_schedules
    op.drop_index('idx_property_schedules_property_id', table_name='property_schedules')
    op.drop_constraint('uq_schedule_instrument_designation', 'property_schedules', type_='unique')
    op.drop_column('property_schedules', 'property_id')
    op.drop_column('property_schedules', 'schedule_designation')
    op.create_unique_constraint('property_schedules_legal_instrument_id_key', 'property_schedules', ['legal_instrument_id'])

    # Revert legal_instruments.property_id to not null safely
    op.execute("""
        UPDATE legal_instruments li
        SET property_id = ip.property_id
        FROM instrument_properties ip
        WHERE li.id = ip.legal_instrument_id AND li.property_id IS NULL;
    """)
    op.execute("""
        UPDATE legal_instruments li
        SET property_id = rt.property_id
        FROM recorded_transactions rt
        WHERE li.id = rt.legal_instrument_id AND li.property_id IS NULL;
    """)
    op.execute("DELETE FROM legal_instruments WHERE property_id IS NULL;")
    op.alter_column('legal_instruments', 'property_id', nullable=False)

    # Drop instrument_properties
    op.drop_index('idx_instrument_properties_pair', table_name='instrument_properties')
    op.drop_table('instrument_properties')

    # Drop canonical_parties
    op.drop_index('idx_canonical_parties_name', table_name='canonical_parties')
    op.drop_table('canonical_parties')
