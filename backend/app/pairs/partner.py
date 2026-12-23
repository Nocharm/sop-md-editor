"""저장된 원문을 해석해 둔다(D25 · D30) — 미리보기가 타자마다 와도, AI 초안을 묶음마다 넣어도 50만 자 원문을 다시 해석하지 않게 (원문 id, version)으로 캐시한다. DB를 읽으므로 순수 app.pairs 밖에 둔다."""

from collections import OrderedDict
from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dialect.numbers import StepNumbers
from app.documents.models import RevisionSource
from app.pairs.check import PairSide, build_pair_side

PARTNER_CACHE_SIZE = 8  # 프로세스 안에 둘 해석 결과 수 — 늘리면 메모리가(원문 하나가 수십 MB까지) 는다. 단일 워커라 잠금이 없다

_cache: OrderedDict[tuple[int, int], PairSide] = OrderedDict()


@dataclass(frozen=True)
class StoredSide:
    """저장된 원문 하나와 그 version의 해석."""

    source_id: int
    version: int
    author_login: str
    side: PairSide


def clear_partner_cache() -> None:
    _cache.clear()


async def load_partner_side(session: AsyncSession, revision_id: int, mine_lang: str, *, steps: StepNumbers) -> PairSide | None:
    """mine_lang이 아닌 언어의 저장된 원문 — 없으면(한 언어뿐인 판) None. 먼저 id · version만 읽고, 캐시에 없을 때만 글을 읽어 스레드에서 해석한다. steps는 그 판의 규칙 —
    판이 쥔 규칙은 바뀌지 않으니 캐시의 열쇠에는 넣지 않는다."""
    head = (
        await session.execute(
            select(RevisionSource.id, RevisionSource.version, RevisionSource.lang)
            .where(RevisionSource.revision_id == revision_id, RevisionSource.lang != mine_lang)
            .order_by(RevisionSource.id)
            .limit(1)
        )
    ).first()
    if head is None:
        return None
    return (await _load_side(session, head.id, head.version, head.lang, steps))[1]


async def load_both_sides(session: AsyncSession, revision_id: int, *, steps: StepNumbers) -> dict[str, StoredSide]:
    """두 언어의 저장된 원문(D25 — 친 글이 아니다) — 짝 보기와 AI 초안이 함께 본다. 한 언어뿐이면 해석하지 않고 빈 것."""
    return await load_sides(session, revision_id, steps=steps, min_count=2)


async def load_sides(session: AsyncSession, revision_id: int, *, steps: StepNumbers, min_count: int = 1) -> dict[str, StoredSide]:
    """판의 저장된 원문 모두, 언어 차례(영어 먼저) — 점검 보고서는 한 언어뿐인 판도 본다. min_count보다 적으면 해석하지 않고 빈 것."""
    query = (
        select(RevisionSource.id, RevisionSource.version, RevisionSource.lang, RevisionSource.author_login)
        .where(RevisionSource.revision_id == revision_id)
        .order_by(RevisionSource.lang)
    )
    heads = (await session.execute(query)).all()
    stored: dict[str, StoredSide] = {}
    for head in heads if len(heads) >= min_count else ():
        version, side = await _load_side(session, head.id, head.version, head.lang, steps)
        stored[head.lang] = StoredSide(head.id, version, head.author_login, side)
    return stored


async def load_versions(session: AsyncSession, revision_id: int) -> dict[str, tuple[int, int]]:
    """언어 → (원문 id, version) — 글을 읽지 않는다. 잠근 뒤 "계획할 때 본 두 글이 그대로인가"만 볼 때."""
    query = select(RevisionSource.lang, RevisionSource.id, RevisionSource.version).where(RevisionSource.revision_id == revision_id)
    return {lang: (source_id, version) for lang, source_id, version in (await session.execute(query)).all()}


def keep_side(source_id: int, version: int, side: PairSide) -> None:
    """그 version의 해석을 둔다 — AI 초안은 쓰기 전에 확인하느라 이미 해석했으니 다음 요청이 다시 하지 않게. 같은 원문의 지난 version은 더 묻는 곳이 없어 자리를 비운다."""
    for old in [key for key in _cache if key[0] == source_id and key[1] < version]:
        del _cache[old]
    _cache[(source_id, version)] = side
    _cache.move_to_end((source_id, version))
    while len(_cache) > PARTNER_CACHE_SIZE:
        _cache.popitem(last=False)


async def _load_side(session: AsyncSession, source_id: int, version: int, lang: str, steps: StepNumbers) -> tuple[int, PairSide]:
    """(해석한 글의 version, 해석) — version을 읽은 뒤 저장이 끼었으면 새 글과 새 version이다."""
    cached = _cache.get((source_id, version))
    if cached is not None:
        _cache.move_to_end((source_id, version))
        return version, cached
    row = (await session.execute(select(RevisionSource.source, RevisionSource.version).where(RevisionSource.id == source_id))).one()
    side = await run_in_threadpool(build_pair_side, lang, row.source, steps=steps)
    keep_side(source_id, row.version, side)
    return row.version, side
