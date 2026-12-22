"""ai_pair_checks — the result of the AI translation check, kept under the hashes of the two texts

Revision ID: 0016
Revises: 0014
Create Date: 2026-12-23

Whichever branch merges later takes the head of main as its down_revision (the Word import's 0015 is on its way).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0016"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("ai_pair_checks",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("document_id", sa.Integer(), nullable=False),
    sa.Column("en_hash", sa.String(length=64), nullable=False),
    sa.Column("ko_hash", sa.String(length=64), nullable=False),
    sa.Column("verdict", sa.String(length=10), nullable=False),
    sa.Column("en_word", sa.String(length=200), nullable=False),
    sa.Column("ko_word", sa.String(length=200), nullable=False),
    sa.Column("note_en", sa.String(length=300), nullable=False),
    sa.Column("note_ko", sa.String(length=300), nullable=False),
    sa.Column("model", sa.String(length=200), nullable=False),
    sa.Column("prompt_version", sa.Integer(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("dismissed_by", sa.String(length=100), nullable=True),
    sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("verdict IN ('ok', 'meaning', 'missing')", name=op.f("ck_ai_pair_checks_verdict")),
    sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_ai_pair_checks_document_id_documents"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_pair_checks")),
    sa.UniqueConstraint("document_id", "en_hash", "ko_hash", name=op.f("uq_ai_pair_checks_document_id"))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("ai_pair_checks")
