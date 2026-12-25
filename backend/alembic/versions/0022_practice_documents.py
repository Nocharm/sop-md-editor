"""documents.practice_of — the login id of the person whose tutorial document this is, one document per person

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-25

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0022"
down_revision: str | Sequence[str] | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("practice_of", sa.String(length=100), nullable=True))
        batch.create_unique_constraint(batch.f("uq_documents_practice_of"), ["practice_of"])


def downgrade() -> None:
    """Downgrade schema.

    잃는 것: 연습 문서 모두 — 칸만 빼면 옛 앱의 문서 목록에 사람마다의 "저울 점검 (연습)"이 회사의 문서로 나타나므로 문서째 지운다.
    """
    op.execute("DELETE FROM documents WHERE practice_of IS NOT NULL")
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint(batch.f("uq_documents_practice_of"), type_="unique")
        batch.drop_column("practice_of")
