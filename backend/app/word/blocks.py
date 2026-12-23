"""블록 — 구조 나무를 문서 차례의 덩이로 펴고, 조항 줄기가 정해지면 방언 블록으로 맺는다(D54 ~ D57 · D68).

두 걸음이다. 먼저 모든 문단 · 칸을 차례대로 덩이(_Entry)로 편다 — 표를 풀지는 꼴만 보고 정한다. 그다음 번호 후보를 한꺼번에 clauses.find_clauses에 물어
조항을 정하고, 번호를 하나도 받지 못한 단계 표 · 띠 표는 도로 표로 닫는다("7.2 | 합격" 같은 자료 표가 제목이 되지 않게).
버린 글은 모두 dropped에 까닭과 함께 남는다. 버리는 것은 글뿐인 줄이다 — 그림 · 아이콘 · 각주가 든 줄은 남기고, 번호 칸을 옆 칸에 합칠 때도 번호 말고 든 것을 함께 옮긴다.
"""

import itertools
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from app.dialect.flowchart.labels import list_labels
from app.dialect.flowchart.types import Flowchart
from app.word.clauses import (
    APPENDIX_RE,
    LINE_LETTER_RE,
    MAX_HEADING_DEPTH,
    MAX_TITLE_CHARS,
    Candidate,
    NumberMark,
    find_clauses,
    format_parts,
    is_sentence,
    read_mark,
)
from app.word.meta import TITLE_STYLES
from app.word.tables import (
    EN_HEADS,
    KO_HEADS,
    LABEL_WORDS,
    MAX_PART_TITLE_CHARS,
    TOC_TITLES,
    Cell,
    Grid,
    build_grid,
    classify_table,
    find_lang_columns,
    fold_name,
    is_head_row,
    is_line_letter,
    read_band,
)
from app.word.flow import FlowDraft, find_flows
from app.word.text import (
    EMPTY_TITLE,
    Finding,
    InlineReader,
    Part,
    Piece,
    detect_lang,
    drop_prefix,
    clean_text,
    find_flattened,
    is_all_bold,
    iter_paragraphs,
    keeps_bullet,
    make_pieces,
    read_node_text,
    read_number_label,
    read_plain,
    set_bold,
    tidy_pieces,
)
from app.word.types import ImageRef, ListNumber, Node, Paragraph, Shape, ShapeDrawing, Table, WordTree, is_turned

WHY_ICON_KEY = "why"  # 아이콘 사전에서 Why 표시의 열쇠 — 이 아이콘으로 시작하는 문단이 상자가 되는 때는 is_why_paragraph
MOVED_TABLE = "(↓)"  # 표 안의 표가 있던 칸 — 그 표는 바깥 표 바로 아래에 따로 둔다(D57)
MIN_TITLES = 2  # 번호 없는 제목 스타일의 줄이 이만큼이면 그것으로 장을 여는 문서다
MAX_STYLED_CHARS = 120  # 제목 스타일이 걸렸어도 이보다 길면 본문이다
MAX_CAPTION_CHARS = 150
MAX_LIST_DEPTH = 6  # 목록 겹침 상한 — 더 깊은 수준은 여섯째 단에 둔다
MAX_NESTED_GAP = 12  # 번호 목록 두 항목 사이의 덩이를 앞 항목에 넣는 수 — 넘으면 목록이 끝난 것으로 본다
PART_TITLES = frozenset({"processflow", "instruction", "documentinformation", "documentrelationships", "공정흐름", "작업지시", "문서정보", "관련문서"})  # WI 부분 표지(인계 01 §4.2)
MIN_EVEN_ITEMS = 3  # 항목마다 딸린 덩이가 같은 꼴인 목록으로 볼 항목 수 — 그런 목록이면 마지막 항목 아래의 같은 덩이도 그 항목의 것이다
MAX_CHAPTER_DIGITS = 3  # 목차 표에서 장 번호로 읽는 자릿수 — 조작한 수천 자리 수는 int()가 거절한다

_CAPTION_RE = re.compile(  # 출처: sop-archivist renumber.py — (번호)(번호 뒤의 표시)
    r"[<\[(]?\s*(?:그림|사진|Figure|Fig|Photo)(?:\s*[.\-]?\s*(\d+(?:[.\-]\d+)*))?(?:(\s*[>\])]\s*[.:\-–—]?|\s*[.:\-–—](?!\d))|(?=\s|$))", re.IGNORECASE
)
_TABLE_CAPTION_RE = re.compile(r"[<\[(]?\s*(?:표|Table)\s*[.\-]?\s*\d+", re.IGNORECASE)
_TEXT_STYLE_RE = re.compile(r"_text\s*(\d)+_")  # 회사 템플릿의 절 제목 스타일 꼴(<접두>_Text 1_Eng)
_LOOK_RE = re.compile(r"\d+|[①-⑳]")
_PAGE_NUMBER_RE = re.compile(r"(?:(?<=[.·…]{2})|(?<=\s))\d{1,3}$")  # 목차 줄 끝의 쪽 번호 — 점 줄기를 앞에서부터 맞추면 긴 점선에서 제곱으로 느리다


@dataclass(frozen=True)
class CellText:
    lines: tuple[tuple[Piece, ...], ...] = ()
    colspan: int = 1
    rowspan: int = 1
    is_covered: bool = False


@dataclass(frozen=True)
class TableText:
    """표 하나의 글 — 덮인 칸까지 채운 행렬."""

    rows: tuple[tuple[CellText, ...], ...]
    header_rows: int
    is_headerless: bool


@dataclass
class Block:
    """방언 블록 하나 — 언어 꼬리표가 달린 채 Word 차례로 한 줄기다(W3이 이 줄기를 언어로 가른다)."""

    kind: str  # heading | para | table | figure | place(그림 · 도형이 있던 자리)
    lang: str = ""  # ko | en | ""(중립)
    pieces: list[Piece] = field(default_factory=list)  # heading · para
    parts: tuple[int, ...] = ()  # Word의 조항 번호 — 원문에는 적지 않는다. 일곱 마디부터는 여섯째 제목 아래의 단계로 쓴다(nest_deep_clauses)
    level: int = 0  # 제목 단계(1 ~ 6)
    is_unnumbered: bool = False  # 제목에 번호 없음 표시를 단다 — 언어를 가른 뒤에 정한다(mark_unnumbered)
    marker: str = ""  # 목록 항목이면 "-" 또는 "1"
    value: int = 0  # 번호 목록의 번호
    label: str = ""  # 조항 · 번호 목록에 Word가 보이던 번호 그대로("Chapter 1." · "①" · "A-1") — 앱이 센 번호와 견준다(renumbered.py)
    depth: int = 0  # 항목이면 제 깊이(1부터), 아니면 들어 있는 항목의 깊이(0 = 목록 밖)
    is_why: bool = False
    table: TableText | None = None
    image: Piece | None = None  # figure
    captions: list[list[Piece]] = field(default_factory=list)  # figure — 언어마다 하나
    texts: list[str] = field(default_factory=list)  # place — 도형 안 글
    drawings: list[ShapeDrawing] = field(default_factory=list)  # place — 흐름도로 옮기지 못한 도형 그림
    flow: Flowchart | None = None  # place — 도형 흐름도를 옮긴 초안(W4). 있으면 texts는 그 상자 · 화살표 글
    flow_stats: tuple[int, int, int, int] = (0, 0, 0, 0)  # flow — (상자, 화살표, 짐작한 선, 못 이은 선) 수
    is_auto_numbered: bool = False  # 이 번호는 Word에 하나뿐인데 다른 언어의 짝이 이미 썼다(W3이 적는다) — 누락 대조가 둘로 세지 않는다
    list_key: tuple[str, ...] = ()  # 번호를 이어 세는 목록
    scope: int = 0  # 같은 칸 · 글상자 안인가 — 목록은 그 안에서만 이어진다
    pair_row: int = 0  # 국문 | 영문 두 열 표의 행(문서 안 번호, 0이면 그런 표 밖) — 같은 행의 두 언어는 서로의 번역이다
    order: int = 0  # Word 안의 차례 — 언어로 갈라 줄이 뒤섞인 뒤에도 누락 대조가 원래 차례로 본다
    paragraph: int = 0  # 이 블록이 온 Word 문단(Paragraph.index) — 원래 Word를 옆에 볼 때 그리로 간다. 0이면 문단이 하나도 없는 표다
    others: tuple[int, ...] = ()  # 이 블록에 합쳐진 다른 문단들 — 캡션 · 번호 칸 · 표의 칸. 거기 있던 책갈피는 이 블록을 가리킨다
    is_title: bool = False  # 문서 제목의 꼴(제목 스타일) — 세트가 둘인 문서의 둘째 제목은 본문 가운데 있다
    is_copy: bool = False  # Word에는 하나뿐인데 한 번 더 넣은 사본이다(W3이 적는다) — 다른 자리에서 사라진 같은 글을 가려 주지 않게
    findings: list[Finding] = field(default_factory=list)
    inserted: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Dropped:
    """버린 글 하나 — code는 보고 코드, 머리 칸으로 옮겼거나 번호가 대신하는 글이면 ""."""

    code: str
    text: str  # Word에 보이던 글(reader.read_shown) — 누락 대조가 같은 글로 찾는다
    number: str = ""  # 그 글 대신 쓴 번호 — WI의 A가 1.이 됐다. 이 번호는 원문에 있어야 한다


