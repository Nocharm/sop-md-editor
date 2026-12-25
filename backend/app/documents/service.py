"""문서 서비스 — 만들기(뼈대에서 · Word에서 — 넣는 일은 add_document 한 곳) · 읽기 · 원문 저장(낙관적 동시성 · 표지 달기 · 링크 이름표의 번호 · 저장 기록) · 되돌리기 · 작성자 넘기기 · 판 사건."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Protocol

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.clock import now
from app.dialect import (
    DRAFT_MARK,
    ParsedDocument,
    TextEdit,
    apply_edits,
    compose_edits,
    ensure_block_ids,
    normalize_source,
    parse_document,
    remove_draft_marks,
    restore_draft_marks,
    set_front_matter_value,
    split_glued_markers,
)
from app.dialect.links import follow_own_labels
from app.dialect.numbers import StepNumbers
from app.directory import format_author_name, get_active_employee
from app.documents.models import (
    Document,
    EventKind,
    Lang,
    Revision,
    RevisionEvent,
    RevisionSource,
    SnapshotReason,
    SourceSnapshot,
)
from app.documents.practice import IS_REAL, is_practice_revision
from app.errors import raise_rule
from app.imports.current import follow_restored_text, lock_imports
from app.models import Department, Employee
from app.review.notices import move_author_notices
from app.review.stored_anchors import carry_over_labels
from app.sysadmin import is_sysadmin
from app.templates.models import TemplateRuleSet
from app.templates.rules import build_skeleton
from app.templates.service import get_active_rule_set, load_rules

PRINT_LANGS: tuple[Lang, ...] = ("en", "ko")  # 더할 수 있는 언어의 차례 — 영어 → 한국어(U13)
SNAPSHOT_COALESCE = timedelta(minutes=10)  # 자동 저장 기록 하나가 덮는 창(D11, 기록을 처음 만든 때부터) — 늘리면 기록이 성기고, 줄이면 행이 는다


class HasAuthor(Protocol):
    """원문 행이거나, 글 없이 읽은 그 원문의 칸."""

    @property
    def author_login(self) -> str: ...


@dataclass(frozen=True)
class SaveResult:
    version: int
    source: str
    id_edits: list[TextEdit]  # 서버가 단 표지 · 되살린 초안 표시 · 링크 이름표의 새 번호 — 저장한 글(줄바꿈을 바꾼 뒤) 기준 Python 글자 위치, API가 UTF-16으로 바꾼다
    saved_at: datetime


@dataclass(frozen=True)
class SourceMeta:
    """원문 글 없이 읽은 원문 칸 — 목록 · 판 보기는 글을 싣지 않는다(한 벌이 50만 자까지)."""

    lang: str
    version: int
    author_login: str
    author_name: str
    updated_at: datetime
    updated_by: str


@dataclass(frozen=True)
class DocumentRow:
    document: Document
    revision: Revision  # 문서의 마지막 판
    sources: tuple[SourceMeta, ...]
    updated_at: datetime  # 마지막 판 원문 가운데 가장 늦게 고친 시각


@dataclass(frozen=True)
class RevisionView:
    revision: Revision
    document: Document
    rule_set_version: int
    sources: tuple[SourceMeta, ...]


def list_addable_langs(
    revision: Revision, sources: Sequence[RevisionSource | SourceMeta], *, login_id: str, sysadmin: bool
) -> list[Lang]:
    """더할 수 있는 언어 판정 한 곳(D23) — draft이고 그 판 원문의 작성자 중 하나나 관리자면 없는 언어, 아니면 없음. 화면은 이 목록만 본다."""
    if revision.state != "draft" or not (sysadmin or any(source.author_login == login_id for source in sources)):
        return []
    have = {source.lang for source in sources}
    return [lang for lang in PRINT_LANGS if lang not in have]


def can_write_source(revision: Revision, source: HasAuthor, login_id: str) -> bool:
    """원문 쓰기 판정 한 곳(D10) — draft 판의 그 원문 작성자만. 관리자도 남의 원문은 쓰지 못한다."""
    return revision.state == "draft" and source.author_login == login_id


async def create_document(
    session: AsyncSession, *, actor: str, kind: str, lang: Lang, title: str, dept_code: str | None, doc_no: str = "", rev: str = ""
) -> tuple[Document, Revision]:
    """활성 규칙의 뼈대로 판 1(draft)과 원문 하나를 만든다 — 표지를 달아 두어 첫 저장의 고침이 없다."""
    rule_set, department = await load_new_document_refs(session, kind=kind, dept_code=dept_code)
    dept_name = _get_department_name(department, lang) if department is not None else ""
    skeleton = build_skeleton(rule_set.skeleton[lang], title=title, lang=lang, kind=kind, dept=dept_name)
    for key, value in (("doc_no", doc_no), ("rev", rev)):
        if value:  # 뼈대에는 빈 칸으로 있다 — YAML 큰따옴표 글로 넣어 001이 수로 읽히거나 따옴표가 머리를 깨지 않게
            skeleton = set_front_matter_value(skeleton, key, json.dumps(value, ensure_ascii=False))
    parsed = parse_document(skeleton)
    text = apply_edits(parsed.source, ensure_block_ids(parsed))
    document, revision = await add_document(
        session, actor=actor, rule_set=rule_set, dept_code=dept_code, title=title, created_lang=lang,
        sources={lang: text}, front_matter=parsed.front_matter, event="created", payload={},
    )  # fmt: skip
    await session.commit()
    return document, revision


async def load_new_document_refs(session: AsyncSession, *, kind: str, dept_code: str | None) -> tuple[TemplateRuleSet, Department | None]:
    """새 문서가 가리킬 활성 규칙과 부서 — 없는 종류 · 부서는 거절."""
    rule_set = await get_active_rule_set(session, kind)
    if rule_set is None:
        raise_rule(422, "kind_unknown", kind=kind)
    department = await session.get(Department, dept_code) if dept_code is not None else None
    if dept_code is not None and department is None:
        raise_rule(422, "unknown_department", dept_code=dept_code)
    return rule_set, department


async def add_document(
    session: AsyncSession, *, actor: str, rule_set: TemplateRuleSet, dept_code: str | None, title: str, created_lang: Lang,
    sources: Mapping[Lang, str], front_matter: Mapping[str, str], event: EventKind, payload: Mapping[str, Any], practice_of: str | None = None,
) -> tuple[Document, Revision]:  # fmt: skip
    """문서 · 판 1 · 언어마다 원문과 첫 기록 · 사건을 넣는다 — 표지까지 단 원문을 받고, 작성자는 모두 만든 사람. front_matter는 created_lang 원문의 머리.
    이미 있는 문서 번호면 409 doc_no_taken(설계 S20). practice_of가 있으면 그 사람의 연습 문서라 번호를 견주지 않는다(모두 같은 번호를 쓴다). commit은 부르는 쪽이 한다(들여오기는 그림 · 아이콘까지 한 트랜잭션)."""
    doc_no = front_matter.get("doc_no", "").strip()
    if practice_of is None and (owner := await find_number_owner(session, doc_no)) is not None:
        raise_rule(409, "doc_no_taken", doc_no=doc_no, document_id=owner.id, title=owner.title)
    at = now()
    document = Document(
        kind=rule_set.kind, dept_code=dept_code, title=title, created_lang=created_lang, created_by=actor, created_at=at, practice_of=practice_of
    )
    session.add(document)
    await session.flush()
    revision = Revision(document_id=document.id, seq=1, state="draft", rule_set_id=rule_set.id, created_by=actor, created_at=at)
    session.add(revision)
    await session.flush()
    for lang, text in sources.items():
        source = RevisionSource(revision_id=revision.id, lang=lang, source=text, version=1, author_login=actor, updated_by=actor, updated_at=at)
        session.add(source)
        await session.flush()
        add_snapshot(session, source, reason="created", actor=actor, at=at)
    await _copy_front_matter(session, revision, front_matter, lang=created_lang)
    await record_event(session, revision.id, event, actor, payload)
    return document, revision


async def find_number_owner(session: AsyncSession, doc_no: str, *, except_id: int | None = None) -> Document | None:
    """이 번호를 이미 쓰는 문서(마지막 판 머리의 사본) — 앞뒤 빈칸과 대소문자를 접어 본다. 번호가 겹치는지는 여기 한 곳이 정한다: 만들기 · Word 가져오기 · 새 문서 화면 · 쓰는 중의 검사 · 확정.
    표에 유일 제약을 두지 않는 것은 번호가 원문 머리에 있어 사람이 언제든 고치기 때문이다 — 저장을 거절해 글을 잃느니 검사가 알리고 확정이 막는다.
    연습 문서는 번호의 주인이 되지 않는다."""
    wanted = doc_no.strip().lower()
    if not wanted:
        return None
    query = select(Document).where(IS_REAL, func.lower(func.trim(Document.doc_no)) == wanted).order_by(Document.id).limit(1)
    if except_id is not None:
        query = query.where(Document.id != except_id)
    return (await session.execute(query)).scalar_one_or_none()


async def list_documents(session: AsyncSession, *, q: str | None, kind: str | None, document_id: int | None = None) -> list[DocumentRow]:
    """문서마다 마지막 판 하나 — 그 판 원문을 가장 늦게 고친 차례(내림차순), 연습 문서는 뺀다. q는 문서 번호 · 제목에 대소문자 없이 포함, document_id면 그 문서 하나만."""
    latest = select(Revision.document_id, func.max(Revision.seq).label("seq")).group_by(Revision.document_id).subquery()
    touched = (
        select(RevisionSource.revision_id, func.max(RevisionSource.updated_at).label("updated_at"))
        .group_by(RevisionSource.revision_id)
        .subquery()
    )
    query = (
        select(Document, Revision, touched.c.updated_at)
        .join(latest, latest.c.document_id == Document.id)
        .join(Revision, and_(Revision.document_id == Document.id, Revision.seq == latest.c.seq))
        .join(touched, touched.c.revision_id == Revision.id)
        .where(IS_REAL)
        .order_by(touched.c.updated_at.desc(), Document.id.desc())
    )
    needle = (q or "").strip()
    if needle:
        # autoescape: q의 % _ 를 패턴이 아닌 글자로
        query = query.where(Document.doc_no.icontains(needle, autoescape=True) | Document.title.icontains(needle, autoescape=True))
    if kind:
        query = query.where(Document.kind == kind)
    if document_id is not None:
        query = query.where(Document.id == document_id)
    rows = (await session.execute(query)).all()
    metas = await _load_source_metas(session, [revision.id for _, revision, _ in rows])
    return [DocumentRow(document, revision, metas.get(revision.id, ()), updated_at) for document, revision, updated_at in rows]


async def load_document(session: AsyncSession, document_id: int) -> Document:
    document = await session.get(Document, document_id)
    if document is None:
        raise_rule(404, "document_not_found")
    return document


async def load_revision(session: AsyncSession, revision_id: int) -> Revision:
    revision = await session.get(Revision, revision_id)
    if revision is None:
        raise_rule(404, "revision_not_found")
    return revision


async def load_source(session: AsyncSession, revision_id: int, lang: Lang) -> RevisionSource:
    await load_revision(session, revision_id)
    query = select(RevisionSource).where(RevisionSource.revision_id == revision_id, RevisionSource.lang == lang)
    source = (await session.execute(query)).scalar_one_or_none()
    if source is None:
        raise_rule(404, "source_not_found")
    return source


async def list_revisions(session: AsyncSession, document_id: int) -> list[Revision]:
    query = select(Revision).where(Revision.document_id == document_id).order_by(Revision.seq.desc())
    return list((await session.execute(query)).scalars())


async def load_revision_views(session: AsyncSession, document: Document, revisions: Sequence[Revision]) -> list[RevisionView]:
    """판 보기 재료 — 규칙 판 번호와 원문 칸(글 없이)을 한 번씩 읽는다."""
    rule_set_ids = {revision.rule_set_id for revision in revisions}
    versions = dict((await session.execute(select(TemplateRuleSet.id, TemplateRuleSet.version).where(TemplateRuleSet.id.in_(rule_set_ids)))).tuples().all())
    metas = await _load_source_metas(session, [revision.id for revision in revisions])
    return [RevisionView(revision, document, versions[revision.rule_set_id], metas.get(revision.id, ())) for revision in revisions]


async def load_source_meta(session: AsyncSession, source: RevisionSource) -> SourceMeta:
    employee = await session.get(Employee, source.author_login)
    return SourceMeta(
        source.lang, source.version, source.author_login, format_author_name(source.author_login, employee), source.updated_at, source.updated_by
    )


async def load_author_name(session: AsyncSession, login_id: str) -> str:
    return format_author_name(login_id, await session.get(Employee, login_id))


@dataclass(frozen=True)
class PreviousRevision:
    """바로 앞 판 — 화면의 "이전 개정과 비교"가 갈 곳."""

    id: int
    rev: str | None
    langs: tuple[Lang, ...]


async def load_previous_revisions(session: AsyncSession, revisions: Sequence[Revision]) -> dict[int, PreviousRevision]:
    """판 id → 바로 앞 판. 첫 판은 들지 않는다. 판이 몇이든 질의는 하나다."""
    query = (
        select(Revision.document_id, Revision.seq, Revision.id, Revision.rev_label, RevisionSource.lang)
        .join(RevisionSource, RevisionSource.revision_id == Revision.id)
        .where(Revision.document_id.in_({revision.document_id for revision in revisions}))
        .order_by(RevisionSource.lang)
    )
    found: dict[tuple[int, int], PreviousRevision] = {}
    for document_id, seq, revision_id, rev, lang in await session.execute(query):
        langs = found[(document_id, seq)].langs if (document_id, seq) in found else ()
        found[(document_id, seq)] = PreviousRevision(revision_id, rev, (*langs, lang))
    previous = {revision.id: found.get((revision.document_id, revision.seq - 1)) for revision in revisions}
    return {revision_id: one for revision_id, one in previous.items() if one is not None}


async def save_source(session: AsyncSession, *, revision_id: int, lang: Lang, actor: str, source: str, base_version: int) -> SaveResult:
    """저장 차례(이 차례가 판정이다): 줄바꿈 → 잠금 → draft · 작성자 · version → 표지 → 조건부 UPDATE → 기록 → 사본 → commit."""
    text = normalize_source(source)
    revision, row = await lock_source(session, revision_id, lang)
    check_writable(revision, row, actor, base_version)
    result = await write_source(session, revision=revision, source=row, actor=actor, text=text, base_version=base_version, at=now())
    await session.commit()
    return result


async def restore_snapshot(
    session: AsyncSession, *, revision_id: int, lang: Lang, actor: str, snapshot_id: int, base_version: int
) -> SaveResult:
    """저장과 같은 가드 → 지금 글을 restore 기록으로 남기고 → 그 기록의 글로 저장 차례 4부터. 들여온 판이면 지금 들여오기도 그 글의 것으로 돌아간다 — 앞 Word의 글이 뒤 Word의
    확정으로 얼리지 않게(follow_restored_text)."""
    await lock_revision(session, revision_id)
    await lock_imports(session, revision_id)
    revision, row = await lock_source(session, revision_id, lang)
    check_writable(revision, row, actor, base_version)
    snapshot = await load_snapshot(session, snapshot_id)
    if snapshot.source_id != row.id:  # 다른 원문(다른 문서 · 언어)의 기록은 이 원문 아래에 없다
        raise_rule(404, "snapshot_not_found")
    at = now()
    followed = await follow_restored_text(session, revision.id, lang=lang, replaced=row.version, restored=snapshot.version, at=at)
    add_snapshot(session, row, reason="restore", actor=actor, at=at)
    result = await write_source(session, revision=revision, source=row, actor=actor, text=snapshot.source, base_version=base_version, at=at)
    await record_event(session, revision.id, "restore", actor, {"snapshot_id": snapshot.id, **followed})
    await session.commit()
    return result


async def change_author(session: AsyncSession, *, revision_id: int, lang: Lang, actor: str, new_author: str) -> RevisionSource:
    """작성자 넘기기 — draft만, 지금 작성자나 관리자만(D10), 넘겨받는 사람은 재직자. 바꾸기 전 글을 author 기록으로."""
    revision, row = await lock_source(session, revision_id, lang)
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    if not can_write_source(revision, row, actor) and not is_sysadmin(actor):
        raise_rule(403, "not_author")
    if await is_practice_revision(session, revision_id):  # 연습이 다른 사람의 할 일이 되지 않게
        raise_rule(409, "practice_only")
    if await get_active_employee(session, new_author) is None:
        raise_rule(422, "unknown_employee", login_id=new_author)
    if new_author == row.author_login:
        return row
    previous = row.author_login
    add_snapshot(session, row, reason="author", actor=actor, at=now())
    row.author_login = new_author
    await move_author_notices(session, revision_id=revision.id, lang=lang, previous=previous, new_author=new_author)  # 안 보낸 알림은 새 작성자에게
    await record_event(session, revision.id, "author", actor, {"from": previous, "to": new_author})
    await session.commit()
    return row


async def add_source(session: AsyncSession, *, revision_id: int, lang: Lang, actor: str) -> RevisionSource:
    """둘째 언어 더하기(D23) — 지금 원문을 표지째 복사하고 머리 lang만 바꾼다. 판 잠금 → draft · 이미 있음 · 권한 순서가 판정이다."""
    revision = await lock_revision(session, revision_id)
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    query = select(RevisionSource).where(RevisionSource.revision_id == revision_id).order_by(RevisionSource.id)
    sources = list((await session.execute(query.execution_options(populate_existing=True))).scalars())
    if any(existing.lang == lang for existing in sources):
        raise_rule(409, "lang_exists")
    if lang not in list_addable_langs(revision, sources, login_id=actor, sysadmin=is_sysadmin(actor)):
        raise_rule(403, "not_allowed")
    origin = sources[0]  # 언어는 둘뿐이니 이 판에 없는 언어를 더한다는 것은 원문이 하나라는 뜻
    at = now()
    row = RevisionSource(
        revision_id=revision.id,
        lang=lang,
        source=set_front_matter_value(remove_draft_marks(origin.source), "lang", lang),
        version=1,
        author_login=actor,
        updated_by=actor,
        updated_at=at,
    )
    session.add(row)
    await session.flush()
    add_snapshot(session, row, reason="created", actor=actor, at=at)
    await record_event(session, revision.id, "language", actor, {"lang": lang, "from_lang": origin.lang})
    await session.commit()
    return row


async def list_snapshots(session: AsyncSession, *, revision_id: int, lang: Lang) -> list[SourceSnapshot]:
    """저장 기록 목록(새것부터) — 글은 읽지 않는다(raiseload: 목록에서 글을 건드리면 바로 오류)."""
    source = await load_source(session, revision_id, lang)
    query = (
        select(SourceSnapshot)
        .where(SourceSnapshot.source_id == source.id)
        .options(defer(SourceSnapshot.source, raiseload=True))
        .order_by(SourceSnapshot.saved_at.desc(), SourceSnapshot.id.desc())
    )
    return list((await session.execute(query)).scalars())


async def load_snapshot(session: AsyncSession, snapshot_id: int) -> SourceSnapshot:
    snapshot = await session.get(SourceSnapshot, snapshot_id)
    if snapshot is None:
        raise_rule(404, "snapshot_not_found")
    return snapshot


async def list_events(session: AsyncSession, revision_id: int) -> list[RevisionEvent]:
    await load_revision(session, revision_id)
    query = select(RevisionEvent).where(RevisionEvent.revision_id == revision_id).order_by(RevisionEvent.at.desc(), RevisionEvent.id.desc())
    return list((await session.execute(query)).scalars())


async def record_event(session: AsyncSession, revision_id: int, kind: EventKind, actor: str, payload: Mapping[str, Any]) -> None:
    """판 사건 한 줄 — payload에는 id · 사람 · 날짜 · 사유만(원문 글 금지). commit은 부르는 쪽이 한다."""
    session.add(RevisionEvent(revision_id=revision_id, kind=kind, actor=actor, at=now(), payload=dict(payload)))


async def lock_revision(session: AsyncSession, revision_id: int) -> Revision:
    """판 행 잠금(PG FOR UPDATE, sqlite는 FOR UPDATE를 쓰지 않는다) — 판 · 원문 · 검토를 바꾸는 일은 모두 이것부터라 차례가 엇갈리지 않는다."""
    revision = await session.get(Revision, revision_id, with_for_update=True, populate_existing=True)
    if revision is None:
        raise_rule(404, "revision_not_found")
    return revision


async def lock_source(session: AsyncSession, revision_id: int, lang: Lang) -> tuple[Revision, RevisionSource]:
    """판 → 원문 차례로 잠근다. FOR UPDATE가 없는 sqlite에서는 저장의 조건부 UPDATE가 지킨다."""
    revision = await lock_revision(session, revision_id)
    query = (
        select(RevisionSource)
        .where(RevisionSource.revision_id == revision_id, RevisionSource.lang == lang)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    source = (await session.execute(query)).scalar_one_or_none()
    if source is None:
        raise_rule(404, "source_not_found")
    return revision, source


def check_writable(revision: Revision, source: RevisionSource, actor: str, base_version: int) -> None:
    """잠근 뒤의 저장 가드 — draft · 작성자 · version. 되돌리기 · 제안 받기 · 받기 취소도 이것을 쓴다."""
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    if not can_write_source(revision, source, actor):
        raise_rule(403, "not_author")
    if source.version != base_version:
        raise_rule(409, "version_conflict", current_version=source.version)


async def write_source(
    session: AsyncSession, *, revision: Revision, source: RevisionSource, actor: str, text: str, base_version: int, at: datetime,
    keeps_autosave: bool = False, is_other_text: bool = False,
) -> SaveResult:  # fmt: skip
    """저장 차례 4~7 — 표지 달기(source의 지금 글에 있던 초안의 표시까지)와 링크 이름표의 번호 · 조건부 UPDATE · 자동 저장 기록 · 목록 사본. 잠금과 가드는 부르는 쪽이 먼저, commit은 나중에.
    keeps_autosave면 창이 열린 자동 저장 기록(사람이 친 글)을 덮지 않고 새 기록을 연다 — 서버가 사람의 글을 바꾸거나 지우는 쓰기.
    is_other_text면 앞 글을 고친 것이 아니라 다른 글로 갈아 끼운 것이다(Word에서 다시 들여오기) — 초안 표시는 받은 글의 것만 두고(앞의 AI 초안과 비슷한 사람의 번역에 달지 않게),
    새 기록은 닫아 둔다(바로 뒤의 저장이 덮지 않아, 넣은 그대로로 되돌아갈 수 있다)."""
    # 해석 · 표지 달기는 50만 자면 0.25초쯤(확인 안 한 초안이 있으면 앞 글도 해석해 세 배) — 단일 워커의 이벤트 루프를 막지 않게 스레드에서(판 · 원문 잠금은 그대로 쥔다)
    steps = (await load_rules(session, revision.rule_set_id)).numbering_steps
    stored = await run_in_threadpool(_build_stored_text, text, "" if is_other_text else source.source, steps)
    version = base_version + 1
    written = await session.execute(
        update(RevisionSource)
        .where(RevisionSource.id == source.id, RevisionSource.version == base_version)
        .values(source=stored.text, version=version, updated_by=actor, updated_at=at)
        .execution_options(synchronize_session="evaluate")
    )
    if written.rowcount == 0:
        current = (await session.execute(select(RevisionSource.version).where(RevisionSource.id == source.id))).scalar_one()
        raise_rule(409, "version_conflict", current_version=current)
    if stored.has_new_numbers and not is_other_text:
        await carry_over_labels(session, revision_id=revision.id, lang=source.lang, before=stored.parsed, text=stored.text)
    await _record_autosave(session, source_id=source.id, version=version, text=stored.text, actor=actor, at=at, is_new=keeps_autosave or is_other_text, is_closed=is_other_text)
    await _copy_front_matter(session, revision, stored.parsed.front_matter, lang=source.lang)
    return SaveResult(version=version, source=stored.text, id_edits=stored.edits, saved_at=at)


@dataclass(frozen=True)
class _StoredText:
    """저장할 글."""

    parsed: ParsedDocument  # 받은 글을 해석한 것
    edits: list[TextEdit]  # 받은 글 기준, 오름차순
    text: str
    has_new_numbers: bool  # 링크 이름표의 번호를 바꿨나 — 글자 수가 달라진 블록의 의견 닻을 옮겨야 한다


def _build_stored_text(text: str, previous: str, steps: StepNumbers) -> _StoredText:
    """표지를 달고(_mark_blocks), 문서 안 링크의 이름표를 가리킨 조항의 지금 번호로 바꾼다. 번호는 받은 글의 짜임에서 센다 — 표지는 짜임을 바꾸지 않는다."""
    parsed, marks, final = _mark_blocks(text, previous)
    labels = [edit for edit in follow_own_labels(parsed, steps=steps) if not any(mark.start < edit.end and edit.start < mark.end for mark in marks)]
    if not labels:
        return _StoredText(parsed, marks, final, has_new_numbers=False)
    edits = sorted([*marks, *labels], key=lambda edit: (edit.start, edit.end))
    return _StoredText(parsed, edits, apply_edits(parsed.source, edits), has_new_numbers=True)


def _mark_blocks(text: str, previous: str = "") -> tuple[ParsedDocument, list[TextEdit], str]:
    """원문을 해석해 표지가 없는 블록에 표지를 달고, 앞에 저장된 글(previous)의 확인 안 한 초안이 표시를 잃었으면 되살린다 — 해석 결과 · 고침 · 고친 글."""
    place_markers = partial(restore_draft_marks, parse_document(previous)) if DRAFT_MARK in previous else ensure_block_ids
    parsed = parse_document(text)
    length = len(parsed.source)
    glued = split_glued_markers(parsed)
    edits = compose_edits(length, glued, place_markers(parse_document(apply_edits(parsed.source, glued)))) if glued else place_markers(parsed)
    final = apply_edits(parsed.source, edits)
    # 외톨이 표지를 지운 글은 달리 읽히기도 한다(표지가 끼어 문단이던 것이 표 · 목록이 된다) — 초안이 있으면 그 글로 한 번 더 본다
    if DRAFT_MARK in previous and any(not edit.text for edit in edits) and (again := place_markers(parse_document(final))):
        edits = compose_edits(length, edits, again)
        final = apply_edits(parsed.source, edits)
    return parsed, edits, final


async def _record_autosave(
    session: AsyncSession, *, source_id: int, version: int, text: str, actor: str, at: datetime, is_new: bool = False, is_closed: bool = False
) -> None:
    """이 사람의 마지막 autosave 기록의 창이 아직 열려 있으면(창 시작이 at - 10분보다 뒤) 그 행을 덮고, 아니면(is_new도) 새 행.
    창 시작은 처음 만들 때 고정 — 덮을 때 saved_at만 바꾼다. 창 비교는 SQL에서(sqlite는 시각을 tz 없이 돌려준다). is_closed면 창이 없어 아무도 덮지 않는다."""
    is_open = (SourceSnapshot.window_started_at > at - SNAPSHOT_COALESCE).label("is_open")
    query = (
        select(SourceSnapshot, is_open)
        .where(SourceSnapshot.source_id == source_id, SourceSnapshot.reason == "autosave", SourceSnapshot.saved_by == actor)
        .order_by(SourceSnapshot.saved_at.desc(), SourceSnapshot.id.desc())
        .limit(1)
    )
    last = None if is_new else (await session.execute(query)).one_or_none()
    if last is not None and last.is_open:
        snapshot = last.SourceSnapshot
        snapshot.source, snapshot.version, snapshot.saved_at = text, version, at
        return
    session.add(
        SourceSnapshot(
            source_id=source_id, version=version, source=text, reason="autosave", saved_by=actor, saved_at=at, window_started_at=None if is_closed else at
        )
    )


async def _copy_front_matter(session: AsyncSession, revision: Revision, front_matter: Mapping[str, str], *, lang: str) -> None:
    """목록용 사본(D3) — 문서를 만든 언어(D29)의 원문일 때만, 판의 Rev.는 늘, 문서 번호 · 제목은 이 판이 문서의 마지막 판일 때만.
    제목 칸은 비울 수 없어 머리의 제목이 비면 앞 사본을 둔다."""
    document = await load_document(session, revision.document_id)
    if lang != document.created_lang:
        return
    revision.rev_label = _clip_text(front_matter.get("rev"), 50)
    latest_seq = (await session.execute(select(func.max(Revision.seq)).where(Revision.document_id == revision.document_id))).scalar_one()
    if revision.seq != latest_seq:
        return
    document.doc_no = _clip_text(front_matter.get("doc_no"), 100)
    title = _clip_text(front_matter.get("title"), 300)
    if title is not None:
        document.title = title


def add_snapshot(session: AsyncSession, source: RevisionSource, *, reason: SnapshotReason, actor: str, at: datetime) -> None:
    """원문의 지금 글을 기록 한 줄로(만들기 · 되돌리기 · 작성자 넘기기 · 얼림 · 고침 제안 받기와 취소 전 — D11 · D35). commit은 부르는 쪽이 한다."""
    session.add(SourceSnapshot(source_id=source.id, version=source.version, source=source.source, reason=reason, saved_by=actor, saved_at=at))


async def _load_source_metas(session: AsyncSession, revision_ids: Sequence[int]) -> dict[int, tuple[SourceMeta, ...]]:
    if not revision_ids:
        return {}
    query = (
        select(
            RevisionSource.revision_id,
            RevisionSource.lang,
            RevisionSource.version,
            RevisionSource.author_login,
            RevisionSource.updated_at,
            RevisionSource.updated_by,
            Employee,
        )
        .outerjoin(Employee, Employee.login_id == RevisionSource.author_login)
        .where(RevisionSource.revision_id.in_(revision_ids))
        .order_by(RevisionSource.revision_id, RevisionSource.lang)
    )
    metas: dict[int, list[SourceMeta]] = {}
    for revision_id, lang, version, author_login, updated_at, updated_by, employee in await session.execute(query):
        metas.setdefault(revision_id, []).append(SourceMeta(lang, version, author_login, format_author_name(author_login, employee), updated_at, updated_by))
    return {revision_id: tuple(found) for revision_id, found in metas.items()}


def _get_department_name(department: Department, lang: Lang) -> str:
    """원문 머리 dept — 원문 언어의 부서 이름(없으면 다른 언어, 그래도 없으면 코드)."""
    names = (department.name_ko, department.name) if lang == "ko" else (department.name, department.name_ko)
    return next((name for name in names if name), department.dept_code)


def _clip_text(value: str | None, limit: int) -> str | None:
    text = (value or "").strip()[:limit]
    return text or None
