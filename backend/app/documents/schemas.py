"""문서 API 입출력 꼴 — 글 위치는 UTF-16 code unit(브라우저 · CodeMirror와 같다)."""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.dialect.flowchart.types import BoxKind
from app.documents.compare import DiffStatus, FlowNoteKind, FlowNotePart, Word
from app.documents.lifecycle import RevisionAction
from app.documents.service import Lang
from app.documents.steps import StepKey, StepState
from app.equis.schemas import EquisInfoOut, EquisMatchOut
from app.ids import BodyId
from app.imports.access import ImportAction, ReimportMode
from app.text_input import MAX_SOURCE_CHARS, StoredText

MAX_REASON_CHARS = 500  # 얼림 풀기 사유 — 사건 payload에 그대로 남는다


def _require_text(value: str) -> str:
    # StringConstraints의 min_length는 앞 검증기(StoredText) 뒤에 붙으면 공백을 떼기 전에 재서 공백뿐인 글이 지나간다
    if not value:
        raise ValueError("must not be blank")
    return value


class CreateDocumentIn(BaseModel):
    kind: Annotated[StoredText, Field(max_length=20)]
    lang: Lang  # 기본값 없음(D21) — 만드는 사람이 고른다
    title: Annotated[StoredText, Field(min_length=1, max_length=300)]
    dept_code: Annotated[StoredText, Field(max_length=100)] | None = None
    doc_no: Annotated[StoredText, Field(max_length=100)] = ""  # 비우면 번호 없이 시작한다 — 확정할 때는 둘 다 있어야 한다
    rev: Annotated[StoredText, Field(max_length=50)] = ""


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
    is_imported_draft: bool  # Word에서 들여와 아직 원래 문서와 대조하지 않은 초안


class DocumentRowOut(BaseModel):
    id: int
    doc_no: str | None
    title: str
    kind: str
    dept_code: str | None
    revision: RevisionSummaryOut
    equis: EquisInfoOut | None  # 받아 둔 EQUIS 정보(docs/architecture/equis-api.md) — 조회가 꺼졌거나 문서 번호가 없으면 null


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


class PersonOut(BaseModel):
    login_id: str
    name: str = ""  # 직원 행이 없으면 이름 · 부서 넷은 빈 글
    korean_name: str = ""
    department: str = ""
    korean_dept: str = ""


class ActiveRoundOut(BaseModel):
    no: int
    state: Literal["draft", "open"]
    due_on: date | None


class RevisionReviewOut(BaseModel):
    round: ActiveRoundOut | None  # 지금 검토 차수 — 초안은 여닫을 수 있는 사람(판의 작성자 · 관리자)에게만
    open_counts: dict[str, int]  # 판에 있는 언어마다 열린 의견 수
    closed_no: int | None  # 끝난 검토 차수 가운데 가장 새 것의 번호


class PrintFileOut(BaseModel):
    """원본의 출력물(PDF) — 바이트는 GET /api/imports/{id}/print로만."""

    name: str
    size: int


class RevisionImportOut(BaseModel):
    import_id: int
    is_confirmed: bool
    confirmed_by: PersonOut | None
    confirmed_at: datetime | None
    must_count: int  # 꼭 볼 것의 수
    has_file: bool  # 이 글이 온 원래 Word가 남아 있다
    print: PrintFileOut | None  # 그 Word의 출력물 — 올리지 않았으면 null
    actions: list[ImportAction]  # 서버 판정(app/imports/access.py) — 화면은 이것만 보고 단추를 그린다


class StepOut(BaseModel):
    key: StepKey
    state: StepState


class PreviousRevisionOut(BaseModel):
    id: int
    rev: str | None
    langs: list[Lang]  # 그 판에 있는 언어 — 비교는 두 판에 다 있는 언어로만 된다


class NextRevisionIn(BaseModel):
    rev: Annotated[StoredText, Field(max_length=50)] | None = None  # 비우면 서버의 제안(RevisionOut.next_rev)으로


