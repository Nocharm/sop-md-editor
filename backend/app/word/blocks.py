"""블록 — 구조 나무를 문서 차례의 덩이로 펴고, 조항 줄기가 정해지면 방언 블록으로 맺는다(D54 ~ D57 · D68).

두 걸음이다. 먼저 모든 문단 · 칸을 차례대로 덩이(_Entry)로 편다 — 표를 풀지는 꼴만 보고 정한다. 그다음 번호 후보를 한꺼번에 clauses.find_clauses에 물어
조항을 정하고, 번호를 하나도 받지 못한 단계 표 · 띠 표는 도로 표로 닫는다("7.2 | 합격" 같은 자료 표가 제목이 되지 않게).
버린 글은 모두 dropped에 까닭과 함께 남는다. 글이 조용히 사라지는 길을 두지 않는다.
"""

import itertools
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace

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
from app.word.tables import (
    EN_HEADS,
    KO_HEADS,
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
    read_node_text,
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
    is_all_bold,
    make_pieces,
    read_plain,
    set_bold,
    tidy_pieces,
)
from app.word.types import ImageRef, Node, Paragraph, Shape, ShapeDrawing, Table, WordTree

WHY_ICON_KEY = "why"  # 아이콘 사전에서 Why 표시의 열쇠 — 번호 목록 항목 안에서 이 아이콘으로 시작하는 문단은 :::why 상자가 된다(D55)
MOVED_TABLE = "(↓)"  # 표 안의 표가 있던 칸 — 그 표는 바깥 표 바로 아래에 따로 둔다(D57)
MIN_TITLES = 2  # 번호 없는 제목 스타일의 줄이 이만큼이면 그것으로 장을 여는 문서다
MAX_STYLED_CHARS = 120  # 제목 스타일이 걸렸어도 이보다 길면 본문이다
MAX_CAPTION_CHARS = 150
MAX_LIST_DEPTH = 6  # 목록 겹침 상한 — 더 깊은 수준은 여섯째 단에 둔다
MAX_NESTED_GAP = 12  # 번호 목록 두 항목 사이의 덩이를 앞 항목에 넣는 수 — 넘으면 목록이 끝난 것으로 본다
PART_TITLES = frozenset({"processflow", "instruction", "documentinformation", "documentrelationships", "공정흐름", "작업지시", "문서정보", "관련문서"})  # WI 부분 표지(인계 01 §4.2)
LABEL_WORDS = frozenset({"keypoint", "keypoints", "핵심", "핵심사항", "주의", "주의사항"})  # 단계 표에서 행 전체를 쓰는 이름표

_CAPTION_RE = re.compile(  # 출처: sop-archivist renumber.py — (번호)(번호 뒤의 표시)
    r"[<\[(]?\s*(?:그림|사진|Figure|Fig|Photo)(?:\s*[.\-]?\s*(\d+(?:[.\-]\d+)*))?(?:(\s*[>\])]\s*[.:\-–—]?|\s*[.:\-–—](?!\d))|(?=\s|$))", re.IGNORECASE
)
_TABLE_CAPTION_RE = re.compile(r"[<\[(]?\s*(?:표|Table)\s*[.\-]?\s*\d+", re.IGNORECASE)
_TEXT_STYLE_RE = re.compile(r"_text\s*(\d)+_")  # 회사 템플릿의 절 제목 스타일 꼴(<접두>_Text 1_Eng)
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
    parts: tuple[int, ...] = ()  # 조항 번호 — 일곱 마디부터는 번호로 시작하는 문단으로 쓴다
    level: int = 0  # 제목 단계(1 ~ 6)
    marker: str = ""  # 목록 항목이면 "-" 또는 "1"
    value: int = 0  # 번호 목록의 번호
    depth: int = 0  # 항목이면 제 깊이(1부터), 아니면 들어 있는 항목의 깊이(0 = 목록 밖)
    is_why: bool = False
    table: TableText | None = None
    image: Piece | None = None  # figure
    captions: list[list[Piece]] = field(default_factory=list)  # figure — 언어마다 하나
    texts: list[str] = field(default_factory=list)  # place — 도형 안 글
    drawings: list[ShapeDrawing] = field(default_factory=list)  # place — 흐름도로 옮기지 못한 도형 그림
    flow: Flowchart | None = None  # place — 도형 흐름도를 옮긴 초안(W4). 있으면 texts는 그 상자 · 화살표 글
    is_auto_numbered: bool = False  # 글에 보이는 번호가 Word 글에는 없다(자동 번호)
    list_key: tuple[str, ...] = ()  # 번호를 이어 세는 목록
    scope: int = 0  # 같은 칸 · 글상자 안인가 — 목록은 그 안에서만 이어진다
    findings: list[Finding] = field(default_factory=list)
    inserted: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Dropped:
    """버린 글 하나 — code는 보고 코드, 머리 칸으로 옮겼거나 번호가 대신하는 글이면 ""."""

    code: str
    text: str


