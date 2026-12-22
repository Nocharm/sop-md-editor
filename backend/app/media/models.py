"""그림 표 — icons(아이콘 사전) · icon_aliases(Word 속 그림 파일 → 아이콘) · assets(문서 그림)."""

from datetime import datetime
from typing import Literal, get_args

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.documents.models import Document
from app.models import Base

# 값 목록은 Literal 하나에서 — CHECK 제약과 서비스 타입이 어긋나지 않게(바꾸면 리비전으로 CHECK도 바꾼다)
IconStatus = Literal["provisional", "official", "merged"]


class Icon(Base):
    """아이콘 사전 한 칸 — 누구나 provisional로 올리고 관리자가 official로 올리거나 다른 official로 합친다(D15)."""

    __tablename__ = "icons"
    __table_args__ = (
        CheckConstraint(f"status IN ({', '.join(repr(value) for value in get_args(IconStatus))})", name="status"),
    )

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name_ko: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(30))
    image: Mapped[bytes] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="provisional")
    # 합친 아이콘이 가리키는 official — 합칠 때 옛 별칭도 함께 옮겨 한 걸음이면 끝에 닿는다
    merged_into: Mapped[str | None] = mapped_column(ForeignKey("icons.key"), default=None)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_by: Mapped[str | None] = mapped_column(String(100), default=None)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class IconAlias(Base):
    """Word 속 이 파일(sha256)을 사람이 이은 아이콘(D62). 그림이 서로 다르니 틀렸을 수 있다 — 다음 문서에는 미리 골라져 보일 뿐이고, 그 아이콘이 합쳐지면 치지 않는다."""

    __tablename__ = "icon_aliases"

    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    icon_key: Mapped[str] = mapped_column(ForeignKey("icons.key"))
    linked_by: Mapped[str] = mapped_column(String(100))  # 마지막에 고른 사람 — 잘못 이은 것을 되짚게
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Asset(Base):
    """문서에 붙은 그림 — id는 "a-" + 8자, 원문에는 asset:<id>로 쓴다(D19). 문서를 지우면 함께 지운다."""

    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey(Document.id, ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(30))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    width_mm: Mapped[float | None] = mapped_column(Float, default=None)  # Word에 놓였던 폭(D61) — 인쇄 꼴만 쓴다, 없으면 칸 폭의 80%
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
