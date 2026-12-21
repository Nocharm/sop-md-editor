"""문서 API 입출력 꼴 — 글 위치는 UTF-16 code unit(브라우저 · CodeMirror와 같다)."""

from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field

from app.documents.service import Lang
from app.text_input import MAX_SOURCE_CHARS, StoredText


class CreateDocumentIn(BaseModel):
    kind: Annotated[StoredText, Field(max_length=20)]
    lang: Lang  # 기본값 없음(D21) — 만드는 사람이 고른다
    title: Annotated[StoredText, Field(min_length=1, max_length=300)]
    dept_code: Annotated[StoredText, Field(max_length=100)] | None = None


class CreatedDocumentOut(BaseModel):
    document_id: int
    revision_id: int


class AuthorOut(BaseModel):
    lang: str
    login_id: str
    name: str


class RevisionSummaryOut(BaseModel):
    id: int
    seq: int
    state: str
    rev: str | None
    authors: list[AuthorOut]
    updated_at: datetime


class DocumentRowOut(BaseModel):
    id: int
    doc_no: str | None
    title: str
    kind: str
    dept_code: str | None
    revision: RevisionSummaryOut


class DocumentRefOut(BaseModel):
    id: int
    doc_no: str | None
    title: str
    kind: str


class RuleSetRefOut(BaseModel):
    id: int
    version: int


class SourceMetaOut(BaseModel):
    lang: str
    version: int
    author_login: str
    author_name: str
    updated_at: datetime
    updated_by: str


class RevisionOut(BaseModel):
    id: int
    document: DocumentRefOut
    seq: int
    state: str
    rev: str | None
    rule_set: RuleSetRefOut
    frozen_at: datetime | None
    published_at: datetime | None
    approved_on: date | None
    effective_on: date | None
    sources: list[SourceMetaOut]


class DocumentOut(BaseModel):
    id: int
    doc_no: str | None
    title: str
    kind: str
    dept_code: str | None
    created_by: str
    created_at: datetime
    revisions: list[RevisionOut]  # 새 판부터


class SourceOut(BaseModel):
    lang: str
    source: str
    version: int
    author_login: str
    author_name: str
    updated_at: datetime
    can_write: bool  # 서버 판정(can_write_source) — 화면은 이 값으로 읽기 전용을 정한다


class SaveSourceIn(BaseModel):
    source: Annotated[StoredText, Field(max_length=MAX_SOURCE_CHARS)]
    base_version: int = Field(ge=1)


class TextEditOut(BaseModel):
    start: int
    end: int
    text: str


class SaveSourceOut(BaseModel):
    version: int
    id_edits: list[TextEditOut]  # 보낸 글(줄바꿈을 바꾼 뒤) 기준 — 되돌리기는 그 기록의 글 기준
    saved_at: datetime


class ChangeAuthorIn(BaseModel):
    login_id: Annotated[StoredText, Field(min_length=1, max_length=100)]


class SnapshotOut(BaseModel):
    id: int
    version: int
    reason: str
    saved_by: str
    saved_at: datetime


class SnapshotDetailOut(SnapshotOut):
    source: str


class RestoreSnapshotIn(BaseModel):
    snapshot_id: int
    base_version: int = Field(ge=1)


class EventOut(BaseModel):
    kind: str
    actor: str
    at: datetime
    payload: dict[str, Any]
