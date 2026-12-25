"""문서 표 — documents · revisions · revision_sources(언어별 원문) · source_snapshots(저장 기록) · revision_events."""

from datetime import date, datetime
from typing import Any, Literal, get_args

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.models import Base
from app.templates.models import TemplateRuleSet

# 값 목록은 Literal 하나에서 — CHECK 제약과 서비스 타입이 어긋나지 않게(바꾸면 리비전으로 CHECK도 바꾼다)
Lang = Literal["ko", "en"]
RevisionState = Literal["draft", "frozen", "published"]
SnapshotReason = Literal["created", "autosave", "restore", "author", "freeze", "review", "ai_draft", "import"]
EventKind = Literal[
    "created", "author", "restore", "freeze", "unfreeze", "publish", "language", "review_round", "review_accept", "review_unaccept",
    "import", "import_confirm",
]


def build_in_check(column: str, values: object) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in get_args(values))})"


class Document(Base):
    """문서 하나 — doc_no · title은 마지막 판 원문의 머리(front matter)를 저장 때 다시 읽은 목록용 사본(D3)."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(build_in_check("created_lang", Lang), name="created_lang"),
        UniqueConstraint("practice_of"),  # 연습 문서는 사람마다 하나 — null(회사의 문서)은 몇이든 된다
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(20))
    # departments.dept_code 느슨 참조(FK 없음) — HR 미러에서 사라진 부서의 문서도 남아야 한다
    dept_code: Mapped[str | None] = mapped_column(String(100), default=None)
    doc_no: Mapped[str | None] = mapped_column(String(100), default=None)
    title: Mapped[str] = mapped_column(String(300))
    # 목록 사본(D3)을 따라가는 언어(D29) — 둘째 언어를 저장할 때 목록 제목이 오가지 않게
    created_lang: Mapped[str] = mapped_column(String(2))
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    practice_of: Mapped[str | None] = mapped_column(String(100), default=None)  # 튜토리얼의 연습 문서면 그 사람의 로그인 id — 회사의 문서를 세는 곳은 documents/practice.py IS_REAL로 뺀다


class Revision(Base):
    """판 — draft → frozen → published(D8). 규칙은 만들 때의 활성 판에 묶인다(옛 판은 옛 규칙으로 검사)."""

    __tablename__ = "revisions"
    __table_args__ = (
        UniqueConstraint("document_id", "seq"),
        CheckConstraint(build_in_check("state", RevisionState), name="state"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default="draft")
    # 규칙 묶음은 참조일 뿐 주인이 아니다 — 판을 함께 지우지 않게 CASCADE를 두지 않는다(규칙 판은 더하기만 한다)
    rule_set_id: Mapped[int] = mapped_column(ForeignKey(TemplateRuleSet.id))
    rev_label: Mapped[str | None] = mapped_column(String(50), default=None)  # 원문 머리 rev의 사본
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    frozen_by: Mapped[str | None] = mapped_column(String(100), default=None)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    approved_on: Mapped[date | None] = mapped_column(Date, default=None)
    effective_on: Mapped[date | None] = mapped_column(Date, default=None)


class RevisionSource(Base):
    """판의 언어별 원문 한 벌 — 작성자는 언어마다 하나(D9), version은 저장마다 1씩(낙관적 동시성)."""

    __tablename__ = "revision_sources"
    __table_args__ = (
        UniqueConstraint("revision_id", "lang"),
        CheckConstraint(build_in_check("lang", Lang), name="lang"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    lang: Mapped[str] = mapped_column(String(2))
    source: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    author_login: Mapped[str] = mapped_column(String(100))
    updated_by: Mapped[str] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SourceSnapshot(Base):
    """원문 저장 기록 — 자동 저장은 같은 사람의 기록을 창(처음 만든 때부터 10분) 안에서만 덮고, 만들기 · 되돌리기 · 작성자 넘기기 · 얼림 · 고침 제안 받기(review) 전에는 늘 새로(D11 · D35),
    AI 초안을 넣기 전에는 한 번 돌릴 때마다, 버리기 전에는 그때마다 하나(ai_draft — D75)."""

    __tablename__ = "source_snapshots"
    __table_args__ = (
        CheckConstraint(build_in_check("reason", SnapshotReason), name="reason"),
        Index("ix_source_snapshots_source_id_saved_at", "source_id", "saved_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("revision_sources.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(String(20))
    saved_by: Mapped[str] = mapped_column(String(100))
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # autosave 기록만 — 처음 만들 때 정하고 덮어도 바꾸지 않는다. saved_at으로 창을 재면 쉬지 않고 쓰는 동안 기록이 하나뿐이다. 다시 들여온 글의 기록은 비워 둔다(덮이지 않는다)
    window_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class RevisionEvent(Base):
    """판 사건 — payload에는 id · 사람 · 날짜 · 사유처럼 원문 밖의 값만 싣는다(원문 글 금지)."""

    __tablename__ = "revision_events"
    __table_args__ = (CheckConstraint(build_in_check("kind", EventKind), name="kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(100))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
