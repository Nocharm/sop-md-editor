"""검토 표 — review_rounds(차수) · review_round_reviewers · review_threads(의견) · review_messages(글) · review_notices(묶음 메일로 보낼 알림)."""

from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.documents.models import Lang, build_in_check
from app.models import Base
from app.review.anchors import NO_TWIN

# 값 목록은 Literal 하나에서 — CHECK 제약과 판정(access) · 응답 꼴이 어긋나지 않게(바꾸면 리비전으로 CHECK도 바꾼다)
RoundState = Literal["draft", "open", "closed"]
RoundCloseReason = Literal["closed", "frozen"]  # frozen — 판을 얼리며 함께 닫혔다(D38)
ThreadKind = Literal["comment", "suggestion", "follow_up"]  # follow_up — 다른 언어에서 받은 고침을 따라 고칠 것(D37)
ThreadState = Literal["open", "accepted", "rejected", "resolved"]
NoticeKind = Literal["new", "reply", "accepted", "rejected", "resolved", "reopened", "follow_up"]

_IS_ACTIVE = text("state IN ('draft', 'open')")


class ReviewRound(Base):
    """검토 차수(D32) — 판마다 1, 2, …(버린 초안의 번호는 다시 쓴다), draft → open → closed. 검토 중은 판 상태가 아니다(D31)."""

    __tablename__ = "review_rounds"
    __table_args__ = (
        UniqueConstraint("revision_id", "no"),
        CheckConstraint(build_in_check("state", RoundState), name="state"),
        CheckConstraint(build_in_check("closed_reason", RoundCloseReason), name="closed_reason"),
        # 한 판에 초안 · 열린 차수는 하나 — 서비스는 판 잠금 아래 먼저 보고, FOR UPDATE가 없는 sqlite의 경합은 이 색인이 막는다
        Index("ix_review_rounds_active", "revision_id", unique=True, sqlite_where=_IS_ACTIVE, postgresql_where=_IS_ACTIVE),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    no: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default="draft")
    due_on: Mapped[date | None] = mapped_column(Date, default=None)  # KST 날짜 — 보낼 때부터는 늘 있다
    message: Mapped[str] = mapped_column(Text, default="")  # 요청 메일에 넣을 글(작성자가 쓴 그대로)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    sent_by: Mapped[str | None] = mapped_column(String(100), default=None)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    closed_by: Mapped[str | None] = mapped_column(String(100), default=None)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    closed_reason: Mapped[str | None] = mapped_column(String(20), default=None)


class ReviewRoundReviewer(Base):
    """차수의 검토자 한 사람 — 차례는 id(넣은 차례)."""

    __tablename__ = "review_round_reviewers"
    __table_args__ = (UniqueConstraint("round_id", "login_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("review_rounds.id", ondelete="CASCADE"))
    login_id: Mapped[str] = mapped_column(String(100), index=True)  # 색인은 홈 "검토 요청"(나에게 열린 차수)이 쓴다
    added_by: Mapped[str] = mapped_column(String(100))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)  # 요청 메일을 줄에 넣은 때 — 메일이 꺼졌으면 비어 있다
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)  # "검토 끝"을 누른 때


class ReviewThread(Base):
    """의견 하나(D36) — 닻과 상태. 글은 review_messages에, 첫 글이 본문이다(따라 고칠 것에는 없다 — 화면이 원래 의견으로 글을 짓는다).

    닻(D34)은 읽을 때마다 지금 원문에서 다시 찾는다 — block_id부터 block_length까지 일곱 칸이 app/review/anchors.py Anchor 그대로이고, 위치 start는
    블록 글 안의 Python 글자 자리다(API로 낼 때 UTF-16). 흐름도면 상자 하나의 글 안이고, prefix 맨 앞에 그 상자 id가 있다.
    """

    __tablename__ = "review_threads"
    __table_args__ = (
        CheckConstraint(build_in_check("lang", Lang), name="lang"),
        CheckConstraint(build_in_check("kind", ThreadKind), name="kind"),
        CheckConstraint(build_in_check("state", ThreadState), name="state"),
        Index("ix_review_threads_revision_id_state", "revision_id", "state"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    round_id: Mapped[int | None] = mapped_column(ForeignKey("review_rounds.id", ondelete="SET NULL"), default=None)  # 의견을 단 때의 열린 차수
    lang: Mapped[str] = mapped_column(String(2))
    kind: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20), default="open")
    block_id: Mapped[str | None] = mapped_column(String(20), default=None)  # 비면 문서 전체 의견
    quote: Mapped[str] = mapped_column(Text, default="")  # 고른 글 — 비면 블록 전체
    prefix: Mapped[str] = mapped_column(Text, default="")
    suffix: Mapped[str] = mapped_column(Text, default="")
    start: Mapped[int] = mapped_column(Integer, default=0)
    twin_context: Mapped[int] = mapped_column(Integer, default=NO_TWIN)
    block_length: Mapped[int] = mapped_column(Integer, default=0)
    suggestion_text: Mapped[str | None] = mapped_column(Text, default=None)  # 고침 제안 — 빈 글은 지우자는 제안. 되돌릴 일(is_undone)이면 받았다가 취소한 제안 글
    is_applied: Mapped[bool] = mapped_column(Boolean, default=False)  # resolved 가운데 "반영함"으로 닫음
    origin_thread_id: Mapped[int | None] = mapped_column(ForeignKey("review_threads.id", ondelete="SET NULL"), index=True, default=None)  # 따라 고칠 것만 — 받은 의견
    is_undone: Mapped[bool] = mapped_column(Boolean, default=False)  # 따라 고칠 것만 — 원래 의견의 받기가 취소됐으니 따라 고쳤으면 되돌리라는 것
    # 받은 제안만 — 넣은 글의 닻과 그 자리의 원문 조각 전 · 후(app/review/anchors.py AppliedSuggestion), 그 옆 "covered"는 그 고침에 덮여 낡은 다른 의견의
    # {의견 id: 자리}(CarriedAnchor.covered_at) — 받기를 취소하면 제자리로 되돌리고 비운다
    applied: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True), default=None)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    closed_by: Mapped[str | None] = mapped_column(String(100), default=None)  # accepted · rejected · resolved로 바꾼 사람
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class ReviewMessage(Base):
    """의견의 글 하나 — 차례는 id(쓴 차례)."""

    __tablename__ = "review_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("review_threads.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(100))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class ReviewNotice(Base):
    """받는 사람에게 묶어 보낼 알림 한 줄(D39) — 묶음 메일이 sent_at을 채운다. 의견 · 글을 지우면 아직 안 보낸 알림도 함께 사라진다."""

    __tablename__ = "review_notices"
    __table_args__ = (
        CheckConstraint(build_in_check("kind", NoticeKind), name="kind"),
        Index("ix_review_notices_sent_at_to_login", "sent_at", "to_login"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    thread_id: Mapped[int] = mapped_column(ForeignKey("review_threads.id", ondelete="CASCADE"))
    message_id: Mapped[int | None] = mapped_column(ForeignKey("review_messages.id", ondelete="CASCADE"), default=None)  # new · reply의 그 글
    to_login: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
