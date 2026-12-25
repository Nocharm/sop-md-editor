"""GET /api/me/todos — 홈의 "내 할 일": 나에게 온 검토 요청, 내 글에 달린 열린 의견, 원본과 대조하지 않은 초안, 확정하고 EQUIS 등록을 기다리는 것. 판정은 여기 한 곳이고 화면은 온 차례로 그린다."""

from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.clock import as_kst
from app.db import get_session
from app.documents.models import Document, Lang, Revision, RevisionSource
from app.documents.practice import IS_REAL
from app.documents.schemas import DocumentRefOut, PersonOut
from app.documents.steps import find_current_step
from app.equis.service import load_lookups
from app.equis.views import build_equis_match
from app.imports.models import IS_CURRENT, WordImport
from app.review.models import ReviewThread
from app.review.views import load_assigned_outs, load_people

router = APIRouter(prefix="/api/me", tags=["me"])

# review 검토 요청 · publish EQUIS가 승인했다(발행으로 표시할 것) · threads 내 글의 열린 의견 · import_check 원본과 대조할 초안 · register EQUIS에 올릴 것
TodoKind = Literal["review", "publish", "threads", "import_check", "register"]
_ORDER: tuple[TodoKind, ...] = ("review", "publish", "threads", "import_check", "register")  # 남이 기다리는 것 먼저


class TodoOut(BaseModel):
    kind: TodoKind
    document: DocumentRefOut
    revision_id: int
    rev: str | None
    langs: list[Lang] = []  # review — 그 판에 있는 언어
    lang: Lang | None = None  # threads — 의견이 달린 내 글의 언어
    thread_id: int | None = None  # threads — 가장 새 의견
    count: int = 0  # threads — 열린 의견(제안까지) · import_check — 필수 확인의 수
    suggestions: int = 0  # threads — 그 가운데 수정 제안
    follow_ups: int = 0  # threads — 그 가운데 함께 수정할 항목(다른 언어에서 반영한 것)
    person: PersonOut | None = None  # review — 요청한 사람 · threads — 가장 새 의견을 단 사람(함께 수정할 항목이면 없다 — 앱이 만든 것이다)
    due_on: date | None = None
    at: datetime | None = None  # threads — 가장 새 의견 · publish · register — 확정한 때


@router.get("/todos", response_model=list[TodoOut])
async def get_todos(login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> list[TodoOut]:
    todos = [*await _list_reviews(session, login_id), *await _list_mine(session, login_id)]
    return sorted(todos, key=lambda todo: _ORDER.index(todo.kind))  # 안정 정렬 — 갈래 안의 차례는 만든 쪽이 정한다


async def _list_reviews(session: AsyncSession, login_id: str) -> list[TodoOut]:
    assigned = await load_assigned_outs(session, login_id)
    return [
        TodoOut(kind="review", document=item.document, revision_id=item.revision_id, rev=item.rev, langs=item.langs, person=item.requested_by, due_on=item.round.due_on)
        for item in assigned
        if item.done_at is None
    ]


async def _list_mine(session: AsyncSession, login_id: str) -> list[TodoOut]:
    """내가 작성자인 글이 든 마지막 판들 — 초안이면 의견과 대조, 확정이면 EQUIS. 연습 문서는 할 일이 아니다."""
    latest = select(Revision.document_id, func.max(Revision.seq).label("seq")).group_by(Revision.document_id).subquery()
    query = (
        select(Document, Revision, RevisionSource.lang)
        .join(latest, latest.c.document_id == Document.id)
        .join(Revision, and_(Revision.document_id == Document.id, Revision.seq == latest.c.seq))
        .join(RevisionSource, RevisionSource.revision_id == Revision.id)
        .where(IS_REAL, RevisionSource.author_login == login_id, Revision.state.in_(("draft", "frozen")))
        .order_by(Revision.id)
    )
    mine: dict[int, tuple[Document, Revision]] = {}
    langs: dict[int, set[str]] = defaultdict(set)
    for document, revision, lang in (await session.execute(query)).tuples():
        mine[revision.id] = (document, revision)
        langs[revision.id].add(lang)
    drafts = {id_: pair for id_, pair in mine.items() if pair[1].state == "draft"}
    frozen = [pair for pair in mine.values() if pair[1].state == "frozen"]
    return [*await _list_threads(session, login_id, drafts, langs), *await _list_import_checks(session, drafts), *await _list_registrations(session, frozen)]


async def _list_threads(session: AsyncSession, login_id: str, drafts: dict[int, tuple[Document, Revision]], langs: dict[int, set[str]]) -> list[TodoOut]:
    """판과 언어마다 하나 — 내가 단 의견은 치지 않는다(함께 수정할 항목은 반영한 사람이 나여도 할 일이다)."""
    if not drafts:
        return []
    columns = (ReviewThread.id, ReviewThread.revision_id, ReviewThread.lang, ReviewThread.kind, ReviewThread.created_by, ReviewThread.created_at)
    query = select(*columns).where(ReviewThread.revision_id.in_(drafts), ReviewThread.state == "open").order_by(ReviewThread.id.desc())
    groups = defaultdict(list)
    for row in (await session.execute(query)).all():
        if row.lang in langs[row.revision_id] and (row.kind == "follow_up" or row.created_by != login_id):
            groups[row.revision_id, row.lang].append(row)
    people = await load_people(session, [rows[0].created_by for rows in groups.values()])
    found = []
    for (revision_id, lang), rows in groups.items():
        newest, (document, revision) = rows[0], drafts[revision_id]
        kinds = Counter(row.kind for row in rows)
        found.append(_build(
            "threads", document, revision, lang=lang, thread_id=newest.id, count=len(rows), suggestions=kinds["suggestion"], follow_ups=kinds["follow_up"],
            person=None if newest.kind == "follow_up" else people[newest.created_by], at=as_kst(newest.created_at),
        ))  # fmt: skip
    return sorted(found, key=lambda todo: todo.at, reverse=True)


async def _list_import_checks(session: AsyncSession, drafts: dict[int, tuple[Document, Revision]]) -> list[TodoOut]:
    if not drafts:
        return []
    query = select(WordImport.revision_id, WordImport.must_count).where(WordImport.revision_id.in_(drafts), IS_CURRENT, WordImport.state == "created").order_by(WordImport.id.desc())
    return [_build("import_check", *drafts[revision_id], count=must_count) for revision_id, must_count in (await session.execute(query)).tuples() if revision_id is not None]


async def _list_registrations(session: AsyncSession, frozen: list[tuple[Document, Revision]]) -> list[TodoOut]:
    """확정한 판 — EQUIS가 그 Rev.를 현행으로 알리면 발행으로 표시할 것, 아니면 등록하거나 승인을 기다릴 것. 오래 기다린 것부터."""
    lookups = await load_lookups(session, [document.doc_no for document, _ in frozen])
    found = []
    for document, revision in frozen:
        match = build_equis_match(document.doc_no, revision.rev_label, lookups)
        kind: TodoKind = "publish" if find_current_step(revision.state, is_approved=match is not None and match.state == "current") == "publish" else "register"
        found.append(_build(kind, document, revision, at=None if revision.frozen_at is None else as_kst(revision.frozen_at)))
    return sorted(found, key=lambda todo: (todo.at is None, todo.at))


def _build(kind: TodoKind, document: Document, revision: Revision, **values: object) -> TodoOut:
    ref = DocumentRefOut(id=document.id, doc_no=document.doc_no, title=document.title, kind=document.kind)
    return TodoOut(kind=kind, document=ref, revision_id=revision.id, rev=revision.rev_label, **values)
