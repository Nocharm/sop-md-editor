"""들여오기 API 입출력 꼴 — docs/architecture/word-import-api.md 그대로(tests/imports/test_contract.py가 대조한다)."""

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from app.documents.models import Lang
from app.documents.schemas import PrintFileOut, SourceMetaOut
from app.imports.access import ReimportMode, ReimportRefusal
from app.imports.leave_out import NewLangChoice
from app.imports.report import BlockState
from app.text_input import StoredText

ImportLayout = Literal["ko_only", "en_only", "sets_ko_en", "sets_en_ko", "interleaved", "columns"]  # app.word.languages.LAYOUTS와 같다
ImportState = Literal["read", "created"]
HeadName = Literal["doc_no", "title", "type", "rev", "dept"]

_CONTROL_RE = re.compile(f"[\x00-\x1f\x7f-\x9f{chr(0xFFFE)}{chr(0xFFFF)}]")  # 제어 글자 — YAML이 하나라도 만나면 문서 머리를 통째로 읽지 못한다


def _fold_line(value: str) -> str:
    """머리 칸은 한 줄이다 — 줄바꿈 · 제어 글자는 빈칸으로, 앞뒤와 겹친 빈칸은 뺀다."""
    return " ".join(_CONTROL_RE.sub(" ", value).split())


def _require_text(value: str) -> str:
    if not value:
        raise ValueError("must not be blank")
    return value


HeadText = Annotated[StoredText, AfterValidator(_fold_line)]


class HeadValueOut(BaseModel):
    value: str
    origin: str  # 어디서 읽었나 — 못 읽었으면 ""


class ReportItemOut(BaseModel):
    code: str
    level: Literal["must", "note"]
    lang: Lang | None
    block_id: str | None
    line: int | None
    text: str
    count: int
    block_state: BlockState | None = None  # 만든 뒤에만 — 그 블록이 지금 원문에 그대로(same) · 고쳐짐(edited) · 지워짐(gone), 자리가 없던 보고는 None


class LinkChoice(BaseModel):
    action: Literal["link"]
    key: Annotated[StoredText, Field(max_length=100)]


class NewChoice(BaseModel):
    action: Literal["new"]
    key: Annotated[StoredText, Field(max_length=100)]


class ImageChoice(BaseModel):
    action: Literal["image"]


class DropChoice(BaseModel):
    action: Literal["drop"]


IconChoice = Annotated[LinkChoice | NewChoice | ImageChoice | DropChoice, Field(discriminator="action")]


class UnknownIconOut(BaseModel):
    sha256: str
    count: int
    url: str
    choice: IconChoice | None  # 고르지 않았으면 None — 그대로 두면 임시 아이콘으로 만든다
    from_alias: bool  # choice가 전에 누가 이어 둔 것 — 이 사람은 아직 고르지 않았다


class ImportImageOut(BaseModel):
    asset_id: str
    kind: str
    needs_png: bool
    width_mm: float
    url: str


class SameFileOut(BaseModel):
    document_id: int
    doc_no: str | None
    title: str
    created_at: datetime


class CheckCountOut(BaseModel):
    block: int
    warn: int


class HeadChangeOut(BaseModel):
    """다시 들여올 때 지금 판의 값을 지킬 머리 칸 — Word의 값이 그것과 다르다."""

    lang: Lang
    name: HeadName
    current: str
    word: str


class ReimportTargetOut(BaseModel):
    """다시 들여올 판의 지금 모습 — 적용하면 이 판의 원문을 바꾸거나(replace), 새 판 초안을 열어 넣는다(next)."""

    document_id: int
    revision_id: int
    doc_no: str | None
    title: str
    rev: str | None
    mode: ReimportMode
    refusal: ReimportRefusal | None  # 지금 적용할 수 없는 까닭(rule.<까닭>) — 없으면 None. 겹치는 언어가 없는 것(import_no_shared_lang)은 배치를 잘못 읽은 것이면 바꿔 풀린다
    edited_revs: list[str]  # 마지막으로 Word에서 온 판 뒤에 앱에서 고쳐 발행한 판들의 Rev. — 거기서 고친 것은 이번 Word에 없다
    sources: list[SourceMetaOut]  # 지금 원문들 — 적용은 이 version들을 그대로 보낸다
    added_langs: list[Lang]  # 지금 판에 없는데 이번 Word에 있는 언어 — 더할지 넣지 않을지 화면이 적용 전에 묻는다(apply의 new_lang)
    kept_langs: list[Lang]  # 이번 Word에 없어 그대로 두는 언어
    broken_pairs: int  # 그대로 두는 언어에서 짝을 잃는 문단 수
    head: list[HeadChangeOut]


class ImportOut(BaseModel):
    id: int
    file_name: str
    size: int
    state: ImportState
    layout: ImportLayout
    is_layout_pinned: bool
    langs: list[Lang]
    head: dict[Lang, dict[HeadName, HeadValueOut]]
    report: list[ReportItemOut]
    icons: list[UnknownIconOut]
    images: list[ImportImageOut]  # 화면이 할 일이 있는 것과 보고에 걸린 것만
    images_pending: int
    checks: dict[Lang, CheckCountOut]
    same_file: list[SameFileOut]
    document_id: int | None
    revision_id: int | None
    has_file: bool
    print: PrintFileOut | None  # 함께 올린 출력물 PDF
    counts: dict[str, int]
    target: ReimportTargetOut | None  # 다시 들여올 읽기면 — 만든 뒤에는 None


class OriginalMarksOut(BaseModel):
    marks: dict[str, int]  # 블록 표지 → 보기용 사본의 문단 번호(책갈피 p<n>)


class ChangeLayoutIn(BaseModel):
    layout: ImportLayout


class IconChoicesIn(BaseModel):
    choices: Annotated[dict[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")], IconChoice], Field(max_length=2048)]  # 초안의 아이콘 수 한도(app.word.wire.MAX_ICONS)


class ImportHeadIn(BaseModel):
    doc_no: Annotated[HeadText, Field(max_length=100)]
    title: Annotated[HeadText, AfterValidator(_require_text), Field(max_length=300)]
    rev: Annotated[HeadText, Field(max_length=50)]
    dept: Annotated[HeadText, Field(max_length=300)]


class SeenVersionsIn(BaseModel):
    """화면이 본 원문들의 version — 판의 모든 언어, 열어 보지 않은 언어는 0. 하나라도 지금과 다르면 보지 않은 글이 있으니 거절한다."""

    versions: Annotated[dict[Lang, Annotated[int, Field(ge=0)]], Field(min_length=1)]


class ApplyImportIn(SeenVersionsIn):
    layout: ImportLayout  # 화면이 본 배치 — 만들기와 같은 까닭
    mode: ReimportMode  # 화면이 본 것 — 그 사이 발행됐으면 원문을 바꾸는 대신 새 판이 생긴다
    new_lang: NewLangChoice | None = None  # 지금 판에 없는 언어를 더할지 넣지 않을지 — 그런 언어가 있는데 없으면 거절(import_new_lang), 없는데 있으면 뜻이 없다


class CreateFromImportIn(BaseModel):
    kind: Annotated[StoredText, Field(max_length=20)]
    dept_code: Annotated[StoredText, Field(max_length=100)] | None = None
    created_lang: Lang
    layout: ImportLayout  # 화면이 본 배치 — 다른 탭에서 바꿨으면 본 적 없는 원문으로 만들지 않는다
    head: dict[Lang, ImportHeadIn]
