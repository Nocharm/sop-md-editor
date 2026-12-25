"""문서 API — 읽기 · 만들기 · 비교는 로그인한 누구나(D10), 원문 쓰기 · 되돌리기는 작성자, 작성자 넘기기는 작성자나 관리자,
얼림 · 얼림 풀기 · 발행 표시는 그 판 원문의 작성자나 관리자, 다음 판 열기는 누구나(판정은 lifecycle.list_revision_actions)."""

from collections.abc import Mapping, Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.directory import load_person_names
from app.dialect import IconView, normalize_source, parse_document, to_utf16_edits
from app.documents import compare, lifecycle, service
from app.documents.models import Document, Revision, SourceSnapshot
from app.documents.schemas import (
    ActiveRoundOut,
    AddSourceIn,
    AuthorOut,
    BlockDiffOut,
    ChangeAuthorIn,
    CompareOut,
    CompareSideOut,
    CompareSnapshotOut,
    CreatedDocumentOut,
    CreateDocumentIn,
    DocumentOut,
    DocumentRefOut,
    DocumentRowOut,
    EventOut,
    FlowNoteOut,
    NextRevisionIn,
    PracticeOut,
    PreviousRevisionOut,
    PublishIn,
    RestoreSnapshotIn,
    RevisionOut,
    RevisionReviewOut,
    RevisionSummaryOut,
    RuleSetRefOut,
    SaveSourceIn,
    SaveSourceOut,
    SnapshotDetailOut,
    SnapshotOut,
    SourceMetaOut,
    SourceOut,
    StepOut,
    TextEditOut,
    UnfreezeIn,
)
from app.documents.steps import list_steps
from app.equis.schemas import EquisMatchOut
from app.equis.service import load_lookups
from app.equis.views import build_equis_info, build_equis_match
from app.errors import raise_rule
from app.ids import PathId
from app.imports.current import find_unchecked_revisions
from app.imports.summary import load_import_summaries
from app.media.icons import load_icon_views
from app.practice.service import read_role
from app.review.context import ReviewSummary, load_review_summaries
from app.sysadmin import is_sysadmin
from app.text_input import StoredText

router = APIRouter(prefix="/api", tags=["documents"])

COMPARE_REF_PATTERN = r"^(rev|snap)-[0-9]{1,10}$"  # 판의 지금 원문(rev-<판 id>) 또는 저장 기록(snap-<기록 id>) — 10자리는 32비트 id를 덮고, 넘는 값은 load_compare_text가 404로


