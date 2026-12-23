"""equis_lookups — what EQUIS answered for a document number (title, department, versions, dates), one row per number

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-23

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("equis_lookups",
    sa.Column("doc_number", sa.String(length=100), nullable=False),
    sa.Column("state", sa.String(length=11), nullable=False),
    sa.Column("facts", sa.JSON(none_as_null=True), nullable=True),
    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("failure", sa.String(length=100), nullable=True),
    sa.CheckConstraint("state IN ('found', 'not_found', 'unavailable')", name=op.f("ck_equis_lookups_state")),
    sa.PrimaryKeyConstraint("doc_number", name=op.f("pk_equis_lookups"))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("equis_lookups")
