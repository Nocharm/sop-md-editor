"""방언 자료형 — 파서 · 표지 · 표 · 나무 · 검사가 함께 쓰는 값(순수, DB 없음)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from markdown_it.token import Token

Severity = Literal["block", "warn", "suspect"]  # 이슈의 무게 — suspect는 AI의 번역 의심(D81): 얼림을 막지 않고 경고 수에도 들지 않는다
RuleSeverity = Literal["block", "warn"]  # 관리자 규칙 JSON이 고를 수 있는 무게 — suspect는 규칙이 아니라 AI 결과라 받지 않는다
BlockKind = Literal["heading", "paragraph", "table", "fence"]
Align = Literal["", "left", "center", "right"]
DocTree = dict[str, Any]  # JSON 나무(D6) — 미리보기 HTML(Python)과 PDF(Typst)가 같은 값을 그린다
BLOCK_ID_PATTERN = r"b-[a-z0-9]{4,12}"  # 블록 표지 — 읽을 때 4–12자, 만들 때는 markers.NEW_ID_LENGTH자. 표지({#b-…}) · 링크 주소(#b-…) · 흐름도의 click이 같은 것을 읽는다


@dataclass(frozen=True)
class TextEdit:
    start: int  # Python 글자 위치 — API로 낼 때 offsets.to_utf16_edit
    end: int
    text: str


@dataclass(frozen=True)
class Issue:
    code: str  # 첫 인자 글자 그대로 쓴다 — T11 시험이 AST로 모아 check.<code> 문구를 대조한다
    severity: Severity
    line: int
    args: Mapping[str, str | int] = field(default_factory=dict)
    block_id: str | None = None
    fix: tuple[TextEdit, ...] = ()


@dataclass(frozen=True)
class BlockRef:
    kind: BlockKind
    id: str | None
    line_start: int
    line_end: int  # 제외(markdown-it map)
    marker: tuple[int, int] | None  # 지울 때의 자리 — 제목 · 문단: 앞 공백부터 "}"까지, 표 · 울타리: 표지 줄 전체와 "\n"
    is_draft: bool = False  # 표지에 ".ai-draft" — AI가 쓰고 사람이 아직 확인하지 않은 글
    is_unnumbered: bool = False  # 제목의 표지에 ".no-number" — 그 제목과 그 아래에는 조항 번호가 없다(numbers.py)


@dataclass(frozen=True)
class StrayMarker:
    id: str
    span: tuple[int, int]  # 지울 자리 — 문단 가운데 표지 · 표나 울타리 앞이 아닌 표지 줄
    line: int


@dataclass(frozen=True)
class IconView:
    key: str
    resolved_key: str
    status: Literal["official", "provisional", "merged"]
    name: str
    asset_id: str | None = None  # 그림이 사전이 아니라 자산 길에 있는 아이콘 — Word 들여오기의 미리보기에서 아직 등록하지 않은 것뿐


@dataclass(frozen=True)
class GridCell:
    text: str  # 표 칸 글 — "\|"는 "|", "<br>"은 줄바꿈으로 읽는다(format_table이 되돌린다)
    colspan: int = 1
    rowspan: int = 1
    covered: bool = False


@dataclass(frozen=True)
class TableGrid:
    aligns: tuple[Align, ...]
    rows: tuple[tuple[GridCell, ...], ...]
    header_rows: int = 1
    weights: tuple[int, ...] | None = None  # 열마다 폭의 비율(구분 줄에 적힌 줄표 수) — None이면 내용에 맞춰 나눈다. %로 바꾸는 것은 tables.calc_shares, 다시 쓸 때 줄이는 것은 pick_weights


@dataclass(frozen=True)
class ParsedDocument:
    source: str  # 줄바꿈을 "\n"으로 바꾼 원문 — 모든 위치의 기준
    lines: tuple[str, ...]
    line_starts: tuple[int, ...]
    front_matter: Mapping[str, str]
    tokens: Sequence[Token]
    blocks: tuple[BlockRef, ...]
    strays: tuple[StrayMarker, ...]
    issues: tuple[Issue, ...]  # 파싱 중에 난 것(front matter · 표 병합)
    references: Mapping[str, str] = field(default_factory=dict)  # 참조식 링크의 정의([std]: 주소) — 이름(markdown-it이 고르게 한 꼴) → 주소. 글 조각만 떼어 읽을 때 쓴다