@dataclass
class Body:
    blocks: list[Block]
    dropped: list[Dropped]
    table_kinds: Counter[str]
    findings: list[Finding]  # 붙일 블록이 없는 까닭 — 문서 끝에서 버린 머리 행 따위


@dataclass
class _Entry:
    """차례대로 편 덩이 하나 — 번호를 조항으로 받을지는 아직 모른다."""

    kind: str  # line | figure | place | table | toc | group(풀지 말지를 번호가 정하는 표)
    pieces: list[Piece] = field(default_factory=list)
    lang: str = ""
    mark: NumberMark | None = None
    level: int = 0  # 제목 스타일 단계(없으면 0)
    role: str = ""  # label(첫 칸 이름표) | part(한 칸 표의 부분 제목) | appendix(부록 제목 스타일) | inside(앞 항목에 딸린 글) | maybe(점줄뿐이라 목차인지 모르는 줄)
    scope: int = 0
    findings: list[Finding] = field(default_factory=list)
    inserted: list[str] = field(default_factory=list)
    table: TableText | None = None
    image: Piece | None = None
    captions: list[list[Piece]] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)  # place — 도형 안 글, toc — 버릴 때 적을 Word의 글
    drawings: list[ShapeDrawing] = field(default_factory=list)
    flow: Flowchart | None = None
    flow_stats: tuple[int, int, int, int] = (0, 0, 0, 0)
    mates: list["_Entry"] = field(default_factory=list)  # 한 문단에서 나온 줄들 — 머리 칸으로 옮긴 문단은 모두 함께 버린다
    children: list["_Entry"] = field(default_factory=list)  # group
    grid: Grid | None = None  # group — 닫을 때의 표
    keys: list["_Entry"] = field(default_factory=list)  # group — 이 가운데 조항이 있어야 연다(비면 늘 연다)
    dropped: list[Dropped] = field(default_factory=list)  # group — 열 때 버리는 글(머리 행 · 줄 글자)
    starts_row: bool = False  # 단계 표의 새 행 — 앞 행 칸의 목록 아래로 들어가지 않는다
    is_title: bool = False  # 제목 스타일이 걸린, 글뿐인 한 줄
    pair_row: int = 0
    line: int = 0
    paragraph: int = 0  # 온 문단(Paragraph.index) — 여러 문단을 합쳤으면 글이 있는 첫 문단
    others: list[int] = field(default_factory=list)  # 합쳐진 다른 문단들(Block.others)


def build_blocks(tree: WordTree, reader: InlineReader, *, is_wi: bool, head_texts: Sequence[str], opens_columns: bool | None = None) -> Body:
    """본문 → 블록. head_texts는 문서 머리로 옮긴 글(문서 번호 · 제목) — 첫 조항 앞의 같은 줄은 버린다(D68). opens_columns는 국문 | 영문 두 열 표를
    푸는지 — None이면 꼴을 보고, 배치가 정해진 뒤(W3)에는 표로 두거나(False) 두 열 표를 모두 푼다(True)."""
    collector = _Collector(reader, is_wi=is_wi, opens_columns=opens_columns)
    entries = collector.walk(tree.body, 0)
    everything = list(_iter_entries(entries))
    lines = [entry for entry in everything if entry.mark is not None and entry.mark.kind in ("clause", "appendix") or entry.role == "appendix"]
    titles = sum(0 < entry.level <= 2 and entry.mark is None and _is_title(entry) for entry in everything)
    chain = find_clauses([_make_candidate(entry) for entry in lines], has_titles=titles >= MIN_TITLES, line_count=collector.count_lines())
    for index in chain.unsure:
        lines[index].findings.append(Finding("chapter_unsure", _read_labeled_text(lines[index])))
    for index in chain.lines:
        lines[index].mark = None  # 첨부 목록의 한 줄 — 제목이 아니라 글이다
    assembler = _Assembler({id(lines[index]) for index in chain.clauses}, collector, frozenset(filter(None, map(_fold_title, head_texts))), everything)
    assembler.add_all(entries)
    return Body(assembler.blocks, assembler.dropped, collector.table_kinds, assembler.pending)


def _iter_entries(entries: Sequence[_Entry]) -> Iterator[_Entry]:
    for entry in entries:
        yield entry
        yield from _iter_entries(entry.children)


def _make_candidate(entry: _Entry) -> Candidate:
    mark = entry.mark if entry.mark is not None and entry.role != "appendix" else NumberMark("appendix")
    rest = read_plain(entry.pieces)[mark.length :].strip()
    return Candidate(mark, rest, detect_lang(rest) or entry.lang, entry.role == "appendix" or _is_styled(entry, mark), entry.line)


def _is_styled(entry: _Entry, mark: NumberMark) -> bool:
    """스타일이 조항 번호라고 말하는가 — 깊은 제목 스타일의 "1."은 장이 아니라 목록이다."""
    return entry.level > 0 and (len(mark.parts) > 1 or entry.level <= 2)


# --- 펴기 ---


