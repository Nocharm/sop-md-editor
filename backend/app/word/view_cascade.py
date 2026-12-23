"""보기용 사본의 모양 — Word가 서식을 겹치는 차례를 여기서 풀어, 문단과 칸마다 제 값을 낸다(S14). 순수 — 받은 요소를 읽기만 하고, 적는 일과 값 거르기는 view_format이 한다.

차례는 ECMA-376 17.7.2 · 17.7.6: 문서 기본 → 표 스타일(표 전체 → 세로 띠 → 가로 띠 → 첫 · 끝 행 → 첫 · 끝 열 → 귀퉁이) → 문단 스타일(조상부터) → 직접 준 것. 표의 선은 표에 직접 준 것이
표 스타일을, 칸에 준 것이 둘 다를 이긴다.
그리개(docx-preview)에 스타일을 넘기지 않는 까닭: 그 CSS는 이 차례를 지키지 못한다 — 표 스타일의 안쪽 선을 모르고 바깥 선을 칸마다 두르며, 첫 행 · 띠의 서식은 Word가 행마다 적어 두는
표시(cnfStyle)가 있어야만 걸리고, 문서 기본 글꼴이 표 스타일의 글꼴을 이긴다. 회사 문서의 테두리와 회색 머리 행은 거의 다 표 스타일에서 온다.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import accumulate, islice
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.numbering import INDENT_GROUPS, MAX_STYLE_LAYERS

Properties = dict[str, Element]  # 요소 이름 → 서식. 값은 아직 거르지 않은 것이라, 사본에는 view_format을 거쳐서만 넣는다
Look = tuple["StyleLayer", ...]  # 표 스타일이 그 칸의 글에 주는 것 — 낮은 것부터

W_SPACING, W_TBL_BORDERS, W_TC_BORDERS, W_TBL_CELL_MAR, W_TC_MAR, W_SHD, W_VALIGN = (x.w(name) for name in ("spacing", "tblBorders", "tcBorders", "tblCellMar", "tcMar", "shd", "vAlign"))
W_SZ, W_JC, W_TBL_LAYOUT, W_TBL_IND, W_TBL_W, W_TBL_LOOK, W_TC_W, W_POS = (x.w(name) for name in ("sz", "jc", "tblLayout", "tblInd", "tblW", "tblLook", "tcW", "pos"))
_BY_ATTRIBUTE = frozenset({W_SPACING})  # 속성마다 따로 이어받는 것 — 위층이 앞 간격만 적으면 줄 간격은 아래층의 것이 남는다
_BY_CHILD = frozenset({x.w("pBdr"), x.W_TABS})  # 안의 요소마다 따로 이어받는 것(변마다 · 탭 자리마다)
_SIDES = {"top": ("top",), "left": ("left", "start"), "bottom": ("bottom",), "right": ("right", "end")}
_INSIDE = {"top": "insideH", "bottom": "insideH", "left": "insideV", "right": "insideV"}
_CELL_MARGINS = {"top": 0, "left": 108, "bottom": 0, "right": 108}  # twip — 아무것도 적지 않은 표에 Word가 두는 칸 안 여백
_BANDS = ("band1Vert", "band2Vert", "band1Horz", "band2Horz")
_LOOK_BITS = {"firstRow": 0x20, "lastRow": 0x40, "firstColumn": 0x80, "lastColumn": 0x100, "noHBand": 0x200, "noVBand": 0x400}
_GRID_SLACK = 0.1  # 칸이 적은 폭과 격자의 폭이 이만큼(몫) 달라도 같은 것으로 — Word는 둘을 따로 반올림한다
WORD_FONT, WORD_SIZE = "Times New Roman", 20  # 글꼴과 크기(반 pt)를 아무 데도 적지 않은 문서에서 Word가 쓰는 것


def _name(*names: str) -> frozenset[str]:
    return frozenset(map(x.w, names))


# 스타일에서 골라 두는 것 — 칸과 문단마다 다시 보는 것이라 여기 없는 요소와 속성은 처음에 버린다. 그러지 않으면 요소 백만 개짜리 스타일 하나를 칸 십만 개가 저마다 다시 훑는다
_PARAGRAPH_TAGS = _name("jc", "textAlignment", "ind", "spacing", "shd", "pBdr", "bidi", "wordWrap", "tabs", "contextualSpacing", "snapToGrid")
_RUN_TAGS = _name("rFonts", "b", "i", "caps", "smallCaps", "color", "sz", "u", "shd", "bdr", "highlight", "em")
_TABLE_TAGS = _name("tblBorders", "tblCellMar", "shd", "jc", "tblW", "tblInd", "tblCellSpacing", "tblStyleRowBandSize", "tblStyleColBandSize")
_CELL_TAGS = _name("tcBorders", "tcMar", "shd", "vAlign")
_OWN_CELL_TAGS = _name("tcW", "gridSpan", "vMerge", "textDirection")  # 칸이 직접 적은 것만 뜻이 있는 것
_SIDED_TAGS = _name("pBdr", "tblBorders", "tcBorders", "tblCellMar", "tcMar")
_SIDE_TAGS = _name("top", "left", "start", "bottom", "right", "end", "insideH", "insideV")
_MAX_ATTRIBUTES, _MAX_TAB_STOPS, _MAX_COLUMNS = 32, 64, 200  # Word가 쓰는 것을 넉넉히 담는 수 — 탭 자리는 문단 하나에 64개까지, 표는 63열까지다


@dataclass(frozen=True, eq=False)
class StyleLayer:
    """스타일 하나(나 표 스타일의 한 부분)가 주는 서식 — 아는 것만."""

    paragraph: Properties = field(default_factory=dict)
    run: Properties = field(default_factory=dict)
    table: Properties = field(default_factory=dict)
    cell: Properties = field(default_factory=dict)


@dataclass(frozen=True)
class _SheetStyle:
    kind: str
    based_on: str | None
    whole: StyleLayer
    parts: Mapping[str, StyleLayer]  # 표 스타일의 조건부 서식(w:tblStylePr) — firstRow · band1Horz …


@dataclass(frozen=True)
class ParagraphLook:
    """문단 하나의 겹친 서식 — props는 문단의 것, run은 그 글자들이 깔고 앉는 것(글자 스타일과 직접 준 것은 그 위에)."""

    props: Properties
    run: Properties


@dataclass(frozen=True)
class ThemeFonts:
    """테마 글꼴의 이름 — 문서는 "본문 글꼴"이라고만 적고 이름은 테마에 있다."""

    names: Mapping[str, str] = field(default_factory=dict)  # minorHAnsi · majorEastAsia … → 글꼴 이름

    def resolve(self, fonts: Element) -> Element:
        """w:rFonts를 이름만으로 — 테마를 고른 것이 같은 요소의 이름을 이긴다. 층마다 먼저 풀어야 위층의 이름이 아래층의 테마를 이긴다."""
        named = {}
        for slot in ("ascii", "eastAsia"):
            name = self.names.get(fonts.get(x.w(f"{slot}Theme"), "")) or fonts.get(x.w(slot))
            if name:
                named[x.w(slot)] = name
        return Element(fonts.tag, named)


def read_theme_fonts(theme: Element | None) -> ThemeFonts:
    """한글 자리가 비었으면 한글 글씨체로 정해 둔 것(script="Hang")을 — 회사 PC의 Word가 그렇게 고른다."""
    names: dict[str, str] = {}
    for scheme in theme.iter(f"{{{x.A_NS}}}fontScheme") if theme is not None else ():
        for size in ("major", "minor"):
            fonts = scheme.find(f"{{{x.A_NS}}}{size}Font")
            if fonts is None:
                continue
            latin, east = (item.get("typeface", "") if (item := fonts.find(f"{{{x.A_NS}}}{name}")) is not None else "" for name in ("latin", "ea"))
            hangul = next((item.get("typeface", "") for item in fonts.findall(f"{{{x.A_NS}}}font") if item.get("script") == "Hang"), "")
            names |= {f"{size}{slot}": name for slot, name in (("Ascii", latin), ("HAnsi", latin), ("EastAsia", east or hangul)) if name}
    return ThemeFonts(names)


def read_number(element: Element | None, name: str = "val", default: int = 0) -> int:
    """음수도 받는 정수 속성 — 없거나 수가 아니면 default."""
    value = element.get(x.w(name)) if element is not None else None
    return x.parse_int(value) if value is not None else default


def _pick(holder: Element | None, tags: frozenset[str]) -> Properties:
    """아는 서식만 새 요소로 — 안에 든 것도 아는 것만."""
    return {child.tag: _trim(child) for child in (holder if holder is not None else ()) if child.tag in tags}


def _trim(item: Element) -> Element:
    made = Element(item.tag, dict(islice(item.attrib.items(), _MAX_ATTRIBUTES)))
    if item.tag in _SIDED_TAGS:
        made.extend({child.tag: _trim(child) for child in item if child.tag in _SIDE_TAGS}.values())
    elif item.tag == x.W_TABS:
        made.extend(_trim(child) for child in islice(item, _MAX_TAB_STOPS))
    return made


class StyleSheet:
    """문서의 스타일 — root가 None이면(스타일 없는 문서 · 덜 꾸민 사본) 아무것도 주지 않는다."""

    def __init__(self, root: Element | None, fonts: ThemeFonts) -> None:
        self.fonts = fonts
        self._styles: dict[str, _SheetStyle] = {}
        self._defaults: dict[str, str] = {}  # 종류 → 따로 고르지 않은 것이 따르는 스타일
        self._bases: dict[tuple[str | None, Look], ParagraphLook] = {}  # 같은 스타일의 문단이 수천이다
        for element in root.findall(x.W_STYLE) if root is not None else ():
            style_id, kind = element.get(x.W_STYLE_ID), element.get(x.W_TYPE, "paragraph")
            if style_id is None:
                continue
            based_on = element.find(x.W_BASED_ON)
            parts = {part.get(x.W_TYPE, ""): _read_layer(part) for part in element.findall(x.w("tblStylePr"))}
            self._styles[style_id] = _SheetStyle(kind, based_on.get(x.W_VAL) if based_on is not None else None, _read_layer(element), parts)
            if element.get(x.w("default")) in ("1", "true", "on"):
                self._defaults[kind] = style_id
        defaults = root.find(x.w("docDefaults")) if root is not None else None
        ppr, rpr = (defaults.find(f"{x.w(name)}/{tag}") if defaults is not None else None for name, tag in (("pPrDefault", x.W_PPR), ("rPrDefault", x.W_RPR)))
        self._document = StyleLayer(_pick(ppr, _PARAGRAPH_TAGS), _pick(rpr, _RUN_TAGS))

    def list_chain(self, style_id: str | None, kind: str) -> list[_SheetStyle]:
        """조상부터 자기까지 — 없는 스타일이면 그 종류의 기본 스타일(Word와 같다)."""
        found = self._styles.get(style_id or "")
        current = style_id if found is not None and found.kind == kind else self._defaults.get(kind)
        chain: dict[str, _SheetStyle] = {}
        while current is not None and current not in chain and current in self._styles and len(chain) < MAX_STYLE_LAYERS:
            chain[current] = self._styles[current]
            current = chain[current].based_on
        return [style for style in reversed(chain.values()) if style.kind == kind]

    def read_paragraph(self, p_pr: Element | None, look: Look) -> ParagraphLook:
        """문단의 서식 — p_pr은 문단이 직접 적은 것, look은 그 문단이 든 칸에 표 스타일이 주는 것."""
        style = p_pr.find(x.W_PSTYLE) if p_pr is not None else None
        key = (style.get(x.W_VAL) if style is not None else None, look)
        if key not in self._bases:
            layers = [self._document, *look, *(item.whole for item in self.list_chain(key[0], "paragraph"))]
            self._bases[key] = ParagraphLook(self.merge(layer.paragraph for layer in layers), self.merge(layer.run for layer in layers))
        base = self._bases[key]
        return ParagraphLook(self.merge([_pick(p_pr, _PARAGRAPH_TAGS)], base.props), base.run) if p_pr is not None else base

    def merge_letters(self, layers: Iterable[Element]) -> Properties:
        """run의 서식 층(w:rPr, 낮은 것부터)이 정하는 글꼴과 크기."""
        return self.merge(_pick(layer, _name("rFonts", "sz")) for layer in layers)

    def merge(self, layers: Iterable[Properties], base: Properties | None = None) -> Properties:
        """낮은 층부터 겹친 것 — 뒤의 것이 이긴다."""
        found: Properties = dict(base or {})
        for child in (child for layer in layers for child in layer.values()):
            known = found.get(child.tag)
            if child.tag == x.W_RFONTS:
                fonts = self.fonts.resolve(child)
                found[child.tag] = Element(child.tag, {**known.attrib, **fonts.attrib}) if known is not None else fonts
            elif child.tag == x.W_IND:
                found[child.tag] = Element(child.tag, merge_indents([child.attrib, *([known.attrib] if known is not None else [])]))
            elif known is not None and child.tag in _BY_ATTRIBUTE:
                found[child.tag] = Element(child.tag, {**known.attrib, **child.attrib})
            elif known is not None and child.tag in _BY_CHILD:
                found[child.tag] = Element(child.tag)
                found[child.tag].extend({(item.tag, item.get(W_POS)): item for item in (*known, *child)}.values())
            else:
                found[child.tag] = child
        return found


def _read_layer(style: Element) -> StyleLayer:
    holders = ((x.W_PPR, _PARAGRAPH_TAGS), (x.W_RPR, _RUN_TAGS), (x.W_TBL_PR, _TABLE_TAGS), (x.W_TC_PR, _CELL_TAGS))
    return StyleLayer(*(_pick(style.find(holder), tags) for holder, tags in holders))


def merge_indents(layers: Iterable[Mapping[str, str]]) -> dict[str, str]:
    """w:ind의 속성들 — 높은 층부터. 서로를 대신하는 무리(내어쓰기 · 첫 줄 …)는 위층이 하나라도 적었으면 아래층의 것을 쓰지 않는다."""
    merged: dict[str, str] = {}
    for layer in layers:
        for names in INDENT_GROUPS:
            if not any(name in merged for name in names):
                merged.update({name: value for name in names if (value := layer.get(name)) is not None})
    return merged


# --- 표 ---


@dataclass(frozen=True)
class CellSpot:
    """격자에서 칸 하나의 자리."""

    element: Element
    column: int
    span: int
    last_row: int  # 세로로 묶인 칸이면 묶음의 끝 행
    bottom: Element | None  # 그 끝 행의 칸이 적은 아랫변 — 묶인 칸의 아랫변은 이것이다


def read_grid(rows: Sequence[Sequence[Element]], starts: Sequence[int]) -> list[list[CellSpot]]:
    """행마다의 칸들 → 격자의 자리. starts는 행이 앞에 비워 둔 열 수(w:gridBefore)."""
    grid: list[list[CellSpot]] = []
    below: dict[int, CellSpot] = {}  # 바로 아래 행에서 위 칸에 이어지는 칸 — 열마다
    for number in reversed(range(len(rows))):  # 아래부터 봐야 묶음의 끝을 한 번에 안다
        cells = rows[number]
        spans = [max(x.read_int(cell.find(f"{x.W_TC_PR}/{x.W_GRID_SPAN}"), 1), 1) for cell in cells]
        spots = []
        for cell, column, span in zip(cells, accumulate([starts[number], *spans[:-1]]), spans, strict=False):
            end = below.get(column) if cell.find(f"{x.W_TC_PR}/{x.W_V_MERGE}") is not None else None
            own = _pick(cell.find(x.W_TC_PR), _CELL_TAGS).get(W_TC_BORDERS) if end is None else None
            bottom = end.bottom if end is not None else own.find(x.w("bottom")) if own is not None else None
            spots.append(CellSpot(cell, column, span, end.last_row if end is not None else number, bottom))
        below = {spot.column: spot for spot in spots if _is_continued(spot.element)}
        grid.append(spots)
    return grid[::-1]


def _is_continued(cell: Element) -> bool:
    """세로로 묶인 칸의 둘째부터인가."""
    merge = cell.find(f"{x.W_TC_PR}/{x.W_V_MERGE}")
    return merge is not None and merge.get(x.W_VAL, "continue") != "restart"


class TableLook:
    """표 하나의 모양 — 칸마다 네 변 · 바탕 · 안쪽 여백 · 세로 자리와, 그 칸의 글에 표 스타일이 주는 것."""

    def __init__(self, sheet: StyleSheet, table: Element, grid: Sequence[Sequence[CellSpot]]) -> None:
        props = table.find(x.W_TBL_PR)
        self._own = _pick(props, _TABLE_TAGS)  # 표에 직접 준 것
        self._grid = grid
        style = props.find(x.W_TBL_STYLE) if props is not None else None
        self._styles = sheet.list_chain(style.get(x.W_VAL) if style is not None else None, "table")
        self._flags = _read_flags(props)
        self._merged = sheet.merge([*(style.whole.table for style in self._styles), self._own])
        self._row_band, self._column_band = (max(x.read_int(self._merged.get(x.w(f"tblStyle{name}BandSize")), 1), 1) for name in ("Row", "Col"))
        self._width = max((spot.column + spot.span for row in grid for spot in row), default=0)
        self._looks: dict[tuple[str, ...], Look] = {}  # 같은 부분의 칸은 같은 것을 — 문단의 서식을 이것으로 외워 둔다
        self._columns = [read_number(column, "w") for column in table.findall(f"{x.W_TBL_GRID}/{x.W_GRID_COL}")]
        self.has_grid = 0 < len(self._columns) <= _MAX_COLUMNS
        self._margins = self._merge_margins([style.whole.table for style in self._styles], {}, {})

    def list_parts(self, row: int, spot: CellSpot) -> tuple[str, ...]:
        """그 칸에 걸리는 표 스타일의 부분 — 낮은 것부터. 띠는 머리 행 · 열 다음부터 센다."""
        is_first_row, is_last_row = self._flags["firstRow"] and row == 0, self._flags["lastRow"] and row == len(self._grid) - 1
        is_first_column, is_last_column = self._flags["firstColumn"] and spot.column == 0, self._flags["lastColumn"] and spot.column + spot.span == self._width
        parts = []
        if not self._flags["noVBand"] and not is_first_column and not is_last_column:
            parts.append(_BANDS[(spot.column - self._flags["firstColumn"]) // self._column_band % 2])
        if not self._flags["noHBand"] and not is_first_row and not is_last_row:
            parts.append(_BANDS[2 + (row - self._flags["firstRow"]) // self._row_band % 2])
        parts.extend(name for name, is_in in (("firstRow", is_first_row), ("lastRow", is_last_row), ("firstCol", is_first_column), ("lastCol", is_last_column)) if is_in)
        corners = (("nwCell", is_first_row and is_first_column), ("neCell", is_first_row and is_last_column), ("swCell", is_last_row and is_first_column), ("seCell", is_last_row and is_last_column))
        return (*parts, *(name for name, is_in in corners if is_in))

    def get_look(self, row: int, spot: CellSpot) -> Look:
        """그 칸의 문단에 표 스타일이 주는 글자 · 문단 서식."""
        parts = self.list_parts(row, spot)
        if parts not in self._looks:
            layers = [*(style.whole for style in self._styles), *(style.parts[part] for part in parts for style in self._styles if part in style.parts)]
            self._looks[parts] = tuple(layer for layer in layers if layer.paragraph or layer.run)
        return self._looks[parts]

    def read_exception(self, row: Element) -> Properties:
        """그 행만 다르게 적은 표 서식(w:tblPrEx) — 없으면 빈 것."""
        return _pick(row.find(x.W_TBL_PR_EX), _TABLE_TAGS)

    def read_cell(self, row: int, spot: CellSpot, exception: Properties, *, opens_part: bool = False) -> Element:
        """칸의 서식(w:tcPr) — 스타일과 표가 준 것까지 이 칸의 것으로. opens_part면 쪽이 나뉜 뒤 첫 행이라, 위 쪽에서 이어지던 칸이 여기서 새 묶음을 연다."""
        holder = spot.element.find(x.W_TC_PR)
        own, layers = _pick(holder, _CELL_TAGS), self._list_layers(row, spot)
        made = Element(x.W_TC_PR)
        made.extend(_pick(holder, _OWN_CELL_TAGS).values())
        merge = made.find(x.W_V_MERGE)
        if opens_part and merge is not None:
            merge.set(x.W_VAL, "restart")
        lines = self._read_borders(row, spot, layers, exception, own)
        made.extend([_write_sides(W_TC_BORDERS, lines)] if lines else [])
        margins = self._merge_margins([layer.table for _, layer in layers], exception, own)
        made.extend([_write_margins(W_TC_MAR, margins)] if margins != self._margins else [])  # 표의 것과 같으면 적지 않는다 — 칸이 만 개인 문서에서 사본이 배로 커진다
        cells = [layer.cell for _, layer in layers]
        for tag, holders in ((W_SHD, [*cells, self._own, exception, own]), (W_VALIGN, [*cells, own])):
            made.extend([item for each in holders if (item := each.get(tag)) is not None][-1:])
        return made

    def read_table(self, *, is_old: bool) -> Element:
        """표의 서식(w:tblPr) — 폭 · 자리와 칸 안의 여백. 선은 칸마다 적는다. 격자를 믿을 수 있으면 열 폭을 그대로 지키게 한다(그리개는 글 길이에 맞춰 열을 다시 나눈다)."""
        found, widths = self._merged, self._read_widths()
        made = Element(x.W_TBL_PR)
        if widths is not None:
            made.append(Element(W_TBL_W, {x.W_W: str(sum(widths)), x.W_TYPE: "dxa"}))
            made.append(Element(W_TBL_LAYOUT, {x.W_VAL: "fixed"}))  # 그리개는 이 요소의 type이 아니라 val을 본다
        elif W_TBL_W in found:
            made.append(found[W_TBL_W])
        jc = found.get(W_JC)
        if jc is not None and jc.get(x.W_VAL) in ("center", "right", "end"):
            made.append(jc)
        elif indent := self._read_indent(is_old=is_old):
            made.append(Element(x.W_IND, {x.w("left"): str(indent)}))
        made.extend(found[tag] for tag in (x.w("tblCellSpacing"),) if tag in found)
        made.append(_write_margins(W_TBL_CELL_MAR, self._margins))
        return made

    def _read_widths(self) -> list[int] | None:
        """격자의 열 폭(twip) — Word가 마지막에 짠 그대로다. 칸들이 적은 폭과 어긋나면(다른 프로그램이 지은 문서) 믿지 않는다."""
        if not self.has_grid or len(self._columns) < self._width or min(self._columns) <= 0:
            return None
        for spot in (spot for row in self._grid for spot in row):
            width = spot.element.find(f"{x.W_TC_PR}/{W_TC_W}")
            wanted, given = read_number(width, "w"), sum(self._columns[spot.column : spot.column + spot.span])
            if width is not None and width.get(x.W_TYPE) == "dxa" and wanted > 0 and abs(wanted - given) > given * _GRID_SLACK:
                return None
        return self._columns

    def _read_indent(self, *, is_old: bool) -> int:
        """표의 왼쪽 변이 글의 왼쪽 끝에서 떨어진 거리(twip) — 옛 방식(is_old, Word 2010까지)은 변이 아니라 칸 안의 글을 그 자리에 맞춘다."""
        indent = self._merged.get(W_TBL_IND)
        own = read_number(indent, "w") if indent is not None and indent.get(x.W_TYPE, "dxa") == "dxa" else 0
        return own - (self._margins["left"] if is_old else 0)

    def _list_layers(self, row: int, spot: CellSpot) -> list[tuple[str | None, StyleLayer]]:
        """표 스타일이 칸에 주는 층들 — (부분의 이름, 표 전체면 None)."""
        whole: list[tuple[str | None, StyleLayer]] = [(None, style.whole) for style in self._styles]
        return [*whole, *((part, style.parts[part]) for part in self.list_parts(row, spot) for style in self._styles if part in style.parts)]

    def _read_borders(self, row: int, spot: CellSpot, layers: Sequence[tuple[str | None, StyleLayer]], exception: Properties, own: Properties) -> dict[str, Element]:
        """칸의 네 변의 선 — 안쪽 변은 이웃과 나눠 쓰니 안쪽 선(insideH · insideV)이다. 선이 없는 변은 없다."""
        lines: dict[str, Element] = {}

        def lay(borders: Element | None, edges: Mapping[str, bool]) -> None:
            for side, names in _SIDES.items() if borders is not None else ():
                for line in (borders.find(x.w(name)) for name in (names if edges[side] else (_INSIDE[side],))):
                    if line is not None:
                        lines[side] = line

        table_edges = self._find_edges(None, row, spot)
        for part, layer in layers:
            edges = self._find_edges(part, row, spot)
            lay(layer.table.get(W_TBL_BORDERS), edges)
            lay(layer.cell.get(W_TC_BORDERS), edges)
        for given in (self._own, exception):
            lay(given.get(W_TBL_BORDERS), table_edges)
        lay(own.get(W_TC_BORDERS), dict.fromkeys(_SIDES, True))
        return {**lines, **({"bottom": spot.bottom} if spot.bottom is not None else {})}

    def _find_edges(self, part: str | None, row: int, spot: CellSpot) -> dict[str, bool]:
        """그 부분(표 전체면 None)의 바깥 변인가 — 띠 하나 · 머리 행 하나도 저마다 바깥이 있다."""
        edges = {"top": row == 0, "bottom": spot.last_row == len(self._grid) - 1, "left": spot.column == 0, "right": spot.column + spot.span == self._width}
        if part in ("firstRow", "lastRow"):
            return {**edges, "top": True, "bottom": True}
        if part in ("firstCol", "lastCol"):
            return {**edges, "left": True, "right": True}
        if part in _BANDS[2:]:
            at = (row - self._flags["firstRow"]) % self._row_band
            return {**edges, "top": at == 0, "bottom": at == self._row_band - 1 or edges["bottom"]}
        if part in _BANDS[:2]:
            at = (spot.column - self._flags["firstColumn"]) % self._column_band
            return {**edges, "left": at == 0, "right": at + spot.span >= self._column_band or edges["right"]}
        return edges if part is None else dict.fromkeys(edges, True)

    def _merge_margins(self, styles: Sequence[Properties], exception: Properties, own: Properties) -> dict[str, int]:
        """칸 안쪽 여백(twip) — 그리개의 기본(1 px)은 글이 선에 붙어 보인다."""
        found: dict[str, int] = dict(_CELL_MARGINS)
        for margins in (*(given.get(W_TBL_CELL_MAR) for given in (*styles, self._own, exception)), own.get(W_TC_MAR)):
            for side, names in _SIDES.items() if margins is not None else ():
                for item in (margins.find(x.w(name)) for name in names):
                    if item is not None and item.get(x.W_TYPE, "dxa") == "dxa":
                        found[side] = read_number(item, "w")
        return found


def _write_sides(tag: str, lines: Mapping[str, Element]) -> Element:
    made = Element(tag)
    made.extend(Element(x.w(side), line.attrib) for side, line in lines.items())
    return made


def _write_margins(tag: str, margins: Mapping[str, int]) -> Element:
    made = Element(tag)
    made.extend(Element(x.w(side), {x.W_W: str(value), x.W_TYPE: "dxa"}) for side, value in margins.items())
    return made


def _read_flags(props: Element | None) -> dict[str, bool]:
    """표 스타일의 어느 부분을 켰나(w:tblLook) — 낱말로 적은 것이 먼저, 없으면 옛 꼴인 열여섯 진수."""
    look = props.find(W_TBL_LOOK) if props is not None else None
    if look is None:
        return dict.fromkeys(_LOOK_BITS, False)
    code = look.get(x.W_VAL, "")
    bits = int(code, 16) if len(code) == 4 and all(digit in "0123456789abcdefABCDEF" for digit in code) else 0
    return {name: value in ("1", "true", "on") if (value := look.get(x.w(name))) is not None else bool(bits & bit) for name, bit in _LOOK_BITS.items()}

