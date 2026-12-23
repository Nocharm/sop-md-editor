"""판에 붙는 들여오기 요약 — RevisionOut.imported · RevisionOut.reimport. 문서 화면이 판 목록을 그릴 때마다 부르므로 보고 · 파일은 읽지 않는다."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.clock import as_kst
from app.documents.schemas import PrintFileOut, RevisionImportOut
from app.documents.service import RevisionView
from app.imports.access import ImportSituation, ReimportMode, find_allowed_reimport, list_import_actions
from app.imports.current import find_documents_from_word, has_any_file
from app.imports.models import IS_CURRENT, WordImport
from app.review.views import load_people
from app.sysadmin import is_sysadmin


@dataclass(frozen=True)
class ImportSummary:
    imported: RevisionImportOut | None  # Word에서 들여온 판이면
    reimport: ReimportMode | None  # 이 사람이 지금 이 판에 다시 들여올 수 있으면 그 갈래


def build_print_out(row: WordImport) -> PrintFileOut | None:
    """함께 올린 출력물의 이름과 크기 — 없으면 None. 바이트는 읽지 않는다."""
    return PrintFileOut(name=row.print_name, size=row.print_size or 0) if row.print_name is not None else None


async def load_import_summaries(
    session: AsyncSession, views: Sequence[RevisionView], *, login_id: str, latest_seq: int, open_round_ids: Collection[int]
) -> dict[int, ImportSummary]:
    """판마다 하나 — 판이 몇이든 질의 둘(확정한 사람이 있으면 셋). 한 판에 여럿이면(다시 들여오기) 지금 것(IS_CURRENT)이다. latest_seq는 그 문서의 마지막 판 차례,
    open_round_ids는 검토 차수가 열린 판 — 부르는 쪽이 이미 읽은 것이다."""
    columns = (
        WordImport.revision_id, WordImport.state, WordImport.must_count, WordImport.confirmed_by, WordImport.confirmed_at, WordImport.print_name, WordImport.print_size,
    )  # fmt: skip
    query = (
        select(WordImport, WordImport.data.is_not(None), has_any_file(WordImport.revision_id))
        .where(WordImport.revision_id.in_([view.revision.id for view in views]), IS_CURRENT)
        .options(load_only(*columns))
    )
    rows = {row.revision_id: (row, has_file, has_any) for row, has_file, has_any in (await session.execute(query)).tuples().all()}
    from_word = await find_documents_from_word(session, {view.document.id for view in views})
    people = await load_people(session, [row.confirmed_by for row, _, _ in rows.values()])
    sysadmin = is_sysadmin(login_id)
    summaries: dict[int, ImportSummary] = {}
    for view in views:
        row, has_file, has_any = rows.get(view.revision.id, (None, False, False))
        situation = ImportSituation(
            revision_state=view.revision.state,
            is_latest=view.revision.seq == latest_seq,
            import_state=row.state if row is not None else None,
            is_from_word=view.document.id in from_word,
            has_file=has_any,
            has_current_file=has_file,
            has_open_round=view.revision.id in open_round_ids,
            authors=frozenset(meta.author_login for meta in view.sources),
        )
        imported = (
            RevisionImportOut(
                import_id=row.id,
                is_confirmed=row.state == "confirmed",
                confirmed_by=people[row.confirmed_by] if row.confirmed_by else None,
                confirmed_at=as_kst(row.confirmed_at) if row.confirmed_at else None,
                must_count=row.must_count,
                has_file=has_file,
                print=build_print_out(row),
                actions=list_import_actions(situation, login_id=login_id, sysadmin=sysadmin),
            )
            if row is not None
            else None
        )
        summaries[view.revision.id] = ImportSummary(imported, find_allowed_reimport(situation, login_id=login_id, sysadmin=sysadmin))
    return summaries
