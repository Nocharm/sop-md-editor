"""template_rule_sets — 문서 종류마다 판을 쌓는 검사 규칙 표(활성 = 가장 큰 version)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.models import Base


class TemplateRuleSet(Base):
    __tablename__ = "template_rule_sets"
    __table_args__ = (UniqueConstraint("kind", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    rules: Mapped[dict[str, Any]] = mapped_column(JSON)
    skeleton: Mapped[dict[str, str]] = mapped_column(JSON)  # {"en": 글, "ko": 글} — 새 문서 뼈대
    created_by: Mapped[str] = mapped_column(String(100))  # 로그인 id 또는 "seed"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
