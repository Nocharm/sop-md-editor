"""ai_calls — one line per call to the company AI model (counts and codes only, no text)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-22

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("ai_calls",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("login_id", sa.String(length=100), nullable=False),
    sa.Column("feature", sa.String(length=30), nullable=False),
    sa.Column("model", sa.String(length=200), nullable=False),
    sa.Column("prompt_tokens", sa.Integer(), nullable=True),
    sa.Column("completion_tokens", sa.Integer(), nullable=True),
    sa.Column("duration_ms", sa.Integer(), nullable=False),
    sa.Column("code", sa.String(length=30), nullable=False),
    sa.Column("pieces", sa.Integer(), nullable=False),
    sa.Column("failed", sa.JSON(), nullable=True),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_calls"))
    )
    op.create_index("ix_ai_calls_created_at", "ai_calls", ["created_at"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_ai_calls_created_at", table_name="ai_calls")
    op.drop_table("ai_calls")
