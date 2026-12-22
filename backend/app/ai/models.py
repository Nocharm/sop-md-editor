"""AI 표 둘 — ai_calls(호출 하나가 한 줄. 글 · 프롬프트 · 답 · 주소 · 토큰은 싣지 않는다, 수와 까닭 코드뿐)와 ai_pair_checks(번역 확인의 결과, 두 글의 해시에 붙는다)."""

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.ai.check_replies import MAX_NOTE_CHARS, MAX_WORD_CHARS, PAIR_VERDICTS
from app.documents.models import build_in_check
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


class AiPairCheck(Base):
    """번역 확인의 결과 한 줄 — 열쇠는 (문서, 영어 글 해시, 한국어 글 해시)다. 두 글 가운데 하나라도 바뀌면 다른 열쇠가 되어 이 줄은 저절로 안 쓰이고(낡음을 따로 적지 않는다),
    다음 판에서 글이 그대로면 같은 줄을 다시 쓴다. verdict가 ok인 줄도 남긴다(본 짝의 수 · 다시 묻지 않기). dismissed_*는 사람이 "문제없음"으로 닫은 것 — 누가 언제."""

    __tablename__ = "ai_pair_checks"
    __table_args__ = (
        UniqueConstraint("document_id", "en_hash", "ko_hash"),
        CheckConstraint(build_in_check("verdict", PAIR_VERDICTS), name="verdict"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    en_hash: Mapped[str] = mapped_column(String(64))  # PairBlock.text_hash — 초안 확인이 쓰는 것과 같은 해시
    ko_hash: Mapped[str] = mapped_column(String(64))
    verdict: Mapped[str] = mapped_column(String(10))
    en_word: Mapped[str] = mapped_column(String(MAX_WORD_CHARS), default="")  # 다른 낱말 — 그 글에 정말 있는 것만, 없으면 빈 글
    ko_word: Mapped[str] = mapped_column(String(MAX_WORD_CHARS), default="")
    note_en: Mapped[str] = mapped_column(String(MAX_NOTE_CHARS), default="")  # 까닭 한 문장 — 글로만(HTML · 링크 없음)
    note_ko: Mapped[str] = mapped_column(String(MAX_NOTE_CHARS), default="")
    model: Mapped[str] = mapped_column(String(200), default="")
    prompt_version: Mapped[int] = mapped_column(Integer, default=0)  # llm.PROMPT_VERSIONS["check"] — 어느 프롬프트로 물은 결과인지
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    dismissed_by: Mapped[str | None] = mapped_column(String(100), default=None)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
