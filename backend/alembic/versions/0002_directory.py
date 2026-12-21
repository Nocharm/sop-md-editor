"""directory — employees and departments

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("departments",
    sa.Column("dept_code", sa.String(length=100), nullable=False),
    sa.Column("parent_dept_code", sa.String(length=100), nullable=True),
    sa.Column("level", sa.Integer(), nullable=False),
    sa.Column("name", sa.String(length=300), nullable=False),
    sa.Column("name_ko", sa.String(length=300), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("dept_code", name=op.f("pk_departments"))
    )
    op.create_table("employees",
    sa.Column("login_id", sa.String(length=100), nullable=False),
    sa.Column("name", sa.String(length=200), nullable=False),
    sa.Column("korean_name", sa.String(length=200), nullable=False),
    sa.Column("department", sa.String(length=200), nullable=False),
    sa.Column("korean_dept", sa.String(length=200), nullable=False),
    sa.Column("dept_code", sa.String(length=100), nullable=True),
    sa.Column("active", sa.Boolean(), nullable=False),
    sa.Column("source", sa.String(length=10), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("login_id", name=op.f("pk_employees"))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("employees")
    op.drop_table("departments")