class PracticeOut(BaseModel):
    """부른 사람의 연습 문서 — 어느 연습이고 주로 쓰는 언어가 무엇인지(docs/architecture/practice-api.md)."""

    role: Literal["author", "reviewer"]
    lang: Lang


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
    actions: list[RevisionAction]  # 서버 판정(list_revision_actions) — 화면은 이것만 보고 판 단추를 그린다
    steps: list[StepOut]  # 서버 판정(steps.list_steps) — 작성에서 발행까지 다섯 단계, 늘 같은 차례. 지금 할 단계(now)는 많아야 하나
    addable_langs: list[Lang]  # 서버 판정(list_addable_langs) — 화면은 이것만 보고 "+ 언어"를 그린다
    review: RevisionReviewOut
    imported: RevisionImportOut | None  # Word에서 들여온 판이면
    previous: PreviousRevisionOut | None  # 바로 앞 판 — 첫 판이면 null
    next_rev: str | None  # 다음 판을 열 수 있을 때만, 서버가 제안하는 번호(제안할 수 없으면 빈 글)
    reimport: ReimportMode | None  # 서버 판정 — 이 사람이 지금 Word를 다시 들여올 수 있으면 무엇이 되나. 앱에서 고쳐 발행한 판에도 있다(imported는 None)
    equis: EquisInfoOut | None  # 그 문서의 것 — 판마다 같다
    practice: PracticeOut | None  # 이 사람의 연습 문서일 때만 — 튜토리얼의 카드가 이것을 보고 선다
    equis_match: EquisMatchOut | None  # 서버 판정(app/equis/rules.py match_rev) — 이 판의 Rev.가 EQUIS의 현행 버전이거나 그리로 가는 중이면


class DocumentOut(BaseModel):
    id: int
    doc_no: str | None
    title: str
    kind: str
    dept_code: str | None
    created_by: str
    created_at: datetime
    equis: EquisInfoOut | None
    revisions: list[RevisionOut]  # 새 판부터


class SourceOut(BaseModel):
    lang: str
    source: str
    version: int
    author_login: str
    author_name: str
    updated_at: datetime
    can_write: bool  # 서버 판정(can_write_source) — 화면은 이 값으로 읽기 전용을 정한다


class AddSourceIn(BaseModel):
    lang: Lang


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
    saved_by_name: str  # 직원 표에 없으면 빈 글
    saved_at: datetime


class SnapshotDetailOut(SnapshotOut):
    source: str


class RestoreSnapshotIn(BaseModel):
    snapshot_id: BodyId
    base_version: int = Field(ge=1)


class UnfreezeIn(BaseModel):
    reason: Annotated[StoredText, StringConstraints(strip_whitespace=True, max_length=MAX_REASON_CHARS), AfterValidator(_require_text)]


class PublishIn(BaseModel):
    approved_on: date
    effective_on: date


class CompareSnapshotOut(BaseModel):
    version: int
    reason: str
    saved_at: datetime


class CompareSideOut(BaseModel):
    label: str
    revision_id: int
    snapshot: CompareSnapshotOut | None  # 저장 기록의 글이면 — 그 판의 지금 글이면 null


class FlowNoteOut(BaseModel):
    kind: FlowNoteKind
    part: FlowNotePart
    text: str
    box_kind: BoxKind | None = None  # 상자만 — process · decision · terminal


class BlockDiffOut(BaseModel):
    status: DiffStatus
    block_id: str | None
    old_source: str | None
    new_source: str | None
    old_html: str | None
    new_html: str | None
    words: list[Word] | None  # changed만 — [쪽, 낱말], 이어 붙이면 양쪽 원문
    layout_only: bool = False  # 흐름도 짝에서 자리 · 방향만 바뀜(상자 · 화살표 · 글은 같음)
    old_marks: list[FlowNoteOut] | None = None  # 흐름도 짝에서 그림에 표시한 것 — 스크린 리더용 말(옛 · 새 쪽)
    new_marks: list[FlowNoteOut] | None = None


class CompareOut(BaseModel):
    document: DocumentRefOut
    old: CompareSideOut
    new: CompareSideOut
    blocks: list[BlockDiffOut]


class EventOut(BaseModel):
    kind: str
    actor: str
    actor_name: str  # 직원 표에 없으면 빈 글
    at: datetime
    payload: dict[str, Any]
