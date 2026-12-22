"""batch_job_runs — sidecar run log and the "Back up now" request row

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-22

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("batch_job_runs",
    sa.Column("job", sa.String(length=40), nullable=False),
    sa.Column("outcome", sa.String(length=10), nullable=False),
    sa.Column("ran_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("detail", sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint("job", "outcome", name=op.f("pk_batch_job_runs"))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("batch_job_runs")
