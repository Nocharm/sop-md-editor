"""documents — documents, revisions, per-language sources, source snapshots and revision events

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("documents",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("kind", sa.String(length=20), nullable=False),
    sa.Column("dept_code", sa.String(length=100), nullable=True),
    sa.Column("doc_no", sa.String(length=100), nullable=True),
    sa.Column("title", sa.String(length=300), nullable=False),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_documents"))
    )
    op.create_table("revisions",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("document_id", sa.Integer(), nullable=False),
    sa.Column("seq", sa.Integer(), nullable=False),
    sa.Column("state", sa.String(length=20), nullable=False),
    sa.Column("rule_set_id", sa.Integer(), nullable=False),
    sa.Column("rev_label", sa.String(length=50), nullable=True),
    sa.Column("created_by", sa.String(length=100), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("frozen_by", sa.String(length=100), nullable=True),
    sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("approved_on", sa.Date(), nullable=True),
    sa.Column("effective_on", sa.Date(), nullable=True),
    sa.CheckConstraint("state IN ('draft', 'frozen', 'published')", name=op.f("ck_revisions_state")),
    sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_revisions_document_id_documents"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["rule_set_id"], ["template_rule_sets.id"], name=op.f("fk_revisions_rule_set_id_template_rule_sets")),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_revisions")),
    sa.UniqueConstraint("document_id", "seq", name=op.f("uq_revisions_document_id"))
    )
    op.create_table("revision_events",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("revision_id", sa.Integer(), nullable=False),
    sa.Column("kind", sa.String(length=20), nullable=False),
    sa.Column("actor", sa.String(length=100), nullable=False),
    sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("payload", sa.JSON(), nullable=False),
    sa.CheckConstraint("kind IN ('created', 'author', 'restore', 'freeze', 'unfreeze', 'publish')", name=op.f("ck_revision_events_kind")),
    sa.ForeignKeyConstraint(["revision_id"], ["revisions.id"], name=op.f("fk_revision_events_revision_id_revisions"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_revision_events"))
    )
    op.create_index(op.f("ix_revision_events_revision_id"), "revision_events", ["revision_id"], unique=False)
    op.create_table("revision_sources",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("revision_id", sa.Integer(), nullable=False),
    sa.Column("lang", sa.String(length=2), nullable=False),
    sa.Column("source", sa.Text(), nullable=False),
    sa.Column("version", sa.Integer(), nullable=False),
    sa.Column("author_login", sa.String(length=100), nullable=False),
    sa.Column("updated_by", sa.String(length=100), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("lang IN ('ko', 'en')", name=op.f("ck_revision_sources_lang")),
    sa.ForeignKeyConstraint(["revision_id"], ["revisions.id"], name=op.f("fk_revision_sources_revision_id_revisions"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_revision_sources")),
    sa.UniqueConstraint("revision_id", "lang", name=op.f("uq_revision_sources_revision_id"))
    )
    op.create_table("source_snapshots",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("source_id", sa.Integer(), nullable=False),
    sa.Column("version", sa.Integer(), nullable=False),
    sa.Column("source", sa.Text(), nullable=False),
    sa.Column("reason", sa.String(length=20), nullable=False),
    sa.Column("saved_by", sa.String(length=100), nullable=False),
    sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("reason IN ('created', 'autosave', 'restore', 'author', 'freeze')", name=op.f("ck_source_snapshots_reason")),
    sa.ForeignKeyConstraint(["source_id"], ["revision_sources.id"], name=op.f("fk_source_snapshots_source_id_revision_sources"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_source_snapshots"))
    )
    op.create_index("ix_source_snapshots_source_id_saved_at", "source_snapshots", ["source_id", "saved_at"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_source_snapshots_source_id_saved_at", table_name="source_snapshots")
    op.drop_table("source_snapshots")
    op.drop_table("revision_sources")
    op.drop_index(op.f("ix_revision_events_revision_id"), table_name="revision_events")
    op.drop_table("revision_events")
    op.drop_table("revisions")
    op.drop_table("documents")
