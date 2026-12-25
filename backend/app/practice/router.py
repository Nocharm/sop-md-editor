"""연습 문서 API(설계 §15 S36) — 꼴은 docs/architecture/practice-api.md. 늘 부른 사람의 것만 만든다."""

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.documents.models import Lang
from app.practice.content import PracticeRole
from app.practice.service import settle_practice, start_practice

router = APIRouter(prefix="/api", tags=["practice"])


class StartPracticeIn(BaseModel):
    role: PracticeRole
    lang: Lang  # 주로 쓰는 언어 — 화면 언어


class StartedPracticeOut(BaseModel):
    document_id: int
    revision_id: int


@router.post("/practice", response_model=StartedPracticeOut, status_code=201)
async def create_practice(
    body: StartPracticeIn, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> StartedPracticeOut:
    """처음이든 다시든 같은 길 — 앞의 연습 문서는 사라지고 새 id가 온다."""
    revision = await start_practice(session, login_id=login_id, role=body.role, lang=body.lang)
    return StartedPracticeOut(document_id=revision.document_id, revision_id=revision.id)


@router.post("/practice/settle", status_code=204, response_class=Response)
async def settle(login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> None:
    """작성자 연습의 남은 오류를 한 번에 정리한다 — 원문이 바뀌니 화면은 판을 다시 연다."""
    await settle_practice(session, login_id=login_id)
