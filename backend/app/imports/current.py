"""판에 이어진 지금의 들여오기 — 얼림 · 발행 · 확정 · 다시 들여오기가 함께 읽는다. 한 판에 여럿이면(다시 들여오기) 마지막 것이 지금 것이다.

documents.lifecycle이 부르므로 lifecycle을 들이지 않는다(순환 import).
"""

from collections.abc import Collection, Mapping

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Revision, RevisionSource
from app.errors import raise_rule
from app.imports.access import ImportSituation
from app.imports.models import WordImport, WordImportImage
from app.review.models import ReviewRound


async def load_current_import(session: AsyncSession, revision_id: int) -> WordImport | None:
    """그 판을 만들었거나 마지막으로 바꾼 들여오기 — 아직 적용하지 않은 읽기(read)는 치지 않는다."""
    query = (
        select(WordImport)
        .where(WordImport.revision_id == revision_id, WordImport.state != "read")
        .order_by(WordImport.id.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(query)).scalar_one_or_none()


async def is_awaiting_check(session: AsyncSession, revision_id: int) -> bool:
    """들여온 뒤 원래 Word와 아직 대조하지 않은 판인가 — 얼림을 막는다(D66)."""
    current = await load_current_import(session, revision_id)
    return current is not None and current.state == "created"


async def find_unchecked_revisions(session: AsyncSession, revision_ids: Collection[int]) -> set[int]:
    """이 판들 가운데 대조를 끝내지 않은 들여온 판 — 판마다 마지막 들여오기만 본다. 문서 목록이 부른다."""
    if not revision_ids:
        return set()
    query = select(WordImport.revision_id, WordImport.state).where(WordImport.revision_id.in_(revision_ids), WordImport.state != "read").order_by(WordImport.id)
    states: dict[int, str] = {}
    for revision_id, state in (await session.execute(query)).tuples():
        if revision_id is not None:
            states[revision_id] = state
    return {revision_id for revision_id, state in states.items() if state == "created"}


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


async def check_seen_versions(session: AsyncSession, revision_id: int, versions: Mapping[str, int]) -> None:
    """화면이 본 version이 지금 원문들의 것과 모두 같은지 — 하나라도 다르거나, 그 사이 언어가 더해져 본 적이 없으면 version_conflict. 판을 잠근 뒤에 부른다."""
    query = select(RevisionSource.lang, RevisionSource.version).where(RevisionSource.revision_id == revision_id).order_by(RevisionSource.lang)
    current: dict[str, int] = dict((await session.execute(query)).tuples().all())
    if dict(versions) != current:
        moved_on = [version for lang, version in current.items() if versions.get(lang) != version]
        raise_rule(409, "version_conflict", current_version=moved_on[0] if moved_on else max(current.values()))


async def delete_word_files(session: AsyncSession, revision_id: int) -> None:
    """그 판에 이어진 원래 Word의 바이트와 남은 그림 — 발행할 때(D67). 해시 · 이름 · 보고 · 표지 표는 남는다. 아직 적용하지 않은 읽기는 7일 규칙이
    지운다(cleanup). commit은 부르는 쪽(발행과 한 트랜잭션)."""
    mine = (WordImport.revision_id == revision_id, WordImport.state != "read")
    without_sync = {"synchronize_session": False}  # 이 세션이 쥔 행을 다시 맞출 것이 없다 — 바이트는 물을 때만 읽는 칸이라 파이썬에서 조건을 볼 수도 없다
    await session.execute(delete(WordImportImage).where(WordImportImage.import_id.in_(select(WordImport.id).where(*mine))).execution_options(**without_sync))
    await session.execute(update(WordImport).where(*mine, WordImport.data.is_not(None)).values(data=None).execution_options(**without_sync))
