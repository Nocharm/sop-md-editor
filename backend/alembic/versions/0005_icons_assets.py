"""icons · assets — icon dictionary and document image assets

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-21

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("icons",
    sa.Column("key", sa.String(length=40), nullable=False),
    sa.Column("name_ko", sa.String(length=200), nullable=False),
    sa.Column("name_en", sa.String(length=200), nullable=False),
    sa.Column("media_type", sa.String(length=30), nullable=False),
    sa.Column("image", sa.LargeBinary(), nullable=False),
    sa.Column("sha256", sa.String(length=64), nullable=False),
    sa.Column("status", sa.String(length=20), nullable=False),
    sa.Column("merged_into", sa.String(length=40), nullable=True),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("decided_by", sa.String(length=100), nullable=True),
    sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('provisional', 'official', 'merged')", name=op.f("ck_icons_status")),
    sa.ForeignKeyConstraint(["merged_into"], ["icons.key"], name=op.f("fk_icons_merged_into_icons")),
    sa.PrimaryKeyConstraint("key", name=op.f("pk_icons"))
    )
    op.create_table("assets",
    sa.Column("id", sa.String(length=10), nullable=False),
    sa.Column("document_id", sa.Integer(), nullable=False),
    sa.Column("filename", sa.String(length=255), nullable=False),
    sa.Column("media_type", sa.String(length=30), nullable=False),
    sa.Column("data", sa.LargeBinary(), nullable=False),
    sa.Column("sha256", sa.String(length=64), nullable=False),
    sa.Column("size", sa.Integer(), nullable=False),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_assets_document_id_documents"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_assets"))
    )
    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_assets_document_id"), ["document_id"], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_assets_document_id"))

    op.drop_table("assets")
    op.drop_table("icons")
