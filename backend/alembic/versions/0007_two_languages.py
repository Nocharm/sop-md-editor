"""two languages — documents.created_lang and the 'language' revision event

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-22

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "kind IN ('created', 'author', 'restore', 'freeze', 'unfreeze', 'publish')"
NEW_KINDS = "kind IN ('created', 'author', 'restore', 'freeze', 'unfreeze', 'publish', 'language')"


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("created_lang", sa.String(length=2), nullable=True))
    # 만든 언어 = 가장 작은 판(첫 판)의 가장 먼저 만든 원문의 언어 — 1단계 문서는 원문이 하나뿐이다
    op.execute(
        "UPDATE documents SET created_lang = COALESCE(("
        "SELECT s.lang FROM revision_sources s JOIN revisions r ON r.id = s.revision_id "
        "WHERE r.document_id = documents.id ORDER BY r.seq, s.id LIMIT 1), 'ko')"
    )
    with op.batch_alter_table("documents") as batch:
        batch.alter_column("created_lang", existing_type=sa.String(length=2), nullable=False)
        batch.create_check_constraint(op.f("ck_documents_created_lang"), "created_lang IN ('ko', 'en')")
    with op.batch_alter_table("revision_events") as batch:
        batch.drop_constraint(op.f("ck_revision_events_kind"), type_="check")
        batch.create_check_constraint(op.f("ck_revision_events_kind"), NEW_KINDS)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM revision_events WHERE kind = 'language'")
    with op.batch_alter_table("revision_events") as batch:
        batch.drop_constraint(op.f("ck_revision_events_kind"), type_="check")
        batch.create_check_constraint(op.f("ck_revision_events_kind"), OLD_KINDS)
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint(op.f("ck_documents_created_lang"), type_="check")
        batch.drop_column("created_lang")
