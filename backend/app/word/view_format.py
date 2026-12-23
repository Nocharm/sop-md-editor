"""보기용 사본의 서식 — 허용한 요소 · 속성 · 값만 새 요소로 옮겨 적는다(5단계 W7).

그리개(docx-preview)는 이름공간을 보지 않고 요소의 이름만 보며, 색과 글꼴을 CSS 글에 그대로 끼워 넣는다. 받은 요소를 그대로 넘기면 서식 자리에 숨긴 것(altChunk · pict …)이
함께 가고, 값 하나로 규칙을 닫고 딴 규칙을 열 수 있다. 그래서 RULES에 있는 것만 새로 짓고 나머지는 버린다 — 여기 오는 것은 서식뿐이라 버려도 글은 잃지 않는다.
RULES에는 그리개가 쓰는 서식만 있다. 더하려면 그리개가 그 값을 어디에 끼우는지 먼저 보고, 값은 되도록 낱말 목록이나 수로 묶는다.

스타일은 넘기지 않는다 — 스타일이 겹친 결과를 view_cascade가 풀어, 문단 · 칸 · run마다 제 값을 직접 적는다. 글자 서식은 둘로 나눠 적는다: 문단 스타일까지의 것은 문단에(그 안의 글이
CSS로 물려받는다), 글자 스타일과 직접 준 것은 run마다 하나로 합쳐서(write_run). 첨자 · 취소선은 읽기 층의 판정(RunFormat)을 따른다 — 10⁶이 106으로 보이면 맞는 원문을 틀리게 고치게 된다.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.numbering import Style, list_format_layers
from app.word.reader import RunFormat
from app.word.view_cascade import Properties, ThemeFonts

DOTS_STYLE = "smde-dots"  # 글자 스타일 — 강조점이 찍힌 글. 그리개가 모르는 서식이라 화면이 찍는다(view_copy의 이름들과 함께 계약 문서에)

Kind = re.Pattern[str] | frozenset[str]  # 값의 꼴 — 통째로 맞아야 하는 정규식이거나 아는 낱말들


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


NUMBER = re.compile(r"-?[0-9]{1,9}(?:\.[0-9]{1,6})?(?:pt|%)?")
COLOR = re.compile(r"auto|[0-9A-Fa-f]{6}")
FONT = re.compile(r"\w[\w .,+&-]{0,63}")  # 글자 · 수 · 빈칸과 이름에 흔한 부호만 — CSS를 가르는 글자({ } ( ) ; : @ \\ < > " ' /)는 없다
SWITCH = _words("0 1 true false on off")
_THEME_COLORS = _words(
    "dark1 light1 dark2 light2 accent1 accent2 accent3 accent4 accent5 accent6 hyperlink followedHyperlink none background1 text1 background2 text2",
)
_HIGHLIGHTS: Mapping[str, str] = {  # 형광펜의 이름 → 색 — 그리개는 이름을 CSS에 그대로 적어 darkYellow처럼 CSS에 없는 것은 사라진다
    "black": "000000", "blue": "0000FF", "cyan": "00FFFF", "green": "00FF00", "magenta": "FF00FF", "red": "FF0000", "yellow": "FFFF00", "white": "FFFFFF",
    "darkBlue": "000080", "darkCyan": "008080", "darkGreen": "008000", "darkMagenta": "800080", "darkRed": "800000", "darkYellow": "808000", "darkGray": "808080", "lightGray": "C0C0C0",
}
_PATTERNS = re.compile(r"clear|nil|solid|pct[0-9]{1,2}|(?:thin)?(?:Horz|Vert|ReverseDiag|Diag|horz|vert|reverseDiag|diag)(?:Stripe|Cross)")
_UNDERLINES = _words(
    "none single words double thick dotted dottedHeavy dash dashedHeavy dashLong dashLongHeavy dotDash dashDotHeavy dotDotDash dashDotDotHeavy wave wavyHeavy wavyDouble",
)
_BORDER_LINES = _words(
    "none nil single thick double dotted dashed dashSmallGap dotDash dotDotDash triple thinThickSmallGap thickThinSmallGap thinThickThinSmallGap thinThickMediumGap thickThinMediumGap"
    " thinThickThinMediumGap thinThickLargeGap thickThinLargeGap thinThickThinLargeGap wave doubleWave dashDotStroked threeDEmboss threeDEngrave outset inset",
)


@dataclass(frozen=True)
class Rule:
    """옮겨 적을 요소 하나 — 속성마다 값의 꼴, 안에 둘 수 있는 요소."""

    attributes: Mapping[str, Kind] = field(default_factory=dict)
    children: Mapping[str, "Rule"] = field(default_factory=dict)
    tag: str = ""  # 있으면 이 이름으로 적는다
    convert: Callable[[dict[str, str]], dict[str, str]] | None = None  # 꼴이 맞는 값들 → 적을 값들


def _rule(
    tag: str = "", children: Mapping[str, Rule] | None = None, convert: Callable[[dict[str, str]], dict[str, str]] | None = None, **attributes: Kind
) -> Rule:
    """w: 이름공간의 규칙 — 속성 이름은 이름공간 없이 적는다."""
    return Rule({x.w(name): kind for name, kind in attributes.items()}, children or {}, tag, convert)


def _mix_shade(values: dict[str, str]) -> dict[str, str]:
    """음영을 고른 색 하나로 — 그리개는 fill만 칠한다. solid는 color로만, pct25는 color 25 %를 fill 위에 뿌린 것이고 줄무늬는 절반(가는 것은 넷에 하나)으로 본다."""
    pattern, fill, color = (values.get(x.w(name), default) for name, default in (("val", "clear"), ("fill", "auto"), ("color", "auto")))
    if pattern in ("clear", "nil"):
        return {x.w("fill"): "auto" if pattern == "nil" else fill}
    share = 100 if pattern == "solid" else int(pattern[3:]) if pattern.startswith("pct") else 25 if pattern.startswith("thin") else 50
    ink, paper = "000000" if color == "auto" else color, "FFFFFF" if fill == "auto" else fill
    mixed = (round((int(ink[at : at + 2], 16) * share + int(paper[at : at + 2], 16) * (100 - share)) / 100) for at in (0, 2, 4))
    return {x.w("fill"): "".join(f"{value:02X}" for value in mixed)}


def _group(**children: Rule) -> dict[str, Rule]:
    return {x.w(name): rule for name, rule in children.items()}


_ON = _rule(val=SWITCH)
_COUNT = _rule(val=NUMBER)
_LENGTH = _rule(w=NUMBER, type=_words("auto dxa nil pct"))
_LINE = _rule(val=_BORDER_LINES, sz=NUMBER, color=COLOR, themeColor=_THEME_COLORS)
_BORDERS = _rule(children=_group(top=_LINE, left=_LINE, bottom=_LINE, right=_LINE))
_MARGINS = _rule(children=_group(top=_LENGTH, left=_LENGTH, bottom=_LENGTH, right=_LENGTH))
_SHADE = _rule(val=_PATTERNS, fill=COLOR, color=COLOR, convert=_mix_shade)
_INDENT = _rule(**dict.fromkeys(("left", "start", "right", "end", "hanging", "firstLine"), NUMBER))
_COLOR = _rule(val=COLOR, themeColor=_THEME_COLORS)

_INHERITED = _group(rFonts=_rule(ascii=FONT, eastAsia=FONT), b=_ON, i=_ON, caps=_ON, smallCaps=_ON, color=_COLOR, sz=_COUNT)  # 문단에 적으면 그 안의 글이 물려받는 것
INHERITED = frozenset(_INHERITED)
RUN_RULES = {**_INHERITED, **_group(u=_rule(val=_UNDERLINES, color=COLOR), shd=_SHADE, bdr=_LINE, rtl=_ON)}
_HIGHLIGHT = _rule(x.w("shd"), val=frozenset(_HIGHLIGHTS), convert=lambda values: {x.w("fill"): _HIGHLIGHTS[values[x.W_VAL]]})
_PARAGRAPH = _rule(children={**_INHERITED, **_group(
    jc=_rule(val=_words("left start center right end both")), textAlignment=_rule(val=_words("auto baseline top center bottom")), ind=_INDENT,
    spacing=_rule(before=NUMBER, after=NUMBER, line=NUMBER, lineRule=_words("auto exact")), shd=_SHADE, pBdr=_BORDERS, bidi=_ON, wordWrap=_ON,
)})
_TABLE = _rule(children=_group(
    tblW=_LENGTH, jc=_rule(val=_words("left start center right end")), ind=_INDENT, tblLayout=_rule(val=_words("fixed")), tblCellSpacing=_LENGTH, tblCellMar=_MARGINS,
))
_ROW = _rule(children=_group(trHeight=_rule(val=NUMBER, hRule=_words("auto exact atLeast")), gridBefore=_COUNT, gridAfter=_COUNT, tblCellSpacing=_LENGTH))
_CELL = _rule(children=_group(
    tcW=_LENGTH, gridSpan=_COUNT, vMerge=_rule(val=_words("restart continue")), tcBorders=_BORDERS, shd=_SHADE, tcMar=_MARGINS, vAlign=_rule(val=_words("top center bottom")),
    textDirection=_rule(val=_words("btLr lrTb tbRl")),
))


def _a(name: str) -> str:
    return f"{{{x.A_NS}}}{name}"


_HEX = re.compile(r"[0-9A-Fa-f]{6}")
_THEME_SLOT = Rule(children={_a("srgbClr"): Rule({"val": _HEX}), _a("sysClr"): Rule({"lastClr": _HEX})})
_THEME_SLOTS = "dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink".split()
_THEME = Rule(children={_a("themeElements"): Rule(children={_a("clrScheme"): Rule(children={_a(slot): _THEME_SLOT for slot in _THEME_SLOTS})})})  # 색만 — 글꼴은 이름으로 풀어 적는다

RULES: Mapping[str, Rule] = {  # 통째로 옮길 수 있는 서식 — 부르는 쪽은 이 이름으로만 부른다
    x.W_PPR: _PARAGRAPH, x.W_TBL_PR: _TABLE, x.W_TR_PR: _ROW, x.W_TC_PR: _CELL,
    x.W_TBL_GRID: _rule(children={x.W_GRID_COL: _rule(w=NUMBER)}),
    x.W_TYPE: _rule(val=_words("continuous nextPage nextColumn evenPage oddPage")), x.W_PG_SZ: _rule(w=NUMBER, h=NUMBER, orient=_words("portrait landscape")),
    x.W_PG_MAR: _rule(**dict.fromkeys(("top", "right", "bottom", "left", "header", "footer", "gutter"), NUMBER)),
    x.W_COLS: _rule(num=NUMBER, space=NUMBER, sep=SWITCH, equalWidth=SWITCH, children=_group(col=_rule(w=NUMBER, space=NUMBER))), x.W_TITLE_PG: _ON,
    _a("theme"): _THEME, x.A_SRC_RECT: Rule(dict.fromkeys("ltrb", NUMBER)),
}


def write_script(vert: str, *, is_struck: bool) -> list[Element]:
    """첨자와 취소선 — 늘 서식의 맨 끝에. 그리개는 밑줄과 취소선을 한 칸(text-decoration)에 적어 뒤의 것이 이긴다: 밑줄이 이기면 지운 글이 산 글로 보인다."""
    script = [Element(x.W_VERT_ALIGN, {x.W_VAL: "superscript" if vert == "sup" else "subscript"})] if vert else []
    return [*script, *([Element(x.W_STRIKE)] if is_struck else [])]


_NOT_INHERITED = frozenset({x.W_U, x.w("shd"), x.w("bdr"), x.W_HIGHLIGHT, x.w("em")})  # CSS가 물려주지 않거나(바탕 · 테두리) 물려받은 글이 끌 수 없는 것(밑줄) — 문단의 것도 run마다 적는다


class FormatWriter:
    """문서 하나의 서식을 옮겨 적는다."""

    def __init__(self, styles: Mapping[str, Style], fonts: ThemeFonts | None = None) -> None:
        self._styles = dict(styles)
        self._fonts = fonts or ThemeFonts()

    def write_run(
        self, rpr: Element | None, fmt: RunFormat, *, base: Properties | None = None, has_own_size: bool = False, over: Element | None = None, mark: str = "", drops_font: bool = False,
    ) -> Element | None:
        """run의 서식 — 글자 스타일부터 직접 준 것까지(그 위에 over — 번호 글자의 것) 한 벌로. base는 문단이 물려주는 서식(그 가운데 CSS가 물려주지 못하는 것만 여기 적는다. has_own_size면
        문단이 딴 크기를 적었으니 크기도), mark는 화면이 아는 우리 글자 스타일, drops_font면 글꼴을 적지 않는다(기호 글꼴의 글자를 유니코드로 옮겨 적은 글)."""
        found = {tag: element for tag, element in (base or {}).items() if tag in _NOT_INHERITED or has_own_size and tag == x.w("sz")}
        for layer in [*list_format_layers(rpr, self._styles), *([over] if over is not None else [])]:
            for child in layer:
                if child.tag == x.W_RFONTS:  # 글꼴은 글자 갈래마다 따로 적는다 — 한글 글꼴만 바꾼 run에도 스타일의 영문 글꼴이 남는다
                    known, fonts = found.get(child.tag), self._fonts.resolve(child)
                    found[child.tag] = Element(child.tag, {**(known.attrib if known is not None else {}), **fonts.attrib})
                else:
                    found[child.tag] = child
        light, dots = found.get(x.W_HIGHLIGHT), found.get(x.w("em"))
        has_light = light is not None and light.get(x.W_VAL) in _HIGHLIGHTS
        rules = {**RUN_RULES, **({x.W_HIGHLIGHT: _HIGHLIGHT} if has_light else {})}
        # 형광펜은 음영 위에 칠한다. 올려 써서 첨자로 만든 글은 이미 작게 적혀 있어, 그 크기까지 적으면 그리개가 한 번 더 줄인다
        skipped = {*([x.w("shd")] if has_light else []), *([x.W_RFONTS] if drops_font else []), *([x.w("sz")] if fmt.vert and x.W_POSITION in found else [])}
        own_mark = mark or (DOTS_STYLE if dots is not None and dots.get(x.W_VAL) != "none" else "")
        parts = [Element(x.W_RSTYLE, {x.W_VAL: own_mark})] if own_mark else []
        if not fmt.is_struck and (x.W_STRIKE in found or x.W_DSTRIKE in found):
            parts.append(Element(x.W_STRIKE, {x.W_VAL: "0"}))  # 문단 스타일의 취소선을 끈 run — 밑줄보다 앞이라야 밑줄은 남는다
        parts.extend(made for tag, rule in rules.items() if tag in found and tag not in skipped and (made := self._write(found[tag], rule)) is not None)
        parts.extend(write_script(fmt.vert, is_struck=fmt.is_struck))
        if not parts:
            return None
        made_format = Element(x.W_RPR)
        made_format.extend(parts)
        return made_format

    def copy(self, element: Element) -> Element | None:
        """RULES에 있는 서식 하나를 새로 — 없는 이름이거나 값이 모두 틀렸으면 None."""
        rule = RULES.get(element.tag)
        return self._write(element, rule) if rule is not None else None

    def pick(self, parent: Element | None, *tags: str) -> list[Element]:
        """parent의 자식 서식 가운데 있는 것만, tags의 차례로."""
        found = (parent.find(tag) for tag in tags) if parent is not None else ()
        return [made for element in found if element is not None and (made := self.copy(element)) is not None]

    def _write(self, element: Element, rule: Rule) -> Element | None:
        values = {name: value for name, kind in rule.attributes.items() if (value := self._fit(element.get(name), kind)) is not None}
        if not values and any(name in element.attrib for name in rule.attributes):
            return None  # 값이 있었는데 모두 틀렸다 — 빈 요소를 두면 "켬"으로 읽힌다
        made = Element(rule.tag or element.tag, rule.convert(values) if rule.convert is not None else values)
        for child in element:
            inner = rule.children.get(child.tag)
            if inner is not None and (part := self._write(child, inner)) is not None:
                made.append(part)
        return made

    def _fit(self, value: str | None, kind: Kind) -> str | None:
        if value is None:
            return None
        is_fit = kind.fullmatch(value) is not None if isinstance(kind, re.Pattern) else value in kind
        return value if is_fit else None
