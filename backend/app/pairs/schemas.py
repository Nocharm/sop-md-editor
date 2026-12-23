"""짝 보기 응답 꼴 — 짝 보기 전체(GET …/pairs)와 AI가 바꾼 몇 행(docs/architecture/ai-api.md)이 같은 행을 쓴다."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.ai.segments import SegmentKind
from app.clock import as_kst
from app.documents.models import Lang
from app.pairs.facts import FactKind
from app.pairs.rows import PairCell, PairRow
from app.pairs.verdicts import PairVerdict
from app.review.schemas import PersonOut
from app.text_input import MAX_SOURCE_CHARS, StoredText

MAX_PIECES = 20_000  # 한 문단의 글 조각 수 — 가장 큰 표의 칸보다 넉넉하다
TextHash = Annotated[StoredText, Field(max_length=64)]


class PairSideOut(BaseModel):
    line: int
    html: str
    hash: str  # 그 블록 글(적어 둔 조항 번호를 뺀)의 해시
    is_draft: bool
    can_draft: bool


class PairIssueOut(BaseModel):
    lang: str
    code: str
    severity: str
    line: int
    args: dict[str, str | int]


class PairSuspectOut(BaseModel):
    """AI가 의심한 짝(D80 · D81) — 번역 확인이 채운다. 닫은 의심도 남아(dismissed_by) "문제없음"으로 보이고 되돌릴 수 있다."""

    id: int
    verdict: Literal["meaning", "missing"]
    en: str
    ko: str
    note_en: str
    note_ko: str
    dismissed_by: PersonOut | None
    dismissed_at: datetime | None


class PairRowOut(BaseModel):
    block_id: str
    en: PairSideOut | None
    ko: PairSideOut | None
    issues: list[PairIssueOut]
    chapter: str | None
    suspect: PairSuspectOut | None = None


class PairsOut(BaseModel):
    rows: list[PairRowOut]


class PlaceOut(BaseModel):
    """문단이 든 조항 — 바로 위 제목(제목이면 제 자신)의 번호와 언어마다의 글. 첫 제목 앞이면 빈 것."""

    number: str = ""
    names: dict[Lang, str] = {}


class PairPieceOut(BaseModel):
    kind: SegmentKind
    text: str
    marks: list[tuple[int, int]]  # 수(붙은 단위까지)의 UTF-16 자리


class PairFactOut(BaseModel):
    kind: FactKind
    en: str
    ko: str
    is_same: bool


class PairDetailOut(BaseModel):
    """한 문단 보기 — 화면의 타입 frontend/src/lib/api-report.ts와 같다."""

    row: PairRowOut
    place: PlaceOut
    pieces: dict[Lang, list[PairPieceOut] | None]  # 그 문단이 없는 언어는 빠지고, 조각으로 뗄 수 없으면 null
    facts: list[PairFactOut]


class PiecesIn(BaseModel):
    """한 문단에서 고친 글 — 조각마다 하나씩, 고치지 않은 것도 온 그대로."""

    hash: TextHash  # 화면에서 본 두 글의 해시 — 그사이 바뀌었으면 쓰지 않는다
    partner_hash: TextHash | None
    texts: Annotated[list[Annotated[StoredText, Field(max_length=MAX_SOURCE_CHARS)]], Field(min_length=1, max_length=MAX_PIECES)]
    confirm: bool  # 참이면 확인 안 한 AI 초안을 확인까지 한다


def build_row_outs(rows: Iterable[PairRow], people: Mapping[str, PersonOut] | None = None) -> list[PairRowOut]:
    """people — 닫은 사람의 이름 · 부서(로그인 id → 사람). 짝 보기가 한 번에 읽어 넘긴다."""
    return [
        PairRowOut(
            block_id=row.block_id,
            en=_build_side_out(row.sides["en"]),
            ko=_build_side_out(row.sides["ko"]),
            issues=[PairIssueOut(lang=lang, code=issue.code, severity=issue.severity, line=issue.line, args=dict(issue.args)) for lang, issue in row.issues],
            chapter=row.chapter,
            suspect=_build_suspect_out(row.suspect, people or {}),
        )
        for row in rows
    ]


def _build_side_out(cell: PairCell | None) -> PairSideOut | None:
    if cell is None:
        return None
    return PairSideOut(line=cell.line, html=cell.html, hash=cell.text_hash, is_draft=cell.is_draft, can_draft=cell.can_draft)


def _build_suspect_out(verdict: PairVerdict | None, people: Mapping[str, PersonOut]) -> PairSuspectOut | None:
    if verdict is None or verdict.verdict not in ("meaning", "missing"):
        return None
    closer = None if verdict.dismissed_by is None else people.get(verdict.dismissed_by, PersonOut(login_id=verdict.dismissed_by))
    return PairSuspectOut(
        id=verdict.id, verdict=verdict.verdict, en=verdict.en, ko=verdict.ko, note_en=verdict.note_en, note_ko=verdict.note_ko,
        dismissed_by=closer, dismissed_at=as_kst(verdict.dismissed_at) if verdict.dismissed_at is not None else None,
    )