@dataclass
class Body:
    blocks: list[Block]
    dropped: list[Dropped]
    restyled: list[str]  # 번호 모양을 바꾼 곳의 원래 모양 — "Chapter 1." · "2.0" · "A-1" · "①"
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
    role: str = ""  # label(첫 칸 이름표) | part(한 칸 표의 부분 제목) | appendix(부록 제목 스타일) | inside(앞 항목에 딸린 글) | maybe(목차일 수 있는 줄)
    scope: int = 0
    findings: list[Finding] = field(default_factory=list)
    inserted: list[str] = field(default_factory=list)
    table: TableText | None = None
    image: Piece | None = None
    captions: list[list[Piece]] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    drawings: list[ShapeDrawing] = field(default_factory=list)
    flow: Flowchart | None = None
    children: list["_Entry"] = field(default_factory=list)  # group
    grid: Grid | None = None  # group — 닫을 때의 표
    keys: list["_Entry"] = field(default_factory=list)  # group — 이 가운데 조항이 있어야 연다(비면 늘 연다)
    dropped: list[Dropped] = field(default_factory=list)  # group — 열 때 버리는 글(머리 행 · 줄 글자)
    starts_row: bool = False  # 단계 표의 새 행 — 앞 행 칸의 목록 아래로 들어가지 않는다
    line: int = 0


def build_blocks(tree: WordTree, reader: InlineReader, *, is_wi: bool, head_texts: Sequence[str]) -> Body:
    """본문 → 블록. head_texts는 문서 머리로 옮긴 글(문서 번호 · 제목) — 첫 조항 앞의 같은 줄은 버린다(D68)."""
    collector = _Collector(reader, is_wi=is_wi)
    entries = collector.walk(tree.body, 0)
    lines = [entry for entry in _iter_entries(entries) if entry.mark is not None and entry.mark.kind in ("clause", "appendix") or entry.role == "appendix"]
    titles = sum(0 < entry.level <= 2 and entry.mark is None and _is_title(entry) for entry in _iter_entries(entries))
    found = find_clauses([_make_candidate(entry) for entry in lines], has_titles=titles >= MIN_TITLES)
    accepted = {id(lines[index]) for index in found}
    assembler = _Assembler(accepted, collector, frozenset(filter(None, map(_fold_title, head_texts))))
    assembler.add_all(entries)
    return Body(assembler.blocks, assembler.dropped, assembler.restyled, collector.table_kinds, assembler.pending)


def _iter_entries(entries: Sequence[_Entry]) -> Iterator[_Entry]:
    for entry in entries:
        yield entry
        yield from _iter_entries(entry.children)


def _make_candidate(entry: _Entry) -> Candidate:
    mark = entry.mark if entry.mark is not None and entry.role != "appendix" else NumberMark("appendix")
    rest = read_plain(entry.pieces)[mark.length :].strip()
    is_styled = entry.level > 0 and (len(mark.parts) > 1 or entry.level <= 2)  # 깊은 제목 스타일의 "1."은 장이 아니라 목록이다
    return Candidate(mark, rest, detect_lang(rest) or entry.lang, is_styled, entry.line)


# --- 펴기 ---


