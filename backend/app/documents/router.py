"""문서 API — 읽기 · 만들기는 로그인한 누구나(D10), 원문 쓰기 · 되돌리기는 작성자, 작성자 넘기기는 작성자나 관리자."""

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.dialect import normalize_source, to_utf16_edit
from app.documents import service
from app.documents.models import Document, SourceSnapshot
from app.documents.schemas import (
    AuthorOut,
    ChangeAuthorIn,
    CreatedDocumentOut,
    CreateDocumentIn,
    DocumentOut,
    DocumentRefOut,
    DocumentRowOut,
    EventOut,
    RestoreSnapshotIn,
    RevisionOut,
    RevisionSummaryOut,
    RuleSetRefOut,
    SaveSourceIn,
    SaveSourceOut,
    SnapshotDetailOut,
    SnapshotOut,
    SourceMetaOut,
    SourceOut,
    TextEditOut,
)
from app.text_input import StoredText

router = APIRouter(prefix="/api", tags=["documents"])


@router.post("/documents", response_model=CreatedDocumentOut, status_code=201)
async def create_document(
    body: CreateDocumentIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> CreatedDocumentOut:
    document, revision = await service.create_document(
        session, actor=actor, kind=body.kind, lang=body.lang, title=body.title, dept_code=body.dept_code
    )
    return CreatedDocumentOut(document_id=document.id, revision_id=revision.id)


@router.get("/documents", response_model=list[DocumentRowOut])
async def get_documents(
    q: Annotated[StoredText | None, Query(max_length=300)] = None,
    kind: Annotated[StoredText | None, Query(max_length=20)] = None,
    _: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[DocumentRowOut]:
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
            ),
        )
        for row in await service.list_documents(session, q=q, kind=kind)
    ]


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: int, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> DocumentOut:
    document = await service.load_document(session, document_id)
    views = await service.load_revision_views(session, document, await service.list_revisions(session, document.id))
    return DocumentOut(
        id=document.id,
        doc_no=document.doc_no,
        title=document.title,
        kind=document.kind,
        dept_code=document.dept_code,
        created_by=document.created_by,
        created_at=document.created_at,
        revisions=_build_revision_outs(views),
    )


@router.get("/revisions/{revision_id}", response_model=RevisionOut)
async def get_revision(
    revision_id: int, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RevisionOut:
    revision = await service.load_revision(session, revision_id)
    document = await service.load_document(session, revision.document_id)
    [out] = _build_revision_outs(await service.load_revision_views(session, document, [revision]))
    return out


@router.get("/revisions/{revision_id}/sources/{lang}", response_model=SourceOut)
async def get_source(
    revision_id: int,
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


@router.put("/revisions/{revision_id}/sources/{lang}", response_model=SaveSourceOut)
async def save_source(
    revision_id: int,
    lang: service.Lang,
    body: SaveSourceIn,
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SaveSourceOut:
    result = await service.save_source(session, revision_id=revision_id, lang=lang, actor=actor, source=body.source, base_version=body.base_version)
    return _build_save_out(normalize_source(body.source), result)


@router.put("/revisions/{revision_id}/sources/{lang}/author", response_model=SourceMetaOut)
async def change_author(
    revision_id: int,
    lang: service.Lang,
    body: ChangeAuthorIn,
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SourceMetaOut:
    source = await service.change_author(session, revision_id=revision_id, lang=lang, actor=actor, new_author=body.login_id)
    return _convert_source_meta(await service.load_source_meta(session, source))


@router.get("/revisions/{revision_id}/sources/{lang}/snapshots", response_model=list[SnapshotOut])
async def get_snapshots(
    revision_id: int, lang: service.Lang, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[SnapshotOut]:
    return [_build_snapshot_out(snapshot) for snapshot in await service.list_snapshots(session, revision_id=revision_id, lang=lang)]


@router.get("/snapshots/{snapshot_id}", response_model=SnapshotDetailOut)
async def get_snapshot(
    snapshot_id: int, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> SnapshotDetailOut:
    snapshot = await service.load_snapshot(session, snapshot_id)
    return SnapshotDetailOut(**_build_snapshot_out(snapshot).model_dump(), source=snapshot.source)


@router.post("/revisions/{revision_id}/sources/{lang}/restore", response_model=SaveSourceOut)
async def restore_snapshot(
    revision_id: int,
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
    revision_id: int, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[EventOut]:
    return [
        EventOut(kind=event.kind, actor=event.actor, at=event.at, payload=event.payload)
        for event in await service.list_events(session, revision_id)
    ]


def _build_revision_outs(views: Sequence[service.RevisionView]) -> list[RevisionOut]:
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
        )
        for view in views
    ]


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


def _build_snapshot_out(snapshot: SourceSnapshot) -> SnapshotOut:
    return SnapshotOut(id=snapshot.id, version=snapshot.version, reason=snapshot.reason, saved_by=snapshot.saved_by, saved_at=snapshot.saved_at)


def _build_save_out(base_text: str, result: service.SaveResult) -> SaveSourceOut:
    """서버가 단 표지를 UTF-16 위치로 — base_text는 고침을 만든 글(저장: 보낸 글, 되돌리기: 그 기록의 글)."""
    edits = [to_utf16_edit(base_text, edit) for edit in result.id_edits]
    return SaveSourceOut(
        version=result.version,
        id_edits=[TextEditOut(start=edit.start, end=edit.end, text=edit.text) for edit in edits],
        saved_at=result.saved_at,
    )
