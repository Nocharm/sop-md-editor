"""다른 언어의 저장된 원문을 해석해 둔다(D25 · D30) — 미리보기가 타자마다 와도 50만 자 원문을 다시 해석하지 않게 (원문 id, version)으로 캐시한다. DB를 읽으므로 순수 app.pairs 밖에 둔다."""

from collections import OrderedDict

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import RevisionSource
from app.pairs.check import PairSide, build_pair_side

PARTNER_CACHE_SIZE = 8  # 프로세스 안에 둘 해석 결과 수 — 늘리면 메모리가(원문 하나가 수십 MB까지) 는다. 단일 워커라 잠금이 없다

_cache: OrderedDict[tuple[int, int], PairSide] = OrderedDict()


def clear_partner_cache() -> None:
    _cache.clear()


async def load_partner_side(session: AsyncSession, revision_id: int, mine_lang: str) -> PairSide | None:
    """mine_lang이 아닌 언어의 저장된 원문 — 없으면(한 언어뿐인 판) None. 먼저 id · version만 읽고, 캐시에 없을 때만 글을 읽어 스레드에서 해석한다."""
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
    key = (head.id, head.version)
    cached = _cache.get(key)
    if cached is not None:
        _cache.move_to_end(key)
        return cached
    row = (await session.execute(select(RevisionSource.source, RevisionSource.version).where(RevisionSource.id == head.id))).one()
    side = await run_in_threadpool(build_pair_side, head.lang, row.source)
    if row.version == head.version:  # 두 읽기 사이에 저장이 끼었으면 캐시하지 않는다 — 열쇠와 글이 어긋나지 않게
        _cache[key] = side
        while len(_cache) > PARTNER_CACHE_SIZE:
            _cache.popitem(last=False)
    return side
