"""app_versions — when each version first started on this server, one row per version

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-29

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0023"
down_revision: str | Sequence[str] | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("app_versions",
    sa.Column("version", sa.String(length=20), nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("version", name=op.f("pk_app_versions"))
    )


def downgrade() -> None:
    """Downgrade schema.

    잃는 것: 버전마다 이 서버에 올라온 날. 다시 올리면 그때 버전부터 새로 남는다.
    """
    op.drop_table("app_versions")
