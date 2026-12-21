"""SQLAlchemy declarative base — 제약 이름 규칙을 고정한다."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, MetaData, String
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
