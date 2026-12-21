"""PDF 표 — revision_pdfs(얼린 판의 PDF 보관본, 언어마다 하나)."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.documents.models import Revision
from app.models import Base


class RevisionPdf(Base):
    """얼릴 때 뽑은 PDF(D14) — 얼린 · 발행 판은 다시 조판하지 않고 이것을 준다. 판을 지우면 함께 지운다."""

    __tablename__ = "revision_pdfs"
    __table_args__ = (UniqueConstraint("revision_id", "lang"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey(Revision.id, ondelete="CASCADE"))
    lang: Mapped[str] = mapped_column(String(2))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
