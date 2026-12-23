"""보기용 사본의 문단 모양 — 겹친 서식(view_cascade)을 문단 하나의 것으로 짓는다(S14): 글자 크기와 글꼴 · 줄 높이 · 위아래 간격 · 들여쓰기 · 탭 자리.

지은 것은 문단마다 적지 않고 같은 것끼리 우리 문단 스타일 하나(LOOK_STYLE)로 모은다 — 수천 문단이 몇십 가지로 모이고, 그리개가 문단에 직접 적은 글자 크기와 색을 그리지 않는다(읽고 버린다).
글자 서식의 바탕도 여기 적는다: 그 안의 글이 CSS로 물려받는다. 그 크기는 줄 높이의 바닥도 되어, 작은 글만 든 문단에 큰 바탕 크기를 적으면 줄이 벌어진다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.numbering import Style, list_format_layers
from app.word.package import format_xml
from app.word.reader import Leaf
from app.word.view_cascade import W_SPACING, W_SZ, WORD_FONT, WORD_SIZE, Look, ParagraphLook, StyleSheet, merge_indents, read_number
from app.word.view_format import INHERITED, FormatWriter
from app.word.view_lines import measure_factor, write_line

LOOK_STYLE = "smde-p"  # 우리 문단 스타일의 머리 — 뒤는 차례 수. 문서의 스타일 id와 이름은 사본에 없다
# 글자 스타일의 머리 — 탭 하나. 뒤에 그 문단의 탭 자리를 적는다: smde-tab-<기본 간격>-<자리><맞춤 l · c · r · d><채움 n · d · h · u · m>… (twip). 화면(frontend src/lib/original-tabs.ts)이
# 읽어 다음 자리까지 벌린다 — 그리개는 탭을 빈칸 하나로 그린다
TAB_STYLE = "smde-tab"
PAGE_WIDTH, PAGE_SIDE = 11906, 1440  # twip — 종이와 좌우 여백을 적지 않은 구역에서 Word가 쓰는 것(A4 · 2.54 cm)

_TAB_KINDS = {"left": "l", "start": "l", "num": "l", "center": "c", "right": "r", "end": "r", "decimal": "d"}
_TAB_LEADERS = {"dot": "d", "middleDot": "m", "hyphen": "h", "underscore": "u", "heavy": "u"}
_MAX_TAB, _MAX_TAB_STOPS, _TAB_INTERVAL = 31680, 20, 720  # twip — Word가 받는 가장 먼 탭 자리, 문단 하나에 적는 수, 설정에 없을 때의 기본 간격
_AUTO_GAP = 280  # twip — "자동" 문단 간격(웹에서 붙여 넣은 글)을 Word가 두는 만큼
_NO_LETTERS = frozenset({x.W_LAST_PAGE_BREAK, x.W_DRAWING, x.W_PICT, x.W_OBJECT, x.W_TXBX_CONTENT})  # 줄 높이를 정하지 않는 것


@dataclass(frozen=True)
class ParagraphShape:
    """문단 하나를 적기 전에 잰 것 — 크기는 반 pt."""

    look: ParagraphLook
    fonts: Mapping[str, str]  # 글꼴을 적지 않은 글의 글꼴
    size: int  # 문단에 적는 크기 — 줄 높이의 바닥
    has_own_size: bool  # 그 크기가 크기를 적지 않은 글의 크기와 다르다 — 그런 글(번호)에는 제 크기를 따로 적는다
    largest: int
    factor: float  # 글자 크기에 대한 한 줄의 높이


@dataclass(frozen=True)
class _Letters:
    size: int | None  # 적지 않았으면 None — 문단의 것을 물려받는다
    latin: str
    east: str


class ParagraphWriter:
    def __init__(self, sheet: StyleSheet, formats: FormatWriter, styles: Mapping[str, Style], settings: Element | None) -> None:
        self._sheet = sheet
        self._formats = formats
        self._styles = dict(styles)
        self._interval = min(max(read_number(settings.find(x.w("defaultTabStop")) if settings is not None else None, default=_TAB_INTERVAL), 1), _MAX_TAB)
        self._made: dict[bytes, tuple[str, Element]] = {}  # 지은 모양 → (스타일 이름, 그 w:pPr)

    def measure(self, element: Element, leaves: Sequence[Leaf], look: Look) -> ParagraphShape:
        """서식을 겹치고 글자를 잰다 — look은 그 칸에 표 스타일이 주는 것. 글이 없으면 문단 기호의 크기로(빈 줄도 그만큼 높다)."""
        p_pr = element.find(x.W_PPR)
        dressed = self._sheet.read_paragraph(p_pr, look)
        fonts = {x.w("ascii"): WORD_FONT, **(dressed.run[x.W_RFONTS].attrib if x.W_RFONTS in dressed.run else {})}
        runs: dict[int, _Letters] = {}
        pieces: list[tuple[str, _Letters]] = []
        for leaf in leaves:
            if leaf.run is None or leaf.fmt.hidden or leaf.element.tag in _NO_LETTERS:
                continue
            if id(leaf.run) not in runs:
                runs[id(leaf.run)] = self._read_letters(leaf.run.find(x.W_RPR), fonts)
            pieces.append(((leaf.element.text or "") if leaf.element.tag == x.W_T else "", runs[id(leaf.run)]))
        if not pieces:
            pieces = [("", self._read_letters(p_pr.find(x.W_RPR) if p_pr is not None else None, fonts))]
        base = read_number(dressed.run.get(W_SZ), default=WORD_SIZE)
        sizes = [letters.size or base for _, letters in pieces]
        size = base if any(letters.size is None for _, letters in pieces) else min(sizes)
        factor = measure_factor((text, letters.latin, letters.east) for text, letters in pieces)
        return ParagraphShape(dressed, fonts, size, size != base, max(sizes), factor)

    def read_gaps(self, shape: ParagraphShape, element: Element, beside: Sequence[Element | None]) -> tuple[int, int]:
        """문단의 위아래 간격(twip) — beside는 앞뒤의 덩이. "같은 스타일끼리는 띄우지 않기"(목록 단락)를 켰으면 그쪽은 0."""
        props = shape.look.props
        spacing, is_close = props.get(W_SPACING), x.is_on(props.get(x.w("contextualSpacing")))
        above, below = (
            0 if is_close and other is not None and other.tag == x.W_P and _read_style(other) == _read_style(element)
            else _AUTO_GAP if spacing is not None and spacing.get(x.w(f"{name}Autospacing")) in ("1", "true", "on")
            else max(read_number(spacing, name), 0)
            for name, other in zip(("before", "after"), beside, strict=True)
        )  # fmt: skip
        return above, below

    def name_look(self, shape: ParagraphShape, gaps: tuple[int, int], *, list_indent: Mapping[str, str], grid: Element | None) -> str:
        """이 문단의 모양을 담은 스타일의 이름 — list_indent는 목록이 주던 들여쓰기, grid는 줄을 맞출 눈금을 가진 구역(맞추지 않으면 None).

        허용 목록에 없어 빠지는 것: 번호(글로 적었다) · 앞에서 쪽 나누기(부르는 쪽이 적는다) · 떠 있는 틀(그리개가 흐름에서 빼 다른 글을 덮는다)."""
        props, run = shape.look.props, shape.look.run
        line = write_line(props.get(W_SPACING), size=shape.largest / 2, factor=shape.factor, pitch=_read_pitch(grid, props.get(x.w("snapToGrid"))))
        indent = self._merge_indent(shape, list_indent)
        source = Element(x.W_PPR)
        source.extend(item for tag, item in run.items() if tag in INHERITED and tag not in (W_SZ, x.W_RFONTS))
        source.extend([Element(W_SZ, {x.W_VAL: str(shape.size)}), Element(x.W_RFONTS, dict(shape.fonts))])
        source.extend(item for tag, item in props.items() if tag not in (W_SPACING, x.W_IND))
        source.append(Element(W_SPACING, {x.w("before"): str(gaps[0]), x.w("after"): str(gaps[1]), **line}))
        source.extend([Element(x.W_IND, indent)] if indent else [])
        made = self._formats.copy(source)
        assert made is not None  # noqa: S101 -- 간격과 크기는 늘 우리가 적은 수다
        return self._made.setdefault(format_xml(made), (f"{LOOK_STYLE}{len(self._made) + 1}", made))[0]

    def name_tab(self, shape: ParagraphShape, leaves: Sequence[Leaf], *, list_indent: Mapping[str, str], section: Element | None) -> str:
        """이 문단의 탭 자리를 담은 글자 스타일의 이름 — 내어쓰기한 문단은 본문이 시작하는 자리도 탭 자리다(Word)."""
        indent = self._merge_indent(shape, list_indent)
        stops: dict[int, str] = {}
        for tab in shape.look.props.get(x.W_TABS, ()):
            kind = _TAB_KINDS.get(tab.get(x.W_VAL, ""))
            if kind is not None:
                stops[read_number(tab, "pos")] = kind + _TAB_LEADERS.get(tab.get(x.W_LEADER, ""), "n")
        if x.parse_int(indent.get(x.w("hanging"))) > 0:
            stops.setdefault(x.parse_int(indent.get(x.w("left")) or indent.get(x.w("start"))), "ln")
        if any(leaf.element.tag == x.W_PTAB for leaf in leaves):  # 여백에 맞춘 탭(머리말의 가운데 · 오른쪽)
            size, margins = (section.find(tag) if section is not None else None for tag in (x.W_PG_SZ, x.W_PG_MAR))
            room = read_number(size, "w", PAGE_WIDTH) - sum(read_number(margins, side, PAGE_SIDE) for side in ("left", "right"))
            stops |= {room // 2: "cn", room: "rn"}
        kept = sorted((at, kind) for at, kind in stops.items() if 0 < at <= _MAX_TAB)[:_MAX_TAB_STOPS]
        return "-".join([TAB_STYLE, str(self._interval), *(f"{at}{kind}" for at, kind in kept)])

    def write_styles(self) -> Element:
        """지은 모양들 — 사본의 스타일 부분(w:styles)은 이것뿐이다."""
        root = Element(x.w("styles"))
        for name, look in self._made.values():
            style = Element(x.W_STYLE, {x.W_TYPE: "paragraph", x.W_STYLE_ID: name})
            style.append(look)
            root.append(style)
        return root

    def _merge_indent(self, shape: ParagraphShape, list_indent: Mapping[str, str]) -> dict[str, str]:
        own = shape.look.props.get(x.W_IND)
        return merge_indents([list_indent, *([own.attrib] if own is not None else [])])

    def _read_letters(self, rpr: Element | None, fonts: Mapping[str, str]) -> _Letters:
        found = self._sheet.merge_letters(list_format_layers(rpr, self._styles))
        named = {**fonts, **(found[x.W_RFONTS].attrib if x.W_RFONTS in found else {})}
        latin = named[x.w("ascii")]
        return _Letters(read_number(found.get(W_SZ)) or None, latin, named.get(x.w("eastAsia"), latin))


def _read_style(paragraph: Element) -> str | None:
    style = paragraph.find(f"{x.W_PPR}/{x.W_PSTYLE}")
    return style.get(x.W_VAL) if style is not None else None


def _read_pitch(section: Element | None, snap: Element | None) -> float:
    """글의 줄을 맞추는 문서 눈금의 간격(pt) — 구역이 눈금을 켰고 문단이 끄지 않았을 때만, 아니면 0."""
    grid = section.find(x.w("docGrid")) if section is not None else None
    is_used = grid is not None and grid.get(x.W_TYPE) in ("lines", "linesAndChars", "snapToChars") and (snap is None or x.is_on(snap))
    return read_number(grid, "linePitch") / 20 if is_used else 0
