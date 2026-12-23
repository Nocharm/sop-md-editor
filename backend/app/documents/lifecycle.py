"""판 흐름 — 얼림 · 얼림 풀기 · 발행 표시 · 다음 판 열기(D8), 그리고 누가 무엇을 할 수 있는지(판정 한 곳 — D10)."""

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import date
from typing import Literal

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.checks.collect import SourceContext, collect_checks, load_source_context
from app.clock import now
from app.dialect import DocTree, Issue, ParsedDocument, build_doc_tree, parse_document, set_front_matter_value
from app.documents.models import Document, Revision, RevisionSource
from app.documents.service import SourceMeta, add_snapshot, load_document, lock_revision, record_event
from app.documents.service import list_addable_langs as list_addable_langs  # 판정은 service 한 곳(add_source가 쓴다) — 화면 쪽은 lifecycle로 부른다
from app.errors import raise_rule
from app.imports.current import delete_word_files, is_awaiting_check
from app.pairs import PairSide, check_pairs
from app.pdf.service import delete_stored_pdfs, store_revision_pdf, typeset_revision
from app.review.freeze import settle_review_on_freeze
from app.sysadmin import is_sysadmin
from app.templates.service import get_active_rule_set

RevisionAction = Literal["freeze", "unfreeze", "publish", "open_next"]
_REV_RE = re.compile(r"(\D*)(\d{1,6})((?:\.\d{1,6})*)")  # 앞 글자(Ver. · v) · 첫 마디 · 나머지 마디
MAX_REV_CHARS = 50  # revisions.rev_label의 폭


@dataclass(frozen=True)
class _CheckedSource:
    row: RevisionSource
    version: int  # 검사한 글의 version — 상태를 바꾸기 전에 다시 대조한다
    parsed: ParsedDocument
    tree: DocTree
    issues: list[Issue]


def list_revision_actions(
    revision: Revision, sources: Sequence[RevisionSource | SourceMeta], *, login_id: str, sysadmin: bool, is_latest: bool
) -> list[RevisionAction]:
    """판정 한 곳(D10) — 얼림은 draft, 얼림 풀기 · 발행 표시는 frozen에서, 셋 다 그 판 원문의 작성자 중 하나나 관리자.
    다음 판 열기는 마지막 판이 발행됐을 때 로그인한 누구나. 화면은 이 목록만 보고 단추를 그린다."""
    if revision.state == "published":
        return ["open_next"] if is_latest else []
    if not sysadmin and all(source.author_login != login_id for source in sources):
        return []
    return ["freeze"] if revision.state == "draft" else ["unfreeze", "publish"]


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


async def freeze_revision(session: AsyncSession, *, revision_id: int, actor: str) -> Revision:
    """얼림 차례(이 차례가 판정이다): 판 잠금(저장과 같은 FOR UPDATE — 검사와 얼림 사이에 저장이 끼지 않게) → draft · 권한 →
    언어마다 검사 모음 + 얼림 검사, 막는 것이 있으면 409 checks_blocking → 물자국 없이 한 번 조판(두 언어면 한 파일에 두 세트 — D28) →
    상태를 조건부로 바꾸고 원문 version 대조 → 보관본 하나 · 언어마다 freeze 기록 → 검토 정리(차수를 닫고, 열린 의견은 막지 않고 id만 사건에 — D38) ·
    사건 → commit 하나. 조판 · 보관이 실패하면 판은 draft 그대로."""
    revision = await lock_revision(session, revision_id)
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    sources = await _load_sources(session, revision.id, with_text=True)
    _ensure_allowed(revision, sources, actor, "freeze")
    document = await load_document(session, revision.document_id)
    checked: list[_CheckedSource] = []
    for source in sources:
        ctx = await load_source_context(session, revision, source.lang, with_partner=False)  # 얼림은 캐시 없이 — 짝 검사는 아래에서 잠근 채 읽은 두 글로
        parsed, tree, issues = await run_in_threadpool(_check_source, source.source, ctx)  # 긴 원문의 해석 · 검사가 다른 요청을 막지 않게
        checked.append(_CheckedSource(source, source.version, parsed, tree, issues))
    pair_issues = await run_in_threadpool(_check_pair_sides, checked)
    previous = await _load_previous_revision(session, revision)
    taken = await _load_taken_doc_nos(session, document, {item.parsed.front_matter.get("doc_no", "").strip() for item in checked})
    is_awaiting = await is_awaiting_check(session, revision.id)
    blocking = [
        {"lang": item.row.lang, "code": issue.code, "line": issue.line, "args": dict(issue.args)}
        for index, item in enumerate(checked)
        for issue in sorted(
            [
                *item.issues,
                *pair_issues.get(item.row.lang, []),
                *check_freeze_extras(
                    {item.row.lang: item.parsed}, document=document, previous=previous, taken_doc_nos=taken, is_awaiting_import_check=is_awaiting and index == 0
                ),
            ],
            key=lambda issue: (issue.line, issue.code != "import_not_confirmed"),  # 대조를 끝내지 않은 것은 판 전체의 것이라 첫 원문에 한 번, 맨 앞에
        )
        if issue.severity == "block"
    ]
    if blocking:
        raise_rule(409, "checks_blocking", issues=blocking)
    pdf = await typeset_revision(session, revision, {item.row.lang: item.tree for item in checked}, draft=False)
    at = now()
    changed = await session.execute(
        update(Revision)
        .where(Revision.id == revision.id, Revision.state == "draft")
        .values(state="frozen", frozen_at=at, frozen_by=actor)
        .execution_options(synchronize_session="evaluate")
    )
    if changed.rowcount == 0:
        await session.rollback()
        raise_rule(409, "revision_not_draft")
    await _ensure_versions_unchanged(session, revision.id, checked)
    await store_revision_pdf(session, revision_id=revision.id, data=pdf, actor=actor)
    for item in checked:
        add_snapshot(session, item.row, reason="freeze", actor=actor, at=at)
    open_thread_ids = await settle_review_on_freeze(session, revision_id=revision.id, actor=actor, at=at)
    await record_event(session, revision.id, "freeze", actor, {"pdf_sha256": hashlib.sha256(pdf).hexdigest(), "open_thread_ids": open_thread_ids})
    await session.commit()
    return revision


