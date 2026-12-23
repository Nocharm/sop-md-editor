"""점검 보고서의 응답 꼴 — 화면의 타입 frontend/src/lib/api-report.ts와 같다(tests/checks/test_report_contract.py가 칸 이름을 대조한다)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.dialect import Severity
from app.documents.models import Lang
from app.pairs.schemas import PlaceOut


class ReportCountsOut(BaseModel):
    block: int = 0
    warn: int = 0
    suspect: int = 0


class ReportPairsOut(BaseModel):
    total: int  # 어느 쪽에든 있는 문단
    both: int  # 두 언어에 다 있는 문단


class ReportChapterOut(ReportCountsOut):
    id: str | None  # 장 제목의 표지 — 문서 머리와 첫 장 앞의 것을 모은 줄이면 null
    number: str
    names: dict[Lang, str]


class ReportTextOut(BaseModel):
    line: int
    text: str
    marks: list[tuple[int, int]]  # text 안의 UTF-16 자리


class ReportSuspectOut(BaseModel):
    id: int
    note_en: str
    note_ko: str


class ReportItemOut(BaseModel):
    lang: Lang | None  # 두 언어가 같은 짝에 함께 받은 것이면 null
    line: int
    args: dict[str, str | int]
    block_id: str | None
    chapter: str | None
    place: PlaceOut
    en: ReportTextOut | None
    ko: ReportTextOut | None
    suspect: ReportSuspectOut | None


class ReportGroupOut(BaseModel):
    code: str
    severity: Severity
    count: int  # 항목의 수 — items는 상한에서 잘릴 수 있다
    items: list[ReportItemOut]


class RevisionReportOut(BaseModel):
    made_at: datetime
    versions: dict[Literal["en", "ko"], int]
    counts: ReportCountsOut
    pairs: ReportPairsOut | None
    chapters: list[ReportChapterOut]
    groups: list[ReportGroupOut]
