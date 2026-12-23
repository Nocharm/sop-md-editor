"""usage_days — how often a person used each feature on a day (no document, no text), one row per day, person and feature

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-24

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("usage_days",
    sa.Column("day", sa.Date(), nullable=False),
    sa.Column("login_id", sa.String(length=100), nullable=False),
    sa.Column("feature", sa.String(length=20), nullable=False),
    sa.Column("uses", sa.Integer(), nullable=False),
    sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("day", "login_id", "feature", name=op.f("pk_usage_days"))
    )


def downgrade() -> None:
    """Downgrade schema.

    잃는 것: 지금까지 센 사용량 모두. 다시 올리면 빈 표에서 새로 센다 — 지난 날의 수는 되살릴 길이 없다.
    """
    op.drop_table("usage_days")
