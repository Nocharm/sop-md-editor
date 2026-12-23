"""word_imports — the PDF that Word saved of the same document (bytes, name, size)

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-23

The author compares the draft with the exact paper. The file lives and dies with the original Word document in the same row.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("word_imports") as batch:
        batch.add_column(sa.Column("print_data", sa.LargeBinary(), nullable=True))
        batch.add_column(sa.Column("print_name", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("print_size", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema.

    잃는 것: 올려 둔 출력물 PDF. 원래 Word와 보고는 남아 대조는 이어 갈 수 있고, PDF는 작성자가 Word에서 다시 저장해 올리면 된다.
    """
    with op.batch_alter_table("word_imports") as batch:
        batch.drop_column("print_size")
        batch.drop_column("print_name")
        batch.drop_column("print_data")
