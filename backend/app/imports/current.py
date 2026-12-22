"""판에 이어진 지금의 들여오기 — 얼림 · 발행 · 확정 · 다시 들여오기가 함께 읽는다. 한 판에 여럿이면(다시 들여오기) 마지막에 **넣은** 것이 지금 것이다(models.IS_CURRENT).

documents.lifecycle이 부르므로 lifecycle을 들이지 않는다(순환 import).
"""

from collections.abc import Collection, Mapping
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Revision, RevisionSource
from app.errors import raise_rule
from app.imports.access import ImportSituation
from app.imports.models import IS_CURRENT, WordImport, WordImportImage
from app.review.models import ReviewRound


async def load_current_import(session: AsyncSession, revision_id: int) -> WordImport | None:
    """그 판을 만들었거나 마지막으로 바꾼 들여오기 — 아직 넣지 않은 읽기와 갈음된 것은 치지 않는다."""
    query = select(WordImport).where(WordImport.revision_id == revision_id, IS_CURRENT).execution_options(populate_existing=True)
    return (await session.execute(query)).scalar_one_or_none()  # 판마다 하나 — 색인이 지킨다


async def is_awaiting_check(session: AsyncSession, revision_id: int) -> bool:
    """들여온 뒤 원래 Word와 아직 대조하지 않은 판인가 — 얼림을 막는다(D66)."""
    current = await load_current_import(session, revision_id)
    return current is not None and current.state == "created"


async def find_unchecked_revisions(session: AsyncSession, revision_ids: Collection[int]) -> set[int]:
    """이 판들 가운데 대조를 끝내지 않은 들여온 판. 문서 목록이 부른다."""
    if not revision_ids:
        return set()
    query = select(WordImport.revision_id).where(WordImport.revision_id.in_(revision_ids), IS_CURRENT, WordImport.state == "created")
    return {revision_id for revision_id in await session.scalars(query) if revision_id is not None}


async def load_situation(session: AsyncSession, revision: Revision, current: WordImport | None) -> ImportSituation:
    """한 판의 판정 재료 — 쓰기는 판을 잠근 뒤 부른다."""
    latest_seq = await session.scalar(select(func.max(Revision.seq)).where(Revision.document_id == revision.document_id))
    has_file = bool(await session.scalar(select(WordImport.data.is_not(None)).where(WordImport.id == current.id))) if current is not None else False
    open_round = select(ReviewRound.id).where(ReviewRound.revision_id == revision.id, ReviewRound.state == "open").limit(1)
    authors = await session.scalars(select(RevisionSource.author_login).where(RevisionSource.revision_id == revision.id))
    return ImportSituation(
        revision_state=revision.state,
        is_latest=revision.seq == latest_seq,
        import_state=current.state if current is not None else None,
        has_file=has_file,
        has_open_round=await session.scalar(open_round) is not None,
        authors=frozenset(authors),
    )


async def supersede_imports(session: AsyncSession, revision_id: int, at: datetime) -> None:
    """그 판의 지금 들여오기를 갈음된 것으로 — 새 읽기를 넣기 바로 앞에 부른다(지금 것은 판마다 하나다). 앞 Word는 더 견줄 것이 아니라 바이트를 바로 지운다 —
    대외비를 발행까지 두지 않는다. 이름 · 해시 · 보고는 남는다. commit은 부르는 쪽."""
    query = update(WordImport).where(WordImport.revision_id == revision_id, IS_CURRENT).values(superseded_at=at, data=None)
    await session.execute(query.execution_options(synchronize_session=False))


async def check_seen_versions(session: AsyncSession, revision_id: int, versions: Mapping[str, int]) -> None:
    """화면이 본 version이 지금 원문들의 것과 모두 같은지 — 하나라도 다르거나, 그 사이 언어가 더해져 본 적이 없으면 version_conflict. 어느 언어인지도 알린다: 화면이 그 글을
    열어 보게 한다. 판을 잠근 뒤에 부른다."""
    query = select(RevisionSource.lang, RevisionSource.version).where(RevisionSource.revision_id == revision_id)
    current: dict[str, int] = dict((await session.execute(query)).tuples().all())
    moved_on = next((lang for lang in sorted({*current, *versions}) if versions.get(lang) != current.get(lang)), None)
    if moved_on is not None:
        raise_rule(409, "version_conflict", current_version=current.get(moved_on, 0), lang=moved_on)


async def delete_word_files(session: AsyncSession, revision_id: int) -> None:
    """그 판에 이어진 원래 Word의 바이트와 남은 그림 — 발행할 때(D67). 해시 · 이름 · 보고 · 표지 표는 남는다. 아직 적용하지 않은 읽기는 7일 규칙이
    지운다(cleanup). commit은 부르는 쪽(발행과 한 트랜잭션)."""
    mine = (WordImport.revision_id == revision_id, WordImport.state != "read")
    without_sync = {"synchronize_session": False}  # 이 세션이 쥔 행을 다시 맞출 것이 없다 — 바이트는 물을 때만 읽는 칸이라 파이썬에서 조건을 볼 수도 없다
    await session.execute(delete(WordImportImage).where(WordImportImage.import_id.in_(select(WordImport.id).where(*mine))).execution_options(**without_sync))
    await session.execute(update(WordImport).where(*mine, WordImport.data.is_not(None)).values(data=None).execution_options(**without_sync))
