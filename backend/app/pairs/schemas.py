"""짝 보기 응답 꼴 — 짝 보기 전체(GET …/pairs)와 AI가 바꾼 몇 행(docs/architecture/ai-api.md)이 같은 행을 쓴다."""

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel

from app.pairs.rows import PairCell, PairRow
from app.review.schemas import PersonOut


class PairSideOut(BaseModel):
    line: int
    html: str
    hash: str  # 그 블록 글(조항 번호를 뺀)의 해시
    is_draft: bool
    can_draft: bool


class PairIssueOut(BaseModel):
    lang: str
    code: str
    severity: str
    line: int
    args: dict[str, str | int]


class PairSuspectOut(BaseModel):
    """AI가 의심한 짝(D80 · D81) — 번역 확인(A6)이 채운다."""

    id: int
    verdict: Literal["meaning", "missing"]
    en: str
    ko: str
    note_en: str
    note_ko: str
    dismissed_by: PersonOut | None


class PairRowOut(BaseModel):
    block_id: str
    en: PairSideOut | None
    ko: PairSideOut | None
    issues: list[PairIssueOut]
    chapter: str | None
    suspect: PairSuspectOut | None = None


class PairsOut(BaseModel):
    rows: list[PairRowOut]


def build_row_outs(rows: Iterable[PairRow]) -> list[PairRowOut]:
    return [
        PairRowOut(
            block_id=row.block_id,
            en=_build_side_out(row.sides["en"]),
            ko=_build_side_out(row.sides["ko"]),
            issues=[PairIssueOut(lang=lang, code=issue.code, severity=issue.severity, line=issue.line, args=dict(issue.args)) for lang, issue in row.issues],
            chapter=row.chapter,
        )
        for row in rows
    ]


def _build_side_out(cell: PairCell | None) -> PairSideOut | None:
    if cell is None:
        return None
    return PairSideOut(line=cell.line, html=cell.html, hash=cell.text_hash, is_draft=cell.is_draft, can_draft=cell.can_draft)
