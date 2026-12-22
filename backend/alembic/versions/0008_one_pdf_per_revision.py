"""one PDF per revision — revision_pdfs loses lang, the stored copy holds every language's set

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-22

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 0006의 (revision_id, lang) 유일 제약과 새 (revision_id) 유일 제약은 이름 규칙(uq_<표>_<첫 칸>)으로 같은 이름이다
UNIQUE_NAME = "uq_revision_pdfs_revision_id"


def upgrade() -> None:
    """Upgrade schema."""
    # 판마다 보관본 하나(D28) — 언어마다 뽑아 둔 판이면 가장 먼저 둔 것(id가 가장 작은 것)만 남긴다. 1단계 판은 한 언어라 하나뿐이다
    op.execute("DELETE FROM revision_pdfs WHERE id NOT IN (SELECT MIN(id) FROM revision_pdfs GROUP BY revision_id)")
    with op.batch_alter_table("revision_pdfs") as batch:
        batch.drop_constraint(op.f(UNIQUE_NAME), type_="unique")
        batch.drop_column("lang")
        batch.create_unique_constraint(op.f(UNIQUE_NAME), ["revision_id"])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("revision_pdfs") as batch:
        batch.drop_constraint(op.f(UNIQUE_NAME), type_="unique")
        # 남은 보관본은 언어를 모른다(영어 세트가 먼저인 한 파일) — 'en'으로 채운다
        batch.add_column(sa.Column("lang", sa.String(length=2), nullable=False, server_default="en"))
    # 기본값은 채우기에만 — 0006의 칸처럼 기본값 없이 둔다(sqlite 배치는 표를 다시 만들며 채우므로 따로 한 번 더)
    with op.batch_alter_table("revision_pdfs") as batch:
        batch.alter_column("lang", existing_type=sa.String(length=2), existing_nullable=False, server_default=None)
        batch.create_unique_constraint(op.f(UNIQUE_NAME), ["revision_id", "lang"])