class _Collector:
    def __init__(self, reader: InlineReader, *, is_wi: bool, opens_columns: bool | None) -> None:
        self.reader = reader
        self.is_wi = is_wi
        self.opens_columns = opens_columns
        self.table_kinds: Counter[str] = Counter()
        self.chapter_titles: dict[tuple[str, int], str] = {}  # WI 목차 표의 (언어, 장) → 제목 — "Chapter 3."뿐인 머리 칸을 채운다
        self._scopes = itertools.count(1)
        self._pair_rows = itertools.count(1)
        self._lines = itertools.count()

    def count_lines(self) -> int:
        """지금까지 편 줄 수."""
        return next(self._lines)

    def walk(self, nodes: Sequence[Node], scope: int, lang: str = "") -> list[_Entry]:
        out: list[_Entry] = []
        index = 0
        while index < len(nodes):
            node = nodes[index]
            index += 1
            if isinstance(node, Table):
                out.extend(self.read_table(node, lang, scope))
                continue
            entries = self.read_paragraph(node, scope, lang)
            out.extend(entries)
            if entries and entries[-1].kind == "figure" and not entries[-1].captions:
                index += self._take_captions(entries[-1], nodes[index : index + 4])
                above = out[-2] if len(entries) == 1 and len(out) > 1 else None
                if above is not None and not entries[-1].captions and _is_plain_line(above) and _is_caption(read_plain(above.pieces), is_styled=False):
                    out[-2:] = _join_captions([entries[-1], above])  # 캡션을 그림 위에 쓴 문서 — 앞 그림의 캡션이면 그 그림이 이미 가져갔다
        return out

    # --- 문단 ---

    def read_paragraph(self, node: Paragraph, scope: int, lang: str) -> list[_Entry]:
        parts = self.reader.read_parts(node)
        number = node.number if node.number is not None and node.number.is_resolved else None
        if (caption := self._read_numbered_caption(node, parts)) is not None:
            parts, number = [caption], None  # 번호를 글로 적었다
        text = " ".join(read_plain(part.pieces) for part in parts if part.kind == "line")
        if node.toc_reasons and text and _is_toc_line(node, text) and all(part.kind == "line" and is_bare_text(part.pieces, part.inserted) for part in parts):
            role = "maybe" if set(node.toc_reasons) == {"leader"} else ""
            pieces = tidy_pieces([Piece("text", f"{read_number_label(node)} "), *(piece for part in parts for piece in [*part.pieces, Piece("text", " ")])])
            return [_Entry("toc", pieces, role=role, scope=scope, lang=lang, texts=[self.reader.read_shown(node)], line=next(self._lines), paragraph=node.index)]
        level = _read_style_level(node)
        is_chapter_styled = 0 < level <= 2
        entries: list[_Entry] = []
        mates: list[_Entry] = []
        for part in parts:
            if part.kind != "line":
                entries.extend(self._read_aside(part, lang))
                continue
            mark = read_mark(read_plain(part.pieces), None if mates else number, is_styled=is_chapter_styled)
            first = mates[0] if len(mates) == 1 else None
            if first is not None and mark is None and entries[-1] is first and _is_number_only(first):
                first.pieces = tidy_pieces([*first.pieces, Piece("text", " "), *part.pieces])  # 번호만 쓰고 줄을 바꾼 제목 · 항목
                first.findings.extend(part.findings)
                first.inserted.extend(part.inserted)
                continue
            entry = _Entry("line", part.pieces, lang, mark, level, findings=part.findings, inserted=part.inserted, mates=mates, line=next(self._lines))
            if mates and mark is None:
                entry.role = "inside"  # 한 문단의 둘째 줄부터는 첫 줄의 항목에 딸린다
            elif "appendix title" in node.style_name.casefold():
                entry.role = "appendix"
            mates.append(entry)
            entries.append(entry)
        if node.style_name.casefold() in TITLE_STYLES and len(entries) == 1 and entries == mates:
            entries[0].is_title = is_bare_text(entries[0].pieces, entries[0].inserted)
        if number is not None and number.label and not mates:
            self._place_bare_number(number, entries, level, lang)
        if node.number is not None and not node.number.is_resolved and entries:
            entries[0].findings.append(Finding("number_unresolved", text))
        for entry in entries:
            entry.scope, entry.paragraph = entry.scope or scope, entry.paragraph or node.index
        return _join_captions(entries)

    def _place_bare_number(self, number: ListNumber, entries: list[_Entry], level: int, lang: str) -> None:
        """글 없이 번호만 있는 문단 — Word에는 번호가 보였다. 그림이 따르면 그 그림의 번호, 장 · 절이면 제목 없는 조항, 아니면 번호만 적은 항목이나 글이다."""
        mark = read_mark("", number, is_styled=0 < level <= 2)
        if mark is None:
            return
        is_item = mark.kind == "item" or mark.kind == "clause" and mark.source == "list"
        is_plain_bullet = mark.kind == "bullet" and not keeps_bullet(mark.label)  # 글 없는 글머리표는 고르는 칸(□)일 때만 뜻이 있다
        if (is_item or is_plain_bullet) and entries and entries[0].kind == "figure":
            entries[0].mark = replace(mark, kind="item" if is_item else "bullet")
        elif not is_plain_bullet:
            for entry in entries if is_item else ():
                entry.role = entry.role or ("inside" if entry.mark is None else "")
            entries.insert(0, _Entry("line", make_pieces(EMPTY_TITLE) if is_item else [], lang, mark, 0 if is_item else level, line=next(self._lines)))

    def _read_numbered_caption(self, node: Paragraph, parts: Sequence[Part]) -> Part | None:
        """번호를 Word가 찍는("그림 1.") 캡션 문단이면 번호까지 글로 적은 그 한 줄."""
        label = read_number_label(node)
        if not label or len(parts) != 1 or parts[0].kind != "line":
            return None
        pieces = _add_label(parts[0].pieces, label)
        return replace(parts[0], pieces=pieces) if _is_caption(read_plain(pieces), is_styled=node.is_caption) else None

    def _read_aside(self, part: Part, lang: str) -> list[_Entry]:
        """줄 밖에 따로 놓을 것 — 그림 · 글상자 · 도형 · 읽지 못한 그래픽."""
        if part.kind == "figure":
            return [self._make_object(part.pieces[0], lang, part.findings)]
        if part.kind == "box":
            entries = self.walk(part.nodes, next(self._scopes), lang)
            if entries:
                first = next(_iter_leaves(entries), entries[0])
                first.findings.append(Finding("textbox_placed", " ".join(map(read_node_text, part.nodes))))
            return entries
        if part.kind == "lost":
            return [_Entry("place", lang=lang, findings=part.findings, line=next(self._lines))]
        entries = self._read_drawings(part.drawings, lang)
        paragraph = _find_paragraph(node for drawing in part.drawings for shape in drawing.shapes for node in shape.nodes)
        for entry in entries:
            entry.paragraph = paragraph  # 도형 안의 글이 먼저다 — 도형을 품은 문단에는 딴 글이 있을 수 있다
        return entries

    def _make_object(self, piece: Piece, lang: str, findings: Sequence[Finding] = ()) -> _Entry:
        kind = "line" if piece.kind == "icon" else "figure" if piece.key else "place"
        return _Entry(kind, [piece] if kind == "line" else [], lang, image=piece if kind == "figure" else None, findings=list(findings), line=next(self._lines))

    def _read_drawings(self, drawings: list[ShapeDrawing], lang: str, *, as_flow: bool = True) -> list[_Entry]:
        """도형 그림 — 흐름도로 읽히면 초안으로(flow.py), 아니면 자리와 도형 안 글을 남기고 도형 묶음 속 사진은 그림으로 꺼낸다. 표 칸 안은 줄이라 흐름도로 두지 않는다."""
        found = find_flows(drawings, self._read_flow_shape) if as_flow else [drawings]
        if not any(isinstance(item, FlowDraft) for item in found):
            return self._read_plain_drawings(drawings, lang)
        out: list[_Entry] = []
        for item in found:
            if not isinstance(item, FlowDraft):
                out.extend(self._read_plain_drawings(item, lang))
                continue
            texts = [label.text for label in list_labels(item.chart)]
            flow = _Entry("place", lang=lang, texts=texts, flow=item.chart, flow_stats=item.get_stats(), findings=item.list_findings(), line=next(self._lines))
            out.append(flow)
            if item.rest:  # 흐름도에 자리를 못 찾은 글 — 사라지지 않게 글로 둔다
                out.append(_Entry("place", lang=lang, texts=list(item.rest), findings=[Finding("graphic_lost", " / ".join(item.rest), len(item.rest))], line=next(self._lines)))
            out.extend(self._make_object(piece, lang) for piece in item.inner)  # 상자 글 속 그림
        return out

    def _read_flow_shape(self, shape: Shape) -> tuple[list[list[Piece]], list[Finding]]:
        """도형 안 글을 W2의 읽기로 — 첨자 · 기호 · 각주 · 줄바꿈이 글상자와 같은 규칙으로 읽히고, 그 까닭(Finding)이 함께 온다."""
        findings: list[Finding] = []
        return self._read_shape_lines(shape, findings), findings

    def _read_plain_drawings(self, drawings: list[ShapeDrawing], lang: str) -> list[_Entry]:
        """도형 그림 — 흐름도가 아닌 것. 자리와 도형 안 글을 남기고, 도형 묶음 속 사진과 도형 글에 든 그림은 따로 꺼낸다."""
        findings: list[Finding] = []
        texts: list[str] = []
        pictures: list[Piece] = []
        inner: list[Piece] = []
        marks = 0
        for drawing in drawings:
            for shape in sorted(drawing.shapes, key=lambda shape: (shape.y, shape.x)):
                if shape.geom == "pic":
                    piece, found = self.reader.read_object(ImageRef(shape.part, shape.w, shape.h, is_turned=is_turned(shape)), is_figure=True)
                    pictures.append(piece)
                    findings.extend(found)
                    continue
                marks += 1
                lines = self._read_shape_lines(shape, findings)
                texts.extend(filter(None, map(read_plain, lines)))
                inner.extend(piece for line in lines for piece in line if piece.kind != "text")
        out = [self._make_object(piece, lang) for piece in pictures]
        sample = " / ".join(texts)
        if out:
            out[-1].findings = [*findings, *([Finding("marks_on_picture_lost", sample, marks)] if marks else [])]
            if texts:
                out.append(_Entry("place", lang=lang, texts=texts, line=next(self._lines)))
        else:
            findings.append(Finding("graphic_lost", sample, marks))
            out.append(_Entry("place", lang=lang, texts=texts, drawings=drawings, findings=findings, line=next(self._lines)))
        return [*out, *(self._make_object(piece, lang) for piece in inner)]

    def _read_shape_lines(self, shape: Shape, findings: list[Finding]) -> list[list[Piece]]:
        """도형 안 글의 줄들 — 서식 없이 자리 글 하나로 들어간다."""
        findings.extend(find_flattened(shape.nodes))
        lines: list[list[Piece]] = []
        nodes: Sequence[Node] = shape.nodes
        while nodes:
            found, _, lifted = self._read_cell_lines(nodes, findings)
            lines.extend(line for line in found if read_plain(line) != MOVED_TABLE)
            nodes = [child for table in lifted for row in table.rows for cell in row.cells for child in cell.nodes]
        return lines

    def _take_captions(self, figure: _Entry, following: Sequence[Node]) -> int:
        """그림 바로 뒤의 캡션 문단들(언어마다 하나)을 그림에 단다 — 쓴 노드 수를 돌려준다."""
        taken = 0
        for offset, node in enumerate(following):
            if isinstance(node, Table):
                break
            parts = self.reader.read_parts(node)
            label = read_number_label(node)
            if not parts and not label and offset == 0:
                continue  # 그림과 캡션 사이의 빈 문단 하나
            caption = self._read_numbered_caption(node, parts) if label else parts[0] if len(parts) == 1 else None
            if caption is None or caption.kind != "line" or not _is_caption(read_plain(caption.pieces), is_styled=node.is_caption):
                break
            if figure.captions and not _is_twin_caption(read_plain(figure.captions[0]), read_plain(caption.pieces)):
                break
            _add_caption(figure, caption)
            figure.others.append(node.index)
            taken = offset + 1
        return taken

    # --- 표 ---

    def read_table(self, table: Table, lang: str, scope: int) -> list[_Entry]:
        grid = build_grid(table)
        kind = classify_table(grid, is_wi=self.is_wi, opens_columns=self.opens_columns)
        self.table_kinds[kind] += 1
        if kind == "toc":
            return self._read_toc_table(grid)
        if kind == "frame":
            return self._read_frame(grid, lang)
        if kind == "columns":
            return self._read_columns(grid)
        if kind == "band":
            return [self._read_band(grid, lang, scope)]
        return [self._read_steps(grid, lang, scope)] if kind in ("steps", "category") else self.read_data(grid, lang, scope)

    def _read_band(self, grid: Grid, lang: str, scope: int) -> _Entry:
        """장 제목 띠(번호 | 빈 칸 | 제목) — 번호를 받지 못하면 표로 닫는다. 번호 칸 · 가운데 칸의 아이콘 · 각주는 제목 앞에 둔다."""
        band = read_band(grid)
        assert band is not None  # classify_table이 이미 띠로 봤다
        mark, title = band
        findings: list[Finding] = []
        inserted: list[str] = []
        pieces: list[Piece] = []
        for cell in grid.rows[0]:
            flat = self._read_flat(cell, findings, inserted)
            is_number = cell is not title and read_plain(flat).startswith(mark.label)
            pieces = _join_pieces(pieces, _cut_number(flat, len(mark.label), findings) if is_number else flat)
        paragraph = _find_paragraph([*title.nodes, *(node for cell in grid.rows[0] for node in cell.nodes)])
        entry = _Entry("line", pieces, lang, mark, scope=scope, findings=findings, inserted=inserted, line=next(self._lines), paragraph=paragraph, others=_list_paragraphs(grid.rows[0]))
        return _Entry("group", children=[entry], grid=grid, keys=[entry] if mark.kind == "clause" else [], lang=lang, scope=scope)

    def _read_flat(self, cell: Cell, findings: list[Finding], inserted: list[str]) -> list[Piece]:
        """칸 하나를 한 줄로."""
        lines, notes, _ = self._read_cell_lines(cell.nodes, findings)
        inserted.extend(notes)
        return tidy_pieces([piece for line in lines for piece in [*line, Piece("text", " ")]])

    def _read_toc_table(self, grid: Grid) -> list[_Entry]:
        """WI 목차 표(Language | Chapter | Description) — 앱이 목차를 다시 만들 수 있어 버리고, 장 제목만 재료로 남긴다."""
        lang = ""
        for row in grid.rows[1:]:
            texts = {cell.col: cell.shown for cell in row}
            name, number = fold_name(texts.get(0, "")), texts.get(1, "").rstrip(".")
            lang = "ko" if name in KO_HEADS else "en" if name in EN_HEADS else lang
            if number.isdecimal() and len(number) <= MAX_CHAPTER_DIGITS:
                self.chapter_titles[(lang, int(number))] = texts.get(2, "")
        shown = [(paragraph.index, self.reader.read_shown(paragraph)) for cell in grid.cells for paragraph in iter_paragraphs(cell.nodes)]
        return [_Entry("toc", make_pieces(text), texts=[text], line=next(self._lines), paragraph=index) for index, text in shown if text]

    def _read_frame(self, grid: Grid, lang: str) -> list[_Entry]:
        """본문을 감싼 틀은 벗기고, 한 칸짜리 짧은 표는 번호 없는 부분 제목으로 둔다."""
        scope = next(self._scopes)
        out: list[_Entry] = []
        for index, cell in enumerate(grid.cells):
            entries = self.walk(cell.nodes, scope, lang)
            is_alone = len(grid.cells) == 1 or (index == 0 and fold_name(cell.text) in PART_TITLES)
            if is_alone and len(entries) == 1 and _is_part_title(entries[0]):
                if fold_name(cell.text) in TOC_TITLES and is_bare_text(entries[0].pieces, entries[0].inserted):
                    entries[0].kind, entries[0].texts = "toc", [cell.text]
                else:
                    entries[0].role = "part"
            out.extend(entries)
        return out

    def _read_columns(self, grid: Grid) -> list[_Entry]:
        """국문 | 영문 두 열이 본문인 표 — 행마다 두 언어의 덩이를 번갈아 낸다(짝짓기가 이웃을 보게)."""
        ko, _en = find_lang_columns(grid, is_known=True) or (0, 1)
        scopes = {0: next(self._scopes), 1: next(self._scopes)}
        out: list[_Entry] = []
        pending = [Finding("lang_columns_opened", " | ".join(cell.shown for cell in grid.rows[0]))]
        for index, row in enumerate(grid.rows):
            if index == 0 and all(fold_name(cell.text) in KO_HEADS | EN_HEADS and not cell.has_object for cell in row):
                out.append(_Entry("group", dropped=self._drop_row(row)))
                continue
            sides = [self.walk(cell.nodes, scopes[cell.col], "" if cell.colspan > 1 else "ko" if cell.col == ko else "en") for cell in row]
            entries = [entry for group in itertools.zip_longest(*sides) for entry in group if entry is not None]
            number = next(self._pair_rows)
            for entry in _iter_entries(entries):
                entry.pair_row = number
            if entries and pending:
                next(_iter_leaves(entries), entries[0]).findings.extend(pending)
                pending = []
            out.extend(entries)
        return [*out, _Entry("line", findings=pending)]  # 머리 행뿐인 표 — 까닭만 든 덩이는 다음 블록에 붙는다

    def _drop_row(self, row: Sequence[Cell]) -> list[Dropped]:
        shown = [self.reader.read_shown(paragraph) for cell in row for paragraph in iter_paragraphs(cell.nodes)]
        return [Dropped("step_head_dropped", text) for text in shown if text]

    def _read_steps(self, grid: Grid, lang: str, outer: int) -> _Entry:
        """단계 표 · 항목 표(두 열) — 행마다 첫 칸은 제목(번호) · 항목(줄 글자) · 굵은 이름표, 둘째 칸은 그 아래 글."""
        group = _Entry("group", grid=grid, lang=lang, scope=outer)
        scope = next(self._scopes)
        pending: list[Finding] = []
        is_open = False  # 두 칸이 찬 행이 나왔다 — 그 뒤의 "작업 | 내용"은 머리 행이 아니라 글이다
        langs = Counter(detect_lang(cell.text) for cell in grid.cells if len(cell.text) > MAX_TITLE_CHARS // 4)
        table_lang = lang or ("ko" if langs["ko"] >= langs["en"] else "en")
        for index, row in enumerate(grid.rows):
            if not row:
                continue
            if not is_open and is_head_row(grid, index):
                group.dropped.extend(self._drop_row(row))
                pending.append(Finding("step_head_dropped", " | ".join(cell.text for cell in row)))
                continue
            is_open = is_open or sum(cell.is_filled for cell in row) > 1
            entries = self._read_step_row(group, row, scope, lang)
            for entry in entries:
                if entry.mark is not None and entry.mark.source == "chapter" and not _has_rest(entry):
                    entry.lang = table_lang  # 제목 없는 장 — 목차 표에서 이 언어의 제목을 찾는다
            if entries:
                entries[0].starts_row = True
            if entries and pending:
                next(_iter_leaves(entries), entries[0]).findings.extend(pending)
                pending = []
            group.children.extend(entries)
        group.children.append(_Entry("line", findings=pending))
        has_chapter = any(entry.mark is not None and entry.mark.source == "chapter" for entry in group.keys)
        if has_chapter or any(is_line_letter(row[0]) for row in grid.rows if row and self.is_wi):
            group.keys = []
        return group

    def _read_step_row(self, group: _Entry, row: list[Cell], scope: int, lang: str) -> list[_Entry]:
        first, content = (row[0], row[1]) if len(row) > 1 else (row[0], None)
        is_letter = content is not None and self.is_wi and is_line_letter(first)
        if content is None or not is_letter and not content.is_filled:
            entries = [entry for cell in row for entry in self.walk(cell.nodes, scope, lang)]
            if fold_name(first.text) in LABEL_WORDS:
                _mark_labels(entries)
            self._note_keys(group, entries)
            return entries
        heads = self.walk(first.nodes, scope, lang)
        body = self.walk(content.nodes, scope, lang)
        if is_letter:
            return self._open_line_letter(group, first, heads, body, scope, lang)
        for entry in heads:
            if entry.mark is not None and entry.mark.kind == "appendix" and entry.mark.source == "typed":
                entry.mark = None  # "첨부 | 세척 기록지" — 행의 이름이다
        self._note_keys(group, heads)
        lead = heads[0] if heads else None
        if lead is not None and lead.mark is not None and first.text and _is_number_only(lead) and len(heads) > 1 and _is_plain_line(heads[1]) and _has_text(heads[1]):
            mark, lead.pieces = replace(lead.mark, length=0), _cut_number(lead.pieces, lead.mark.length, lead.findings)
            heads = self._join_number(mark, lead, [], heads[1:], scope, lang)  # 번호와 제목을 한 칸에 두 문단으로 썼다
            group.keys = [heads[0] if entry is lead else entry for entry in group.keys]
            return heads + body
        is_number = lead is not None and _is_number_only(lead) and not any(_has_text(entry) for entry in heads[1:])
        if lead is None or not is_number or lead.mark is None:
            if not any(entry.kind == "group" or entry.mark is not None for entry in heads):
                _mark_labels(heads)
            return heads + body
        mark = replace(lead.mark, length=0)
        is_bare = not first.text and read_plain(lead.pieces) == EMPTY_TITLE  # 우리가 넣은 줄표
        lead.pieces = [] if is_bare else _cut_number(lead.pieces, lead.mark.length, lead.findings)
        is_item = mark.kind == "item" or _is_plain_count(mark)
        if not _drop_lone_bullet(body) and not is_item:
            lead.mark = mark  # 옆 칸이 글로 시작하지 않는다 — 제목 없는 조항
            return heads + body
        out = self._join_number(mark, lead, heads[1:], body, scope, lang)
        group.keys = [out[0] if entry is lead else entry for entry in group.keys]
        return out

    def _join_number(self, mark: NumberMark, lead: _Entry, others: list[_Entry], body: list[_Entry], scope: int, lang: str) -> list[_Entry]:
        """번호 칸을 옆 칸의 첫 글에 — 번호 옆에 있던 아이콘 · 각주는 그 글 앞에, 번호 칸의 나머지 덩이는 그 글 바로 뒤에 둔다."""
        if not body or not _is_plain_line(body[0]):
            body.insert(0, _Entry("line", lang=lang, scope=scope, line=lead.line, paragraph=lead.paragraph))
        title = body[0]
        title.pieces = _join_pieces(lead.pieces, title.pieces) or make_pieces(EMPTY_TITLE)
        title.findings[:0], title.inserted[:0] = lead.findings, lead.inserted
        title.mark, title.line, title.mates = mark, lead.line, []
        title.others.extend([lead.paragraph, *lead.others])
        inside = [*others, *body[1:]]
        if mark.kind == "item" or len(mark.parts) == 1:
            for entry in inside:
                if entry.mark is None and entry.role == "":
                    entry.role = "inside"
        return [title, *inside]

    def _note_keys(self, group: _Entry, entries: Sequence[_Entry]) -> None:
        for entry in entries:
            if entry.kind == "group":
                group.keys.extend(entry.keys)
            elif entry.mark is not None and entry.mark.kind == "clause" and not _is_plain_count(entry.mark):
                group.keys.append(entry)

    def _open_line_letter(self, group: _Entry, first: Cell, heads: list[_Entry], body: list[_Entry], scope: int, lang: str) -> list[_Entry]:
        """WI 줄 글자(A · A-1) — 두 단 번호 목록의 항목. 글자는 인쇄 꼴이 찍고(D55), 내용 칸의 나머지 글은 그 항목 안에 둔다."""
        letter = LINE_LETTER_RE.fullmatch(first.shown)
        assert letter is not None  # is_line_letter가 이미 봤다
        major, minor = ord(letter.group(1)) - ord("A") + 1, letter.group(2)
        mark = NumberMark("item", (int(minor) if minor else major,), first.shown, source="letter", key=("wi",), level=1 if minor else 0)
        lead = next((entry for entry in heads if entry.kind == "line" and (entry.mark is not None or read_plain(entry.pieces).startswith(first.text))), None)
        if lead is None:
            return heads + body  # 글자가 도형 안에 있다 — 그 글 그대로
        group.dropped.append(Dropped("", first.shown, f"{mark.parts[0]}."))
        lead.pieces = _cut_number(lead.pieces, len(first.text), lead.findings)
        _drop_lone_bullet(body)
        return self._join_number(mark, lead, [entry for entry in heads if entry is not lead], body, scope, lang)

    def read_data(self, grid: Grid, lang: str, scope: int) -> list[_Entry]:
        """표 그대로 — 표 안의 표는 바로 아래에 따로 낸다."""
        findings: list[Finding] = []
        inserted: list[str] = []
        lifted: list[Table] = []
        matrix = [[CellText() for _ in range(grid.n_cols)] for _ in grid.rows]
        for cell in grid.cells:
            lines, notes, tables = self._read_cell_lines(cell.nodes, findings)
            inserted.extend(notes)
            lifted.extend(tables)
            for row in range(cell.row, min(cell.row + cell.rowspan, len(matrix))):
                for col in range(cell.col, cell.col + cell.colspan):
                    matrix[row][col] = CellText(is_covered=True)
            matrix[cell.row][cell.col] = CellText(tuple(map(tuple, lines)), cell.colspan, cell.rowspan)
        sample = " | ".join(cell.shown for cell in grid.rows[0])
        if grid.is_reshaped:
            findings.append(Finding("table_reshaped", sample))
        if lifted:
            findings.append(Finding("nested_table_moved", sample, len(lifted)))
        text = TableText(tuple(map(tuple, matrix)), grid.header_rows, grid.is_headerless)
        paragraph = _find_paragraph(node for cell in grid.cells for node in cell.nodes)
        others = _list_paragraphs(grid.cells)
        out = [_Entry("table", lang=lang or _pick_table_lang(grid), scope=scope, table=text, findings=findings, inserted=inserted, line=next(self._lines), paragraph=paragraph, others=others)]
        for table in lifted:
            out.extend(self.read_table(table, lang, scope))
        return out

    def _read_cell_lines(self, nodes: Sequence[Node], findings: list[Finding]) -> tuple[list[list[Piece]], list[str], list[Table]]:
        """칸(도형) 안 글을 줄로 — (줄, 끼워 넣은 각주, 따로 뺄 표). 자동 번호 · 글머리표는 글자로 적는다."""
        lines: list[list[Piece]] = []
        inserted: list[str] = []
        lifted: list[Table] = []
        for node in nodes:
            if isinstance(node, Table):
                lifted.append(node)
                lines.append(make_pieces(MOVED_TABLE))
                continue
            label = clean_text(node.number.label) if node.number is not None else ""
            if node.number is not None and not node.number.is_resolved:
                findings.append(Finding("number_unresolved", read_node_text(node)))
            for part in self.reader.read_parts(node):
                findings.extend(part.findings)
                inserted.extend(part.inserted)
                if part.kind in ("line", "figure"):
                    prefix = [Piece("text", f"{label} ")] if label else []
                    lines.append(tidy_pieces([*prefix, *part.pieces]))
                    label = ""
                elif part.kind == "box":
                    inner, notes, tables = self._read_cell_lines(part.nodes, findings)
                    findings.append(Finding("textbox_placed", " ".join(map(read_node_text, part.nodes))))
                    lines.extend(inner)
                    inserted.extend(notes)
                    lifted.extend(tables)
                elif part.kind == "lost":
                    lines.append([Piece("image")])
                else:
                    for entry in self._read_drawings(part.drawings, "", as_flow=False):
                        findings.extend(entry.findings)
                        lines.append(make_pieces(f"〔{' / '.join(entry.texts)}〕") if entry.texts else entry.pieces or [entry.image or Piece("image")])
            if label and read_number_label(node):  # 글 없이 번호만 있는 칸 — "No." 열을 Word가 센다
                lines.append(make_pieces(label))
        return lines, inserted, lifted


def _find_paragraph(nodes: Iterable[Node]) -> int:
    """여러 문단에서 온 덩이가 가리킬 문단 — 글이 있는 첫 문단, 없으면 첫 문단, 문단이 없으면 0. 안에 든 표는 따로 블록이 되므로 보지 않는다."""
    paragraphs = [node for node in nodes if isinstance(node, Paragraph)]
    return next((node.index for node in paragraphs if read_node_text(node) or read_number_label(node)), paragraphs[0].index if paragraphs else 0)


def _list_paragraphs(cells: Iterable[Cell]) -> list[int]:
    """칸들에 든 문단 — 안에 든 표의 것은 그 표의 블록이 갖는다."""
    return [node.index for cell in cells for node in cell.nodes if isinstance(node, Paragraph)]


def _read_style_level(node: Paragraph) -> int:
    if node.heading_level is not None:
        return min(node.heading_level, MAX_HEADING_DEPTH)
    found = _TEXT_STYLE_RE.search(node.style_name.casefold())
    return min(max(int(found.group(1)), 1), MAX_HEADING_DEPTH) if found else 0


def is_bare_text(pieces: Sequence[Piece], inserted: Sequence[str]) -> bool:
    """버려도 글만 없어지는 줄인가 — 그림 · 아이콘 · 각주가 들었거나 지운 글이 섞였으면 아니다."""
    return not inserted and all(piece.kind == "text" and not piece.strike for piece in pieces)


def _is_toc_line(node: Paragraph, text: str) -> bool:
    """목차의 한 줄인가 — 쪽 번호로 끝나거나, 목차 필드 · 구성 요소 안에서 목차 스타일이 걸렸거나 "목차"다. 그 안에 든 다른 글은 본문일 수 있어 남긴다."""
    if _PAGE_NUMBER_RE.search(text):
        return True
    reasons = set(node.toc_reasons)
    return bool(reasons & {"field", "sdt"}) and ("style" in reasons or fold_name(text) in TOC_TITLES)


def _is_caption(text: str, *, is_styled: bool) -> bool:
    if not text or len(text) > MAX_CAPTION_CHARS or _TABLE_CAPTION_RE.match(text):
        return False
    return is_styled or _read_caption_number(text) is not None


def _read_caption_number(text: str) -> str | None:
    """그림 캡션이면 그 번호("그림. 밸브"처럼 없으면 "") — "그림 1과 같이 끼운다." · "그림 1 참조."는 본문이라 None."""
    found = _CAPTION_RE.match(text)
    if found is None or not any(found.groups()) or (not found.group(2) and is_sentence(text)):
        return None
    return found.group(1) or ""


def _is_twin_caption(first: str, second: str) -> bool:
    """같은 그림의 다른 언어 캡션인가 — 번호가 다르면 다음 그림의 것이다."""
    return detect_lang(first) != detect_lang(second) and (_read_caption_number(first) or "") == (_read_caption_number(second) or "")


def _add_caption(figure: _Entry, part: Part) -> None:
    figure.captions.append(part.pieces)
    figure.findings.extend(part.findings)
    figure.inserted.extend(part.inserted)


def _join_captions(entries: list[_Entry]) -> list[_Entry]:
    """한 문단 안에서 그림 바로 아래 줄에 쓴 캡션을 그림에 단다."""
    out: list[_Entry] = []
    for entry in entries:
        last = out[-1] if out else None
        if last is not None and last.kind == "figure" and entry.kind == "line" and entry.mark is None and _is_caption(read_plain(entry.pieces), is_styled=False):
            _add_caption(last, Part("line", entry.pieces, entry.findings, entry.inserted))
            last.others.append(entry.paragraph)
        else:
            out.append(entry)
    return out


def _iter_leaves(entries: Sequence[_Entry]) -> Iterator[_Entry]:
    """블록이 될 덩이들 — 까닭을 붙일 첫 자리를 찾을 때."""
    return (entry for entry in _iter_entries(entries) if entry.kind != "group")


def _fold_title(text: str) -> str:
    """머리 칸과 견주는 글 — "SOP-QA-0101 - 저울 사용"처럼 사이에 둔 부호는 보지 않는다."""
    return re.sub(r"[\W_]+", "", text).casefold()


def _is_plain_line(entry: _Entry) -> bool:
    return entry.kind == "line" and entry.mark is None and entry.role in ("", "inside") and bool(entry.pieces)


def _drop_lone_bullet(entries: Sequence[_Entry]) -> bool:
    """옆 칸 번호의 제목이 될 글로 시작하는 칸인가 — 글머리표가 하나뿐인 칸은 목록이 아니라 글 한 줄이라 글머리표를 뗀다. 두 언어로 하나씩이면 둘 다."""
    if not entries or entries[0].mark is None or entries[0].mark.kind != "bullet":
        return bool(entries) and _is_plain_line(entries[0])
    first, second = entries[0], entries[1] if len(entries) > 1 else None
    if second is not None and second.mark is not None and second.mark.key == first.mark.key:
        if len(entries) != 2 or detect_lang(read_plain(first.pieces)) == detect_lang(read_plain(second.pieces)):
            return False
        second.pieces, second.mark = _cut_bullet(second.pieces, second.mark), None
    first.pieces, first.mark = _cut_bullet(first.pieces, first.mark), None
    return True


def _cut_bullet(pieces: Sequence[Piece], mark: NumberMark) -> list[Piece]:
    """글머리표를 뗀 글 — 고르는 칸(□)처럼 뜻이 있는 것은 글로 앞에 남긴다."""
    text = drop_prefix(pieces, mark.length)
    return _add_label(text, mark.label) if keeps_bullet(mark.label) else text


def _read_rest(entry: _Entry) -> str:
    """번호 뒤의 글 — 끼워 넣은 각주는 빼고."""
    text = read_plain(entry.pieces)[entry.mark.length if entry.mark is not None else 0 :]
    for note in entry.inserted:
        text = text.replace(f"({note})", "", 1)
    return text.strip()


def _has_rest(entry: _Entry) -> bool:
    return bool(_read_rest(entry))


def _is_number_only(entry: _Entry) -> bool:
    is_number = entry.kind == "line" and entry.mark is not None and entry.mark.kind in ("clause", "item")
    return is_number and _read_rest(entry) in ("", EMPTY_TITLE)


def _is_plain_count(mark: NumberMark) -> bool:
    """1 · 2 · 3으로 세기만 하는 번호인가 — 장일 수도 있지만 표를 단계 표로 볼 근거는 아니다."""
    return len(mark.parts) == 1 and mark.source in ("typed", "list")


def _has_text(entry: _Entry) -> bool:
    """글이 든 덩이인가 — 번호 옆에 놓인 그림 · 아이콘은 아니다."""
    return entry.kind not in ("line", "figure", "place") or bool(read_plain(entry.pieces).strip()) or bool(entry.captions or entry.texts)


def _read_labeled_text(entry: _Entry) -> str:
    """사람이 Word에서 보던 줄 — 자동 번호까지."""
    text = read_plain(entry.pieces)
    return text if entry.mark is None or entry.mark.length else f"{entry.mark.label} {text}".strip()


def _cut_number(pieces: Sequence[Piece], length: int, findings: list[Finding]) -> list[Piece]:
    """글 앞의 번호를 뗀 나머지 — 지운 번호였으면 알린다(화면이 찍는 번호에는 취소선을 그을 수 없다)."""
    struck, offset = "", 0
    for piece in pieces:
        struck += piece.text[: max(length - offset, 0)] if piece.strike else ""
        offset += len(piece.text)
    if struck.strip():
        findings.append(Finding("strike_lost", struck.strip()))
    return drop_prefix(pieces, length)


def _join_pieces(first: Sequence[Piece], second: Sequence[Piece]) -> list[Piece]:
    """옆 칸과 잇기 — 글끼리 만나는 자리에만 빈칸을 둔다."""
    needs_space = bool(first and second) and first[-1].kind == "text"
    return tidy_pieces([*first, *([Piece("text", " ")] if needs_space else []), *second])


def _is_part_title(entry: _Entry) -> bool:
    return entry.mark is None and not entry.role and len(read_plain(entry.pieces)) <= MAX_PART_TITLE_CHARS and _is_title(entry)


def _is_title(entry: _Entry) -> bool:
    text = read_plain(entry.pieces)
    return entry.kind == "line" and 0 < len(text) <= MAX_STYLED_CHARS and not is_sentence(text)


def _mark_labels(entries: Sequence[_Entry]) -> None:
    for entry in entries:
        if entry.kind == "line" and entry.mark is None:
            entry.role = "label"


def _pick_table_lang(grid: Grid) -> str:
    langs = {detect_lang(cell.text) for cell in grid.cells}
    return "ko" if "ko" in langs else "en" if "en" in langs else ""


def _find_resumed(entries: Sequence[_Entry], accepted: AbstractSet[int]) -> set[int]:
    """다른 목록이 끼어든 뒤에 이어지는 번호 항목들의 앞 항목 — 그 사이의 같은 꼴 목록은 그 항목 안에 든 것이다."""
    last: dict[tuple[int, tuple[str, ...], int], _Entry] = {}
    resumed: set[int] = set()
    for entry in entries:
        if id(entry) in accepted:
            last.clear()
        elif entry.mark is not None and entry.mark.parts:
            key = (entry.scope, entry.mark.key, entry.mark.level)
            before = last.get(key)
            if before is not None and before.mark is not None and before.mark.parts[-1] + 1 == entry.mark.parts[-1]:
                resumed.add(id(before))
            last[key] = entry
    return resumed


# --- 맺기 ---


class _Level(NamedTuple):
    """열린 목록의 한 단."""

    key: tuple[str, ...]  # 이어 세는 목록
    level: int
    marker: str  # ""면 글로 남긴 글자 표지라 단이 아니다
    look: str  # 번호 · 글머리표의 꼴("#)" · "•")
    is_resumed: bool  # 다른 목록이 끼어든 뒤에 이 목록이 이어진다


class _ListTracker:
    """목록 겹침 — 같은 목록은 그 수준으로, 처음 보는 목록은 바로 앞 항목 아래로(Word 나무에 들여쓰기가 없어 차례로만 안다)."""

    def __init__(self) -> None:
        self._stack: list[_Level] = []
        self._numbered: dict[tuple[tuple[str, ...], int], tuple[int, list[_Level]]] = {}  # 번호 목록마다 (마지막 번호, 그때의 겹침)
        self.is_broken = False  # 항목 뒤에 목록 밖 글이 왔다

    def place(self, mark: NumberMark, marker: str, *, is_resumed: bool = False) -> int:
        """항목의 깊이(1부터) — 글자 표지는 자기가 든 항목의 깊이. 끊긴 번호 목록은 번호가 이어질 때 그 자리로 돌아간다."""
        value = mark.parts[0] if mark.parts else 0
        new = _Level(mark.key, mark.level, marker, _LOOK_RE.sub("#", mark.label), is_resumed)
        last_value, last_stack = self._numbered.get((mark.key, mark.level), (0, []))
        if marker == "1" and last_stack and value == last_value + 1:
            self._stack = [*last_stack[:-1], new]
        else:
            same = [index for index, known in enumerate(self._stack) if known.key == mark.key]
            if self.is_broken and not same:
                self._stack = []
            elif not same:  # 목록 정의만 다르고 보이는 꼴이 같다 — 한 단 깊은 목록이 아니라 같은 단의 다음 줄이다
                same = [index for index, known in enumerate(self._stack) if (known.marker, known.look) == (marker, new.look) and not known.is_resumed]
            cut = next((index for index in same if self._stack[index].level >= mark.level), same[-1] + 1 if same else len(self._stack))
            self._stack = [*self._stack[:cut], new]
        if marker == "1":
            self._numbered[(mark.key, mark.level)] = (value, self._stack)
        self.is_broken = False
        return self.depth

    @property
    def depth(self) -> int:
        """지금 열린 항목의 깊이 — 목록 밖 글이 온 뒤면 0."""
        return 0 if self.is_broken else min(sum(known.marker != "" for known in self._stack), MAX_LIST_DEPTH)

    @property
    def is_ordered(self) -> bool:
        return not self.is_broken and any(known.marker == "1" for known in self._stack)


class _Assembler:
    def __init__(self, accepted: AbstractSet[int], collector: _Collector, head_texts: frozenset[str], entries: Sequence[_Entry]) -> None:
        self.accepted = accepted
        self.collector = collector
        self.head_texts = head_texts
        self.resumed = _find_resumed(entries, accepted)
        heads = (entry for entry in entries if id(entry) in accepted or entry.level and entry.kind == "line" and entry.mark is None)
        self.titles = frozenset(filter(None, (_fold_title(text) for entry in heads for text in (_read_labeled_text(entry), _read_rest(entry)))))
        self.blocks: list[Block] = []
        self.dropped: list[Dropped] = []
        self.trackers: dict[int, _ListTracker] = {}
        self.last_parts: tuple[int, ...] = ()
        self.pending: list[Finding] = []  # 블록이 되지 않은 덩이의 까닭 — 다음 블록에 붙인다
        self.is_started = False  # 첫 조항 · 제목이 나왔다 — 그 앞의 문서 번호 · 제목 줄과 목차는 버린다
        self.in_appendix = False

    def add_all(self, entries: Sequence[_Entry]) -> None:
        for index, entry in enumerate(entries):
            if entry.starts_row:
                self._get_tracker(entry.scope).is_broken = True
            if entry.kind == "group":
                self._add_group(entry)
            elif entry.kind == "toc" and self._is_toc(entry):
                self.dropped.extend(Dropped("toc_dropped", text) for text in entry.texts)
            elif entry.kind in ("line", "toc"):
                self._add_line(entry, entries[index + 1 : index + 3])
            else:
                self._add_object(entry)

    def _is_toc(self, entry: _Entry) -> bool:
        """버릴 목차 줄인가 — 점줄뿐이면 "염화나트륨 (g) … 8" 같은 본문일 수 있어, 첫 조항 앞에서 이 문서의 조항을 가리키는 것만."""
        if entry.kind != "toc" or entry.role != "maybe":
            return entry.kind == "toc"
        return not self.is_started and _fold_title(_PAGE_NUMBER_RE.sub("", read_plain(entry.pieces))) in self.titles

    def _add_group(self, group: _Entry) -> None:
        found = sum(id(entry) in self.accepted for entry in group.keys)
        if group.keys and found * 2 < len(group.keys) and group.grid is not None:
            self.add_all(self.collector.read_data(group.grid, group.lang, group.scope))  # 번호 절반도 조항이 아니다 — 표 그대로
            return
        self.dropped.extend(group.dropped)
        self.add_all(group.children)

    def _add_object(self, entry: _Entry) -> None:
        block = Block(
            entry.kind, entry.lang, table=entry.table, image=entry.image, captions=entry.captions, texts=entry.texts, drawings=entry.drawings, flow=entry.flow, flow_stats=entry.flow_stats,
        )
        tracker = self._get_tracker(entry.scope)
        if entry.mark is not None and entry.kind == "figure":
            self._place_item(block, entry, entry.mark)
        elif entry.role == "inside":
            block.depth = tracker.depth
        else:
            tracker.is_broken = True
        self._append(block, entry)

    def _add_line(self, entry: _Entry, following: Sequence[_Entry]) -> None:
        text = read_plain(entry.pieces)
        mark = entry.mark
        if not self.is_started and self._is_head_text(entry):
            if entry is entry.mates[0]:
                self.dropped.append(Dropped("head_line_dropped", " ".join(read_plain(mate.pieces) for mate in entry.mates)))
            return
        if fold_name(text) in TOC_TITLES and is_bare_text(entry.pieces, entry.inserted) and any(self._is_toc(item) for item in following):
            self.dropped.append(Dropped("toc_dropped", _read_labeled_text(entry)))
        elif mark is not None and mark.kind == "clause" and id(entry) in self.accepted:
            self._add_clause(entry, mark)
        elif entry.role == "appendix" or mark is not None and mark.kind == "appendix":
            self._add_appendix(entry, mark)
        elif entry.role == "part":
            level = 1 if fold_name(text) in PART_TITLES or not self.last_parts else min(len(self.last_parts) + 1, MAX_HEADING_DEPTH)
            self._add_heading(entry, entry.pieces, (), level)
        elif mark is not None and self._is_item(mark) and drop_prefix(entry.pieces, mark.length):
            self._add_item(entry, mark)
        else:
            self._add_text(entry, mark, text)

    def _is_head_text(self, entry: _Entry) -> bool:
        """머리 칸으로 옮긴 문서 번호 · 제목 줄인가 — 번호가 있으면 이름이 같은 첫 조항이고, 문단의 다른 줄에 본문이 있으면 문단째 남긴다."""
        return bool(entry.mates) and all(
            mate.mark is None and is_bare_text(mate.pieces, mate.inserted) and _fold_title(read_plain(mate.pieces)) in self.head_texts for mate in entry.mates
        )

    def _is_item(self, mark: NumberMark) -> bool:
        """목록 항목이 되는 번호인가 — "5.0"과 점 없는 "10 분"은 값이고, "제3장"은 낱말째 글이다."""
        if mark.kind != "clause":
            return mark.kind in ("item", "bullet")
        is_value = mark.is_decimal or mark.source == "chapter" or mark.source == "typed" and not mark.label.endswith(".")
        return len(mark.parts) == 1 and not is_value

    def _add_clause(self, entry: _Entry, mark: NumberMark) -> None:
        pieces = _cut_number(entry.pieces, mark.length, entry.findings)
        if not read_plain(pieces).strip():  # 아이콘만 있는 제목도 글이 없으면 방언이 조항으로 읽지 않는다
            title = self.collector.chapter_titles.get((entry.lang, mark.parts[0]), "") if len(mark.parts) == 1 else ""
            pieces = _join_pieces(pieces, make_pieces(title or EMPTY_TITLE))
            if not title:
                entry.findings.append(Finding("title_missing", format_parts(mark.parts)))
        self.last_parts, self.in_appendix = mark.parts, False
        self._add_heading(entry, pieces, mark.parts, min(len(mark.parts), MAX_HEADING_DEPTH), mark.label)

    def _add_appendix(self, entry: _Entry, mark: NumberMark | None) -> None:
        """부록 제목 — 번호는 글로 둔다. 그 아래 번호는 1부터 다시 세므로 조항이 아니다."""
        self.in_appendix, self.last_parts = True, ()
        has_label = mark is not None and mark.source != "typed" and not APPENDIX_RE.match(read_plain(entry.pieces))
        self._add_heading(entry, _add_label(entry.pieces, mark.label) if has_label and mark is not None else entry.pieces, (), 1)

    def _add_heading(self, entry: _Entry, pieces: list[Piece], parts: tuple[int, ...], level: int, label: str = "") -> None:
        self.is_started = True
        self.trackers.pop(entry.scope, None)
        self._append(Block("heading", entry.lang, pieces, parts, level, label=label), entry)

    def _add_item(self, entry: _Entry, mark: NumberMark) -> None:
        block = Block("para", entry.lang, _cut_bullet(entry.pieces, mark) if mark.kind == "bullet" else _cut_number(entry.pieces, mark.length, entry.findings))
        self._place_item(block, entry, mark)
        if mark.kind == "clause" and _is_styled(entry, mark):
            entry.findings.append(Finding("clause_out_of_order", mark.label))
        self._append(block, entry)

    def _place_item(self, block: Block, entry: _Entry, mark: NumberMark) -> None:
        block.marker = "-" if mark.kind == "bullet" else "1"
        block.value = mark.parts[0] if mark.parts else 0
        block.label = "" if mark.kind == "bullet" else mark.label
        block.list_key = (*mark.key, str(mark.level))
        block.depth = self._get_tracker(entry.scope).place(mark, block.marker, is_resumed=id(entry) in self.resumed)

    def _add_text(self, entry: _Entry, mark: NumberMark | None, text: str) -> None:
        tracker = self._get_tracker(entry.scope)
        pieces = entry.pieces
        block = Block("para", entry.lang)
        if mark is not None:  # 조항도 목록도 아닌 번호 — 보이던 글자를 그대로 글로 둔다
            if mark.source != "typed" or not text.startswith(mark.label):
                pieces = _add_label(pieces, mark.label)
            if mark.kind == "value" or mark.is_decimal:
                entry.findings.extend([Finding("value_not_clause", _read_labeled_text(entry))] if _has_rest(entry) else [])
            elif mark.kind == "clause" and (not self.in_appendix or _is_styled(entry, mark)):
                entry.findings.append(Finding("clause_out_of_order", mark.label))
        if mark is not None and mark.kind == "letter":
            entry.findings.append(Finding("letter_list_plain", mark.label))
            block.depth = tracker.place(mark, "")
        elif entry.level and entry.role != "inside" and mark is None and _is_title(entry):
            self._add_heading(entry, pieces, (), entry.level)
            return
        elif _starts_why(pieces, in_numbered_item=tracker.is_ordered):
            block.depth = tracker.depth  # 앞 항목에 딸린 글 — 상자가 될지는 목록이 다 맺어진 뒤에 정한다(open_whys)
        elif entry.role == "inside":
            block.depth = tracker.depth
        else:
            tracker.is_broken = True
        block.pieces = set_bold(pieces) if entry.role == "label" else pieces
        self._append(block, entry)

    def _get_tracker(self, scope: int) -> _ListTracker:
        return self.trackers.setdefault(scope, _ListTracker())

    def _append(self, block: Block, entry: _Entry) -> None:
        findings = [*self.pending, *block.findings, *entry.findings]
        if block.kind in ("heading", "para") and not block.pieces:
            self.pending = findings
            return
        block.lang = block.lang or detect_lang(read_plain(block.pieces) or " ".join([*block.texts, *map(read_plain, block.captions)]))
        block.scope, block.findings, block.inserted, self.pending = entry.scope, findings, entry.inserted, []
        block.pair_row, block.order, block.is_title, block.paragraph, block.others = entry.pair_row, len(self.blocks), entry.is_title, entry.paragraph, tuple(entry.others)
        self.blocks.append(block)


def _add_label(pieces: Sequence[Piece], label: str) -> list[Piece]:
    return tidy_pieces([Piece("text", f"{clean_text(label)} ", bold=is_all_bold(pieces)), *pieces])


def is_why_paragraph(icon_key: str, *, has_rest: bool, in_numbered_item: bool) -> bool:
    """이 아이콘으로 시작하는 문단이 :::why 상자가 되는가(D55) — 번호 목록 항목 안이고, 아이콘 뒤에 남는 것이 있을 때. 읽을 때와, 들여온 뒤 사람이 그림을 Why에
    이을 때(app.imports.swaps)가 이 판정을 함께 쓴다."""
    return icon_key == WHY_ICON_KEY and has_rest and in_numbered_item


def _starts_why(pieces: Sequence[Piece], *, in_numbered_item: bool) -> bool:
    is_icon = bool(pieces) and pieces[0].kind == "icon"
    return is_icon and is_why_paragraph(pieces[0].key, has_rest=bool(tidy_pieces(pieces[1:])), in_numbered_item=in_numbered_item)


def nest_between_items(blocks: Sequence[Block]) -> None:
    """번호 목록의 두 항목 사이에 낀 글 · 표를 앞 항목 안에 둔다 — 밖에 두면 목록이 끊겨 뒤 번호가 새 목록이 된다. 항목마다 같은 꼴의 덩이가 딸렸으면 마지막 항목
    아래의 같은 덩이도 넣는다.

    블록의 깊이를 고쳐 쓴다 — 언어를 가른 뒤에 줄기마다 부르고(W3), 두 줄기에 함께 넣는 블록은 베껴 넣는다.
    """
    opened: dict[tuple[int, int, tuple[str, ...]], _Run] = {}  # (자리, 깊이, 목록) → 이어지는 항목들
    for index, block in enumerate(blocks):
        if block.kind == "heading":
            _nest_after_last(blocks, opened.values())
            opened.clear()
            continue
        if block.marker != "1":
            continue
        key = (block.scope, block.depth, block.list_key)
        run = opened.get(key)
        if run is None or blocks[run.last].value + 1 != block.value or index - run.last - 1 > MAX_NESTED_GAP:
            _nest_after_last(blocks, [run] if run is not None else [])
            opened[key] = _Run(index)
            continue
        between = blocks[run.last + 1 : index]
        looks = tuple((item.kind, item.lang, item.marker) for item in between)
        run.looks = looks if run.count == 1 or looks == run.looks else ()
        run.last, run.count = index, run.count + 1
        _nest(between, block)
    _nest_after_last(blocks, opened.values())


@dataclass
class _Run:
    last: int  # 마지막 항목의 자리
    count: int = 1
    looks: tuple[tuple[str, str, str], ...] = ()  # 항목마다 딸린 덩이의 꼴 — 항목마다 다르면 ()


def _nest(blocks: Sequence[Block], item: Block) -> None:
    """item과 같은 단의 항목 아래로 — 목록 밖으로 나온 글부터는 깊이를 0에서 다시 셌다."""
    is_outside = False
    for block in blocks:
        is_outside = is_outside or block.scope != item.scope or (not block.marker and block.depth < item.depth)
        if is_outside:
            block.depth = min(block.depth + item.depth, MAX_LIST_DEPTH)


def nest_deep_clauses(blocks: Sequence[Block]) -> None:
    """일곱 마디부터의 조항은 제목이 될 수 없다(여섯 단계까지) — 앞 제목 아래의 단계로 겹치고, 다음 조항 전까지의 글 · 표 · 목록을 그 안에 둔다. 밖에 두면 단계의 겹이 끊긴다.

    블록의 자리를 고쳐 쓴다 — nest_between_items는 조항에서 목록을 끊어 보므로 그 뒤에, 번호 항목 안의 Why를 보는 open_whys 앞에 줄기마다 부른다.
    """
    base = 0  # 지금 든 깊은 조항의 겹 — 여섯 마디까지의 조항 아래면 0
    for block in blocks:
        if block.kind == "heading":
            base = max(len(block.parts) - MAX_HEADING_DEPTH, 0)
            if base:
                block.marker, block.value, block.depth = "1", block.parts[-1], base
        elif base:
            block.depth = min(block.depth + base, MAX_LIST_DEPTH)


def mark_unnumbered(blocks: Sequence[Block]) -> None:
    """Word에서 번호가 없던 제목(WI의 "Instruction" · 부록)에 번호 없음을 적는다 — 세면 그 뒤의 장이 모두 밀린다. 그 단계의 제목에 번호가 하나도 없는 문서면 두고 앱이 센다(회사 양식은
    번호를 쓴다). 그 아래에 조항이 있으면 그 번호가 이 제목의 자리를 말해 준다 — 번호 없는 제목의 아래로 들어간 조항은 번호를 잃는다.

    - 앞 조항을 잇는 번호면(1 뒤에 다른 언어로 한 번 더 쓴 제목과 1.1) 그 조항 안의 제목이다 — 1.1과 같은 단계로 내린다.
    - 아니면("1 목적" 뒤의 "절차"와 2.1) 제 번호를 잃은 조항이라 센다.

    언어를 가른 뒤에 줄기마다 부른다.
    """
    headings = [block for block in blocks if block.kind == "heading"]
    numbered = {block.level for block in headings if block.parts}
    first_below: dict[int, tuple[int, ...]] = {}  # 단계 → 그 단계의 제목 아래에서 처음 만나는 조항의 번호 — 뒤에서부터 채운다
    below: list[tuple[int, ...]] = []
    for block in reversed(headings):
        below.append(first_below.get(block.level, ()))
        first_below = {level: block.parts or first_below.get(level, ()) for level in range(1, block.level)}
    before: tuple[int, ...] = ()
    for block, inner in zip(headings, reversed(below), strict=True):
        before = block.parts or before
        if block.parts or block.level not in numbered:
            continue
        if not inner:
            block.is_unnumbered = True
        elif inner[: block.level] == before[: block.level]:
            block.is_unnumbered, block.level = True, min(len(inner), MAX_HEADING_DEPTH)


def open_whys(blocks: Sequence[Block]) -> None:
    """번호 항목 안에서 Why 아이콘으로 시작하는 문단을 :::why 상자로. 항목 바로 뒤(사이에 Why뿐)에 밖으로 나와 있던 문단은 그 항목 안으로 들인다 — 두 언어를 연달아 쓴
    문서에서는 다른 언어의 글이 사이에 있어 차례로 읽을 때는 모른다. 어느 항목 안인지는 nest_between_items까지 끝나야 정해지고, 쓰는 쪽(markdown)이 여닫는 차례로 본다."""
    opened: list[str] = []  # 앞 블록까지 열려 있는 항목들의 표시("-" · "1")
    for block in blocks:
        if block.marker:
            del opened[max(min(block.depth, len(opened) + 1) - 1, 0) :]
            opened.append(block.marker)
            continue
        if block.kind == "para" and _starts_why(block.pieces, in_numbered_item="1" in opened):
            block.depth = block.depth if "1" in opened[: block.depth] else len(opened)
            block.is_why, block.pieces = True, tidy_pieces(block.pieces[1:])
        del opened[block.depth :]


def _nest_after_last(blocks: Sequence[Block], runs: Iterable[_Run]) -> None:
    for run in runs:
        after = blocks[run.last + 1 : run.last + 1 + len(run.looks)]
        if run.count >= MIN_EVEN_ITEMS and run.looks and tuple((item.kind, item.lang, item.marker) for item in after) == run.looks:
            _nest(after, blocks[run.last])