async def unfreeze_revision(session: AsyncSession, *, revision_id: int, actor: str, reason: str) -> Revision:
    """얼림 풀기(승인 시스템이 돌려보냄) — frozen → draft, 보관본을 지우고 사유와 지운 PDF의 sha256(없었으면 null)을 사건에(D8)."""
    revision = await lock_revision(session, revision_id)
    if revision.state != "frozen":
        raise_rule(409, "not_frozen")
    _ensure_allowed(revision, await _load_sources(session, revision.id, with_text=False), actor, "unfreeze")
    digest = await delete_stored_pdfs(session, revision_id=revision.id)
    revision.state, revision.frozen_at, revision.frozen_by = "draft", None, None
    await record_event(session, revision.id, "unfreeze", actor, {"reason": reason, "pdf_sha256": digest})
    await session.commit()
    return revision


async def publish_revision(session: AsyncSession, *, revision_id: int, actor: str, approved_on: date, effective_on: date) -> Revision:
    """발행 표시 — 앱은 승인 시스템과 이어지지 않아 작성자가 승인일 · 시행일을 적는다(설계 §6.1). 보관본은 그대로 발행본이 되고, 이 문서에
    넣은 원래 Word를 모두 같은 트랜잭션에서 지운다(D67 — 현행본은 EQUIS에 있다. 다시 들여와 갈음된 것도 여기까지만 둔다)."""
    revision = await lock_revision(session, revision_id)
    if revision.state != "frozen":
        raise_rule(409, "not_frozen")
    _ensure_allowed(revision, await _load_sources(session, revision.id, with_text=False), actor, "publish")
    if effective_on < approved_on:
        raise_rule(422, "dates_order")
    revision.state, revision.published_at = "published", now()
    revision.approved_on, revision.effective_on = approved_on, effective_on
    payload = {"approved_on": approved_on.isoformat(), "effective_on": effective_on.isoformat()}
    await record_event(session, revision.id, "publish", actor, payload)
    await delete_word_files(session, revision.document_id)
    await session.commit()
    return revision


def suggest_next_rev(rev: str | None) -> str:
    """다음 개정 번호의 제안 — 첫 마디를 하나 올리고 나머지 마디는 0으로(5.0 → 6.0, 4 → 5, Ver. 1.1 → Ver. 2.0). 그런 꼴이 아니면 빈 글이고 사람이 적는다."""
    found = _REV_RE.fullmatch((rev or "").strip())
    if found is None:
        return ""
    head, major, rest = found.groups()
    return f"{head}{int(major) + 1}{'.0' * rest.count('.')}"[:MAX_REV_CHARS]


def write_rev(source: str, rev: str) -> str:
    """원문 머리의 Rev.만 — 다음 판은 앞 판의 글을 그대로 잇되 번호는 다르다."""
    return set_front_matter_value(source, "rev", json.dumps(rev, ensure_ascii=False))


async def open_next_revision(session: AsyncSession, *, document_id: int, actor: str, rev: str | None = None) -> Revision:
    """마지막 판이 발행됐을 때만 다음 판(draft)을 연다. rev는 사람이 정한 번호 — 없으면 제안(suggest_next_rev)으로."""
    revision = await add_next_revision(session, document_id=document_id, actor=actor, rev=rev)
    await session.commit()
    return revision


