"""AI 호출 기록 표 ai_calls — 호출 하나가 한 줄. 글 · 프롬프트 · 답 · 주소 · 토큰은 싣지 않는다(수와 까닭 코드뿐)."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.models import Base

KEEP_DAYS = 30  # 이보다 오래된 줄은 지운다(usage.purge_old_calls) — 관리 화면도 이 기간만 센다


class AiCall(Base):
    """code는 ok · timeout · refused 같은 짧은 코드 하나(llm.py) — busy는 자리가 없어 모델에 묻지 않은 줄, model은 그때 비어 있다.

    pieces는 물은 조각 수, failed는 그 가운데 못 쓴 것의 까닭별 수({"language": 2}) — 둘 다 부르는 쪽이 센 값이고 글은 없다.
    """

    __tablename__ = "ai_calls"
    __table_args__ = (Index("ix_ai_calls_created_at", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    login_id: Mapped[str] = mapped_column(String(100))  # 누른 사람
    feature: Mapped[str] = mapped_column(String(30))  # draft · check · test
    model: Mapped[str] = mapped_column(String(200), default="")
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    code: Mapped[str] = mapped_column(String(30))
    pieces: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[dict[str, int] | None] = mapped_column(JSON, default=None)
