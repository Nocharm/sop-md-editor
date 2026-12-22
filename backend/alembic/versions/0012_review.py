"""review — rounds, reviewers, threads, messages, notices; review revision events and the 'review' snapshot reason

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-22

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "kind IN ('created', 'author', 'restore', 'freeze', 'unfreeze', 'publish', 'language')"
NEW_KINDS = (
    "kind IN ('created', 'author', 'restore', 'freeze', 'unfreeze', 'publish', 'language', 'review_round', 'review_accept', 'review_unaccept')"
)
OLD_REASONS = "reason IN ('created', 'autosave', 'restore', 'author', 'freeze')"
NEW_REASONS = "reason IN ('created', 'autosave', 'restore', 'author', 'freeze', 'review')"
ACTIVE_ROUND = "state IN ('draft', 'open')"  # 한 판에 초안 · 열린 차수는 하나 — 부분 유일 색인의 조건


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("review_rounds",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("revision_id", sa.Integer(), nullable=False),
    sa.Column("no", sa.Integer(), nullable=False),
    sa.Column("state", sa.String(length=20), nullable=False),
    sa.Column("due_on", sa.Date(), nullable=True),
    sa.Column("message", sa.Text(), nullable=False),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("sent_by", sa.String(length=100), nullable=True),
    sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("closed_by", sa.String(length=100), nullable=True),
    sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("closed_reason", sa.String(length=20), nullable=True),
    sa.CheckConstraint("closed_reason IN ('closed', 'frozen')", name=op.f("ck_review_rounds_closed_reason")),
    sa.CheckConstraint("state IN ('draft', 'open', 'closed')", name=op.f("ck_review_rounds_state")),
    sa.ForeignKeyConstraint(["revision_id"], ["revisions.id"], name=op.f("fk_review_rounds_revision_id_revisions"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_review_rounds")),
    sa.UniqueConstraint("revision_id", "no", name=op.f("uq_review_rounds_revision_id"))
    )
    op.create_index(
        "ix_review_rounds_active", "review_rounds", ["revision_id"], unique=True,
        sqlite_where=sa.text(ACTIVE_ROUND), postgresql_where=sa.text(ACTIVE_ROUND),
    )
    op.create_table("review_round_reviewers",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("round_id", sa.Integer(), nullable=False),
    sa.Column("login_id", sa.String(length=100), nullable=False),
    sa.Column("added_by", sa.String(length=100), nullable=False),
    sa.Column("requested_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(["round_id"], ["review_rounds.id"], name=op.f("fk_review_round_reviewers_round_id_review_rounds"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_review_round_reviewers")),
    sa.UniqueConstraint("round_id", "login_id", name=op.f("uq_review_round_reviewers_round_id"))
    )
    op.create_index(op.f("ix_review_round_reviewers_login_id"), "review_round_reviewers", ["login_id"], unique=False)
    op.create_table("review_threads",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("revision_id", sa.Integer(), nullable=False),
    sa.Column("round_id", sa.Integer(), nullable=True),
    sa.Column("lang", sa.String(length=2), nullable=False),
    sa.Column("kind", sa.String(length=20), nullable=False),
    sa.Column("state", sa.String(length=20), nullable=False),
    sa.Column("block_id", sa.String(length=20), nullable=True),
    sa.Column("quote", sa.Text(), nullable=False),
    sa.Column("prefix", sa.Text(), nullable=False),
    sa.Column("suffix", sa.Text(), nullable=False),
    sa.Column("start", sa.Integer(), nullable=False),
    sa.Column("twin_context", sa.Integer(), nullable=False),
    sa.Column("block_length", sa.Integer(), nullable=False),
    sa.Column("suggestion_text", sa.Text(), nullable=True),
    sa.Column("is_applied", sa.Boolean(), nullable=False),
    sa.Column("origin_thread_id", sa.Integer(), nullable=True),
    sa.Column("is_undone", sa.Boolean(), nullable=False),
    sa.Column("applied", sa.JSON(none_as_null=True), nullable=True),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("closed_by", sa.String(length=100), nullable=True),
    sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind IN ('comment', 'suggestion', 'follow_up')", name=op.f("ck_review_threads_kind")),
    sa.CheckConstraint("lang IN ('ko', 'en')", name=op.f("ck_review_threads_lang")),
    sa.CheckConstraint("state IN ('open', 'accepted', 'rejected', 'resolved')", name=op.f("ck_review_threads_state")),
    sa.ForeignKeyConstraint(["origin_thread_id"], ["review_threads.id"], name=op.f("fk_review_threads_origin_thread_id_review_threads"), ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["revision_id"], ["revisions.id"], name=op.f("fk_review_threads_revision_id_revisions"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["round_id"], ["review_rounds.id"], name=op.f("fk_review_threads_round_id_review_rounds"), ondelete="SET NULL"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_review_threads"))
    )
    op.create_index(op.f("ix_review_threads_origin_thread_id"), "review_threads", ["origin_thread_id"], unique=False)
    op.create_index("ix_review_threads_revision_id_state", "review_threads", ["revision_id", "state"], unique=False)
    op.create_table("review_messages",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("thread_id", sa.Integer(), nullable=False),
    sa.Column("author", sa.String(length=100), nullable=False),
    sa.Column("body", sa.Text(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(["thread_id"], ["review_threads.id"], name=op.f("fk_review_messages_thread_id_review_threads"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_review_messages"))
    )
    op.create_index(op.f("ix_review_messages_thread_id"), "review_messages", ["thread_id"], unique=False)
    op.create_table("review_notices",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("revision_id", sa.Integer(), nullable=False),
    sa.Column("thread_id", sa.Integer(), nullable=False),
    sa.Column("message_id", sa.Integer(), nullable=True),
    sa.Column("to_login", sa.String(length=100), nullable=False),
    sa.Column("kind", sa.String(length=20), nullable=False),
    sa.Column("actor", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint(
        "kind IN ('new', 'reply', 'accepted', 'rejected', 'resolved', 'reopened', 'follow_up')", name=op.f("ck_review_notices_kind")
    ),
    sa.ForeignKeyConstraint(["message_id"], ["review_messages.id"], name=op.f("fk_review_notices_message_id_review_messages"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["revision_id"], ["revisions.id"], name=op.f("fk_review_notices_revision_id_revisions"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["thread_id"], ["review_threads.id"], name=op.f("fk_review_notices_thread_id_review_threads"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_review_notices"))
    )
    op.create_index("ix_review_notices_sent_at_to_login", "review_notices", ["sent_at", "to_login"], unique=False)
    with op.batch_alter_table("revision_events") as batch:
        batch.drop_constraint(op.f("ck_revision_events_kind"), type_="check")
        batch.create_check_constraint(op.f("ck_revision_events_kind"), NEW_KINDS)
    with op.batch_alter_table("source_snapshots") as batch:
        batch.drop_constraint(op.f("ck_source_snapshots_reason"), type_="check")
        batch.create_check_constraint(op.f("ck_source_snapshots_reason"), NEW_REASONS)


def downgrade() -> None:
    """Downgrade schema."""
    # 받기 전 글은 잃지 않는다 — 옛 목록 가운데 뜻이 가장 가까운 restore(다른 글로 바꾸기 직전의 글)로 남긴다
    op.execute("UPDATE source_snapshots SET reason = 'restore' WHERE reason = 'review'")
    with op.batch_alter_table("source_snapshots") as batch:
        batch.drop_constraint(op.f("ck_source_snapshots_reason"), type_="check")
        batch.create_check_constraint(op.f("ck_source_snapshots_reason"), OLD_REASONS)
    op.execute("DELETE FROM revision_events WHERE kind IN ('review_round', 'review_accept', 'review_unaccept')")
    with op.batch_alter_table("revision_events") as batch:
        batch.drop_constraint(op.f("ck_revision_events_kind"), type_="check")
        batch.create_check_constraint(op.f("ck_revision_events_kind"), OLD_KINDS)
    op.drop_index("ix_review_notices_sent_at_to_login", table_name="review_notices")
    op.drop_table("review_notices")
    op.drop_index(op.f("ix_review_messages_thread_id"), table_name="review_messages")
    op.drop_table("review_messages")
    op.drop_index("ix_review_threads_revision_id_state", table_name="review_threads")
    op.drop_index(op.f("ix_review_threads_origin_thread_id"), table_name="review_threads")
    op.drop_table("review_threads")
    op.drop_index(op.f("ix_review_round_reviewers_login_id"), table_name="review_round_reviewers")
    op.drop_table("review_round_reviewers")
    op.drop_index("ix_review_rounds_active", table_name="review_rounds")
    op.drop_table("review_rounds")
