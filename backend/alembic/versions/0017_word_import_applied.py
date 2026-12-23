"""word_imports — when a reading was put into its revision and when another one replaced it

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-23

A revision can be imported again, and readings can be applied in another order than they were uploaded. The one that made the text
is the current one — its report and its original file are what a person compares before freezing.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT = "applied_at IS NOT NULL AND superseded_at IS NULL"


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("word_imports") as batch:
        batch.add_column(sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True))
    # 여기까지의 판은 들여오기로 새로 만든 것뿐이라, 판을 만든 때가 곧 넣은 때다
    op.execute(
        "UPDATE word_imports SET applied_at = (SELECT revisions.created_at FROM revisions WHERE revisions.id = word_imports.revision_id)"
        " WHERE state <> 'read' AND revision_id IS NOT NULL"
    )
    # 0016까지의 앱은 한 판에 하나만 넣는다 — 그래도 여럿이면 옛 규칙(마지막에 올린 것)대로 하나만 남긴다. 파일은 지우지 않는다
    op.execute(
        "UPDATE word_imports SET superseded_at = applied_at WHERE state <> 'read' AND revision_id IS NOT NULL AND EXISTS ("
        "SELECT 1 FROM word_imports AS later WHERE later.revision_id = word_imports.revision_id AND later.state <> 'read' AND later.id > word_imports.id)"
    )
    op.create_index(
        "ix_word_imports_current", "word_imports", ["revision_id"], unique=True, sqlite_where=sa.text(CURRENT), postgresql_where=sa.text(CURRENT)
    )


def downgrade() -> None:
    """Downgrade schema.

    잃는 것: 넣은 때와 갈음 표시. 올린 차례와 다르게 다시 들여온 판이면 옛 앱은 마지막에 올린 것의 보고 · 파일을 그 판의 것으로 본다.
    """
    op.drop_index("ix_word_imports_current", table_name="word_imports")
    with op.batch_alter_table("word_imports") as batch:
        batch.drop_column("superseded_at")
        batch.drop_column("applied_at")