async def add_next_revision(session: AsyncSession, *, document_id: int, actor: str, rev: str | None = None) -> Revision:
    """다음 판(draft)을 넣는다 — 마지막 판이 발행됐을 때만. 규칙은 지금 활성 묶음, 원문은 언어마다 그대로(표지 그대로) 복사하고 작성자는 연 사람. commit은
    부르는 쪽 — 다시 들여오기(app/imports/reimport.py)는 이렇게 연 판의 원문을 같은 트랜잭션에서 Word의 것으로 바꾼다."""
    document = await load_document(session, document_id)
    latest = await _lock_latest_revision(session, document.id)
    # 잠금을 기다리는 사이 다른 사람이 판을 열었으면 잠근 판은 더 이상 마지막 판이 아니다 — 같은 seq를 두 번 넣지 않게 다시 센다
    is_latest = latest.seq == await load_latest_seq(session, document.id)
    if "open_next" not in list_revision_actions(latest, (), login_id=actor, sysadmin=is_sysadmin(actor), is_latest=is_latest):
        raise_rule(409, "revision_open")
    rule_set = await get_active_rule_set(session, document.kind)
    if rule_set is None:
        raise_rule(422, "kind_unknown", kind=document.kind)
    latest_rev = (latest.rev_label or "").strip()
    next_rev = (rev or "").strip() or suggest_next_rev(latest_rev)
    if next_rev and next_rev == latest_rev:  # 같은 번호의 판이 둘이면 목록에서 가릴 수 없고, 얼릴 때에야 막힌다
        raise_rule(422, "next_rev_same", rev=next_rev)
    at = now()
    revision = Revision(
        document_id=document.id,
        seq=latest.seq + 1,
        state="draft",
        rule_set_id=rule_set.id,
        rev_label=next_rev or latest.rev_label,  # 원문 머리 Rev.의 사본
        created_by=actor,
        created_at=at,
    )
    session.add(revision)
    await session.flush()
    for source in await _load_sources(session, latest.id, with_text=True):
        row = RevisionSource(
            revision_id=revision.id, lang=source.lang, source=write_rev(source.source, next_rev) if next_rev else source.source,
            version=1, author_login=actor, updated_by=actor, updated_at=at,
        )  # fmt: skip
        session.add(row)
        await session.flush()
        add_snapshot(session, row, reason="created", actor=actor, at=at)
    await record_event(session, revision.id, "created", actor, {"from_revision": latest.id})
    return revision


async def load_latest_seq(session: AsyncSession, document_id: int) -> int:
    return (await session.execute(select(func.max(Revision.seq)).where(Revision.document_id == document_id))).scalar_one()


def _ensure_allowed(revision: Revision, sources: Sequence[RevisionSource], actor: str, action: RevisionAction) -> None:
    # draft · frozen 판은 늘 문서의 마지막 판이다(새 판은 발행된 마지막 판에서만 열린다) — is_latest는 이 판정에 쓰이지 않는다
    if action not in list_revision_actions(revision, sources, login_id=actor, sysadmin=is_sysadmin(actor), is_latest=True):
        raise_rule(403, "not_allowed")


async def _lock_latest_revision(session: AsyncSession, document_id: int) -> Revision:
    query = (
        select(Revision)
        .where(Revision.document_id == document_id)
        .order_by(Revision.seq.desc())
        .limit(1)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await session.execute(query)).scalar_one()


async def _load_sources(session: AsyncSession, revision_id: int, *, with_text: bool) -> list[RevisionSource]:
    """판의 원문 행(언어 차례) — 권한만 볼 때는 글을 읽지 않는다(raiseload: 글을 건드리면 바로 오류)."""
    query = select(RevisionSource).where(RevisionSource.revision_id == revision_id).order_by(RevisionSource.lang)
    if not with_text:
        query = query.options(defer(RevisionSource.source, raiseload=True))
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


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


async def _ensure_versions_unchanged(session: AsyncSession, revision_id: int, checked: Sequence[_CheckedSource]) -> None:
    """검사 · 조판한 글이 지금 글인지 — PG는 판 잠금이 저장을 기다리게 해 늘 같고, FOR UPDATE가 없는 sqlite에서는
    상태 UPDATE로 쓰기 잠금을 쥔 뒤 다시 읽어 그 사이에 들어온 저장을 409로 막는다."""
    query = select(RevisionSource.id, RevisionSource.version).where(RevisionSource.revision_id == revision_id)
    current: dict[int, int] = dict((await session.execute(query)).tuples().all())
    moved_on = next((current.get(item.row.id, 0) for item in checked if current.get(item.row.id) != item.version), None)
    if moved_on is not None:
        await session.rollback()  # 바꾼 판 상태를 버린다 — 되돌린 뒤에는 ORM 행을 건드리지 않는다(만료되어 다시 읽으려 한다)
        raise_rule(409, "version_conflict", current_version=moved_on)


def _check_pair_sides(checked: Sequence[_CheckedSource]) -> dict[str, list[Issue]]:
    """원문이 둘이면 서로를 짝 검사 — 한 언어뿐이면 돌리지 않는다(D25)."""
    if len(checked) != 2:
        return {}
    sides = [PairSide(item.row.lang, item.parsed, item.tree) for item in checked]
    return {sides[0].lang: check_pairs(sides[0], sides[1]), sides[1].lang: check_pairs(sides[1], sides[0])}


def _check_source(text: str, ctx: SourceContext) -> tuple[ParsedDocument, DocTree, list[Issue]]:
    parsed = parse_document(text)
    tree = build_doc_tree(parsed, steps=ctx.rules.numbering_steps)
    issues = collect_checks(parsed, tree, lang=ctx.lang, kind=ctx.kind, rules=ctx.rules, icons=ctx.icons, asset_ids=ctx.asset_ids)
    return parsed, tree, issues

