"""사용량 표 usage_days — 하루(KST) · 사람 · 기능마다 한 줄."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class UsageDay(Base):
    """누가 언제 어떤 기능을 썼는지만 남긴다 — **어느 문서인지는 남기지 않는다**(문서 id · 번호 · 제목 칸을 더하지 않는다, 설계 §15 S29).

    feature에 CHECK를 두지 않는 것은 기능을 하나 더할 때마다 리비전이 생기지 않게다 — 값은 features.FEATURE_BY_ROUTE만 낸다.
    """

    __tablename__ = "usage_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    login_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    feature: Mapped[str] = mapped_column(String(20), primary_key=True)
    uses: Mapped[int] = mapped_column(Integer)  # 이어서 쓴 것은 한 번 — counter.STRETCH
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
