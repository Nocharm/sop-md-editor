"""판에 이어진 지금의 들여오기 — 얼림 · 발행 · 확정 · 다시 들여오기가 함께 읽는다. 한 판에 여럿이면(다시 들여오기) 마지막에 **넣은** 것이 지금 것이다(models.IS_CURRENT).

documents.lifecycle이 부르므로 lifecycle을 들이지 않는다(순환 import).
"""

from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.documents.models import Revision, RevisionEvent, RevisionSource
from app.errors import raise_rule
from app.imports.access import ImportSituation
from app.imports.models import FILES_GONE, IS_CURRENT, WordImport, WordImportImage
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
    open_round = select(ReviewRound.id).where(ReviewRound.revision_id == revision.id, ReviewRound.state == "open").limit(1)
    authors = await session.scalars(select(RevisionSource.author_login).where(RevisionSource.revision_id == revision.id))
    return ImportSituation(
        revision_state=revision.state,
        is_latest=revision.seq == latest_seq,
        import_state=current.state if current is not None else None,
        is_from_word=bool(await find_documents_from_word(session, [revision.document_id])),
        has_file=bool(await session.scalar(select(has_any_file(revision.id)))),
        has_current_file=current is not None and bool(await session.scalar(select(WordImport.data.is_not(None)).where(WordImport.id == current.id))),
        has_open_round=await session.scalar(open_round) is not None,
        authors=frozenset(authors),
    )


async def find_documents_from_word(session: AsyncSession, document_ids: Collection[int]) -> set[int]:
    """이 문서들 가운데 어느 판이든 Word에서 온 적이 있는 것."""
    query = select(Revision.document_id).join(WordImport, WordImport.revision_id == Revision.id).where(Revision.document_id.in_(document_ids), WordImport.applied_at.is_not(None))
    return set(await session.scalars(query.distinct()))


def has_any_file(revision_id: Any) -> Any:  # noqa: ANN401 -- 판 id나 그 칸(바깥 질의와 잇는다)
    """그 판에 넣은 Word 가운데 바이트가 남은 것이 있나(SQL 조건) — 갈음된 것도 되돌렸을 때 견줄 것이라 발행까지 남는다."""
    row = aliased(WordImport)
    return exists().where(row.revision_id == revision_id, row.applied_at.is_not(None), row.data.is_not(None))


async def lock_imports(session: AsyncSession, revision_id: int) -> None:
    """그 판에 넣은 들여오기를 모두 잠근다 — 잠그는 차례는 늘 판 → 들여오기 → 원문이다. 판을 잠근 뒤에 부른다."""
    query = select(WordImport.id).where(WordImport.revision_id == revision_id, WordImport.applied_at.is_not(None)).order_by(WordImport.id)
    await session.execute(query.with_for_update())


async def supersede_imports(session: AsyncSession, revision_id: int, at: datetime) -> None:
    """그 판의 지금 들여오기를 갈음된 것으로 — 다른 것을 지금 것으로 하기 바로 앞에 부른다(지금 것은 판마다 하나다). 원래 Word는 그대로 둔다: 저장 기록으로 되돌리면 다시 견줄 것이라
    발행할 때 함께 지운다(D67). commit은 부르는 쪽."""
    query = update(WordImport).where(WordImport.revision_id == revision_id, IS_CURRENT).values(superseded_at=at)
    await session.execute(query.execution_options(synchronize_session=False))


def find_text_import(payloads: Iterable[Mapping[str, Any]], lang: str, version: int) -> int | None:
    """그 언어의 그 version의 글이 온 들여오기 — 글을 통째로 바꾼 사건(import, 다른 Word의 글로 되돌린 restore)을 일어난 차례로 받는다. 사건마다 `versions`에 그때 쓴 언어의
    version이 있고(새 문서로 들여온 것은 모두 1), 그 뒤 사람이 고친 글은 그 Word의 글로 친다. 들여오기 전의 글이나 사람이 더한 언어면 None.

    시각이 아니라 version으로 찾는다: 들여오기 앞뒤의 글은 같은 시각에 적히고, 되돌리기로 다시 적용한 것은 넣은 때가 바뀌며, 이번 Word에 없어 그대로 둔 언어의 글은 그
    전 Word의 것이다."""
    found: int | None = None
    for payload in payloads:
        versions = payload.get("versions") or dict.fromkeys(payload.get("langs", ()), 1)
        if lang in versions and versions[lang] <= version:
            found = payload.get("import_id")
    return found


