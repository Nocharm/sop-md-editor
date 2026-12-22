"""메일 줄 표 mail_outbox — 쌓은 메일 한 통이 한 줄(queued → sent · failed · skipped)."""

from datetime import datetime, timedelta
from typing import Literal, get_args

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.models import Base

# 종류는 글이다(CHECK 없음) — 뒤 단계가 종류를 더할 때 리비전이 필요 없게. 타입 힌트로만 묶는다
MailKind = Literal["test", "review_request", "review_digest", "review_due"]
MailState = Literal["queued", "sent", "failed", "skipped"]


DEFAULT_EXPIRY = timedelta(days=3)  # 이만큼 묵은 줄은 보내지 않는다 — 메일이 한참 꺼졌다 켜질 때 지난 마감 알림이 한꺼번에 나가지 않게


def _default_expires_at() -> datetime:
    return now() + DEFAULT_EXPIRY


def _build_in_check(column: str, values: object) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in get_args(values))})"


class MailOutbox(Base):
    """last_error는 짧은 까닭 코드뿐이다 — 'mail_off' · 'bad_address' · 'expired' · 'no_address' · '<예외 클래스> <SMTP 코드>'. 서버가 보낸 글 · 주소는 싣지 않는다."""

    __tablename__ = "mail_outbox"
    __table_args__ = (
        CheckConstraint(_build_in_check("state", MailState), name="state"),
        Index("ix_mail_outbox_state_next_attempt_at", "state", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(30))
    to_login: Mapped[str] = mapped_column(String(100))
    # 만든 주소 — 메일이 꺼졌거나 주소로 쓸 수 없는 id면 None(그 줄은 skipped)
    to_address: Mapped[str | None] = mapped_column(String(320), default=None)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    # 같은 키는 한 줄만(예: 마감 전날 알림이 두 번 쌓이지 않게). 유일 제약이 동시에 넣는 경합을 막는다
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True, default=None)
    state: Mapped[str] = mapped_column(String(10), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_error: Mapped[str | None] = mapped_column(String(100), default=None)
    # 이 시각이 지난 줄은 보내지 않고 skipped 'expired'로 — queue_mail이 짧게 줄 수 있다(마감 전날 알림은 마감까지)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_default_expires_at)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
