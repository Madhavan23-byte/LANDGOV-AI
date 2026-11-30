"""phase_5_allow_unmatched_ec_originating_tx

Revision ID: b72e189a421f
Revises: e8a931c4b270
Create Date: 2026-11-30 12:00:00.000000

Phase 5: Make encumbrance_records.originating_transaction_id nullable
to support unmatched EC entries where originating deed is not yet ingested.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b72e189a421f'
down_revision: Union[str, None] = 'e8a931c4b270'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('encumbrance_records', 'originating_transaction_id', nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM encumbrance_records WHERE originating_transaction_id IS NULL;")
    op.alter_column('encumbrance_records', 'originating_transaction_id', nullable=False)
