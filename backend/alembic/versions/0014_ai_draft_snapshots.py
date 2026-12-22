"""the 'ai_draft' snapshot reason — the text kept before AI drafts are written into a source

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-23

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_REASONS = "reason IN ('created', 'autosave', 'restore', 'author', 'freeze', 'review')"
NEW_REASONS = "reason IN ('created', 'autosave', 'restore', 'author', 'freeze', 'review', 'ai_draft')"


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("source_snapshots") as batch:
        batch.drop_constraint(op.f("ck_source_snapshots_reason"), type_="check")
        batch.create_check_constraint(op.f("ck_source_snapshots_reason"), NEW_REASONS)


def downgrade() -> None:
    """Downgrade schema."""
    # 초안을 넣기 전 글은 잃지 않는다 — 0012와 같이 옛 목록 가운데 뜻이 가장 가까운 restore(다른 글로 바꾸기 직전의 글)로 남긴다
    op.execute("UPDATE source_snapshots SET reason = 'restore' WHERE reason = 'ai_draft'")
    with op.batch_alter_table("source_snapshots") as batch:
        batch.drop_constraint(op.f("ck_source_snapshots_reason"), type_="check")
        batch.create_check_constraint(op.f("ck_source_snapshots_reason"), OLD_REASONS)
