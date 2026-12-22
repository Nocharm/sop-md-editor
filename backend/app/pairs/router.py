"""짝 줄 · 짝 행 API(D26 · D27) — 읽기만, 로그인한 누구나(D10). 두 원문의 저장된 글을 캐시 없이 읽어 스레드에서 해석한다."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.documents import service as documents
from app.documents.models import Lang, RevisionSource
from app.errors import raise_rule
from app.ids import PathId
from app.media.icons import load_icon_views
from app.dialect import IconView
from app.pairs.check import PairSide, build_pair_side
from app.pairs.rows import PairRow, build_pair_rows, find_pair_line

router = APIRouter(prefix="/api", tags=["pairs"])


class PairLineOut(BaseModel):
    line: int
    found: bool


class PairSideOut(BaseModel):
    line: int
    html: str


class PairIssueOut(BaseModel):
    lang: str
    code: str
    severity: str
    line: int
    args: dict[str, str | int]


class PairRowOut(BaseModel):
    block_id: str
    en: PairSideOut | None
    ko: PairSideOut | None
    issues: list[PairIssueOut]


class PairsOut(BaseModel):
    rows: list[PairRowOut]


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
    await documents.load_revision(session, revision_id)
    texts = await _load_two_texts(session, revision_id)
    found_line, is_found = await run_in_threadpool(_find_line, texts, source_lang, target_lang, line)
    return PairLineOut(line=found_line, found=is_found)


@router.get("/revisions/{revision_id}/pairs", response_model=PairsOut)
async def get_pairs(revision_id: PathId, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> PairsOut:
    await documents.load_revision(session, revision_id)
    texts = await _load_two_texts(session, revision_id)
    icons = {lang: await load_icon_views(session, lang) for lang in ("en", "ko")}
    rows = await run_in_threadpool(_build_rows, texts, icons)
    return PairsOut(rows=[_build_row_out(row) for row in rows])


async def _load_two_texts(session: AsyncSession, revision_id: int) -> dict[str, str]:
    query = select(RevisionSource.lang, RevisionSource.source).where(RevisionSource.revision_id == revision_id)
    texts = {row.lang: row.source for row in (await session.execute(query)).all()}
    if "en" not in texts or "ko" not in texts:
        raise_rule(409, "pairs_need_two_langs")
    return texts


def _find_line(texts: dict[str, str], source_lang: str, target_lang: str, line: int) -> tuple[int, bool]:
    return find_pair_line(build_pair_side(source_lang, texts[source_lang]), build_pair_side(target_lang, texts[target_lang]), line)


def _build_rows(texts: dict[str, str], icons: dict[str, dict[str, IconView]]) -> list[PairRow]:
    en: PairSide = build_pair_side("en", texts["en"])
    ko: PairSide = build_pair_side("ko", texts["ko"])
    return build_pair_rows(en, ko, icons=icons)


def _build_row_out(row: PairRow) -> PairRowOut:
    en, ko = row.sides["en"], row.sides["ko"]
    return PairRowOut(
        block_id=row.block_id,
        en=PairSideOut(line=en[0], html=en[1]) if en is not None else None,
        ko=PairSideOut(line=ko[0], html=ko[1]) if ko is not None else None,
        issues=[PairIssueOut(lang=lang, code=i.code, severity=i.severity, line=i.line, args=dict(i.args)) for lang, i in row.issues],
    )