@router.post("/documents", response_model=CreatedDocumentOut, status_code=201)
async def create_document(
    body: CreateDocumentIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> CreatedDocumentOut:
    document, revision = await service.create_document(
        session, actor=actor, kind=body.kind, lang=body.lang, title=body.title, dept_code=body.dept_code, doc_no=body.doc_no.strip(), rev=body.rev.strip()
    )
    return CreatedDocumentOut(document_id=document.id, revision_id=revision.id)


@router.get("/documents", response_model=list[DocumentRowOut])
async def get_documents(
    q: Annotated[StoredText | None, Query(max_length=300)] = None,
    kind: Annotated[StoredText | None, Query(max_length=20)] = None,
    _: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[DocumentRowOut]:
    return await _build_row_outs(session, await service.list_documents(session, q=q, kind=kind))


@router.get("/documents/by-number", response_model=DocumentRowOut | None)
async def get_document_by_number(
    doc_no: Annotated[StoredText, Query(max_length=100)], _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> DocumentRowOut | None:
    """이 번호를 쓰는 문서 — 새 문서를 만들기 전에 알리려고. 없으면 null(판정은 service.find_number_owner)."""
    owner = await service.find_number_owner(session, doc_no)
    if owner is None:
        return None
    return next(iter(await _build_row_outs(session, await service.list_documents(session, q=None, kind=None, document_id=owner.id))), None)


async def _build_row_outs(session: AsyncSession, rows: list[service.DocumentRow]) -> list[DocumentRowOut]:
    unchecked = await find_unchecked_revisions(session, [row.revision.id for row in rows if row.revision.state == "draft"])
    lookups = await load_lookups(session, [row.document.doc_no for row in rows])  # 받아 둔 것만 — 목록은 EQUIS를 기다리지 않는다
    return [
        DocumentRowOut(
            id=row.document.id,
            doc_no=row.document.doc_no,
            title=row.document.title,
            kind=row.document.kind,
            dept_code=row.document.dept_code,
            revision=RevisionSummaryOut(
                id=row.revision.id,
                seq=row.revision.seq,
                state=row.revision.state,
                rev=row.revision.rev_label,
                authors=[AuthorOut(lang=meta.lang, login_id=meta.author_login, name=meta.author_name) for meta in row.sources],
                updated_at=row.updated_at,
                is_imported_draft=row.revision.id in unchecked,
            ),
            equis=build_equis_info(row.document.doc_no, lookups),
        )
        for row in rows
    ]


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> DocumentOut:
    document = await service.load_document(session, document_id)
    views = await service.load_revision_views(session, document, await service.list_revisions(session, document.id))
    latest_seq = max(view.revision.seq for view in views)  # 문서에는 늘 판이 하나 이상 있다
    revisions = await _load_revision_outs(session, views, login_id=login_id, latest_seq=latest_seq)
    return DocumentOut(
        id=document.id,
        doc_no=document.doc_no,
        title=document.title,
        kind=document.kind,
        dept_code=document.dept_code,
        created_by=document.created_by,
        created_at=document.created_at,
        equis=revisions[0].equis,
        revisions=revisions,
    )


@router.post("/documents/{document_id}/revisions", response_model=RevisionOut, status_code=201)
async def open_next_revision(
    document_id: PathId, body: NextRevisionIn | None = None, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RevisionOut:
    """앞 판의 글을 이어받은 초안 — Rev.는 사람이 적은 것(비우면 제안), 앞 판과 같으면 422 next_rev_same."""
    revision = await lifecycle.open_next_revision(session, document_id=document_id, actor=actor, rev=body.rev if body is not None else None)
    return await load_revision_out(session, revision, actor)


@router.get("/revisions/{revision_id}", response_model=RevisionOut)
async def get_revision(
    revision_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RevisionOut:
    return await load_revision_out(session, await service.load_revision(session, revision_id), login_id)


@router.post("/revisions/{revision_id}/freeze", response_model=RevisionOut)
async def freeze_revision(
    revision_id: PathId, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RevisionOut:
    """막는 검사가 있으면 409 checks_blocking {issues: [{lang, code, line, args}]} — 화면은 언어 · 줄 · 문구를 그린다."""
    revision = await lifecycle.freeze_revision(session, revision_id=revision_id, actor=actor)
    return await load_revision_out(session, revision, actor)


@router.post("/revisions/{revision_id}/unfreeze", response_model=RevisionOut)
async def unfreeze_revision(
    revision_id: PathId, body: UnfreezeIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RevisionOut:
    revision = await lifecycle.unfreeze_revision(session, revision_id=revision_id, actor=actor, reason=body.reason)
    return await load_revision_out(session, revision, actor)


@router.post("/revisions/{revision_id}/publish", response_model=RevisionOut)
async def publish_revision(
    revision_id: PathId, body: PublishIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RevisionOut:
    revision = await lifecycle.publish_revision(
        session, revision_id=revision_id, actor=actor, approved_on=body.approved_on, effective_on=body.effective_on
    )
    return await load_revision_out(session, revision, actor)


@router.get("/compare", response_model=CompareOut)
async def get_compare(
    lang: service.Lang,
    old: Annotated[str, Query(pattern=COMPARE_REF_PATTERN)],
    new: Annotated[str, Query(pattern=COMPARE_REF_PATTERN)],
    _: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CompareOut:
    """두 글(판의 지금 원문 · 저장 기록)을 블록 단위로 — 같은 문서끼리만(아니면 422 compare_other_document)."""
    old_text = await compare.load_compare_text(session, old, lang)
    new_text = await compare.load_compare_text(session, new, lang)
    if old_text.revision.document_id != new_text.revision.document_id:
        raise_rule(422, "compare_other_document")
    icons = await load_icon_views(session, lang)
    blocks = await run_in_threadpool(_build_block_diff_outs, old_text, new_text, icons)  # 해석 · 비교 · 블록 HTML을 스레드에서 — 긴 문서가 다른 요청을 막지 않게
    document = await service.load_document(session, new_text.revision.document_id)
    return CompareOut(document=_build_document_ref(document), old=_build_compare_side(old_text), new=_build_compare_side(new_text), blocks=blocks)


def _build_compare_side(text: compare.CompareText) -> CompareSideOut:
    snapshot = text.snapshot
    return CompareSideOut(
        label=text.label,
        revision_id=text.revision.id,
        snapshot=CompareSnapshotOut(version=snapshot.version, reason=snapshot.reason, saved_at=snapshot.saved_at) if snapshot is not None else None,
    )


@router.get("/revisions/{revision_id}/sources/{lang}", response_model=SourceOut)
async def get_source(
    revision_id: PathId,
    lang: service.Lang,
    login_id: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SourceOut:
    revision = await service.load_revision(session, revision_id)
    source = await service.load_source(session, revision_id, lang)
    return SourceOut(
        lang=source.lang,
        source=source.source,
        version=source.version,
        author_login=source.author_login,
        author_name=await service.load_author_name(session, source.author_login),
        updated_at=source.updated_at,
        can_write=service.can_write_source(revision, source, login_id),
    )


@router.post("/revisions/{revision_id}/sources", response_model=SourceMetaOut, status_code=201)
async def add_source(
    revision_id: PathId, body: AddSourceIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> SourceMetaOut:
    """둘째 언어 더하기 — 지금 원문을 표지째 복사한다(D23). draft 판에서 그 판 원문의 작성자 중 하나나 관리자만."""
    row = await service.add_source(session, revision_id=revision_id, lang=body.lang, actor=actor)
    return _convert_source_meta(await service.load_source_meta(session, row))


@router.put("/revisions/{revision_id}/sources/{lang}", response_model=SaveSourceOut)
async def save_source(
    revision_id: PathId,
    lang: service.Lang,
    body: SaveSourceIn,
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SaveSourceOut:
    result = await service.save_source(session, revision_id=revision_id, lang=lang, actor=actor, source=body.source, base_version=body.base_version)
    return _build_save_out(normalize_source(body.source), result)


@router.put("/revisions/{revision_id}/sources/{lang}/author", response_model=SourceMetaOut)
async def change_author(
    revision_id: PathId,
    lang: service.Lang,
    body: ChangeAuthorIn,
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SourceMetaOut:
    source = await service.change_author(session, revision_id=revision_id, lang=lang, actor=actor, new_author=body.login_id)
    return _convert_source_meta(await service.load_source_meta(session, source))


@router.get("/revisions/{revision_id}/sources/{lang}/snapshots", response_model=list[SnapshotOut])
async def get_snapshots(
    revision_id: PathId, lang: service.Lang, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[SnapshotOut]:
    snapshots = await service.list_snapshots(session, revision_id=revision_id, lang=lang)
    names = await load_person_names(session, (snapshot.saved_by for snapshot in snapshots))
    return [_build_snapshot_out(snapshot, names) for snapshot in snapshots]


@router.get("/snapshots/{snapshot_id}", response_model=SnapshotDetailOut)
async def get_snapshot(
    snapshot_id: PathId, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> SnapshotDetailOut:
    snapshot = await service.load_snapshot(session, snapshot_id)
    names = await load_person_names(session, [snapshot.saved_by])
    return SnapshotDetailOut(**_build_snapshot_out(snapshot, names).model_dump(), source=snapshot.source)


@router.post("/revisions/{revision_id}/sources/{lang}/restore", response_model=SaveSourceOut)
async def restore_snapshot(
    revision_id: PathId,
    lang: service.Lang,
    body: RestoreSnapshotIn,
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SaveSourceOut:
    result = await service.restore_snapshot(
        session, revision_id=revision_id, lang=lang, actor=actor, snapshot_id=body.snapshot_id, base_version=body.base_version
    )
    # 고침 위치의 기준은 되돌린 기록의 글이다 — 같은 세션이라 다시 읽지 않는다
    restored = await service.load_snapshot(session, body.snapshot_id)
    return _build_save_out(restored.source, result)


@router.get("/revisions/{revision_id}/events", response_model=list[EventOut])
async def get_events(
    revision_id: PathId, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[EventOut]:
    events = await service.list_events(session, revision_id)
    names = await load_person_names(session, (event.actor for event in events))
    return [EventOut(kind=event.kind, actor=event.actor, actor_name=names.get(event.actor, ""), at=event.at, payload=event.payload) for event in events]


async def load_revision_out(session: AsyncSession, revision: Revision, login_id: str) -> RevisionOut:
    """판 하나의 응답 — 판을 바꾸는 다른 라우터(들여오기 확정)도 이것으로 답한다."""
    document = await service.load_document(session, revision.document_id)
    views = await service.load_revision_views(session, document, [revision])
    [out] = await _load_revision_outs(session, views, login_id=login_id, latest_seq=await lifecycle.load_latest_seq(session, document.id))
    return out


async def _load_revision_outs(
    session: AsyncSession, views: Sequence[service.RevisionView], *, login_id: str, latest_seq: int
) -> list[RevisionOut]:
    sysadmin = is_sysadmin(login_id)
    reviews = await load_review_summaries(session, views, login_id=login_id)
    open_round_ids = {revision_id for revision_id, summary in reviews.items() if summary.is_open}
    imports = await load_import_summaries(session, views, login_id=login_id, latest_seq=latest_seq, open_round_ids=open_round_ids)
    previous = await service.load_previous_revisions(session, [view.revision for view in views])
    numbers = {view.document.id: None if view.document.practice_of is not None else view.document.doc_no for view in views}  # 연습 문서의 번호는 EQUIS와 견주지 않는다
    lookups = await load_lookups(session, numbers.values())
    matches = {view.revision.id: build_equis_match(numbers[view.document.id], view.revision.rev_label, lookups) for view in views}
    return [
        RevisionOut(
            id=view.revision.id,
            document=_build_document_ref(view.document),
            seq=view.revision.seq,
            state=view.revision.state,
            rev=view.revision.rev_label,
            rule_set=RuleSetRefOut(id=view.revision.rule_set_id, version=view.rule_set_version),
            frozen_at=view.revision.frozen_at,
            published_at=view.revision.published_at,
            approved_on=view.revision.approved_on,
            effective_on=view.revision.effective_on,
            sources=[_convert_source_meta(meta) for meta in view.sources],
            actions=lifecycle.list_revision_actions(
                view.revision, view.sources, login_id=login_id, sysadmin=sysadmin, is_latest=view.revision.seq == latest_seq
            ),
            steps=_build_step_outs(view.revision, reviews[view.revision.id], matches[view.revision.id]),
            addable_langs=lifecycle.list_addable_langs(view.revision, view.sources, login_id=login_id, sysadmin=sysadmin),
            review=_build_review_out(reviews[view.revision.id]),
            imported=imports[view.revision.id].imported,
            previous=_build_previous_out(previous.get(view.revision.id)),
            next_rev=lifecycle.suggest_next_rev(view.revision.rev_label) if view.revision.state == "published" and view.revision.seq == latest_seq else None,
            reimport=imports[view.revision.id].reimport,
            equis=build_equis_info(numbers[view.document.id], lookups),
            practice=PracticeOut(role=read_role(view.document), lang=view.document.created_lang) if view.document.practice_of == login_id else None,
            equis_match=matches[view.revision.id],
        )
        for view in views
    ]


def _build_previous_out(previous: service.PreviousRevision | None) -> PreviousRevisionOut | None:
    return PreviousRevisionOut(id=previous.id, rev=previous.rev, langs=list(previous.langs)) if previous is not None else None


def _build_review_out(summary: ReviewSummary) -> RevisionReviewOut:
    active = summary.round
    return RevisionReviewOut(
        round=ActiveRoundOut(no=active.no, state=active.state, due_on=active.due_on) if active is not None else None,
        open_counts=dict(summary.open_counts),
        closed_no=summary.closed_no,
    )


def _build_step_outs(revision: Revision, review: ReviewSummary, match: EquisMatchOut | None) -> list[StepOut]:
    steps = list_steps(
        revision.state, is_review_open=review.is_open, has_closed_round=review.closed_no is not None, is_approved=match is not None and match.state == "current"
    )
    return [StepOut(key=key, state=state) for key, state in steps]


def _build_block_diff_outs(old: compare.CompareText, new: compare.CompareText, icons: Mapping[str, IconView]) -> list[BlockDiffOut]:
    diffs = compare.compare_documents(parse_document(old.source), parse_document(new.source), icons=icons, old_steps=old.steps, new_steps=new.steps)
    return [
        BlockDiffOut(
            status=diff.status,
            block_id=diff.block_id,
            old_source=diff.old_source,
            new_source=diff.new_source,
            old_html=diff.old_html,
            new_html=diff.new_html,
            words=diff.words,
            layout_only=diff.layout_only,
            old_marks=_build_flow_note_outs(diff.old_marks),
            new_marks=_build_flow_note_outs(diff.new_marks),
        )
        for diff in diffs
    ]


def _build_flow_note_outs(notes: tuple[compare.FlowNote, ...] | None) -> list[FlowNoteOut] | None:
    return None if notes is None else [FlowNoteOut(kind=note.kind, part=note.part, text=note.text, box_kind=note.box_kind) for note in notes]


def _build_document_ref(document: Document) -> DocumentRefOut:
    return DocumentRefOut(id=document.id, doc_no=document.doc_no, title=document.title, kind=document.kind)


def _convert_source_meta(meta: service.SourceMeta) -> SourceMetaOut:
    return SourceMetaOut(
        lang=meta.lang,
        version=meta.version,
        author_login=meta.author_login,
        author_name=meta.author_name,
        updated_at=meta.updated_at,
        updated_by=meta.updated_by,
    )


def _build_snapshot_out(snapshot: SourceSnapshot, names: Mapping[str, str]) -> SnapshotOut:
    return SnapshotOut(
        id=snapshot.id, version=snapshot.version, reason=snapshot.reason,
        saved_by=snapshot.saved_by, saved_by_name=names.get(snapshot.saved_by, ""), saved_at=snapshot.saved_at,
    )  # fmt: skip


def _build_save_out(base_text: str, result: service.SaveResult) -> SaveSourceOut:
    """서버가 단 표지를 UTF-16 위치로 — base_text는 고침을 만든 글(저장: 보낸 글, 되돌리기: 그 기록의 글)."""
    edits = to_utf16_edits(base_text, result.id_edits)
    return SaveSourceOut(
        version=result.version,
        id_edits=[TextEditOut(start=edit.start, end=edit.end, text=edit.text) for edit in edits],
        saved_at=result.saved_at,
    )
