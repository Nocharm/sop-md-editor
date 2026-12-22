"""판에 붙는 들여오기 요약 — RevisionOut.imported. 문서 화면이 판 목록을 그릴 때마다 부르므로 보고 · 파일은 읽지 않는다."""

from collections.abc import Collection, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.clock import as_kst
from app.documents.schemas import RevisionImportOut
from app.documents.service import RevisionView
from app.imports.access import ImportSituation, list_import_actions
from app.imports.models import WordImport
from app.review.views import load_people
from app.sysadmin import is_sysadmin


async def load_import_outs(
    session: AsyncSession, views: Sequence[RevisionView], *, login_id: str, latest_seq: int, open_round_ids: Collection[int]
) -> dict[int, RevisionImportOut]:
    """들여온 판만 — 판이 몇이든 질의 하나(확정한 사람이 있으면 둘). 한 판에 여럿이면(다시 들여오기) 마지막 것이다. latest_seq는 그 문서의 마지막 판 차례,
    open_round_ids는 검토 차수가 열린 판 — 부르는 쪽이 이미 읽은 것이다."""
    by_id = {view.revision.id: view for view in views}
    columns = (WordImport.revision_id, WordImport.state, WordImport.must_count, WordImport.confirmed_by, WordImport.confirmed_at)
    query = (
        select(WordImport, WordImport.data.is_not(None))
        .where(WordImport.revision_id.in_(by_id), WordImport.state != "read")
        .options(load_only(*columns))
        .order_by(WordImport.id)
    )
    rows = {row.revision_id: (row, has_file) for row, has_file in (await session.execute(query)).tuples().all()}
    people = await load_people(session, [row.confirmed_by for row, _ in rows.values()])
    sysadmin = is_sysadmin(login_id)
    outs: dict[int, RevisionImportOut] = {}
    for revision_id, (row, has_file) in rows.items():
        if revision_id is None:
            continue
        view = by_id[revision_id]
        situation = ImportSituation(
            revision_state=view.revision.state,
            is_latest=view.revision.seq == latest_seq,
            import_state=row.state,
            has_file=has_file,
            has_open_round=revision_id in open_round_ids,
            authors=frozenset(meta.author_login for meta in view.sources),
        )
        outs[revision_id] = RevisionImportOut(
            import_id=row.id,
            is_confirmed=row.state == "confirmed",
            confirmed_by=people[row.confirmed_by] if row.confirmed_by else None,
            confirmed_at=as_kst(row.confirmed_at) if row.confirmed_at else None,
            must_count=row.must_count,
            has_file=has_file,
            actions=list_import_actions(situation, login_id=login_id, sysadmin=sysadmin),
        )
    return outs
