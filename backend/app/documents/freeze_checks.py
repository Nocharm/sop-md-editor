"""확정을 막는 것 모으기 — 언어마다의 검사 모음 · 두 언어의 짝 검사 · 확정할 때만 보는 검사. 확정(lifecycle.freeze_revision)과 점검 보고서(app/checks/report.py)가 이 함수 하나를 쓴다: 보고서의
막음이 곧 확정이 거절하는 까닭이다. 원문을 읽는 것은 부르는 쪽 — 확정은 잠근 채 읽은 글로, 보고서는 저장된 글의 해석(캐시)으로."""

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.checks.collect import SourceContext, collect_checks, load_source_context
from app.dialect import Issue, ParsedDocument
from app.documents.models import Document, Revision
from app.documents.service import load_document
from app.imports.current import is_awaiting_check
from app.pairs import PairSide, check_pairs


async def gather_freeze_issues(session: AsyncSession, revision: Revision, sides: Sequence[PairSide]) -> dict[str, list[Issue]]:
    """언어 → 그 원문에 선 이슈 모두(막음 · 경고), 줄 차례. sides는 원문마다 하나(언어 차례) — 대조를 끝내지 않은 것은 판 전체의 것이라 첫 원문에 한 번, 맨 앞에."""
    document = await load_document(session, revision.document_id)
    contexts = {side.lang: await load_source_context(session, revision, side.lang, with_partner=False) for side in sides}  # 짝 검사는 아래에서 받은 두 글로
    previous = await _load_previous_revision(session, revision)
    taken = await _load_taken_doc_nos(session, document, {side.parsed.front_matter.get("doc_no", "").strip() for side in sides})
    is_awaiting = await is_awaiting_check(session, revision.id)
    found = await run_in_threadpool(_check_sides, sides, contexts)  # 긴 원문의 검사가 다른 요청을 막지 않게
    for index, side in enumerate(sides):
        found[side.lang] += check_freeze_extras(
            {side.lang: side.parsed}, document=document, previous=previous, taken_doc_nos=taken, is_awaiting_import_check=is_awaiting and index == 0
        )
    return {lang: sorted(issues, key=lambda issue: (issue.line, issue.code != "import_not_confirmed")) for lang, issues in found.items()}


def check_freeze_extras(
    parsed_by_lang: Mapping[str, ParsedDocument], *, document: Document, previous: Revision | None, taken_doc_nos: AbstractSet[str], is_awaiting_import_check: bool = False,
) -> list[Issue]:  # fmt: skip
    """얼릴 때만 보는 검사(설계 §6.1 "판을 얼릴 때 둘 다 필수") — 모두 막음 · 줄 0(문서 머리).
    taken_doc_nos는 document 밖의 문서들이 쓰는 번호(부르는 쪽이 document를 빼고 읽는다), previous는 같은 문서의 바로 앞 판. is_awaiting_import_check면
    들여온 초안의 대조를 끝내지 않았다(D66) — 어느 원문이 아니라 판 전체의 것이다."""
    issues: list[Issue] = [Issue("import_not_confirmed", "block", 0)] if is_awaiting_import_check else []
    previous_rev = (previous.rev_label or "").strip() if previous is not None else None
    for parsed in parsed_by_lang.values():
        doc_no = parsed.front_matter.get("doc_no", "").strip()
        rev = parsed.front_matter.get("rev", "").strip()
        if not doc_no:
            issues.append(Issue("freeze_doc_no", "block", 0))
        elif doc_no in taken_doc_nos:
            issues.append(Issue("doc_no_taken", "block", 0, {"doc_no": doc_no}))
        if not rev:
            issues.append(Issue("freeze_rev", "block", 0))
        elif rev == previous_rev:
            issues.append(Issue("rev_not_changed", "block", 0, {"rev": rev}))
    return issues


def _check_sides(sides: Sequence[PairSide], contexts: Mapping[str, SourceContext]) -> dict[str, list[Issue]]:
    """언어마다 검사 모음, 원문이 둘이면 서로의 짝 검사까지 — 한 언어뿐이면 짝 검사는 돌리지 않는다(D25)."""
    found: dict[str, list[Issue]] = {}
    for side in sides:
        ctx = contexts[side.lang]
        found[side.lang] = collect_checks(side.parsed, side.tree, lang=ctx.lang, kind=ctx.kind, rules=ctx.rules, icons=ctx.icons, asset_ids=ctx.asset_ids)
        for other in sides:
            if other is not side:
                found[side.lang] += check_pairs(side, other)
    return found


async def _load_previous_revision(session: AsyncSession, revision: Revision) -> Revision | None:
    query = (
        select(Revision)
        .where(Revision.document_id == revision.document_id, Revision.seq < revision.seq)
        .order_by(Revision.seq.desc())
        .limit(1)
    )
    return (await session.execute(query)).scalar_one_or_none()


async def _load_taken_doc_nos(session: AsyncSession, document: Document, doc_nos: AbstractSet[str]) -> set[str]:
    """다른 문서의 목록 사본(마지막 판 머리의 문서 번호) 가운데 이 원문들이 쓰는 번호."""
    wanted = doc_nos - {""}
    if not wanted:
        return set()
    query = select(Document.doc_no).where(Document.id != document.id, Document.doc_no.in_(wanted))
    return {doc_no for doc_no in (await session.execute(query)).scalars() if doc_no is not None}
