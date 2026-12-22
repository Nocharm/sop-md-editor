"""word imports — uploaded Word files with their drafts and pictures, icon aliases, picture widths; import events and the 'import' snapshot reason

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-23

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = (
    "kind IN ('created', 'author', 'restore', 'freeze', 'unfreeze', 'publish', 'language', 'review_round', 'review_accept', 'review_unaccept')"
)
NEW_KINDS = (
    "kind IN ('created', 'author', 'restore', 'freeze', 'unfreeze', 'publish', 'language', 'review_round', 'review_accept', 'review_unaccept',"
    " 'import', 'import_confirm')"
)
OLD_REASONS = "reason IN ('created', 'autosave', 'restore', 'author', 'freeze', 'review', 'ai_draft')"
NEW_REASONS = "reason IN ('created', 'autosave', 'restore', 'author', 'freeze', 'review', 'ai_draft', 'import')"


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("icon_aliases",
    sa.Column("sha256", sa.String(length=64), nullable=False),
    sa.Column("icon_key", sa.String(length=40), nullable=False),
    sa.Column("linked_by", sa.String(length=100), nullable=False),
    sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(["icon_key"], ["icons.key"], name=op.f("fk_icon_aliases_icon_key_icons")),
    sa.PrimaryKeyConstraint("sha256", name=op.f("pk_icon_aliases"))
    )
    op.create_table("word_imports",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("file_name", sa.String(length=255), nullable=False),
    sa.Column("sha256", sa.String(length=64), nullable=False),
    sa.Column("size", sa.Integer(), nullable=False),
    sa.Column("data", sa.LargeBinary(), nullable=True),
    sa.Column("state", sa.String(length=20), nullable=False),
    sa.Column("layout", sa.String(length=20), nullable=False),
    sa.Column("is_layout_pinned", sa.Boolean(), nullable=False),
    sa.Column("meta", sa.JSON(), nullable=False),
    sa.Column("sources", sa.JSON(none_as_null=True), nullable=True),
    sa.Column("report", sa.JSON(), nullable=False),
    sa.Column("images", sa.JSON(), nullable=False),
    sa.Column("icons", sa.JSON(), nullable=False),
    sa.Column("choices", sa.JSON(), nullable=False),
    sa.Column("counts", sa.JSON(), nullable=False),
    sa.Column("must_count", sa.Integer(), nullable=False),
    sa.Column("marks", sa.JSON(none_as_null=True), nullable=True),
    sa.Column("revision_id", sa.Integer(), nullable=True),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("confirmed_by", sa.String(length=100), nullable=True),
    sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("state IN ('read', 'created', 'confirmed')", name=op.f("ck_word_imports_state")),
    sa.ForeignKeyConstraint(["revision_id"], ["revisions.id"], name=op.f("fk_word_imports_revision_id_revisions"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_word_imports"))
    )
    op.create_index(op.f("ix_word_imports_revision_id"), "word_imports", ["revision_id"], unique=False)
    op.create_index(op.f("ix_word_imports_sha256"), "word_imports", ["sha256"], unique=False)
    op.create_table("word_import_images",
    sa.Column("import_id", sa.Integer(), nullable=False),
    sa.Column("asset_id", sa.String(length=64), nullable=False),
    sa.Column("media_type", sa.String(length=30), nullable=True),
    sa.Column("data", sa.LargeBinary(), nullable=False),
    sa.Column("size", sa.Integer(), nullable=False),
    sa.Column("is_given_up", sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(["import_id"], ["word_imports.id"], name=op.f("fk_word_import_images_import_id_word_imports"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("import_id", "asset_id", name=op.f("pk_word_import_images"))
    )
    with op.batch_alter_table("assets") as batch:
        batch.add_column(sa.Column("width_mm", sa.Float(), nullable=True))
    with op.batch_alter_table("revision_events") as batch:
        batch.drop_constraint(op.f("ck_revision_events_kind"), type_="check")
        batch.create_check_constraint(op.f("ck_revision_events_kind"), NEW_KINDS)
    with op.batch_alter_table("source_snapshots") as batch:
        batch.drop_constraint(op.f("ck_source_snapshots_reason"), type_="check")
        batch.create_check_constraint(op.f("ck_source_snapshots_reason"), NEW_REASONS)


def downgrade() -> None:
    """Downgrade schema.

    문서 · 원문 · 그림 · 아이콘과 저장 기록은 남는다. 잃는 것: 원래 Word와 들여오기 보고, 확정한 사람과 때(word_imports), 아직 만들지 않은 들여오기와 그 그림(word_import_images),
    사람이 이은 아이콘(icon_aliases — 다음 문서에서 다시 고른다), Word에 놓였던 그림의 폭(assets.width_mm — PDF가 칸의 80%로 찍는다), 확정 사건(import_confirm).
    """
    # 다시 들여오기 전 글은 잃지 않는다 — 옛 목록 가운데 뜻이 가장 가까운 restore(다른 글로 바꾸기 직전의 글)로 남긴다
    op.execute("UPDATE source_snapshots SET reason = 'restore' WHERE reason = 'import'")
    with op.batch_alter_table("source_snapshots") as batch:
        batch.drop_constraint(op.f("ck_source_snapshots_reason"), type_="check")
        batch.create_check_constraint(op.f("ck_source_snapshots_reason"), OLD_REASONS)
    # 들여와 만든 판의 첫 사건은 import뿐이다 — 지우면 누가 언제 만들었는지 사라지니 created로 남긴다
    op.execute("UPDATE revision_events SET kind = 'created' WHERE kind = 'import'")
    op.execute("DELETE FROM revision_events WHERE kind = 'import_confirm'")
    with op.batch_alter_table("revision_events") as batch:
        batch.drop_constraint(op.f("ck_revision_events_kind"), type_="check")
        batch.create_check_constraint(op.f("ck_revision_events_kind"), OLD_KINDS)
    with op.batch_alter_table("assets") as batch:
        batch.drop_column("width_mm")
    op.drop_table("word_import_images")
    op.drop_index(op.f("ix_word_imports_sha256"), table_name="word_imports")
    op.drop_index(op.f("ix_word_imports_revision_id"), table_name="word_imports")
    op.drop_table("word_imports")
    op.drop_table("icon_aliases")
