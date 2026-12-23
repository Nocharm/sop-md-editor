"""짝 줄 · 짝 행 · 한 문단 보기 API(D26 · D27, 설계 §15 S17) — 읽기는 로그인한 누구나(D10), 조각 고치기는 그 언어의 작성자만. 저장된 두 원문의 해석은 (원문 id, version) 캐시에서(partner.py), 행은 AI의
답과 같은 함수(app.ai.views)로 만든다."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas import SettledDraftsOut
from app.ai.views import build_view_rows, load_answer, load_icons, load_pair_view
from app.auth import get_current_user
from app.db import get_session
from app.documents import service as documents
from app.documents.models import Lang
from app.errors import raise_rule
from app.ids import PathId
from app.pairs.detail import build_pair_detail
from app.pairs.partner import load_both_sides
from app.pairs.pieces import change_pieces
from app.pairs.rows import find_pair_line
from app.pairs.schemas import PairDetailOut, PairsOut, PiecesIn
from app.templates.service import load_rules

router = APIRouter(prefix="/api", tags=["pairs"])

BlockIdPath = Annotated[str, Path(min_length=1, max_length=20)]  # 문단의 표지


class PairLineOut(BaseModel):
    line: int
    found: bool


@router.get("/revisions/{revision_id}/pair-line", response_model=PairLineOut)
async def get_pair_line(
    revision_id: PathId,
    source_lang: Annotated[Lang, Query(alias="from")],
    target_lang: Annotated[Lang, Query(alias="to")],
    line: Annotated[int, Query(ge=0)],
    _: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PairLineOut:
    if source_lang == target_lang:
        raise_rule(422, "pair_same_lang")
    revision = await documents.load_revision(session, revision_id)
    rules = await load_rules(session, revision.rule_set_id)
    stored = await load_both_sides(session, revision_id, steps=rules.numbering_steps)
    if not stored:
        raise_rule(409, "pairs_need_two_langs")
    found_line, is_found = await run_in_threadpool(find_pair_line, stored[source_lang].side, stored[target_lang].side, line)
    return PairLineOut(line=found_line, found=is_found)


@router.get("/revisions/{revision_id}/pairs", response_model=PairsOut)
async def get_pairs(revision_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> PairsOut:
    revision = await documents.load_revision(session, revision_id)
    view = await load_pair_view(session, revision, login_id)
    if view is None:
        raise_rule(409, "pairs_need_two_langs")
    icons = await load_icons(session)
    return PairsOut(rows=await run_in_threadpool(build_view_rows, view, icons))


@router.get("/revisions/{revision_id}/pairs/{block_id}", response_model=PairDetailOut)
async def get_pair_detail(
    revision_id: PathId, block_id: BlockIdPath, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> PairDetailOut:
    """한 문단을 크게 — 행에 든 조항, 언어마다의 글 조각, 앱이 먼저 견준 수 · 단위 · 용어."""
    revision = await documents.load_revision(session, revision_id)
    view = await load_pair_view(session, revision, login_id)
    if view is None:
        raise_rule(409, "pairs_need_two_langs")
    icons = await load_icons(session)
    detail = await run_in_threadpool(build_pair_detail, view, icons, block_id)
    if detail is None:
        raise_rule(404, "pair_block_gone")
    return detail


@router.put("/revisions/{revision_id}/sources/{lang}/blocks/{block_id}/pieces", response_model=SettledDraftsOut)
async def update_pieces(
    revision_id: PathId, lang: Lang, block_id: BlockIdPath, body: PiecesIn, login_id: str = Depends(get_current_user)
) -> SettledDraftsOut:
    """고친 글 조각을 제자리에 — 답은 초안 확인과 같은 꼴이다. 화면에서 본 두 글 가운데 하나라도 바뀌었으면 쓰지 않고 changed에."""
    outcome = await change_pieces(
        revision_id=revision_id, lang=lang, block_id=block_id, seen=(body.hash, body.partner_hash), texts=body.texts, is_confirmed=body.confirm, actor=login_id
    )
    rows, state = await load_answer(outcome.view, {block_id})
    return SettledDraftsOut(rows=rows, changed=list(outcome.changed), state=state)
