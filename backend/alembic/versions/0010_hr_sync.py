"""hr_sync — HR sync run history, departments.source

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-22

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 0010 전에 부서를 넣은 길은 dev 시드(app/dev_users.py DEV_DEPARTMENTS, 2026-12-22)뿐이다 — 그 코드만 dev로 바꾼다.
# 리비전은 앱 코드를 들이지 않아 그때의 목록을 여기 적는다(시드가 늘어도 새 행은 시드가 source="dev"로 넣는다).
# 조건 없이 모두 dev로 바꾸면 0009로 내렸다 다시 올릴 때 HR 부서까지 dev가 되어 맞추기가 영영 건너뛴다.
DEV_SEED_DEPT_CODES = ("CORP", "DIV-QA", "TEAM-QA1", "DIV-PROD", "TEAM-PROD1", "DIV-IT", "TEAM-IT1")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table("hr_sync_runs",
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
    sa.Column("ran_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("trigger", sa.String(length=10), nullable=False),
    sa.Column("outcome", sa.String(length=10), nullable=False),
    sa.Column("detail", sa.Text(), nullable=True),
    sa.Column("scanned", sa.Integer(), nullable=False),
    sa.Column("created", sa.Integer(), nullable=False),
    sa.Column("updated", sa.Integer(), nullable=False),
    sa.Column("deactivated", sa.Integer(), nullable=False),
    sa.Column("reactivated", sa.Integer(), nullable=False),
    sa.Column("skipped", sa.Integer(), nullable=False),
    sa.Column("duplicates", sa.Integer(), nullable=False),
    sa.Column("managed", sa.Integer(), nullable=False),
    sa.Column("departments_scanned", sa.Integer(), nullable=False),
    sa.Column("departments_created", sa.Integer(), nullable=False),
    sa.Column("departments_updated", sa.Integer(), nullable=False),
    sa.Column("departments_deleted", sa.Integer(), nullable=False),
    sa.Column("departments_skipped", sa.Integer(), nullable=False),
    sa.Column("changes", sa.JSON(), nullable=True),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_hr_sync_runs"))
    )
    op.create_index(op.f("ix_hr_sync_runs_ran_at"), "hr_sync_runs", ["ran_at"], unique=False)
    with op.batch_alter_table("departments") as batch:
        batch.add_column(sa.Column("source", sa.String(length=10), server_default="hr", nullable=False))
    # dev 시드 코드의 행만 dev(운영에는 아직 부서 행이 없다), 나머지와 앞으로 HR 동기화가 넣는 행은 기본값 hr
    departments = sa.table("departments", sa.column("dept_code", sa.String), sa.column("source", sa.String))
    op.execute(departments.update().where(departments.c.dept_code.in_(DEV_SEED_DEPT_CODES)).values(source="dev"))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("departments") as batch:
        batch.drop_column("source")
    op.drop_index(op.f("ix_hr_sync_runs_ran_at"), table_name="hr_sync_runs")
    op.drop_table("hr_sync_runs")