class _Collector:
    def __init__(self, reader: InlineReader, *, is_wi: bool) -> None:
        self.reader = reader
        self.is_wi = is_wi
        self.table_kinds: Counter[str] = Counter()
        self.chapter_titles: dict[tuple[str, int], str] = {}  # WI 목차 표의 (언어, 장) → 제목 — "Chapter 3."뿐인 머리 칸을 채운다
        self._scopes = itertools.count(1)
        self._lines = itertools.count()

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
        text = " ".join(read_plain(part.pieces) for part in parts if part.kind == "line")
        if node.toc_reasons and text and _is_toc_line(node, text):
            role = "maybe" if set(node.toc_reasons) == {"leader"} else ""
            return [_Entry("toc", make_pieces(text), role=role, scope=scope, lang=lang, line=next(self._lines))]
        level = _read_style_level(node)
        number = node.number if node.number is not None and node.number.is_resolved else None
        is_chapter_styled = 0 < level <= 2
        entries: list[_Entry] = []
        has_line = False
        for part in parts:
            if part.kind == "line":
                entry = _Entry("line", part.pieces, lang, level=level, findings=part.findings, inserted=part.inserted)
                entry.mark = read_mark(read_plain(part.pieces), None if has_line else number, is_styled=is_chapter_styled)
                if has_line and entry.mark is None:
                    entry.role = "inside"  # 한 문단의 둘째 줄부터는 첫 줄의 항목에 딸린다
                elif "appendix title" in node.style_name.casefold():
                    entry.role = "appendix"
                has_line = True
                entries.append(entry)
            else:
                entries.extend(self._read_aside(part, lang))
        if number is not None and number.label and not has_line:  # 글 없이 번호만 있는 문단
            mark = read_mark("", number, is_styled=is_chapter_styled)
            if mark is not None and mark.kind == "clause" and mark.source != "list":
                entries.insert(0, _Entry("line", lang=lang, mark=mark, level=level))
            elif mark is not None and entries and entries[0].kind == "figure":
                entries[0].mark = replace(mark, kind="item" if mark.kind == "clause" else mark.kind)
        if node.number is not None and not node.number.is_resolved and entries:
            entries[0].findings.append(Finding("number_unresolved", text))
        for entry in entries:
            entry.scope = entry.scope or scope
            entry.line = next(self._lines)
        return _join_captions(entries)

    def _read_aside(self, part: Part, lang: str) -> list[_Entry]:
        """줄 밖에 따로 놓을 것 — 그림 · 글상자 · 도형 · 읽지 못한 그래픽."""
        if part.kind == "figure":
            image = part.pieces[0]
            return [_Entry("figure" if image.key else "place", lang=lang, image=image if image.key else None, findings=part.findings)]
        if part.kind == "box":
            entries = self.walk(part.nodes, next(self._scopes), lang)
            if entries:
                first = next(_iter_leaves(entries), entries[0])
                first.findings.append(Finding("textbox_placed", " ".join(map(read_node_text, part.nodes))))
            return entries
        if part.kind == "lost":
            return [_Entry("place", lang=lang, findings=part.findings)]
        return self._read_drawings(part.drawings, lang)

    def _read_drawings(self, drawings: list[ShapeDrawing], lang: str, *, as_flow: bool = True) -> list[_Entry]:
        """도형 그림 — 흐름도로 읽히면 초안으로(flow.py), 아니면 자리와 도형 안 글을 남기고 도형 묶음 속 사진은 그림으로 꺼낸다. 표 칸 안은 줄이라 흐름도로 두지 않는다."""
        found = find_flows(drawings) if as_flow else [drawings]
        if not any(isinstance(item, FlowDraft) for item in found):
            return self._read_plain_drawings(drawings, lang)
        out: list[_Entry] = []
        for item in found:
            if not isinstance(item, FlowDraft):
                out.extend(self._read_plain_drawings(item, lang))
                continue
            texts = [label.text for label in list_labels(item.chart)]
            out.append(_Entry("place", lang=lang, texts=texts, flow=item.chart, findings=[Finding("flow_draft", item.get_report_text())]))
            if item.rest:  # 흐름도에 자리를 못 찾은 글 — 사라지지 않게 글로 둔다
                out.append(_Entry("place", lang=lang, texts=list(item.rest), findings=[Finding("graphic_lost", " / ".join(item.rest), len(item.rest))]))
        return out

    def _read_plain_drawings(self, drawings: list[ShapeDrawing], lang: str) -> list[_Entry]:
        findings: list[Finding] = []
        texts: list[str] = []
        images: list[Piece] = []
        marks = 0
        for drawing in drawings:
            for shape in sorted(drawing.shapes, key=lambda shape: (shape.y, shape.x)):
                if shape.geom == "pic":
                    part = self.reader.read_image(ImageRef(part=shape.part, cx=shape.w, cy=shape.h))
                    images.extend(part.pieces)
                    findings.extend(part.findings)
                else:
                    marks += 1
                    texts.extend(self._read_shape_texts(shape, findings))
        out = [_Entry("figure" if image.key else "place", lang=lang, image=image if image.key else None) for image in images]
        sample = " / ".join(texts)
        if out:
            out[-1].findings = [*findings, *([Finding("marks_on_picture_lost", sample, marks)] if marks else [])]
            if texts:
                out.append(_Entry("place", lang=lang, texts=texts))
        else:
            out.append(_Entry("place", lang=lang, texts=texts, drawings=drawings, findings=[*findings, Finding("graphic_lost", sample, marks)]))
        return out

    def _read_shape_texts(self, shape: Shape, findings: list[Finding]) -> list[str]:
        lines, _, lifted = self._read_cell_lines(shape.nodes, findings)
        texts = [read_plain(line) for line in lines] + [read_node_text(table) for table in lifted]
        return [text for text in texts if text and text != MOVED_TABLE]

    def _take_captions(self, figure: _Entry, following: Sequence[Node]) -> int:
        """그림 바로 뒤의 캡션 문단들(언어마다 하나)을 그림에 단다 — 쓴 노드 수를 돌려준다."""
        taken = 0
        for offset, node in enumerate(following):
            if isinstance(node, Table):
                break
            parts = self.reader.read_parts(node)
            if not parts and offset == 0:
                continue  # 그림과 캡션 사이의 빈 문단 하나
            if len(parts) != 1 or parts[0].kind != "line" or not _is_caption(read_plain(parts[0].pieces), is_styled=node.is_caption):
                break
            if figure.captions and not _is_twin_caption(read_plain(figure.captions[0]), read_plain(parts[0].pieces)):
                break
            _add_caption(figure, parts[0])
            taken = offset + 1
        return taken

    # --- 표 ---

    def read_table(self, table: Table, lang: str, scope: int) -> list[_Entry]:
        grid = build_grid(table)
        kind = classify_table(grid, is_wi=self.is_wi)
        self.table_kinds[kind] += 1
        if kind == "empty":
            return []
        if kind == "toc":
            return self._read_toc_table(grid)
        if kind == "frame":
            return self._read_frame(grid, lang)
        if kind == "columns":
            return self._read_columns(grid)
        if kind == "band":
            return [self._read_band(grid, lang, scope)]
        return self.read_data(grid, lang, scope) if kind == "data" else [self._read_steps(grid, lang, scope)]

    def _read_band(self, grid: Grid, lang: str, scope: int) -> _Entry:
        """장 제목 띠(번호 | 빈 칸 | 제목) — 번호를 받지 못하면 표로 닫는다."""
        band = read_band(grid)
        assert band is not None  # classify_table이 이미 띠로 봤다
        mark, title = band
        findings: list[Finding] = []
        lines, inserted, _ = self._read_cell_lines(title.nodes, findings)
        pieces = tidy_pieces([piece for line in lines for piece in [*line, Piece("text", " ")]])
        entry = _Entry("line", pieces, lang, mark, scope=scope, findings=findings, inserted=inserted, line=next(self._lines))
        return _Entry("group", children=[entry], grid=grid, keys=[entry] if mark.kind == "clause" else [], lang=lang, scope=scope)

    def _read_toc_table(self, grid: Grid) -> list[_Entry]:
        """WI 목차 표(Language | Chapter | Description) — 앱이 목차를 다시 만들 수 있어 버리고, 장 제목만 재료로 남긴다."""
        lang = ""
        for row in grid.rows[1:]:
            texts = {cell.col: cell.text for cell in row}
            name = fold_name(texts.get(0, ""))
            lang = "ko" if name in KO_HEADS else "en" if name in EN_HEADS else lang
            if texts.get(1, "").isdecimal():
                self.chapter_titles[(lang, int(texts[1]))] = texts.get(2, "")
        cells = [node for cell in grid.cells for node in cell.nodes]
        return [_Entry("toc", make_pieces(text), line=next(self._lines)) for node in cells if (text := read_node_text(node))]

    def _read_frame(self, grid: Grid, lang: str) -> list[_Entry]:
        """본문을 감싼 틀은 벗기고, 한 칸짜리 짧은 표는 번호 없는 부분 제목으로 둔다."""
        scope = next(self._scopes)
        out: list[_Entry] = []
        for index, cell in enumerate(grid.cells):
            entries = self.walk(cell.nodes, scope, lang)
            is_alone = len(grid.cells) == 1 or (index == 0 and fold_name(cell.text) in PART_TITLES)
            if is_alone and len(entries) == 1 and _is_part_title(entries[0]):
                if fold_name(cell.text) in TOC_TITLES:
                    entries[0].kind = "toc"
                else:
                    entries[0].role = "part"
            out.extend(entries)
        return out

    def _read_columns(self, grid: Grid) -> list[_Entry]:
        """국문 | 영문 두 열이 본문인 표 — 행마다 두 언어의 덩이를 번갈아 낸다(짝짓기가 이웃을 보게)."""
        ko, _en = find_lang_columns(grid) or (0, 1)
        scopes = {0: next(self._scopes), 1: next(self._scopes)}
        out: list[_Entry] = []
        pending: list[Finding] = []
        for index, row in enumerate(grid.rows):
            if index == 0 and all(fold_name(cell.text) in KO_HEADS | EN_HEADS for cell in row):
                text = " | ".join(cell.text for cell in row)
                out.append(_Entry("group", dropped=_drop_head(row)))
                pending = [Finding("step_head_dropped", text)]
                continue
            sides = [self.walk(cell.nodes, scopes[cell.col], "ko" if cell.col == ko else "en") for cell in row]
            entries = [entry for group in itertools.zip_longest(*sides) for entry in group if entry is not None]
            if entries and pending:
                next(_iter_leaves(entries), entries[0]).findings.extend(pending)
                pending = []
            out.extend(entries)
        return [*out, _Entry("line", findings=pending)]  # 머리 행뿐인 표 — 까닭만 든 덩이는 다음 블록에 붙는다

    def _read_steps(self, grid: Grid, lang: str, outer: int) -> _Entry:
        """단계 표 · 항목 표 — 행마다 첫 칸은 제목(번호) · 항목(줄 글자) · 굵은 이름표, 나머지 칸은 그 아래 글."""
        group = _Entry("group", grid=grid, lang=lang, scope=outer)
        scope = next(self._scopes)
        names: dict[int, str] = {}
        pending: list[Finding] = []
        is_open = False  # 두 칸이 찬 행이 나왔다 — 그 뒤의 "작업 | 내용"은 머리 행이 아니라 글이다
        langs = Counter(detect_lang(cell.text) for cell in grid.cells if len(cell.text) > MAX_TITLE_CHARS // 4)
        table_lang = lang or ("ko" if langs["ko"] >= langs["en"] else "en")
        for index, row in enumerate(grid.rows):
            if not row:
                continue
            if not is_open and is_head_row(grid, index):
                names = {cell.col: cell.text for cell in row}
                group.dropped.extend(_drop_head(row))
                pending.append(Finding("step_head_dropped", " | ".join(names.values())))
                continue
            is_open = is_open or sum(cell.is_filled for cell in row) > 1
            entries = self._read_step_row(group, row, names, scope, lang)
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

    def _read_step_row(self, group: _Entry, row: list[Cell], names: Mapping[int, str], scope: int, lang: str) -> list[_Entry]:
        first, rest = (row[0], row[1:]) if row[0].col == 0 else (None, row)
        is_letter = first is not None and bool(rest) and self.is_wi and is_line_letter(first)
        if first is None or not is_letter and not any(cell.is_filled for cell in rest):
            entries = [entry for cell in row for entry in self.walk(cell.nodes, scope, lang)]
            if first is not None and fold_name(first.text) in LABEL_WORDS:
                _mark_labels(entries)
            self._note_keys(group, entries)
            return entries
        contents = [self.walk(cell.nodes, scope, lang) for cell in rest]
        for cell, entries in list(zip(rest, contents, strict=True))[1:]:
            if entries and names.get(cell.col):  # 셋째 열부터는 머리 글("기준")이 있어야 무슨 칸인지 안다
                entries.insert(0, _Entry("line", make_pieces(names[cell.col]), lang, role="label", scope=scope, line=next(self._lines)))
        body = [entry for entries in contents for entry in entries]
        if is_letter:
            return self._open_line_letter(group, first, body, scope, lang)
        heads = self.walk(first.nodes, scope, lang)
        self._note_keys(group, heads)
        if len(heads) == 1 and heads[0].mark is not None and heads[0].mark.kind == "clause" and not _has_rest(heads[0]):
            lead = next((entries for entries in contents if entries), [])
            if lead and (_is_plain_line(lead[0]) or _is_lone_bullet(lead)):  # 번호만 든 칸 — 옆 칸의 첫 글이 그 조항의 제목이다
                for entry in lead if lead[0].mark is not None and len(lead) == 2 else lead[:1]:  # 두 언어로 하나씩이면 둘 다 제목이다
                    entry.pieces, entry.mark = drop_prefix(entry.pieces, entry.mark.length if entry.mark is not None else 0), None
                lead[0].mark, lead[0].line = replace(heads[0].mark, length=0), heads[0].line
                group.keys = [lead[0] if entry is heads[0] else entry for entry in group.keys]
                return body
        elif not any(entry.kind == "group" or entry.mark is not None for entry in heads):
            _mark_labels(heads)
        return heads + body

    def _note_keys(self, group: _Entry, entries: Sequence[_Entry]) -> None:
        for entry in entries:
            if entry.kind == "group":
                group.keys.extend(entry.keys)
            elif entry.mark is not None and entry.mark.kind == "clause":
                group.keys.append(entry)

    def _open_line_letter(self, group: _Entry, first: Cell, body: list[_Entry], scope: int, lang: str) -> list[_Entry]:
        """WI 줄 글자(A · A-1) — 두 단 번호 목록의 항목. 글자는 인쇄 꼴이 찍고(D55), 내용 칸의 나머지 글은 그 항목 안에 둔다."""
        letter = LINE_LETTER_RE.fullmatch(first.text)
        assert letter is not None  # is_line_letter가 이미 봤다
        major, minor = ord(letter.group(1)) - ord("A") + 1, letter.group(2)
        mark = NumberMark("item", (int(minor) if minor else major,), first.text, source="letter", key=("wi",), level=1 if minor else 0)
        group.dropped.append(Dropped("", first.text))
        if not body or not _is_plain_line(body[0]):
            body.insert(0, _Entry("line", make_pieces(EMPTY_TITLE), lang, scope=scope, line=next(self._lines)))
        body[0].mark = mark
        for entry in body[1:]:
            if entry.mark is None and entry.role == "":
                entry.role = "inside"
        return body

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
        if grid.is_reshaped:
            findings.append(Finding("table_reshaped", " | ".join(cell.text for cell in grid.rows[0])))
        if lifted:
            findings.append(Finding("nested_table_moved", " | ".join(cell.text for cell in grid.rows[0]), len(lifted)))
        text = TableText(tuple(map(tuple, matrix)), grid.header_rows, grid.is_headerless)
        out = [_Entry("table", lang=lang or _pick_table_lang(grid), scope=scope, table=text, findings=findings, inserted=inserted, line=next(self._lines))]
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
            label = node.number.label if node.number is not None else ""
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
                        lines.append([entry.image or Piece("image")] if not entry.texts else make_pieces(f"〔{' / '.join(entry.texts)}〕"))
        return lines, inserted, lifted


def _read_style_level(node: Paragraph) -> int:
    if node.heading_level is not None:
        return min(node.heading_level, MAX_HEADING_DEPTH)
    found = _TEXT_STYLE_RE.search(node.style_name.casefold())
    return min(max(int(found.group(1)), 1), MAX_HEADING_DEPTH) if found else 0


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


def _is_lone_bullet(entries: Sequence[_Entry]) -> bool:
    """글머리표가 하나뿐인 칸 — 목록이 아니라 글 한 줄이다. 두 언어로 하나씩이어도."""
    first, second = entries[0], entries[1] if len(entries) > 1 else None
    if first.mark is None or first.mark.kind != "bullet":
        return False
    is_same_list = second is not None and second.mark is not None and second.mark.key == first.mark.key
    return not is_same_list or detect_lang(read_plain(first.pieces)) != detect_lang(read_plain(second.pieces)) and len(entries) == 2


def _has_rest(entry: _Entry) -> bool:
    """번호 뒤에 글이 있나."""
    return bool(read_plain(entry.pieces)[entry.mark.length if entry.mark is not None else 0 :].strip())


def _is_part_title(entry: _Entry) -> bool:
    return entry.mark is None and not entry.role and len(read_plain(entry.pieces)) <= MAX_PART_TITLE_CHARS and _is_title(entry)


def _is_title(entry: _Entry) -> bool:
    text = read_plain(entry.pieces)
    return entry.kind == "line" and 0 < len(text) <= MAX_STYLED_CHARS and not is_sentence(text)


def _mark_labels(entries: Sequence[_Entry]) -> None:
    for entry in entries:
        if entry.kind == "line" and entry.mark is None:
            entry.role = "label"


def _drop_head(row: Sequence[Cell]) -> list[Dropped]:
    return [Dropped("step_head_dropped", text) for cell in row for node in cell.nodes if (text := read_node_text(node))]


def _pick_table_lang(grid: Grid) -> str:
    langs = {detect_lang(cell.text) for cell in grid.cells}
    return "ko" if "ko" in langs else "en" if "en" in langs else ""


# --- 맺기 ---


class _ListTracker:
    """목록 겹침 — 같은 목록은 그 수준으로, 처음 보는 목록은 바로 앞 항목 아래로(Word 나무에 들여쓰기가 없어 차례로만 안다)."""

    def __init__(self) -> None:
        self._stack: list[tuple[tuple[str, ...], int, str]] = []  # (목록, 수준, 표시) — 표시가 ""면 글로 남긴 글자 표지라 단이 아니다
        self._numbered: dict[tuple[tuple[str, ...], int], tuple[int, list[tuple[tuple[str, ...], int, str]]]] = {}  # 번호 목록마다 (마지막 번호, 그때의 겹침)
        self.is_broken = False  # 항목 뒤에 목록 밖 글이 왔다

    def place(self, key: tuple[str, ...], level: int, marker: str, value: int = 0) -> int:
        """항목의 깊이(1부터) — 글자 표지는 자기가 든 항목의 깊이. 끊긴 번호 목록은 번호가 이어질 때 그 자리로 돌아간다."""
        same = [index for index, (known, _, _) in enumerate(self._stack) if known == key]
        last_value, last_stack = self._numbered.get((key, level), (0, []))
        if marker == "1" and last_stack and value == last_value + 1:
            self._stack = [*last_stack[:-1], (key, level, marker)]
        else:
            if self.is_broken and not same:
                self._stack = []
            cut = next((index for index in same if self._stack[index][1] >= level), same[-1] + 1 if same else len(self._stack))
            self._stack = [*self._stack[:cut], (key, level, marker)]
        if marker == "1":
            self._numbered[(key, level)] = (value, self._stack)
        self.is_broken = False
        return self.depth

    @property
    def depth(self) -> int:
        """지금 열린 항목의 깊이 — 목록 밖 글이 온 뒤면 0."""
        return 0 if self.is_broken else min(sum(marker != "" for _, _, marker in self._stack), MAX_LIST_DEPTH)

    @property
    def is_ordered(self) -> bool:
        return not self.is_broken and any(marker == "1" for _, _, marker in self._stack)


class _Assembler:
    def __init__(self, accepted: AbstractSet[int], collector: _Collector, head_texts: frozenset[str]) -> None:
        self.accepted = accepted
        self.collector = collector
        self.head_texts = head_texts
        self.blocks: list[Block] = []
        self.dropped: list[Dropped] = []
        self.restyled: list[str] = []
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
            elif entry.kind == "toc":
                self._add_toc(entry, entries[max(index - 1, 0) : index + 2])
            elif entry.kind == "line":
                self._add_line(entry, entries[index + 1 : index + 3])
            else:
                self._add_object(entry)

    def _add_group(self, group: _Entry) -> None:
        found = sum(id(entry) in self.accepted for entry in group.keys)
        if group.keys and found * 2 < len(group.keys) and group.grid is not None:
            self.add_all(self.collector.read_data(group.grid, group.lang, group.scope))  # 번호 절반도 조항이 아니다 — 표 그대로
            return
        self.dropped.extend(group.dropped)
        self.restyled.extend(item.text for item in group.dropped if not item.code)
        self.add_all(group.children)

    def _add_toc(self, entry: _Entry, around: Sequence[_Entry]) -> None:
        text = read_plain(entry.pieces)
        if entry.role == "maybe" and self.is_started and sum(item.kind == "toc" for item in around) < 2:
            self._add_line(entry, ())  # 점줄이 든 본문 — "서명 ........ 1"
            return
        self.dropped.append(Dropped("toc_dropped", text))

    def _add_object(self, entry: _Entry) -> None:
        block = Block(
            entry.kind, entry.lang, table=entry.table, image=entry.image, captions=entry.captions, texts=entry.texts, drawings=entry.drawings, flow=entry.flow,
        )
        tracker = self._get_tracker(entry.scope)
        if entry.mark is not None and entry.kind == "figure":
            self._place_item(block, entry.mark, tracker)
        elif entry.role == "inside":
            block.depth = tracker.depth
        else:
            tracker.is_broken = True
        self._append(block, entry)

    def _add_line(self, entry: _Entry, following: Sequence[_Entry]) -> None:
        text = read_plain(entry.pieces)
        mark = entry.mark
        if not self.is_started and _fold_title(text) in self.head_texts:
            self.dropped.append(Dropped("", text))
            return
        if fold_name(text) in TOC_TITLES and any(item.kind == "toc" for item in following):
            self.dropped.append(Dropped("toc_dropped", text))
        elif mark is not None and mark.kind == "clause" and id(entry) in self.accepted:
            self._add_clause(entry, mark)
        elif entry.role == "appendix" or mark is not None and mark.kind == "appendix":
            self._add_appendix(entry, mark)
        elif entry.role == "part":
            level = 1 if fold_name(text) in PART_TITLES or not self.last_parts else min(len(self.last_parts) + 1, MAX_HEADING_DEPTH)
            self._add_heading(entry, entry.pieces, (), level)
        elif mark is not None and (mark.kind in ("item", "bullet") or mark.kind == "clause" and len(mark.parts) == 1) and drop_prefix(entry.pieces, mark.length):
            self._add_item(entry, mark)
        else:
            self._add_text(entry, mark, text)

    def _add_clause(self, entry: _Entry, mark: NumberMark) -> None:
        pieces = drop_prefix(entry.pieces, mark.length)
        if not pieces:
            title = self.collector.chapter_titles.get((entry.lang, mark.parts[0]), "") if len(mark.parts) == 1 else ""
            pieces = make_pieces(title or EMPTY_TITLE)
            if not title:
                entry.findings.append(Finding("title_missing", format_parts(mark.parts)))
        if mark.source == "chapter" or mark.label.strip().removesuffix(".") != format_parts(mark.parts):
            self.restyled.append(mark.label)
        self.last_parts, self.in_appendix = mark.parts, False
        self._add_heading(entry, pieces, mark.parts, min(len(mark.parts), MAX_HEADING_DEPTH))

    def _add_appendix(self, entry: _Entry, mark: NumberMark | None) -> None:
        """부록 제목 — 번호는 글로 둔다. 그 아래 번호는 1부터 다시 세므로 조항이 아니다."""
        self.in_appendix, self.last_parts = True, ()
        has_label = mark is not None and mark.source != "typed" and not APPENDIX_RE.match(read_plain(entry.pieces))
        self._add_heading(entry, _add_label(entry.pieces, mark.label) if has_label and mark is not None else entry.pieces, (), 1)

    def _add_heading(self, entry: _Entry, pieces: list[Piece], parts: tuple[int, ...], level: int) -> None:
        self.is_started = True
        self.trackers.pop(entry.scope, None)
        self._append(Block("heading", entry.lang, pieces, parts, level), entry)

    def _add_item(self, entry: _Entry, mark: NumberMark) -> None:
        block = Block("para", entry.lang, drop_prefix(entry.pieces, mark.length))
        self._place_item(block, mark, self._get_tracker(entry.scope))
        if mark.kind != "bullet" and mark.source != "letter" and mark.label != f"{block.value}.":
            self.restyled.append(mark.label)
        self._append(block, entry)

    def _place_item(self, block: Block, mark: NumberMark, tracker: _ListTracker) -> None:
        block.marker = "-" if mark.kind == "bullet" else "1"
        block.value = mark.parts[0] if mark.parts else 0
        block.list_key = (*mark.key, str(mark.level))
        block.depth = tracker.place(mark.key, mark.level, block.marker, block.value)

    def _add_text(self, entry: _Entry, mark: NumberMark | None, text: str) -> None:
        tracker = self._get_tracker(entry.scope)
        pieces = entry.pieces
        block = Block("para", entry.lang)
        if mark is not None:  # 조항도 목록도 아닌 번호 — 보이던 글자를 그대로 글로 둔다
            if mark.source != "typed" or not text.startswith(mark.label):
                pieces = _add_label(pieces, mark.label)
            if mark.kind == "clause" and not self.in_appendix:
                entry.findings.append(Finding("clause_out_of_order", mark.label))
            elif mark.kind == "value" and _has_rest(entry):
                entry.findings.append(Finding("value_not_clause", text))
        if mark is not None and mark.kind == "letter":
            entry.findings.append(Finding("letter_list_plain", mark.label))
            block.depth = tracker.place(mark.key, mark.level, "")
        elif entry.level and entry.role != "inside" and mark is None and _is_title(entry):
            self._add_heading(entry, pieces, (), entry.level)
            return
        elif pieces and pieces[0].kind == "icon" and pieces[0].key == WHY_ICON_KEY and tracker.is_ordered:
            block.is_why, block.depth, pieces = True, tracker.depth, tidy_pieces(pieces[1:])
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
        block.is_auto_numbered = entry.mark is not None and entry.mark.source in ("auto", "list", "chapter") and not entry.mark.length
        block.scope, block.findings, block.inserted, self.pending = entry.scope, findings, entry.inserted, []
        self.blocks.append(block)


def _add_label(pieces: Sequence[Piece], label: str) -> list[Piece]:
    return tidy_pieces([Piece("text", f"{label} ", bold=is_all_bold(pieces)), *pieces])


def nest_between_items(blocks: Sequence[Block]) -> None:
    """번호 목록의 두 항목 사이에 낀 글 · 표를 앞 항목 안에 둔다 — 밖에 두면 목록이 끊겨 뒤 번호가 새 목록이 된다.

    블록의 깊이를 고쳐 쓴다 — 언어를 가른 뒤에 줄기마다 부르고(W3), 두 줄기에 함께 넣는 블록은 베껴 넣는다.
    """
    opened: dict[tuple[int, int, tuple[str, ...]], int] = {}  # (자리, 깊이, 목록) → 마지막 항목
    for index, block in enumerate(blocks):
        if block.kind == "heading":
            opened.clear()
            continue
        if block.marker != "1":
            continue
        key = (block.scope, block.depth, block.list_key)
        before = opened.get(key)
        opened[key] = index
        if before is None or blocks[before].value + 1 != block.value or index - before - 1 > MAX_NESTED_GAP:
            continue
        is_outside = False
        for item in blocks[before + 1 : index]:
            is_outside = is_outside or item.scope != block.scope or (not item.marker and item.depth < block.depth)
            if is_outside:  # 목록 밖으로 나온 글부터는 깊이를 0에서 다시 셌다
                item.depth = min(item.depth + block.depth, MAX_LIST_DEPTH)
