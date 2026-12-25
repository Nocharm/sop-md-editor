"""연습 문서인가 — documents.practice_of가 있으면 튜토리얼의 연습 문서다(설계 §15 S36). 문서 목록 · 내 할 일 · 사용량 · 메일 · EQUIS처럼 회사의 문서를 세거나 알리는 곳은 모두 이것으로 뺀다.
순수한 조건과 질의 하나뿐이다 — documents.service와 review.notices가 함께 들이니 다른 모듈을 들이지 않는다(순환 import)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Document, Revision

IS_REAL = Document.practice_of.is_(None)  # 회사의 문서 — Document를 읽는 질의의 조건


async def is_practice_revision(session: AsyncSession, revision_id: int) -> bool:
    query = select(Document.practice_of).join(Revision, Revision.document_id == Document.id).where(Revision.id == revision_id)
    return await session.scalar(query) is not None
