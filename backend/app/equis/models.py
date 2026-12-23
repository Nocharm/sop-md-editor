"""EQUIS 조회 결과 표 equis_lookups — 문서 번호마다 한 줄. 화면은 늘 이 줄을 읽고 웹훅을 기다리지 않는다."""

from datetime import datetime
from typing import Any, Literal

from sqlalchemy import JSON, CheckConstraint, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.documents.models import build_in_check
from app.models import Base

LookupState = Literal["found", "not_found", "unavailable"]


class EquisLookup(Base):
    """fetched_at은 EQUIS가 마지막으로 답한 때(있음 · 없음), failed_at은 그 뒤 실패한 때다(답을 받으면 비운다). 실패는 state와 그 두 칸만 바꾼다 — facts는 앞에 받은 것이 남는다.

    문서의 doc_no와는 다듬은 번호(rules.read_number)로 이어지고 FK가 없다 — 번호는 저장마다 바뀔 수 있고, 새 문서 창은 문서보다 먼저 묻는다.
    """

    __tablename__ = "equis_lookups"
    __table_args__ = (CheckConstraint(build_in_check("state", LookupState), name="state"),)

    doc_number: Mapped[str] = mapped_column(String(100), primary_key=True)
    state: Mapped[str] = mapped_column(String(11))
    facts: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True), default=None)  # rules.DocFacts — 사람 이름 칸은 없다
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    failure: Mapped[str | None] = mapped_column(String(100), default=None)  # client.EquisUnavailable의 reason
