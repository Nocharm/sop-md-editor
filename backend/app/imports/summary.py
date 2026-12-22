"""판에 붙는 들여오기 요약 — RevisionOut.imported. 문서 화면이 판 목록을 그릴 때마다 부르므로 보고 · 파일은 읽지 않는다."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.clock import as_kst
from app.documents.schemas import RevisionImportOut
from app.documents.service import RevisionView
from app.imports.access import list_import_actions
from app.imports.models import WordImport
from app.review.views import load_people
from app.sysadmin import is_sysadmin


async def load_import_outs(session: AsyncSession, views: Sequence[RevisionView], *, login_id: str) -> dict[int, RevisionImportOut]:
    """들여온 판만 — 판이 몇이든 질의 하나(확정한 사람이 있으면 둘). 한 판에 여럿이면(다시 들여오기) 마지막 것이다."""
    authors = {view.revision.id: {meta.author_login for meta in view.sources} for view in views}
    columns = (WordImport.revision_id, WordImport.state, WordImport.must_count, WordImport.confirmed_by, WordImport.confirmed_at)
    query = (
        select(WordImport, WordImport.data.is_not(None))
        .where(WordImport.revision_id.in_(authors), WordImport.state != "read")
        .options(load_only(*columns))
        .order_by(WordImport.id)
    )
    rows = (await session.execute(query)).tuples().all()
    people = await load_people(session, [row.confirmed_by for row, _ in rows])
    sysadmin = is_sysadmin(login_id)
    return {
        row.revision_id: RevisionImportOut(
            import_id=row.id,
            is_confirmed=row.state == "confirmed",
            confirmed_by=people[row.confirmed_by] if row.confirmed_by else None,
            confirmed_at=as_kst(row.confirmed_at) if row.confirmed_at else None,
            must_count=row.must_count,
            has_file=has_file,
            actions=list_import_actions(authors[row.revision_id], login_id=login_id, sysadmin=sysadmin, has_file=has_file),
        )
        for row, has_file in rows
        if row.revision_id is not None
    }
