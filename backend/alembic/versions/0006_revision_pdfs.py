"""revision_pdfs — the PDF kept with a frozen revision, one per language

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-21

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("revision_pdfs",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("revision_id", sa.Integer(), nullable=False),
    sa.Column("lang", sa.String(length=2), nullable=False),
    sa.Column("data", sa.LargeBinary(), nullable=False),
    sa.Column("sha256", sa.String(length=64), nullable=False),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(["revision_id"], ["revisions.id"], name=op.f("fk_revision_pdfs_revision_id_revisions"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_revision_pdfs")),
    sa.UniqueConstraint("revision_id", "lang", name=op.f("uq_revision_pdfs_revision_id"))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("revision_pdfs")
