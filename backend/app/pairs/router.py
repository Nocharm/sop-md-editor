"""짝 줄 · 짝 행 API(D26 · D27) — 읽기만, 로그인한 누구나(D10). 저장된 두 원문의 해석은 (원문 id, version) 캐시에서(partner.py), 행은 AI의 답과 같은 함수(app.ai.views)로 만든다."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.views import build_view_rows, load_icons, load_pair_view
from app.auth import get_current_user
from app.db import get_session
from app.documents import service as documents
from app.documents.models import Lang
from app.errors import raise_rule
from app.ids import PathId
from app.pairs.partner import load_both_sides
from app.pairs.rows import find_pair_line
from app.pairs.schemas import PairsOut
from app.templates.service import load_rules

router = APIRouter(prefix="/api", tags=["pairs"])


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
