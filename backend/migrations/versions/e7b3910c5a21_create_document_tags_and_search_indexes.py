"""create document tags and search indexes

Revision ID: e7b3910c5a21
Revises: 26d4a09cc7d0
Create Date: 2026-11-29 18:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "e7b3910c5a21"
down_revision: Union[str, None] = "26d4a09cc7d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Enable pg_trgm extension for fast multilingual and fuzzy full-text search
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")

    # 2. Create document_tags table
    op.create_table(
        "document_tags",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("tag_name", sa.String(length=64), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "tag_name", name="uq_document_tags_doc_tag"),
    )
    op.create_index("idx_document_tags_name", "document_tags", ["tag_name"], unique=False)
    op.create_index("idx_document_tags_doc_id", "document_tags", ["document_id"], unique=False)

    # 3. Create GIN trigram indexes for high-speed multi-lingual text search across English, Tamil, Hindi
    op.execute("CREATE INDEX IF NOT EXISTS idx_ocr_results_text_trgm ON ocr_results USING gin (extracted_raw_text gin_trgm_ops);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_extracted_fields_val_trgm ON extracted_fields USING gin (raw_field_value gin_trgm_ops);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_verified_fields_val_trgm ON verified_fields USING gin (verified_value gin_trgm_ops);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_documents_filename_trgm ON documents USING gin (original_filename gin_trgm_ops);")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_documents_filename_trgm;")
    op.execute("DROP INDEX IF EXISTS idx_verified_fields_val_trgm;")
    op.execute("DROP INDEX IF EXISTS idx_extracted_fields_val_trgm;")
    op.execute("DROP INDEX IF EXISTS idx_ocr_results_text_trgm;")

    op.drop_index("idx_document_tags_doc_id", table_name="document_tags")
    op.drop_index("idx_document_tags_name", table_name="document_tags")
    op.drop_table("document_tags")