async def follow_restored_text(session: AsyncSession, revision_id: int, *, lang: str, replaced: int, restored: int, at: datetime) -> dict[str, Any]:
    """저장 기록으로 되돌리면 지금 들여오기도 그 글의 것으로 — 되돌린 글이 지금 글과 다른 Word에서 왔으면 그 Word를 다시 적용한 것으로 하고(보고 · 원래 Word가 그것이 된다), 들여오기 전의
    글이면 지금 것의 확정만 푼다. 어느 쪽이든 대조한 적 없는 글이라 확정 전이다(D66). 같은 Word의 글끼리면 사람이 고친 것과 같아 아무것도 바꾸지 않는다.

    replaced · restored는 그 언어의 지금 글과 기록의 version. 판과 들여오기를 잠근 뒤, 원문을 쓰기 전에 부른다. 사건 restore에 함께 적을 것을 돌려준다 — 다음 되돌리기가 이것을 읽는다."""
    current = await load_current_import(session, revision_id)
    if current is None:
        return {}
    query = select(RevisionEvent.payload).where(RevisionEvent.revision_id == revision_id, RevisionEvent.kind.in_(("import", "restore"))).order_by(RevisionEvent.id)
    payloads = (await session.scalars(query)).all()
    source_id = find_text_import(payloads, lang, restored)
    if source_id == find_text_import(payloads, lang, replaced):
        return {}
    unchecked = {"state": "created", "confirmed_by": None, "confirmed_at": None}
    if source_id is None or source_id == current.id:
        await _update_import(session, current.id, unchecked)
    else:
        await supersede_imports(session, revision_id, at)
        await _update_import(session, source_id, {**unchecked, "applied_at": at, "superseded_at": None})
    return {"import_id": source_id, "versions": {lang: replaced + 1}}


async def _update_import(session: AsyncSession, import_id: int, values: Mapping[str, Any]) -> None:
    await session.execute(update(WordImport).where(WordImport.id == import_id).values(**values).execution_options(synchronize_session=False))


async def check_seen_versions(session: AsyncSession, revision_id: int, versions: Mapping[str, int]) -> None:
    """화면이 본 version이 지금 원문들의 것과 모두 같은지 — 하나라도 다르거나, 그 사이 언어가 더해져 본 적이 없으면 version_conflict. 어느 언어인지도 알린다: 화면이 그 글을
    열어 보게 한다. 판을 잠근 뒤에 부른다."""
    query = select(RevisionSource.lang, RevisionSource.version).where(RevisionSource.revision_id == revision_id)
    current: dict[str, int] = dict((await session.execute(query)).tuples().all())
    moved_on = next((lang for lang in sorted({*current, *versions}) if versions.get(lang) != current.get(lang)), None)
    if moved_on is not None:
        raise_rule(409, "version_conflict", current_version=current.get(moved_on, 0), lang=moved_on)


async def delete_word_files(session: AsyncSession, document_id: int) -> None:
    """그 문서에 넣은 원래 Word 모두의 바이트 · 출력물 PDF와 남은 그림 — 발행할 때(D67 · S14), 갈음된 것까지. 해시 · Word 이름 · 보고 · 표지 표는 남는다. 아직 적용하지 않은 읽기는
    7일 규칙이 지운다(cleanup). commit은 부르는 쪽(발행과 한 트랜잭션)."""
    mine = (WordImport.revision_id.in_(select(Revision.id).where(Revision.document_id == document_id)), WordImport.applied_at.is_not(None))
    without_sync = {"synchronize_session": False}  # 이 세션이 쥔 행을 다시 맞출 것이 없다 — 바이트는 물을 때만 읽는 칸이라 파이썬에서 조건을 볼 수도 없다
    await session.execute(delete(WordImportImage).where(WordImportImage.import_id.in_(select(WordImport.id).where(*mine))).execution_options(**without_sync))
    await session.execute(update(WordImport).where(*mine).values(**FILES_GONE).execution_options(**without_sync))
