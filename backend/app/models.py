"""SQLAlchemy declarative base — 제약 이름 규칙을 고정한다."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, MetaData, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.clock import now

# 이름 규칙이 없으면 sqlite 배치 ALTER가 이름 없는 제약을 못 찾는다
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Employee(Base):
    """사내 직원 디렉터리 — loginId PK. source=hr(HR 동기화가 관리)|dev(로컬 시드, 동기화가 건드리지 않음)."""

    __tablename__ = "employees"

    login_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    korean_name: Mapped[str] = mapped_column(String(200), default="")
    department: Mapped[str] = mapped_column(String(200), default="")
    korean_dept: Mapped[str] = mapped_column(String(200), default="")
    # departments.dept_code 느슨 참조(FK 없음: 미러에 없는 코드도 받아야 한다)
    dept_code: Mapped[str | None] = mapped_column(String(100), default=None)
    # 퇴직자는 행을 지우지 않고 false — 검색에서만 빠진다
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(10), default="hr")  # hr | dev
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Department(Base):
    """HR 조직도 미러 — dept_code 키."""

    __tablename__ = "departments"

    dept_code: Mapped[str] = mapped_column(String(100), primary_key=True)
    parent_dept_code: Mapped[str | None] = mapped_column(String(100), default=None)
    level: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(300), default="")
    name_ko: Mapped[str] = mapped_column(String(300), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class BatchJobRun(Base):
    """배치 작업 실행 기록 — (job, outcome)별 최신 1행만 남긴다(관리 화면의 마지막 성공 · 실패 소스).

    db-backup 사이드카(scripts/db-backup.sh)가 psql로 같은 표에 직접 INSERT ... ON CONFLICT 한다 — 계약이다:
    칸 이름 · 기본 키(job, outcome)를 바꾸면 사이드카의 SQL도 같은 커밋에서 고칠 것. 표는 backend 리비전 0009가
    만든다(사이드카가 먼저 만들면 0009가 "already exists"로 깨지므로 생길 때까지 기다린다).
    job 'db_backup'의 outcome은 success | failure(실행 결과)와 requested | running(지금 백업 요청 — app/backups.py).
    """

    __tablename__ = "batch_job_runs"

    # 작업 식별자 — 'db_backup'(이후 'hr_sync')
    job: Mapped[str] = mapped_column(String(40), primary_key=True)
    # success | failure | requested | running — 결과별 최신 1행이 기본 키로 강제된다
    outcome: Mapped[str] = mapped_column(String(10), primary_key=True)
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # 성공 = 요약, 실패 = 사유, requested · running = 요청자 loginId
    detail: Mapped[str | None] = mapped_column(Text, default=None)
