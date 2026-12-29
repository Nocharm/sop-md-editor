"""SQLAlchemy declarative base — 제약 이름 규칙을 고정한다."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, MetaData, String, Text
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
    """HR 조직도 미러 — dept_code 키. source=hr(HR 동기화가 만들고 고치고, 피드에서 빠지면 지운다)|dev(로컬 시드, 동기화가 건드리지 않음).

    문서의 dept_code는 느슨한 참조라 HR 부서를 지워도 문서는 그대로다 — 그런 코드는 고아 부서로 보인다(app/hr/orphans.py).
    """

    __tablename__ = "departments"

    dept_code: Mapped[str] = mapped_column(String(100), primary_key=True)
    parent_dept_code: Mapped[str | None] = mapped_column(String(100), default=None)
    level: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(300), default="")
    name_ko: Mapped[str] = mapped_column(String(300), default="")
    # hr | dev — 리비전 0010이 그 전의 dev 시드 코드 행만 dev로 채웠다(나머지는 기본값 hr)
    source: Mapped[str] = mapped_column(String(10), default="hr", server_default="hr")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class UserPreference(Base):
    """사람마다의 설정 한 줄(설계 §15 S30) — 한 번도 바꾸지 않은 사람은 줄이 없고 모두 기본값이다.

    chosen은 그 사람이 고른 칸만 담는다. 어떤 칸이 있고 무엇이 맞는 값인지는 app/preferences.py가 정한다 — 칸마다 열을 두면 켬 · 끔이 하나 늘 때마다 리비전이 생긴다.
    employees로 가는 FK가 없는 것은 직원 행이 아직 없는 사람(HR 동기화 전)도 설정을 바꾸기 때문이다.
    """

    __tablename__ = "user_preferences"

    login_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    chosen: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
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


class HrSyncRun(Base):
    """HR 전부 맞추기 한 번(밤 · 따라잡기 · 관리자) — 최근 200번만 남긴다(app/hr/history.py). 멈춘 맞추기도 까닭과 함께 남는다.

    수는 맞추기가 실제로 바꾼 것이다 — 멈춘(failure) 회차는 받은 · 건너뛴 수만 있고 만든 · 고친 수는 0이다.
    """

    __tablename__ = "hr_sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    # schedule(매일 06:30 KST) | catch_up(기동 뒤 따라잡기) | manual(관리자)
    trigger: Mapped[str] = mapped_column(String(10))
    # success | failure — batch_job_runs와 같은 값
    outcome: Mapped[str] = mapped_column(String(10))
    # failure의 까닭 '<코드>[: <수>]'(지키는 문 · source_failed: HTTP 500 · internal_error: <예외 클래스>), success는 None.
    # 웹훅 주소 · 키 · 행 값은 싣지 않는다
    detail: Mapped[str | None] = mapped_column(Text, default=None)
    scanned: Mapped[int] = mapped_column(Integer, default=0)  # 받은 직원 행(못 읽은 행 포함)
    created: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)  # 칸(이름 · 부서)이 바뀐 사람 — 재직 여부만 바뀐 사람은 빼고 센다
    deactivated: Mapped[int] = mapped_column(Integer, default=0)  # 피드에서 빠졌거나 status가 재직이 아니게 된 사람(지우지 않는다)
    reactivated: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)  # 못 읽은 행 · dev 행과 같은 loginId · 칸이 너무 긴 행
    duplicates: Mapped[int] = mapped_column(Integer, default=0)  # 여러 번 온 loginId 수(재직 행을 고른다)
    managed: Mapped[int] = mapped_column(Integer, default=0)  # 맞추기 전 재직 관리 행(source=hr) — 지키는 문의 분모
    departments_scanned: Mapped[int] = mapped_column(Integer, default=0)
    departments_created: Mapped[int] = mapped_column(Integer, default=0)
    departments_updated: Mapped[int] = mapped_column(Integer, default=0)
    departments_deleted: Mapped[int] = mapped_column(Integer, default=0)  # 피드에서 빠진 HR 부서 — 문서는 dept_code를 지킨다
    departments_skipped: Mapped[int] = mapped_column(Integer, default=0)
    # 바뀐 사람 표본 [{login_id, change: created | deactivated | reactivated | duplicate}] — 처음 500개까지(수는 위 칸이 참)
    changes: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, default=None)


class AppVersion(Base):
    """이 서버에서 켜진 적 있는 버전과 처음 켜진 때 — 배포한 날을 사람이 적지 않게(app/versions.py)."""

    __tablename__ = "app_versions"

    version: Mapped[str] = mapped_column(String(20), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
