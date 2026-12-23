"""user_preferences — what a person chose in the settings (only the chosen fields, as one JSON), one row per person

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-24

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("user_preferences",
    sa.Column("login_id", sa.String(length=100), nullable=False),
    sa.Column("chosen", sa.JSON(), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("login_id", name=op.f("pk_user_preferences"))
    )


def downgrade() -> None:
    """Downgrade schema.

    잃는 것: 사람마다 고른 설정 모두 — 다시 올리면 모두 기본값에서 시작하고, 메일을 꺼 둔 사람에게 다시 메일이 간다.
    """
    op.drop_table("user_preferences")
