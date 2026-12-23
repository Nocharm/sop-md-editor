"""보기용 사본 — 올린 docx를 화면의 그리개(docx-preview)가 빠짐없이 그릴 수 있는 꼴로 다시 쓴다(5단계 W7, D67).

그리개는 자동 번호를 Word와 다르게 세고, 도형 · 글상자 · 내용 컨트롤이 감싼 칸 · 한 run에 든 필드 · 줄 안 바꿈 하이픈을 말없이 빠뜨린다. 원래 문서를 옆에 두고 견주는 화면이라
빠진 글은 "원래 없던 글"로, 다르게 보이는 글은 "잘못 들어온 글"로 읽힌다. 그래서 받은 XML을 고쳐 쓰지 않고, 읽기 층이 보인다고 본 조각(reader.Leaf)만으로 문단과 표를 새로 짠다.
**받은 요소는 하나도 그대로 넣지 않는다** — 그리개는 이름공간을 보지 않고 이름만 보며 값을 CSS에 그대로 끼운다. 글은 새 요소에, 서식은 view_format의 허용 목록으로, 수식은 view_math로 옮겨 적는다.
- 자동 번호는 글로 적는다 — 읽기 층이 센 글자 그대로라 원문에 쓴 번호와 같은 값이다. 번호 정의는 넣지 않으니 그리개가 따로 셀 길이 없다.
- 본문의 문단마다 책갈피 p<Paragraph.index> — 블록이 온 문단(DraftSource.marks)과 같은 번호다. 문서에 있던 책갈피는 뺀다(이름이 겹칠 수 있다).
- 글상자의 글은 그 문단 바로 뒤의 표(BOX_STYLE)로, 그릴 수 없는 도형 · 차트는 안의 글과 사진만 든 표(SHAPE_STYLE)로 — 도형마다 한 줄이고 바탕색은 칸의 음영이다. 무엇인지는 화면이
  "Word에서 보기"로 적는다.
- 자르거나 돌린 그림은 자르기 전 그림을 그대로 두고 표시한다(ALTERED_STYLE) — 그리개는 모양만 바꾸고 자리는 그대로 둬 위아래 글을 덮고, 원문에 들어가는 것도 자르기 전 그림이다.
- 각주 번호도 글로 — 그리개는 쪽마다 1부터 다시 센다. 그리개가 찍는 번호는 화면이 감춘다(NOTE_STYLE).
- 모양은 Word가 겹친 결과를 칸마다, 문단은 우리가 지은 스타일로 적는다(S14) — 스타일의 테두리와 음영(view_cascade), 글꼴이 정한 줄 높이(view_lines). 문서의 스타일은 사본에 없다.
- 표도 Word가 쪽을 나눈 행에서 나누고 머리 행을 다시 적는다 — 그리개는 표 안의 쪽 나눔을 몰라, 표가 거의 다인 SOP가 종이 한 장으로 이어졌다.
- 탭은 화면이 벌린다 — 탭 자리를 글자 스타일의 이름(view_paragraph.TAB_STYLE)에 적어 보낸다. 번호와 글 사이도 탭이라 글이 들여쓰기 자리에서 가지런히 시작한다.
- 매크로 · 붙은 개체 · 바깥 그림 · 메모 · 글꼴 파일은 들어갈 길이 없다: 넣는 부분은 write가 적은 것뿐이고, 바깥 주소는 웹 링크(LINK_PREFIXES)만 남는다.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field, replace
from itertools import pairwise
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.drawing import A_EXT, A_GRAPHIC, A_OFF, A_XFRM, PIC_PIC, PIC_SP_PR
from app.word.numbering import ListLayout, format_number, list_format_layers, read_list_layout, read_para_style, starts_new_page
from app.word.package import find_targets, format_xml, open_package, parse_xml, read_entry, write_package
from app.word.reader import Leaf, read_base, read_format, read_sources, read_sym, read_symex
from app.word.text import LINK_PREFIXES, SYMBOL_FONTS, UNKNOWN_CHAR, map_symbols
from app.word.types import (
    TOO_DEEP,
    Break,
    DrawingRef,
    ImageRef,
    Paragraph,
    Run,
    ShapeDrawing,
    UnknownGraphic,
    WordLimits,
    WordRejected,
    is_turned,
)
from app.word.view_cascade import CellSpot, Look, Properties, StyleSheet, TableLook, read_grid, read_number, read_theme_fonts
from app.word.view_format import FONT, FormatWriter, write_script
from app.word.view_math import write_math
from app.word.view_paragraph import PAGE_SIDE, PAGE_WIDTH, ParagraphWriter

# 화면(frontend src/lib/original-render.ts)이 함께 아는 이름 — 바꾸면 그 파일과 docs/architecture/word-import-api.md "보기용 사본"을 같은 커밋에서
MARK_PREFIX = "p"  # 책갈피 이름의 머리 — 뒤는 Paragraph.index
BOX_STYLE = "smde-box"  # 표 스타일 — 글상자
SHAPE_STYLE = "smde-shape"  # 표 스타일 — 그리지 못한 도형 · 차트
HOST_STYLE = "smde-host"  # 문단 스타일 — 화면이 감추고 책갈피만 쓰는 문단: 상자만 든 것(그 상자 안 맨 앞에 둔다 — 빈 줄이 하나 더 보이지 않게)과 줄째 숨긴 것
NOTE_STYLE = "smde-note"  # 글자 스타일 — 그리개가 쪽마다 새로 센 각주 번호. 화면이 감춘다(맞는 번호는 바로 앞에 글로 있다)
ALTERED_STYLE = "smde-altered"  # 글자 스타일 — Word에서 자르거나 돌린 그림. 화면이 그 말을 적는다. 강조점(view_format.DOTS_STYLE)도 화면이 찍는다
IMAGE_TYPES: Mapping[str, str] = {  # 그림의 종류(머리 바이트로 가른 것) → 사본에 적는 형식. 화면은 이 형식을 보고 그릴 수 있는지 안다
    "png": "image/png", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "emf": "image/x-emf", "wmf": "image/x-wmf",
}
NO_IMAGE = "none.bin"  # 쓸 수 없는 그림(TIFF · 바깥에 연결된 것 · 파일이 없는 것)의 자리 — 그림 형식이 아니라 화면이 "Word에서 보기" 상자로 바꾼다
NO_IMAGE_SIZE = (1_440_000, 720_000)  # 크기를 모르는 그림 자리의 폭 · 높이(EMU, 4 × 2 cm)
MAX_WHOLE_HEIGHT = 2  # 자르기 전 그림이 놓인 높이의 몇 배까지 커지나 — 긴 화면 갈무리의 한 토막만 쓴 문서에서 그림이 여러 쪽을 차지하지 않게
PAGE_MARK = "#"  # 머리말 · 꼬리말의 쪽 번호 자리 — 파일에는 마지막에 저장한 쪽의 수 하나뿐이라 모든 쪽이 "1"로 보인다

_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml."
_BLIP_FILL = f"{{{x.PIC_NS}}}blipFill"
_THEME_ELEMENTS = f"{{{x.A_NS}}}themeElements"
_SOLID_FILL, _RGB_COLOR = f"{{{x.A_NS}}}solidFill", f"{{{x.A_NS}}}srgbClr"
_HEX_RE = re.compile(r"[0-9A-Fa-f]{6}")
_VML_COLOR_RE = re.compile(r"#([0-9A-Fa-f]{6})(?![0-9A-Fa-f])")  # fillcolor="#1f497d [3215]"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_NOT_XML_RE = re.compile(f"[{chr(0)}-{chr(8)}{chr(0xB)}{chr(0xC)}{chr(0xE)}-{chr(0x1F)}{chr(0xFFFE)}{chr(0xFFFF)}]")  # 글자 코드로만 적힌 기호가 XML에 못 쓰는 글자일 수 있다 — 하나만 섞여도 문서 전체가 그려지지 않는다
_NOTE_FORMATS = {"footnote": "decimal", "endnote": "lowerRoman"}  # Word의 기본 번호 꼴 — 문서가 고른 것이 있으면 그것(_NoteRule)
_CUSTOM_MARK = x.w("customMarkFollows")  # 번호 대신 사람이 친 글(*)이 뒤따르는 각주 — 번호를 세지 않는다
_FONT_NAMES = {key: name.title() for name, key in SYMBOL_FONTS.items()}  # reader의 기호 글꼴 열쇠 → 글꼴 이름
_PAGE_SIZE = {x.W_W: str(PAGE_WIDTH), x.w("h"): "16838"}  # twip — 종이를 적지 않은 문서에서 Word가 쓰는 A4. 없으면 그리개가 종이 없이 그린다
_PAGE_MARGINS = {**{x.w(side): str(PAGE_SIDE) for side in ("top", "right", "bottom", "left")}, x.w("header"): "851", x.w("footer"): "992"}
_SECTION_TAGS = (x.W_TYPE, x.W_PG_SZ, x.W_PG_MAR, x.W_COLS, x.W_TITLE_PG)
_BLANK = "blank "  # 비운 머리말 · 꼬리말의 이름(뒤에 header · footer) — 부분 이름과 겹치지 않는다
_NEW_LAYOUT = 15  # 이 호환 모드(Word 2013)부터 표의 왼쪽 변을 글의 왼쪽 끝에 맞춘다 — 그 앞은 칸 안의 글을 맞춘다
_REFERENCES = (x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE)
# 덩이가 놓이는 자리 — 책갈피는 본문에만, 쪽 나눔은 본문 바로 아래에만 둔다(그리개가 칸 안의 쪽 나눔을 모른다)
_BODY, _INNER, _MARGIN = "body", "inner", "margin"  # 본문 바로 아래 | 본문의 칸 · 상자 안 | 머리말 · 꼬리말 · 각주


def build_view_copy(data: bytes, limits: WordLimits | None = None, *, is_plain: bool = False) -> bytes:
    """docx 바이트 → 보기용 docx 바이트. 받지 않는 파일은 WordRejected. is_plain은 화면이 그리다 멈췄을 때의 둘째 길 — 수식은 글로, 스타일 · 테마 없이 글 · 표 · 그림만."""
    limits = limits or WordLimits()
    try:
        return _ViewWriter(data, limits, is_plain=is_plain).write()
    except RecursionError as error:
        raise WordRejected(TOO_DEEP, "recursion") from error


def _make(tag: str, attributes: Mapping[str, str] | None = None, children: Iterable[Element] = ()) -> Element:
    element = Element(tag, dict(attributes or {}))
    element.extend(children)
    return element


def _make_text(text: str) -> Element:
    element = Element(x.W_T, {_XML_SPACE: "preserve"})
    element.text = _NOT_XML_RE.sub(UNKNOWN_CHAR, text)
    return element


def _make_symbol(font: str, code: int) -> Element:
    return _make(x.W_SYM, {x.W_FONT: font, x.W_CHAR: f"{code:04X}"})


def _write_text(text: str, font: str) -> list[Element]:
    """글 — 기호 글꼴(font)의 글자는 그 글꼴로 그려지지 않으면 딴 글로 읽힌다(Symbol의 "5 mm"는 5 μm다). Symbol은 뜻이 같은 유니코드가 정해져 있어 그것으로,
    나머지는 사설 영역 코드로 — 글꼴이 없는 컴퓨터에서 틀린 글자 대신 빈 네모가 된다."""
    if not font:
        return [_make_text(text)]
    out: list[Element] = []
    plain = ""
    for char in text:
        shown, unknown = map_symbols(char, font)
        if shown == char or font == "symbol" and not unknown:
            plain += shown
            continue
        out.extend([_make_text(plain)] if plain else [])
        plain, code = "", ord(char)
        out.append(_make_symbol(_FONT_NAMES[font], code + 0xF000 if code <= 0xFF else code))
    return [*out, _make_text(plain)] if plain else out


@dataclass
class _Frame:
    """상자의 한 칸 — 글상자나 도형 하나의 안과 바탕색(여섯 자리, 없거나 모르면 "")."""

    blocks: list[Element]
    fill: str = ""


@dataclass
class _Line:
    """새로 짜는 문단 하나의 내용."""

    formats: FormatWriter
    base: Properties = field(default_factory=dict)  # 문단이 그 글에 물려주는 서식
    has_own_size: bool = False  # 문단에 적는 크기가 물려줄 크기와 다르다 — 크기를 적지 않은 글에는 물려줄 크기를 적는다
    tab: str = ""  # 이 문단의 탭에 줄 글자 스타일
    parts: list[Element] = field(default_factory=list)  # w:r · w:hyperlink · m:oMath
    boxes: list[tuple[str, list[_Frame]]] = field(default_factory=list)  # 문단 뒤에 놓을 상자 — (표 스타일, 칸들)
    breaks: list[tuple[int, bool]] = field(default_factory=list)  # 쪽 나눔 — (앞에 놓인 parts의 수, 사람이 넣은 것인가)
    starts_page: bool = False
    is_flowed: bool = False  # 쪽을 넘긴 것이 사람이 아니다 — Word는 그런 쪽의 맨 위에서 문단 앞 간격을 두지 않는다
    ends_page: bool = False
    is_in_page_field: bool = False  # 바로 앞에 쪽 번호 자리를 적었다 — 값이 여러 조각이어도 한 번만
    _run: Element | None = None
    _source: tuple[int, str | None, str] | None = None  # _run이 온 (원래 w:r, 링크, 우리 글자 스타일)

    def add(self, child: Element, leaf: Leaf, *, link_id: str | None = None, mark: str = "") -> None:
        """조각을 원래 run의 서식으로 — 같은 run · 같은 링크가 이어지면 한 w:r에 담는다."""
        source = (id(leaf.run), leaf.href, mark)
        if self._run is None or self._source != source:
            own = leaf.run.find(x.W_RPR) if leaf.run is not None else None
            rpr = self.formats.write_run(own, leaf.fmt, base=self.base, has_own_size=self.has_own_size, mark=mark, drops_font=bool(leaf.fmt.font))
            self._run, self._source = _make(x.W_R, children=[rpr] if rpr is not None else []), source
            self.parts.append(_make(x.W_HYPERLINK, {x.R_ID: link_id}, [self._run]) if link_id else self._run)
        self._run.append(child)

    def add_part(self, part: Element) -> None:
        """run 밖에 홀로 서는 것(수식 · 감추는 각주 표시) — 뒤에 오는 글은 새 run이다."""
        self.parts.append(part)
        self._run = None

    def add_box(self, style: str, frames: list[_Frame]) -> None:
        """낱개로 이어 띄운 도형들은 한 그림이다 — 앞의 상자에 잇는다."""
        if self.boxes and self.boxes[-1][0] == style == SHAPE_STYLE:
            self.boxes[-1][1].extend(frames)
        else:
            self.boxes.append((style, frames))

    def add_page_break(self, *, is_hard: bool) -> None:
        self.breaks.append((len(self.parts), is_hard))
        self._run = None

    def settle_breaks(self) -> None:
        """쪽 나눔을 그리개가 아는 자리로 — 내용 앞의 것은 문단의 성질(starts_page)로 바꾼다. 그대로 두면 그리개가 책갈피만 앞 쪽에 남기고 글을 넘긴다.
        글 가운데의 것은 첫째만 그 자리에(그리개가 하나만 본다), 쪽만 나눈 문단은 그 문단에서 쪽이 끝난다."""
        at = next((at for at, _ in self.breaks if at), None)
        if not (self.parts or self.boxes) and any(is_hard for _, is_hard in self.breaks):
            at = 0
        starts = [is_hard for spot, is_hard in self.breaks if spot == 0]
        self.starts_page, self.is_flowed = at != 0 and bool(starts), not any(starts)
        if at == len(self.parts):
            self.end_page()
        elif at is not None:
            self.parts.insert(at, _write_page_break())

    def end_page(self) -> None:
        self.parts.append(_write_page_break())
        self.ends_page = True


@dataclass(frozen=True)
class _Weight:
    """요소와 글자의 수."""

    elements: int
    chars: int

    def add(self, other: "_Weight") -> "_Weight":
        return _Weight(self.elements + other.elements, self.chars + other.chars)

    def fits(self, limit: "_Weight") -> bool:
        return self.elements <= limit.elements and self.chars <= limit.chars


@dataclass
class _Spare:
    """나눈 표에 다시 적는 것(표의 틀 · 머리 행)에 남은 몫 — 표를 나눌 자리는 파일이 정하니, 세지 않으면 큰 머리 행과 수만 번의 쪽 나눔을 함께 담은 작은 파일이 사본을 제 몇백 배로 불린다.
    몫은 받은 문서와 합쳐 문서 하나의 한도(WordLimits)까지다. 떨어지면 머리 행 없이 나누고, 그것도 안 되면 그 뒤는 나누지 않는다 — 글은 빠지지 않는다."""

    left: _Weight

    def take(self, weight: _Weight) -> bool:
        if not weight.fits(self.left):
            return False
        self.left = _Weight(self.left.elements - weight.elements, self.left.chars - weight.chars)
        return True


_MAX_HEAD_ROWS, _MAX_HEADS = 5, _Weight(1_000, 2_000)  # 이보다 큰 머리 행은 되풀이하지 않는다 — 회사 양식의 머리는 많아야 세 줄이다


@dataclass(frozen=True)
class _NoteRule:
    """각주 번호를 매기는 법 — 구역이 적지 않은 것은 문서 설정을, 그것도 없으면 Word의 기본을 따른다."""

    fmt: str
    start: int = 1
    restart: str = ""  # eachSect · eachPage면 그때마다 처음부터

    def update(self, holder: Element | None, kind: str) -> "_NoteRule":
        """holder(w:sectPr · w:settings)가 적은 것만 바꾼 것."""
        props = holder.find(x.w(f"{kind}Pr")) if holder is not None else None
        if props is None:
            return self
        fmt, restart = (found.get(x.W_VAL, "") if (found := props.find(x.w(name))) is not None else own for name, own in (("numFmt", self.fmt), ("numRestart", self.restart)))
        return _NoteRule(fmt or self.fmt, x.read_int(props.find(x.w("numStart")), self.start), restart)


class _ViewWriter:
    def __init__(self, data: bytes, limits: WordLimits, *, is_plain: bool) -> None:
        self.data = data
        self.limits = limits
        self.is_plain = is_plain
        self.word = read_sources(data, limits)
        self.traces = {id(trace.element): trace for trace in self.word.paragraphs}
        self.images = {image.part: image for image in self.word.tree.images}
        self.theme, self.settings = self._read_part("theme"), self._read_part("settings")
        fonts = read_theme_fonts(self.theme)
        self.formats = FormatWriter(self.word.styles, fonts)
        self.sheet = StyleSheet(None if is_plain else self._read_part("styles"), fonts)
        self.paragraphs = ParagraphWriter(self.sheet, self.formats, self.word.styles, self.settings)
        self.notes = {(note.kind, note.note_id): element for note, element in self.word.notes}
        self.note_marks: dict[tuple[str, str], tuple[str, str]] = {}  # 가리킨 차례대로 — (사본의 id, 번호 글)
        self.note_rules = {kind: _NoteRule(fmt).update(self.settings, kind) for kind, fmt in _NOTE_FORMATS.items()}
        self.note_counts = dict.fromkeys(_NOTE_FORMATS, 0)  # 마지막으로 처음부터 센 뒤의 수
        modes = [item for item in self.settings.iter(x.w("compatSetting")) if item.get(x.W_NAME) == "compatibilityMode"] if self.settings is not None else []
        self.is_old_layout = read_number(modes[0] if modes else None) < _NEW_LAYOUT
        self.has_even_margins = self.settings is not None and x.is_on(self.settings.find(x.w("evenAndOddHeaders")))
        self.relations: dict[tuple[str, str], str] = {}  # (종류, 대상) → 관계 id
        self.files: dict[str, bytes] = {}  # 그림 파일
        self.margin_names: dict[str, str] = {}  # 구역이 쓰는 머리말 · 꼬리말의 원래 부분 이름 → 사본의 이름
        self.margins_shown: dict[tuple[str, str], str] = {}  # 지금 구역의 (머리말 · 꼬리말, 종류) → 원래 부분 이름
        self.sections = list(self.word.document.root.iter(x.W_SECT_PR))  # 문서 차례 — 구역의 서식은 그 구역 끝에 있다
        self.section_index = 0  # 지금 쓰는 구역
        self.last_of_page = _find_sections_before_a_page(self.sections)
        self.is_new_page = True  # 지금 쪽에 아직 아무것도 놓지 않았다
        self.spare = _Spare(_Weight(max(limits.max_xml_elements - sum(1 for _ in self.word.document.root.iter()), 0), limits.max_source_chars))

    def write(self) -> bytes:
        body = self.word.document.root.find(x.W_BODY)
        assert body is not None  # noqa: S101 -- read_sources가 이미 봤다
        blocks = self._write_blocks(body, _BODY)
        blocks.append(self._write_section(body.find(x.W_SECT_PR)))
        roots = {"document": _make(x.w("document"), children=[_make(x.W_BODY, children=blocks)])}
        for part in self.word.margins:
            if (name := self.margin_names.get(part.name)) is not None:
                roots[name] = _make(x.w("hdr" if name.startswith("header") else "ftr"), children=self._write_blocks(part.root, _MARGIN))
        for kind in _NOTE_FORMATS:
            notes = [self._write_note(key) for key in self.note_marks if key[0] == kind]
            if notes:
                roots[f"{kind}s"] = _make(x.w(f"{kind}s"), children=notes)
        roots["styles"] = self.paragraphs.write_styles()  # 머리말 · 각주의 문단까지 다 쓴 뒤에 — 모양이 모두 모였다
        for kind in ("header", "footer"):
            if (name := self.margin_names.get(_BLANK + kind)) is not None:
                roots[name] = _make(x.w("hdr" if kind == "header" else "ftr"), children=[_make(x.W_P)])
        if not self.is_plain and self.theme is not None and (theme := self.formats.copy(self.theme)) is not None and theme.find(_THEME_ELEMENTS) is not None:
            roots["theme"] = theme  # 테마 색을 이름으로 고른 글 · 칸이 본다. 그리개는 themeElements가 없으면 멈춘다
        if self.has_even_margins:
            roots["settings"] = _make(x.w("settings"), children=[_make(x.w("evenAndOddHeaders"))])  # 짝수 쪽 머리말을 따로 둔 문서 — 이것이 없으면 그리개가 홀수 쪽 것만 그린다
        for name in roots:
            if name not in ("document", *self.margin_names.values()):
                self._relate(name, f"{name}.xml")
        return write_package(self._list_entries(roots))

    # --- 꾸러미 ---

    def _list_entries(self, roots: Mapping[str, Element]) -> Iterable[tuple[str, bytes]]:
        yield "[Content_Types].xml", format_xml(_write_content_types(roots))
        yield x.ROOT_RELS_PART, format_xml(_write_relations([("officeDocument", x.DOCUMENT_PART, "rId1")]))
        for name, root in roots.items():
            relations = [(kind, target, rel_id) for (kind, target), rel_id in self.relations.items() if name == "document" or kind in ("image", "hyperlink")]
            yield f"word/{name}.xml", format_xml(root)
            yield f"word/_rels/{name}.xml.rels", format_xml(_write_relations(relations))
        yield from self.files.items()

    def _relate(self, kind: str, target: str) -> str:
        """관계 id — 그림과 링크의 것은 모든 부분이 한 벌을 같이 쓴다(화면이 그림을 이 id로 한 번만 읽어 나눠 쓴다)."""
        return self.relations.setdefault((kind, target), f"rId{len(self.relations) + 1}")

    def _read_part(self, kind: str) -> Element | None:
        """본문 곁의 부분(스타일 · 테마 · 설정) — 없으면 None. 테마와 설정은 읽기 층이 보지 않아 여기서 처음 읽는다: 깨졌으면 빼고 그린다."""
        names = find_targets(self.word.document.relationships, kind)[:1]
        with open_package(self.data, self.limits) as archive:
            content = read_entry(archive, names[0], self.limits.max_xml_part_bytes) if names else None
        if content is None:
            return None
        try:
            return parse_xml(content, self.limits)
        except WordRejected:
            if kind == "styles":
                raise
            return None

    # --- 덩이 ---

    def _write_blocks(self, parent: Element, place: str, look: Look = ()) -> list[Element]:
        """문단과 표 — 읽기 층과 같은 훑기(iter_tagged)라 감싸는 요소(내용 컨트롤 …) 안의 것도 모두 나온다. look은 이 칸의 글에 표 스타일이 주는 것."""
        out: list[Element] = []
        items = [None, *(item for item, _path in x.iter_tagged(parent, "", x.BLOCK_TAGS)), None]
        below = 0  # 바로 앞 문단의 아래 간격(twip)
        for before, item, after in zip(items, items[1:], items[2:], strict=False):
            assert item is not None  # noqa: S101 -- 없는 것은 앞뒤 끝뿐이다
            if item.tag == x.W_P:
                made, below = self._write_paragraph(item, place, look, (before, after), below)
                out.extend(made)
            elif table := self._write_table(item, place):
                out.extend(table)
                self.is_new_page, below = self.is_new_page and place != _BODY, 0
        return out

    def _write_table(self, table: Element, place: str) -> list[Element]:
        """표 하나 — 본문 바로 아래의 표는 Word가 쪽을 나눈 행에서 나눠, 다음 쪽에 머리 행(w:tblHeader)을 다시 적고 잇는다. 떠 있는 표의 자리(tblpPr)는 적지 않는다: 그리개가 흐름에서
        빼, 쪽에 그 표뿐이면 아래가 잘린다."""
        rows = [row for row, _path in x.iter_tagged(table, "", x.ROW_TAGS) if id(row) not in self.word.hidden_row_ids]
        starts = [x.read_int(row.find(f"{x.W_TR_PR}/{x.W_GRID_BEFORE}"), 0) for row in rows]
        grid = read_grid([[cell for cell, _path in x.iter_tagged(row, "", x.CELL_TAGS)] for row in rows], starts)
        look = TableLook(self.sheet, table, grid)
        props = self.formats.copy(look.read_table(is_old=self.is_old_layout))
        frame = [*([props] if props is not None else []), *(self.formats.pick(table, x.W_TBL_GRID) if look.has_grid else [])]
        turn = _write_host([_write_page_break()])  # 쪽을 넘기는 감춘 문단 — 표의 틀과 함께 나눌 때마다 같은 것을 쓴다
        frame_weight, heads_weight = _weigh([*frame, turn]), _Weight(0, 0)
        out: list[Element] = []
        shown: list[Element] = []  # 지금 쪽의 행들
        heads: list[Element] = []  # 쪽마다 다시 적을 머리 행 — 표 맨 앞에 이어진 것만
        can_repeat = True
        for number, (row, spots) in enumerate(zip(rows, grid, strict=True)):
            is_cut = place == _BODY and self._starts_page(row) and not (self.is_new_page and not shown) and self.spare.take(frame_weight)
            if is_cut:
                out.extend([_make(x.W_TBL, children=[*frame, *shown])] if shown else [])
                out.append(turn)
                shown = list(heads) if heads and self.spare.take(heads_weight) else []
            shown.append(self._write_row(row, number, spots, look, _go_inside(place), opens_part=is_cut))
            if can_repeat and number == len(heads) and x.is_on(row.find(f"{x.W_TR_PR}/{x.W_TBL_HEADER}")):
                heads_weight = heads_weight.add(_weigh(shown[-1:]))
                can_repeat = number < _MAX_HEAD_ROWS and heads_weight.fits(_MAX_HEADS)
                heads = [*heads, _copy_as_repeat(shown[-1])] if can_repeat else []
        return [*out, *([_make(x.W_TBL, children=[*frame, *shown])] if shown else [])]

    def _write_row(self, row: Element, number: int, spots: Sequence[CellSpot], look: TableLook, place: str, *, opens_part: bool) -> Element:
        exception = look.read_exception(row)
        cells = []
        for spot in spots:
            props = self.formats.copy(look.read_cell(number, spot, exception, opens_part=opens_part))
            cells.append(_make(x.W_TC, children=[*([props] if props is not None else []), *self._write_blocks(spot.element, place, look.get_look(number, spot))]))
        return _make(x.W_TR, children=[*self.formats.pick(row, x.W_TR_PR), *cells])

    def _starts_page(self, row: Element) -> bool:
        """Word가 이 행 앞에서 쪽을 나눴나 — 그 행의 첫 글에 표시(w:lastRenderedPageBreak)가 있다. 행 가운데에서 나뉜 것은 그 행을 통째로 앞 쪽에 둔다."""
        for paragraph in row.iter(x.W_P):
            trace = self.traces.get(id(paragraph))
            first = next((leaf for leaf in trace.leaves if not leaf.fmt.hidden), None) if trace is not None else None
            if first is not None:
                return first.element.tag == x.W_LAST_PAGE_BREAK
        return False

    def _write_paragraph(self, element: Element, place: str, look: Look, beside: tuple[Element | None, Element | None], below: int) -> tuple[list[Element], int]:
        """문단 하나와 거기 딸린 상자들, 그리고 이 문단의 아래 간격 — beside는 앞뒤의 덩이, below는 앞 문단의 아래 간격."""
        trace = self.traces.get(id(element))
        if trace is None or trace.paragraph is None:  # 읽기 층이 버린 도형(한 그림에 500개 넘게 겹친 것 따위)의 글 — 원문에 없는 글일수록 여기서는 보여야 한다
            return [_make(x.W_P, children=[_make(x.W_R, children=[_make_text("".join(text.text or "" for text in element.iter(x.W_T)))])])], 0
        paragraph = trace.paragraph
        p_pr = element.find(x.W_PPR)
        ends_section = p_pr is not None and p_pr.find(x.W_SECT_PR) is not None
        if trace.is_hidden and not ends_section:  # 줄째 숨긴 문단 — 책갈피만 남긴다
            return [_write_host(_write_mark(paragraph))] if place != _MARGIN else [], below
        breaks_before = place == _BODY and starts_new_page(element, self.word.styles)
        if breaks_before:
            self._restart_notes("eachPage")
        layout = read_list_layout(element, self.word.styles, self.word.numbering) if paragraph.number is not None else ListLayout({}, None, has_tab=False)
        shape = self.paragraphs.measure(element, trace.leaves, look)
        holder = self._get_section()  # 이 문단이 든 구역 — 구역의 마지막 문단이면 아래에서 다음 구역으로 넘어간다
        line = _Line(self.formats, shape.look.run, has_own_size=shape.has_own_size, tab=self.paragraphs.name_tab(shape, trace.leaves, list_indent=layout.indent, section=holder))
        for leaf in trace.leaves:
            self._add_leaf(line, leaf, place)
        line.settle_breaks()
        mark = _write_mark(paragraph) if place != _MARGIN else []
        label = self._write_label(element, paragraph, layout, line)
        section = [self._write_section(found)] if p_pr is not None and (found := p_pr.find(x.W_SECT_PR)) is not None else []
        if section and id(found) in self.last_of_page and not line.ends_page:
            line.end_page()
        starts_page = place == _BODY and not self.is_new_page and (line.starts_page or breaks_before)
        if place == _BODY:
            self.is_new_page = line.ends_page
        is_host = bool(line.boxes) and not (line.parts or label or section or starts_page)
        if is_host:
            line.boxes[0][1][0].blocks.insert(0, _write_host(mark))
        boxes = [_write_box(style, frames) for style, frames in line.boxes]
        if is_host:
            return boxes, 0
        above, own_below = self.paragraphs.read_gaps(shape, element, beside)
        if starts_page:
            above = 0 if line.is_flowed and not breaks_before else above  # Word는 저절로 넘어간 쪽의 맨 위에서 문단 앞 간격을 두지 않는다
        elif above:
            above += below  # 그리개의 CSS는 맞닿은 두 간격을 큰 것 하나로 접는다 — Word는 더한다
        name = self.paragraphs.name_look(shape, (above, own_below), list_indent=layout.indent, grid=holder if place == _BODY else None)  # 표 안의 글은 눈금에 맞추지 않는다(Word의 기본)
        # 쪽 맨 앞에서 또 넘기면 빈 쪽이 생긴다 — 문단이 적은 것(w:pageBreakBefore)은 옮기지 않고 여기서 정해 적는다
        props = [_make(x.W_PSTYLE, {x.W_VAL: name}), *([_make(x.W_PAGE_BREAK_BEFORE)] if starts_page else []), *section]
        return [_make(x.W_P, children=[_make(x.W_PPR, children=props), *mark, *label, *line.parts]), *boxes], 0 if boxes else own_below

    def _write_label(self, element: Element, paragraph: Paragraph, layout: ListLayout, line: _Line) -> list[Element]:
        """Word가 찍던 번호를 글로 — 글자는 읽기 층이 센 그대로, 서식은 문단 기호의 것 위에 목록 수준의 것(Word의 차례). 글머리표는 이미 유니코드라 기호 글꼴을 적지 않는다."""
        number, p_pr = paragraph.number, element.find(x.W_PPR)
        if number is None or not number.label:
            return []
        own = p_pr.find(x.W_RPR) if p_pr is not None else None
        layers = [*list_format_layers(own, self.word.styles), *([layout.rpr] if layout.rpr is not None else [])]
        fmt = replace(read_format(layers, read_base(read_para_style(element, self.word.styles).run_props)), vert="")
        rpr = self.formats.write_run(own, fmt, base=line.base, has_own_size=line.has_own_size, over=layout.rpr, drops_font=number.fmt == "bullet")
        text = _make(x.W_R, children=[*([rpr] if rpr is not None else []), _make_text(number.label if layout.has_tab else f"{number.label} ")])
        return [text, *([_write_styled(line.tab, _make(x.W_TAB))] if layout.has_tab else [])]

    def _write_section(self, section: Element | None) -> Element:
        """구역 — 종이 · 여백 · 단과 머리말 · 꼬리말만. 머리말을 적지 않은 구역은 앞 구역의 것을 잇는데(Word), 그리개는 그것을 몰라 여기서 채운다 — 구역은 문서 차례로 온다."""
        targets = self.word.document.get_rel_targets()
        margins = {part.name for part in self.word.margins}
        for child in section if section is not None else ():
            target = targets.get(child.get(x.R_ID, "")) if child.tag in (x.W_HEADER_REF, x.W_FOOTER_REF) else None
            if target in margins:
                which = child.get(x.W_TYPE, "")
                self.margins_shown[(child.tag, which if which in ("first", "even") else "default")] = target
        children = []
        blanks = {key: name for key, name in self._list_blank_margins(section).items() if key not in self.margins_shown}
        for (tag, which), target in {**self.margins_shown, **blanks}.items():
            kind = "header" if tag == x.W_HEADER_REF else "footer"
            name = self.margin_names.setdefault(target, f"{kind}{len(self.margin_names) + 1}")
            children.append(_make(tag, {x.W_TYPE: which, x.R_ID: self._relate(kind, f"{name}.xml")}))
        paper = _make(x.W_SECT_PR, children=[_write_page_margins(section.find(x.W_PG_MAR) if section is not None else None)])
        picked = {item.tag: item for item in (*self.formats.pick(section, *_SECTION_TAGS), *self.formats.pick(paper, x.W_PG_MAR))}
        picked.setdefault(x.W_PG_SZ, _make(x.W_PG_SZ, _PAGE_SIZE))
        children.extend(picked[tag] for tag in _SECTION_TAGS if tag in picked)
        self.section_index += 1
        self._restart_notes("eachSect", *(["eachPage"] if id(section) in self.last_of_page else []))
        return _make(x.W_SECT_PR, children=children)

    def _list_blank_margins(self, section: Element | None) -> dict[tuple[str, str], str]:
        """첫 쪽 · 짝수 쪽을 따로 두기로 하고 적지 않은 머리말 · 꼬리말 — Word는 비워 두는데 그리개는 여느 쪽의 것을 대신 그린다."""
        is_apart = {"first": section is not None and x.is_on(section.find(x.W_TITLE_PG)), "even": self.has_even_margins}
        return {(tag, which): _BLANK + kind for tag, kind in ((x.W_HEADER_REF, "header"), (x.W_FOOTER_REF, "footer")) if (tag, "default") in self.margins_shown for which, is_on in is_apart.items() if is_on}

    def _get_section(self) -> Element | None:
        """지금 쓰는 문단이 든 구역의 서식 — 본문을 다 쓴 뒤(머리말 · 꼬리말)에는 마지막 구역의 것."""
        return self.sections[min(self.section_index, len(self.sections) - 1)] if self.sections else None

    # --- 문단 안 ---

    def _add_leaf(self, line: _Line, leaf: Leaf, place: str) -> None:
        tag = leaf.element.tag
        is_page_mark, line.is_in_page_field = line.is_in_page_field, False
        if tag in (x.W_DRAWING, x.W_PICT, x.W_OBJECT):
            self._add_graphic(line, leaf, place)
        elif tag == x.W_TXBX_CONTENT:
            line.add_box(BOX_STYLE, [_Frame(self._write_blocks(leaf.element, _go_inside(place)))])
        elif tag in (x.M_OMATH, x.M_OMATH_PARA):  # 그리개는 각주 안의 수식을 그리다 멈춘다
            line.add_part(write_math(leaf.element, self.word.styles, leaf.fmt, as_text=self.is_plain or place == _MARGIN))
        elif tag == x.W_LAST_PAGE_BREAK or tag == x.W_BR and leaf.element.get(x.W_TYPE) == "page":
            if place != _MARGIN:
                self._restart_notes("eachPage")
            if place == _BODY:
                line.add_page_break(is_hard=tag == x.W_BR)
        elif tag in (x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE):
            self._add_note(line, leaf, "footnote" if tag == x.W_FOOTNOTE_REFERENCE else "endnote")
        elif leaf.fmt.hidden:
            return
        elif leaf.page_field and place == _MARGIN:
            line.is_in_page_field = True
            if not is_page_mark:
                line.add(_make_text(PAGE_MARK), leaf)
        else:
            href = leaf.href or ""
            link_id = self._relate("hyperlink", href) if href.lower().startswith(LINK_PREFIXES) else None
            for child in self._write_characters(leaf):
                line.add(child, leaf, link_id=link_id, mark=line.tab if tag in (x.W_TAB, x.W_PTAB) else "")

    def _write_characters(self, leaf: Leaf) -> list[Element]:
        """글자 조각 하나 — 그리개가 모르는 것은 같은 뜻의 아는 것으로."""
        element, tag = leaf.element, leaf.element.tag
        if tag in (x.W_TAB, x.W_PTAB):
            return [_make(x.W_TAB)]
        if tag in (x.W_BR, x.W_CR):
            return [_make(x.W_BR)]  # 단 나눔도 — 그리개는 단을 넘기지 않고 앞뒤 글을 붙인다
        if tag == x.W_SYM:
            name, char = element.get(x.W_FONT, ""), read_sym(element)
            font = SYMBOL_FONTS.get(name.lower(), leaf.fmt.font)
            is_plain = bool(font) or ord(char) > 0xFFFF or FONT.fullmatch(name) is None  # 그 밖의 글꼴(수식 기호 …)은 이름이 있어야 그 글자로 보인다
            return _write_text(char, font) if is_plain else [_make_symbol(name, ord(char))]
        if tag == x.W_FLD_CHAR:  # 결과 없이 닫힌 필드 — 읽기 층이 정한 값이나 자리 표시
            (item,) = leaf.items
            return _write_text(item.text, item.font) if isinstance(item, Run) else [_make_text(f"〔{item.text or item.kind}〕")]  # type: ignore[union-attr] -- 필드의 값은 글이나 자리 표시뿐이다
        text = "-" if tag == x.W_NO_BREAK_HYPHEN else read_symex(element) if tag == x.SYMEX else element.text if tag in (x.W_T, x.M_T) else None
        return _write_text(text, leaf.fmt.font) if text else []

    def _restart_notes(self, *occasions: str) -> None:
        """새 쪽이나 새 구역 — 그때마다 다시 세는 문서면 각주 번호를 처음으로."""
        for kind in _NOTE_FORMATS:
            if self._get_note_rule(kind).restart in occasions:
                self.note_counts[kind] = 0

    def _get_note_rule(self, kind: str) -> _NoteRule:
        return self.note_rules[kind].update(self._get_section(), kind)

    def _add_note(self, line: _Line, leaf: Leaf, kind: str) -> None:
        """각주를 가리키는 자리 — 번호는 가리킨 차례(Word와 같다)로 세어 글로, 각주를 쪽 아래에 그리게 하는 표시는 감추는 run에."""
        key = (kind, leaf.element.get(x.W_ID, ""))
        if key not in self.notes:
            return
        if key not in self.note_marks:
            rule, has_own_mark = self._get_note_rule(kind), leaf.element.get(_CUSTOM_MARK) in ("1", "true", "on")
            self.note_marks[key] = (str(len(self.note_marks) + 1), "" if has_own_mark else format_number(rule.start + self.note_counts[kind], rule.fmt))
            self.note_counts[kind] += not has_own_mark
        note_id, mark = self.note_marks[key]
        if mark:
            line.add_part(_write_note_mark(mark))
        line.add_part(_write_styled(NOTE_STYLE, _make(leaf.element.tag, {x.W_ID: note_id})))

    def _write_note(self, key: tuple[str, str]) -> Element:
        """각주 하나 — 번호를 그 글 앞에."""
        note_id, mark = self.note_marks[key]
        blocks = self._write_blocks(self.notes[key], _MARGIN)
        first = next((block for block in blocks if block.tag == x.W_P), None)
        if mark and first is not None:
            first.insert(1, _write_note_mark(f"{mark} "))  # 문단 서식(w:pPr) 다음
        return _make(x.w(key[0]), {x.W_ID: note_id}, blocks)

    def _add_graphic(self, line: _Line, leaf: Leaf, place: str) -> None:
        """그림은 글 가운데 그대로, 글상자의 글은 상자로, 그리지 못하는 것은 안의 글 · 사진과 함께 "도형" 상자로."""
        element = leaf.element
        pictures = [item for item in leaf.items if isinstance(item, ImageRef)]
        missing = [item for item in leaf.items if item == UnknownGraphic("image_missing")]
        for picture in pictures:
            size = _measure_whole(picture, element) if len(pictures) == 1 else (picture.cx, picture.cy)
            line.add(self._write_picture(picture.part, *size), leaf, mark=ALTERED_STYLE if picture.is_cropped or picture.is_turned else "")
        for _ in missing:
            line.add(self._write_picture(None), leaf)
        drawings = [item.drawing for item in leaf.items if isinstance(item, DrawingRef)]
        frames = self._write_graphic_text(element, drawings, _go_inside(place))
        is_undrawn = bool(drawings) or not leaf.items or any(isinstance(item, UnknownGraphic) for item in leaf.items if item not in missing)
        if not is_undrawn:
            if frames:
                line.add_box(BOX_STYLE, frames)
            return
        photos = [
            _write_styled(ALTERED_STYLE if is_turned(shape) else "", self._write_picture(shape.part, shape.w, shape.h))
            for drawing in drawings for shape in drawing.shapes if shape.geom == "pic"
        ]
        if photos:
            frames.insert(0, _Frame([_make(x.W_P, children=photos)]))
        if frames or place != _MARGIN:  # 머리말의 줄 · 네모는 꾸밈이다 — 쪽마다 "도형" 상자가 서지 않게
            line.add_box(SHAPE_STYLE, frames or [_Frame([])])

    def _write_graphic_text(self, element: Element, drawings: Sequence[ShapeDrawing], place: str) -> list[_Frame]:
        """도형 · 글상자 안의 글 — 도형마다 한 칸, 도형이면 위에서 아래로(파일에는 그린 차례로 있다)."""
        spots = {node.index: (shape.y, shape.x) for drawing in drawings for shape in drawing.shapes for node in shape.nodes if isinstance(node, Paragraph)}
        fills = _find_fills(element)

        def find_spot(content: Element) -> tuple[int, int]:
            traces = (self.traces.get(id(item)) for item in content.iter(x.W_P))
            return next((spots[trace.paragraph.index] for trace in traces if trace and trace.paragraph and trace.paragraph.index in spots), (0, 0))

        frames = [_Frame(self._write_blocks(content, place), fills.get(id(content), "")) for content in sorted(x.find_outer_textboxes(element), key=find_spot)]
        holders: dict[int, _Frame] = {}
        for item, holder in x.find_outside_textboxes(element, x.A_P):  # 잠긴 캔버스의 글 — 다른 언어(DrawingML)의 문단이다
            trace = self.traces.get(id(item))
            if trace is not None and trace.paragraph is not None:
                holders.setdefault(id(holder), _Frame([], fills.get(id(holder), ""))).blocks.append(self._write_canvas_paragraph(trace.paragraph, place))
        return [*frames, *holders.values()]

    def _write_canvas_paragraph(self, paragraph: Paragraph, place: str) -> Element:
        """잠긴 캔버스의 문단 — 서식이 다른 언어로 적혀 있어 읽기 층이 옮긴 조각으로 쓴다."""
        runs = []
        for item in paragraph.runs:
            if isinstance(item, Break):
                runs.append(_make(x.W_R, children=[_make(x.W_BR)]))
            elif isinstance(item, Run):
                rpr = [*([_make(x.W_B)] if item.bold else []), *write_script(item.vert, is_struck=item.strike)]
                runs.append(_make(x.W_R, children=[*([_make(x.W_RPR, children=rpr)] if rpr else []), *_write_text(item.text, item.font)]))
        return _make(x.W_P, children=[*(_write_mark(paragraph) if place != _MARGIN else []), *runs])

    def _write_picture(self, part: str | None, width: int | None = None, height: int | None = None) -> Element:
        """그림 하나를 글 흐름 안에 — 떠 있던 그림도 그렇게 둔다(그리개는 떠 있는 그림을 다른 글 위에 겹쳐 그린다)."""
        image = self.images.get(part or "")
        if image is not None and image.kind in IMAGE_TYPES and image.data:
            name, data = f"{image.sha256[:16]}.{image.kind}", image.data
        else:
            name, data = NO_IMAGE, b"-"
            width, height = width or NO_IMAGE_SIZE[0], height or NO_IMAGE_SIZE[1]
        self.files.setdefault(f"word/media/{name}", data)
        extent = {"cx": str(width), "cy": str(height)} if width and height else {}  # 크기를 모르면 그림의 제 크기로
        fill = _make(_BLIP_FILL, children=[_make(x.A_BLIP, {x.R_EMBED: self._relate("image", f"media/{name}")})])
        shape = [_make(A_XFRM, children=[_make(A_OFF, {"x": "0", "y": "0"}), _make(A_EXT, extent)])] if extent else []
        picture = _make(PIC_PIC, children=[fill, _make(PIC_SP_PR, children=shape)])
        graphic = _make(A_GRAPHIC, children=[_make(x.A_GRAPHIC_DATA, {"uri": x.PIC_NS}, [picture])])
        return _make(x.W_DRAWING, children=[_make(x.WP_INLINE, children=[*([_make(x.WP_EXTENT, extent)] if extent else []), graphic])])


def _go_inside(place: str) -> str:
    return _INNER if place == _BODY else place


def _find_sections_before_a_page(sections: Sequence[Element]) -> set[int]:
    """다음 구역이 새 쪽에서 시작하는 구역들(요소 id) — Word는 이어서(continuous) 시작한다고 적지 않았거나 종이가 바뀌면 쪽을 넘긴다. 그리개는 넘기지 않고 앞 구역의 종이에 이어 그린다."""

    def read_paper(section: Element) -> list[tuple[str | None, ...]]:
        return [(size.get(x.W_W), size.get(x.w("h"))) for size in section.iter(x.W_PG_SZ)]

    def is_continuous(section: Element) -> bool:
        kind = section.find(x.W_TYPE)
        return kind is not None and kind.get(x.W_VAL) in ("continuous", "nextColumn")

    return {id(section) for section, following in pairwise(sections) if not is_continuous(following) or read_paper(section) != read_paper(following)}


def _write_page_margins(margins: Element | None) -> Element:
    """종이의 여백 — 적지 않은 것은 Word의 기본. 묶는 쪽(gutter)은 왼쪽 여백에 더하고(그리개가 모른다), 음수(머리말이 길어도 밀리지 않게 못 박은 것)는 그 크기로."""
    values = {**_PAGE_MARGINS, **(margins.attrib if margins is not None else {})}
    values |= {x.w(side): str(abs(x.parse_int(values[x.w(side)]))) for side in ("top", "bottom")}
    values[x.w("left")] = str(x.parse_int(values[x.w("left")]) + x.parse_int(values.get(x.w("gutter"))))
    return _make(x.W_PG_MAR, values)


def _weigh(parts: Iterable[Element]) -> _Weight:
    elements = chars = 0
    for node in (node for part in parts for node in part.iter()):
        elements += 1
        chars += len(node.text or "")
    return _Weight(elements, chars)


def _copy_as_repeat(row: Element) -> Element:
    """다음 쪽에 다시 찍는 머리 행 — 책갈피와 각주 표시를 뺀다(책갈피는 문서에 하나뿐이고, 각주는 처음 쪽 아래에 이미 있다)."""
    copied = deepcopy(row)
    for parent in list(copied.iter()):
        for child in list(parent):
            if child.tag in (x.W_BOOKMARK_START, x.W_BOOKMARK_END) or any(child.find(tag) is not None for tag in _REFERENCES):
                parent.remove(child)
    return copied


def _write_page_break() -> Element:
    return _make(x.W_R, children=[_make(x.W_BR, {x.W_TYPE: "page"})])


def _write_mark(paragraph: Paragraph) -> list[Element]:
    number = str(paragraph.index)
    return [_make(x.W_BOOKMARK_START, {x.W_ID: number, x.W_NAME: MARK_PREFIX + number}), _make(x.W_BOOKMARK_END, {x.W_ID: number})]


def _write_host(mark: Sequence[Element]) -> Element:
    return _make(x.W_P, children=[_make(x.W_PPR, children=[_make(x.W_PSTYLE, {x.W_VAL: HOST_STYLE})]), *mark])


def _write_styled(style: str, child: Element) -> Element:
    """화면이 아는 우리 글자 스타일의 run — ""면 스타일 없이."""
    return _make(x.W_R, children=[*([_make(x.W_RPR, children=[_make(x.W_RSTYLE, {x.W_VAL: style})])] if style else []), child])


def _write_note_mark(text: str) -> Element:
    return _make(x.W_R, children=[_make(x.W_RPR, children=write_script("sup", is_struck=False)), _make_text(text)])


def _write_box(style: str, frames: Sequence[_Frame]) -> Element:
    """글상자 · 도형의 자리 — 한 줄에 한 칸인 표. 화면이 꼴을 얹지 않아도 상자로 보이게 테두리를 직접 적는다."""
    line = {x.W_VAL: "single", x.w("sz"): "4", x.w("color"): "auto"}
    borders = _make(x.w("tblBorders"), children=[_make(x.w(side), line) for side in ("top", "left", "bottom", "right")])
    props = [_make(x.W_TBL_STYLE, {x.W_VAL: style}), _make(x.w("tblW"), {x.W_W: "5000", x.W_TYPE: "pct"}), borders]  # 폭 5000 = 100 %
    rows = []
    for frame in frames:
        shade = [_make(x.W_TC_PR, children=[_make(x.w("shd"), {x.w("fill"): frame.fill})])] if frame.fill else []
        rows.append(_make(x.W_TR, children=[_make(x.W_TC, children=[*shade, *(frame.blocks or [_make(x.W_P)])])]))
    return _make(x.W_TBL, children=[_make(x.W_TBL_PR, children=props), _make(x.W_TBL_GRID), *rows])


# --- 그림과 도형 읽기 ---


def _measure_whole(picture: ImageRef, source: Element) -> tuple[int | None, int | None]:
    """자르기 전 그림의 폭 · 높이 — 폭은 Word에 놓인 대로, 높이는 전체 그림의 비율로(잘린 크기에 욱여넣으면 찌그러진다)."""
    crop = next(source.iter(x.A_SRC_RECT), None) if picture.is_cropped else None
    if crop is None or not picture.cx or not picture.cy:
        return picture.cx, picture.cy
    left, top, right, bottom = (x.parse_int(crop.get(side)) / 100_000 for side in "ltrb")
    across, down = 1 - left - right, 1 - top - bottom
    if across <= 0 or down <= 0:
        return picture.cx, picture.cy
    height = picture.cy * across / down
    scale = min(1, MAX_WHOLE_HEIGHT * picture.cy / height)
    return max(round(picture.cx * scale), 1), max(round(height * scale), 1)


def _find_fills(graphic: Element) -> dict[int, str]:
    """글을 담은 요소(글상자의 w:txbxContent · DrawingML의 글 몸) id → 그 도형의 바탕색. 흰 글을 짙은 도형에 쓴 문서가 흔해, 바탕을 잃으면 흰 종이에 흰 글이 된다."""
    fills: dict[int, str] = {}
    waiting = [(graphic, "")]
    while waiting:
        node, outer = waiting.pop()
        own = _read_fill(node)
        fill = outer if own is None else own
        if node.tag == x.W_TXBX_CONTENT or any(child.tag == x.A_P for child in node):
            fills[id(node)] = fill
        if node.tag != x.W_TXBX_CONTENT:  # 글 안의 도형은 그 글을 쓸 때 따로 본다
            waiting.extend((child, fill) for child in node)
    return fills


def _read_fill(node: Element) -> str | None:
    """도형 하나가 적은 바탕색 — 도형이 아니면 None, 색 하나로 칠하지 않았으면 "". 테마 색 · 그림 · 여러 색은 ""다 — 그 위의 글이 묻히지 않는지는 화면이 그려 놓고 본다."""
    props = next((child for child in node if x.get_local_name(child.tag) == "spPr"), None)
    if props is not None:
        color = props.find(f"{_SOLID_FILL}/{_RGB_COLOR}")
        value = color.get("val", "") if color is not None and not len(color) else ""  # 안에 든 것은 밝기 · 비침을 바꾼다
        return value if _HEX_RE.fullmatch(value) else ""
    if not node.tag.startswith(f"{{{x.V_NS}}}") or "fillcolor" not in node.attrib:
        return None
    found = _VML_COLOR_RE.match(node.get("fillcolor", "")) if node.get("filled") not in ("f", "false") else None
    return found.group(1) if found else ""


# --- 꾸러미의 목록 ---


def _write_relations(relations: Iterable[tuple[str, str, str]]) -> Element:
    """(종류, 대상, id)들 — 바깥 대상은 웹 링크뿐이다."""
    entries = [
        _make(x.PKG_RELATIONSHIP, {"Id": rel_id, "Type": _REL_TYPE + kind, "Target": target, **({"TargetMode": "External"} if kind == "hyperlink" else {})})
        for kind, target, rel_id in relations
    ]
    return _make(f"{{{x.PKG_REL_NS}}}Relationships", children=entries)


def _write_content_types(names: Iterable[str]) -> Element:
    defaults = {"rels": "application/vnd.openxmlformats-package.relationships+xml", "xml": "application/xml", "bin": "application/octet-stream", **IMAGE_TYPES}
    entries = [_make(f"{{{_TYPES_NS}}}Default", {"Extension": extension, "ContentType": kind}) for extension, kind in defaults.items()]
    for name in names:
        kind = name.rstrip("0123456789")
        content_type = "application/vnd.openxmlformats-officedocument.theme+xml" if kind == "theme" else f"{_WORD_TYPE}{'document.main' if kind == 'document' else kind}+xml"
        entries.append(_make(f"{{{_TYPES_NS}}}Override", {"PartName": f"/word/{name}.xml", "ContentType": content_type}))
    return _make(f"{{{_TYPES_NS}}}Types", children=entries)
