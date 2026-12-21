"""baseline — no tables yet

Revision ID: 0001
Revises:
Create Date: 2026-12-21

"""
from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema — 기준선은 표가 없다. 표는 이후 작업의 리비전이 더한다."""


def downgrade() -> None:
    """Downgrade schema."""
