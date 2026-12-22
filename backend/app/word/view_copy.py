"""보기용 사본 — 올린 docx를 화면의 그리개(docx-preview)가 빠짐없이 그릴 수 있는 꼴로 다시 쓴다(5단계 W7, D67).

그리개는 자동 번호를 Word와 다르게 세고, 도형 · 글상자 · 내용 컨트롤이 감싼 칸 · 한 run에 든 필드 · 줄 안 바꿈 하이픈을 말없이 빠뜨린다. 원래 문서를 옆에 두고 견주는 화면이라
빠진 글은 "원래 없던 글"로 읽힌다. 그래서 받은 XML을 고쳐 쓰지 않고, 읽기 층이 보인다고 본 조각(reader.Leaf)만으로 문단과 표를 새로 짠다.
**받은 요소는 하나도 그대로 넣지 않는다** — 그리개는 이름공간을 보지 않고 이름만 보며 값을 CSS에 그대로 끼운다. 글은 새 요소에, 서식은 view_format의 허용 목록으로, 수식은 _rebuild_math로 옮겨 적는다.
- 자동 번호는 글로 적는다 — 읽기 층이 센 글자 그대로라 원문에 쓴 번호와 같은 값이다. 번호 정의는 넣지 않으니 그리개가 따로 셀 길이 없다.
- 본문의 문단마다 책갈피 p<Paragraph.index> — 블록이 온 문단(DraftSource.marks)과 같은 번호다. 문서에 있던 책갈피는 뺀다(이름이 겹칠 수 있다).
- 글상자의 글은 그 문단 바로 뒤의 한 칸 표(BOX_STYLE)로, 그릴 수 없는 도형 · 차트는 안의 글과 사진만 든 표(SHAPE_STYLE)로 — 무엇인지는 화면이 "Word에서 보기"로 적는다.
- 각주 번호도 글로 — 그리개는 쪽마다 1부터 다시 센다. 그리개가 찍는 번호는 화면이 감춘다(NOTE_STYLE).
- 매크로 · 붙은 개체 · 바깥 그림 · 메모 · 글꼴 파일은 들어갈 길이 없다: 넣는 부분은 write가 적은 것뿐이고, 바깥 주소는 웹 링크(LINK_PREFIXES)만 남는다.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.drawing import A_EXT, A_GRAPHIC, A_OFF, A_XFRM, PIC_PIC, PIC_SP_PR
from app.word.numbering import format_number, read_list_layout, starts_new_page
from app.word.package import find_targets, format_xml, open_package, parse_xml, read_entry, write_package
from app.word.reader import SYMBOL_FONTS, Leaf, read_sources, read_sym, read_symex
from app.word.text import LINK_PREFIXES, UNKNOWN_CHAR, map_symbols
from app.word.types import (
    TOO_DEEP,
    DrawingRef,
    ImageRef,
    Paragraph,
    Run,
    ShapeDrawing,
    UnknownGraphic,
    WordLimits,
    WordRejected,
)
from app.word.view_format import FONT, SWITCH, FormatWriter

# 화면(frontend src/lib/original-render.ts)이 함께 아는 이름 — 바꾸면 그 파일과 docs/architecture/word-import-api.md "보기용 사본"을 같은 커밋에서
MARK_PREFIX = "p"  # 책갈피 이름의 머리 — 뒤는 Paragraph.index
BOX_STYLE = "smde-box"  # 표 스타일 — 글상자
SHAPE_STYLE = "smde-shape"  # 표 스타일 — 그리지 못한 도형 · 차트
HOST_STYLE = "smde-host"  # 문단 스타일 — 상자만 든 문단. 그 상자 안 맨 앞에 두고 화면이 감춘다(빈 줄이 하나 더 보이지 않게)
NOTE_STYLE = "smde-note"  # 글자 스타일 — 그리개가 쪽마다 새로 센 각주 번호. 화면이 감춘다(맞는 번호는 바로 앞에 글로 있다)
IMAGE_TYPES: Mapping[str, str] = {  # 그림의 종류(머리 바이트로 가른 것) → 사본에 적는 형식. 화면은 이 형식을 보고 그릴 수 있는지 안다
    "png": "image/png", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "emf": "image/x-emf", "wmf": "image/x-wmf",
}
NO_IMAGE = "none.bin"  # 쓸 수 없는 그림(TIFF · 바깥에 연결된 것 · 파일이 없는 것)의 자리 — 그림 형식이 아니라 화면이 "Word에서 보기" 상자로 바꾼다
NO_IMAGE_SIZE = (1_440_000, 720_000)  # 크기를 모르는 그림 자리의 폭 · 높이(EMU, 4 × 2 cm)

_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml."
_BLIP_FILL = f"{{{x.PIC_NS}}}blipFill"
_THEME_ELEMENTS = f"{{{x.A_NS}}}themeElements"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_NOT_XML_RE = re.compile(f"[{chr(0)}-{chr(8)}{chr(0xB)}{chr(0xC)}{chr(0xE)}-{chr(0x1F)}{chr(0xFFFE)}{chr(0xFFFF)}]")  # 글자 코드로만 적힌 기호가 XML에 못 쓰는 글자일 수 있다 — 하나만 섞여도 문서 전체가 그려지지 않는다
_NOTE_FORMATS = {"footnote": "decimal", "endnote": "lowerRoman"}  # Word의 기본 번호 꼴 — 문서가 딴 꼴을 골랐으면 꼴만 다르고 값은 같다
_CUSTOM_MARK = x.w("customMarkFollows")  # 번호 대신 사람이 친 글(*)이 뒤따르는 각주 — 번호를 세지 않는다
_ROTATION_RE = re.compile(r"-?[0-9]{1,9}")  # 1/60000도
_FONT_NAMES = {key: name.title() for name, key in SYMBOL_FONTS.items()}  # reader의 기호 글꼴 열쇠 → 글꼴 이름
_PAGE_SIZE = {x.W_W: "11906", x.w("h"): "16838"}  # twip — 종이를 적지 않은 문서에서 Word가 쓰는 A4. 없으면 그리개가 종이 없이 그린다
_PAGE_MARGINS = {x.w(side): value for side, value in (("top", "1440"), ("right", "1440"), ("bottom", "1440"), ("left", "1440"), ("header", "851"), ("footer", "992"))}
_SECTION_TAGS = (x.W_TYPE, x.W_PG_SZ, x.W_PG_MAR, x.W_COLS, x.W_TITLE_PG)
# 그리개(docx-preview 0.4.1)가 아는 수식 요소 · 속성과, 없으면 그리다 멈추는 자식 — 이 밖의 수식은 글로 적는다
_MATH_NAMES = frozenset("oMath oMathPara f func fName num den rad deg e sSup sSub sPre sup sub d nary eqArr lim limLow m mr box bar groupChr".split())
_MATH_NEEDS = {"d": {"dPr"}, "groupChr": {"groupChrPr"}, "bar": {"barPr"}, "nary": {"e"}, "sPre": {"e"}, "rad": {"e", "deg"}}
_MATH_SIGN = re.compile(r"\S{0,2}")  # 괄호 · 큰 연산자의 글자 하나(결합 글자까지)
_MATH_SETTINGS: Mapping[str, re.Pattern[str] | frozenset[str]] = {
    "chr": _MATH_SIGN, "begChr": _MATH_SIGN, "endChr": _MATH_SIGN, "pos": frozenset({"top", "bot"}), "vertJc": frozenset({"top", "bot"}), "degHide": SWITCH,
}
_M_VAL = f"{{{x.M_NS}}}val"

# 덩이가 놓이는 자리 — 책갈피는 본문에만, 쪽 나눔은 본문 바로 아래에만 둔다(그리개가 칸 안의 쪽 나눔을 모른다)
_BODY, _INNER, _MARGIN = "body", "inner", "margin"  # 본문 바로 아래 | 본문의 칸 · 상자 안 | 머리말 · 꼬리말 · 각주


def build_view_copy(data: bytes, limits: WordLimits | None = None) -> bytes:
    """docx 바이트 → 보기용 docx 바이트. 받지 않는 파일은 WordRejected."""
    limits = limits or WordLimits()
    try:
        return _ViewWriter(data, limits).write()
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
class _Line:
    """새로 짜는 문단 하나의 내용."""

    formats: FormatWriter
    parts: list[Element] = field(default_factory=list)  # w:r · w:hyperlink · m:oMath
    boxes: list[tuple[str, list[Element]]] = field(default_factory=list)  # 문단 뒤에 놓을 상자 — (표 스타일, 안의 덩이)
    breaks: list[tuple[int, bool]] = field(default_factory=list)  # 쪽 나눔 — (앞에 놓인 parts의 수, 사람이 넣은 것인가)
    starts_page: bool = False
    ends_page: bool = False
    _run: Element | None = None
    _source: tuple[int, str | None] | None = None  # _run이 온 (원래 w:r, 링크)

    def add(self, child: Element, leaf: Leaf, link_id: str | None = None) -> None:
        """조각을 원래 run의 서식으로 — 같은 run · 같은 링크가 이어지면 한 w:r에 담는다."""
        source = (id(leaf.run), leaf.href)
        if self._run is None or self._source != source:
            self._run, self._source = _make(x.W_R, children=self.formats.pick(leaf.run, x.W_RPR)), source
            self.parts.append(_make(x.W_HYPERLINK, {x.R_ID: link_id}, [self._run]) if link_id else self._run)
        self._run.append(child)

    def add_part(self, part: Element) -> None:
        """run 밖에 홀로 서는 것(수식 · 감추는 각주 표시) — 뒤에 오는 글은 새 run이다."""
        self.parts.append(part)
        self._run = None

    def add_box(self, style: str, blocks: list[Element]) -> None:
        """낱개로 이어 띄운 도형들은 한 그림이다 — 앞의 상자에 잇는다."""
        if self.boxes and self.boxes[-1][0] == style == SHAPE_STYLE:
            self.boxes[-1][1].extend(blocks)
        else:
            self.boxes.append((style, blocks))

    def add_page_break(self, *, is_hard: bool) -> None:
        self.breaks.append((len(self.parts), is_hard))
        self._run = None

    def settle_breaks(self) -> None:
        """쪽 나눔을 그리개가 아는 자리로 — 내용 앞의 것은 문단의 성질(starts_page)로 바꾼다. 그대로 두면 그리개가 책갈피만 앞 쪽에 남기고 글을 넘긴다.
        글 가운데의 것은 첫째만 그 자리에(그리개가 하나만 본다), 쪽만 나눈 문단은 그 문단에서 쪽이 끝난다."""
        at = next((at for at, _ in self.breaks if at), None)
        if not (self.parts or self.boxes) and any(is_hard for _, is_hard in self.breaks):
            at = 0
        self.starts_page = at != 0 and any(spot == 0 for spot, _ in self.breaks)
        if at == len(self.parts):
            self.end_page()
        elif at is not None:
            self.parts.insert(at, _write_page_break())

    def end_page(self) -> None:
        self.parts.append(_write_page_break())
        self.ends_page = True


class _ViewWriter:
    def __init__(self, data: bytes, limits: WordLimits) -> None:
        self.data = data
        self.limits = limits
        self.word = read_sources(data, limits)
        self.traces = {id(trace.element): trace for trace in self.word.paragraphs}
        self.images = {image.part: image for image in self.word.tree.images}
        self.formats = FormatWriter(self.word.styles)
        self.notes = {(note.kind, note.note_id): element for note, element in self.word.notes}
        self.note_marks: dict[tuple[str, str], tuple[str, str]] = {}  # 가리킨 차례대로 — (사본의 id, 번호 글)
        self.relations: dict[tuple[str, str], str] = {}  # (종류, 대상) → 관계 id
        self.files: dict[str, bytes] = {}  # 그림 파일
        self.margin_names: dict[str, str] = {}  # 구역이 쓰는 머리말 · 꼬리말의 원래 부분 이름 → 사본의 이름
        self.margins_shown: dict[tuple[str, str], str] = {}  # 지금 구역의 (머리말 · 꼬리말, 종류) → 원래 부분 이름
        self.last_of_page = _find_sections_before_a_page(self.word.document.root)
        self.is_new_page = True  # 지금 쪽에 아직 아무것도 놓지 않았다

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
        for kind in ("styles", "theme"):
            if (root := self._read_side_part(kind)) is not None:
                roots[kind] = root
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
        """관계 id — 그림과 링크의 것은 모든 부분이 한 벌을 같이 쓴다."""
        return self.relations.setdefault((kind, target), f"rId{len(self.relations) + 1}")

    def _read_side_part(self, kind: str) -> Element | None:
        """스타일 · 테마 — 없으면 None. 테마는 색과 글꼴의 이름뿐이라 깨졌으면 빼고 그린다(읽기 층이 테마를 보지 않아 여기서 처음 읽는다)."""
        names = find_targets(self.word.document.relationships, kind)[:1]
        with open_package(self.data, self.limits) as archive:
            content = read_entry(archive, names[0], self.limits.max_xml_part_bytes) if names else None
        if content is None:
            return None
        try:
            root = parse_xml(content, self.limits)
        except WordRejected:
            if kind == "theme":
                return None
            raise
        copied = self.formats.copy(root)
        if kind == "theme" and (copied is None or copied.find(_THEME_ELEMENTS) is None):
            return None  # 그리개는 이것이 없으면 멈춘다
        return copied

    # --- 덩이 ---

    def _write_blocks(self, parent: Element, place: str) -> list[Element]:
        """문단과 표 — 읽기 층과 같은 훑기(iter_tagged)라 감싸는 요소(내용 컨트롤 …) 안의 것도 모두 나온다."""
        out: list[Element] = []
        for item, _path in x.iter_tagged(parent, "", x.BLOCK_TAGS):
            if item.tag == x.W_P:
                out.extend(self._write_paragraph(item, place))
            else:
                out.extend(self._write_table(item, _go_inside(place)))
                self.is_new_page = self.is_new_page and place != _BODY
        return out

    def _write_table(self, table: Element, place: str) -> list[Element]:
        rows = []
        for row, _path in x.iter_tagged(table, "", x.ROW_TAGS):
            cells = [_make(x.W_TC, children=[*self.formats.pick(cell, x.W_TC_PR), *self._write_blocks(cell, place)]) for cell, _path in x.iter_tagged(row, "", x.CELL_TAGS)]
            rows.append(_make(x.W_TR, children=[*self.formats.pick(row, x.W_TBL_PR_EX, x.W_TR_PR), *cells]))
        # 떠 있는 표의 자리(tblpPr)는 허용 목록에 없다 — 그리개가 흐름에서 빼, 쪽에 그 표뿐이면 아래가 잘린다
        return [_make(x.W_TBL, children=[*self.formats.pick(table, x.W_TBL_PR, x.W_TBL_GRID), *rows])] if rows else []

    def _write_paragraph(self, element: Element, place: str) -> list[Element]:
        trace = self.traces.get(id(element))
        if trace is None or trace.paragraph is None:  # 읽기 층이 버린 도형(한 그림에 500개 넘게 겹친 것 따위)의 글 — 원문에 없는 글일수록 여기서는 보여야 한다
            return [_make(x.W_P, children=[_make(x.W_R, children=[_make_text("".join(text.text or "" for text in element.iter(x.W_T)))])])]
        paragraph = trace.paragraph
        line = _Line(self.formats)
        for leaf in trace.leaves:
            self._add_leaf(line, leaf, place)
        line.settle_breaks()
        p_pr = element.find(x.W_PPR)
        indent, number_format = read_list_layout(element, self.word.styles, self.word.numbering) if paragraph.number is not None else ({}, None)
        mark = _write_mark(paragraph) if place != _MARGIN else []
        label = self._write_label(paragraph, p_pr, number_format)
        section = [self._write_section(found)] if p_pr is not None and (found := p_pr.find(x.W_SECT_PR)) is not None else []
        if section and id(found) in self.last_of_page and not line.ends_page:
            line.end_page()
        starts_page = place == _BODY and not self.is_new_page and (line.starts_page or starts_new_page(element, self.word.styles))
        if place == _BODY:
            self.is_new_page = line.ends_page
        is_host = bool(line.boxes) and not (line.parts or label or section or starts_page)
        if is_host:
            line.boxes[0][1].insert(0, _make(x.W_P, children=[_make(x.W_PPR, children=[_make(x.W_PSTYLE, {x.W_VAL: HOST_STYLE})]), *mark]))
        boxes = [_write_box(style, blocks) for style, blocks in line.boxes]
        if is_host:
            return boxes
        # 허용 목록에 없어 빠지는 것 — 번호(글로 적었다) · 구역과 앞에서 쪽 나누기(여기서 다시 적는다 — 쪽 맨 앞에서 또 넘기면 빈 쪽이 생긴다) · 떠 있는 틀(그리개가 흐름에서 빼 다른 글을 덮는다)
        props = next(iter(self.formats.pick(element, x.W_PPR)), _make(x.W_PPR))
        kept = [child for child in props if not (indent and child.tag == x.W_IND)]
        moved = self.formats.copy(_make(x.W_IND, indent)) if indent else None
        extra = [*([moved] if moved is not None else []), *([_make(x.W_PAGE_BREAK_BEFORE)] if starts_page else []), *section]
        return [_make(x.W_P, children=[_make(x.W_PPR, children=[*kept, *extra]), *mark, *label, *line.parts]), *boxes]

    def _write_label(self, paragraph: Paragraph, p_pr: Element | None, number_format: Element | None) -> list[Element]:
        """Word가 찍던 번호를 글로 — 글자는 읽기 층이 센 그대로, 서식은 문단 기호의 것 위에 목록 수준의 것(Word의 차례)."""
        number = paragraph.number
        if number is None or not number.label:
            return []
        props: dict[str, Element] = {}
        for source in (*self.formats.pick(p_pr, x.W_RPR), self.formats.copy(number_format) if number_format is not None else None):
            props.update({child.tag: child for child in source} if source is not None else {})
        if number.fmt == "bullet":
            props.pop(x.W_RFONTS, None)  # 기호 글꼴의 글자가 아니라 "•"로 적었다
        return [_make(x.W_R, children=[_make(x.W_RPR, children=props.values()), _make_text(f"{number.label} ")])]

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
        for (tag, which), target in self.margins_shown.items():
            kind = "header" if tag == x.W_HEADER_REF else "footer"
            name = self.margin_names.setdefault(target, f"{kind}{len(self.margin_names) + 1}")
            children.append(_make(tag, {x.W_TYPE: which, x.R_ID: self._relate(kind, f"{name}.xml")}))
        children.extend(self.formats.pick(section, *_SECTION_TAGS))
        tags = {child.tag for child in children}
        children.extend(_make(tag, values) for tag, values in ((x.W_PG_SZ, _PAGE_SIZE), (x.W_PG_MAR, _PAGE_MARGINS)) if tag not in tags)
        return _make(x.W_SECT_PR, children=children)

    # --- 문단 안 ---

    def _add_leaf(self, line: _Line, leaf: Leaf, place: str) -> None:
        tag = leaf.element.tag
        if tag in (x.W_DRAWING, x.W_PICT, x.W_OBJECT):
            self._add_graphic(line, leaf, place)
        elif tag == x.W_TXBX_CONTENT:
            line.add_box(BOX_STYLE, self._write_blocks(leaf.element, _go_inside(place)))
        elif tag in (x.M_OMATH, x.M_OMATH_PARA):
            line.add_part(_write_math(leaf.element))
        elif tag == x.W_LAST_PAGE_BREAK or tag == x.W_BR and leaf.element.get(x.W_TYPE) == "page":
            if place == _BODY:
                line.add_page_break(is_hard=tag == x.W_BR)
        elif tag in (x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE):
            self._add_note(line, leaf, "footnote" if tag == x.W_FOOTNOTE_REFERENCE else "endnote")
        elif not leaf.is_hidden:
            href = leaf.href or ""
            link_id = self._relate("hyperlink", href) if href.lower().startswith(LINK_PREFIXES) else None
            for child in self._write_characters(leaf):
                line.add(child, leaf, link_id)

    def _write_characters(self, leaf: Leaf) -> list[Element]:
        """글자 조각 하나 — 그리개가 모르는 것은 같은 뜻의 아는 것으로."""
        element, tag = leaf.element, leaf.element.tag
        if tag in (x.W_TAB, x.W_PTAB):
            return [_make(x.W_TAB)]
        if tag in (x.W_BR, x.W_CR):
            return [_make(x.W_BR)]  # 단 나눔도 — 그리개는 단을 넘기지 않고 앞뒤 글을 붙인다
        if tag == x.W_SYM:
            name, char = element.get(x.W_FONT, ""), read_sym(element)
            font = SYMBOL_FONTS.get(name.lower(), leaf.font)
            is_plain = bool(font) or ord(char) > 0xFFFF or FONT.fullmatch(name) is None  # 그 밖의 글꼴(수식 기호 …)은 이름이 있어야 그 글자로 보인다
            return _write_text(char, font) if is_plain else [_make_symbol(name, ord(char))]
        if tag == x.W_FLD_CHAR:  # 결과 없이 닫힌 필드 — 읽기 층이 정한 값이나 자리 표시
            (item,) = leaf.items
            return _write_text(item.text, item.font) if isinstance(item, Run) else [_make_text(f"〔{item.text or item.kind}〕")]  # type: ignore[union-attr] -- 필드의 값은 글이나 자리 표시뿐이다
        text = "-" if tag == x.W_NO_BREAK_HYPHEN else read_symex(element) if tag == x.SYMEX else element.text if tag in (x.W_T, x.M_T) else None
        return _write_text(text, leaf.font) if text else []

    def _add_note(self, line: _Line, leaf: Leaf, kind: str) -> None:
        """각주를 가리키는 자리 — 번호는 가리킨 차례(Word와 같다)로 세어 글로, 각주를 쪽 아래에 그리게 하는 표시는 감추는 run에."""
        key = (kind, leaf.element.get(x.W_ID, ""))
        if key not in self.notes:
            return
        if key not in self.note_marks:
            counted = sum(bool(mark) for (other, _), (_, mark) in self.note_marks.items() if other == kind)
            has_own_mark = leaf.element.get(_CUSTOM_MARK) in ("1", "true", "on")
            self.note_marks[key] = (str(len(self.note_marks) + 1), "" if has_own_mark else format_number(counted + 1, _NOTE_FORMATS[kind]))
        note_id, mark = self.note_marks[key]
        if mark:
            line.add_part(_write_note_mark(mark))
        hidden = _make(x.W_RPR, children=[_make(x.W_RSTYLE, {x.W_VAL: NOTE_STYLE})])
        line.add_part(_make(x.W_R, children=[hidden, _make(leaf.element.tag, {x.W_ID: note_id})]))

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
            line.add(self._write_picture(picture.part, picture.cx, picture.cy, element if len(pictures) == 1 else None), leaf)
        for _ in missing:
            line.add(self._write_picture(None), leaf)
        drawings = [item.drawing for item in leaf.items if isinstance(item, DrawingRef)]
        texts = self._write_graphic_text(element, drawings, _go_inside(place))
        is_undrawn = bool(drawings) or not leaf.items or any(isinstance(item, UnknownGraphic) for item in leaf.items if item not in missing)
        if not is_undrawn:
            if texts:
                line.add_box(BOX_STYLE, texts)
            return
        photos = [self._write_picture(shape.part, shape.w, shape.h) for drawing in drawings for shape in drawing.shapes if shape.geom == "pic"]
        content = [*([_make(x.W_P, children=[_make(x.W_R, children=photos)])] if photos else []), *texts]
        if content or place != _MARGIN:  # 머리말의 줄 · 네모는 꾸밈이다 — 쪽마다 "도형" 상자가 서지 않게
            line.add_box(SHAPE_STYLE, content)

    def _write_graphic_text(self, element: Element, drawings: Sequence[ShapeDrawing], place: str) -> list[Element]:
        """도형 · 글상자 안의 글 — 도형이면 위에서 아래로(파일에는 그린 차례로 있다)."""
        spots = {node.index: (shape.y, shape.x) for drawing in drawings for shape in drawing.shapes for node in shape.nodes if isinstance(node, Paragraph)}

        def find_spot(content: Element) -> tuple[int, int]:
            traces = (self.traces.get(id(item)) for item in content.iter(x.W_P))
            return next((spots[trace.paragraph.index] for trace in traces if trace and trace.paragraph and trace.paragraph.index in spots), (0, 0))

        blocks = [block for content in sorted(x.find_outer_textboxes(element), key=find_spot) for block in self._write_blocks(content, place)]
        for item in element.iter(x.A_P):  # 잠긴 캔버스의 글 — 다른 언어(DrawingML)의 문단이다
            if (trace := self.traces.get(id(item))) is not None and trace.paragraph is not None:
                text = "".join(run.text for run in trace.paragraph.runs if isinstance(run, Run))
                blocks.append(_make(x.W_P, children=[*(_write_mark(trace.paragraph) if place != _MARGIN else []), _make(x.W_R, children=[_make_text(text)])]))
        return blocks

    def _write_picture(self, part: str | None, width: int | None = None, height: int | None = None, source: Element | None = None) -> Element:
        """그림 하나를 글 흐름 안에 — 떠 있던 그림도 그렇게 둔다(그리개는 떠 있는 그림을 다른 글 위에 겹쳐 그린다). source는 자르기 · 돌리기를 읽을 원래 그림."""
        image = self.images.get(part or "")
        if image is not None and image.kind in IMAGE_TYPES and image.data:
            name, data = f"{image.sha256[:16]}.{image.kind}", image.data
        else:
            name, data = NO_IMAGE, b"-"
            width, height = width or NO_IMAGE_SIZE[0], height or NO_IMAGE_SIZE[1]
        self.files.setdefault(f"word/media/{name}", data)
        crop = next(source.iter(x.A_SRC_RECT), None) if source is not None else None
        frame = next(source.iter(A_XFRM), None) if source is not None else None
        extent = {"cx": str(width), "cy": str(height)} if width and height else {}  # 크기를 모르면 그림의 제 크기로
        cut = self.formats.copy(crop) if crop is not None else None
        fill = [_make(x.A_BLIP, {x.R_EMBED: self._relate("image", f"media/{name}")}), *([cut] if cut is not None else [])]
        rotation = frame.get("rot", "") if frame is not None else ""
        turn = {"rot": rotation} if _ROTATION_RE.fullmatch(rotation) else {}
        shape = [_make(A_XFRM, turn, [_make(A_OFF, {"x": "0", "y": "0"}), _make(A_EXT, extent)])] if extent else []
        picture = _make(PIC_PIC, children=[_make(_BLIP_FILL, children=fill), _make(PIC_SP_PR, children=shape)])
        graphic = _make(A_GRAPHIC, children=[_make(x.A_GRAPHIC_DATA, {"uri": x.PIC_NS}, [picture])])
        return _make(x.W_DRAWING, children=[_make(x.WP_INLINE, children=[*([_make(x.WP_EXTENT, extent)] if extent else []), graphic])])


def _go_inside(place: str) -> str:
    return _INNER if place == _BODY else place


def _find_sections_before_a_page(root: Element) -> set[int]:
    """다음 구역이 새 쪽에서 시작하는 구역들(요소 id) — Word는 이어서(continuous) 시작한다고 적지 않았거나 종이가 바뀌면 쪽을 넘긴다. 그리개는 넘기지 않고 앞 구역의 종이에 이어 그린다."""

    def read_paper(section: Element) -> list[tuple[str | None, ...]]:
        return [(size.get(x.W_W), size.get(x.w("h"))) for size in section.iter(x.W_PG_SZ)]

    def is_continuous(section: Element) -> bool:
        kind = section.find(x.W_TYPE)
        return kind is not None and kind.get(x.W_VAL) in ("continuous", "nextColumn")

    return {id(section) for section, following in pairwise(root.iter(x.W_SECT_PR)) if not is_continuous(following) or read_paper(section) != read_paper(following)}


def _write_page_break() -> Element:
    return _make(x.W_R, children=[_make(x.W_BR, {x.W_TYPE: "page"})])


def _write_mark(paragraph: Paragraph) -> list[Element]:
    number = str(paragraph.index)
    return [_make(x.W_BOOKMARK_START, {x.W_ID: number, x.W_NAME: MARK_PREFIX + number}), _make(x.W_BOOKMARK_END, {x.W_ID: number})]


def _write_note_mark(text: str) -> Element:
    return _make(x.W_R, children=[_make(x.W_RPR, children=[_make(x.W_VERT_ALIGN, {x.W_VAL: "superscript"})]), _make_text(text)])


def _write_box(style: str, blocks: Sequence[Element]) -> Element:
    """글상자 · 도형의 자리 — 한 칸 표. 화면이 꼴을 얹지 않아도 상자로 보이게 테두리를 직접 적는다."""
    line = {x.W_VAL: "single", x.w("sz"): "4", x.w("color"): "auto"}
    borders = _make(x.w("tblBorders"), children=[_make(x.w(side), line) for side in ("top", "left", "bottom", "right")])
    props = [_make(x.W_TBL_STYLE, {x.W_VAL: style}), _make(x.w("tblW"), {x.W_W: "5000", x.W_TYPE: "pct"}), borders]  # 폭 5000 = 100 %
    row = _make(x.W_TR, children=[_make(x.W_TC, children=blocks or [_make(x.W_P)])])
    return _make(x.W_TBL, children=[_make(x.W_TBL_PR, children=props), _make(x.W_TBL_GRID), row])


# --- 수식 ---


def _write_math(element: Element) -> Element:
    """그리개가 그릴 수 있는 수식은 새로 지어 그대로, 아니면 글로."""
    rebuilt = _rebuild_math(element)
    return rebuilt if rebuilt is not None else _make(x.W_R, children=[_make_text(_read_math_text(element))])


def _rebuild_math(element: Element) -> Element | None:
    """아는 수식 요소만으로 새로 짓는다 — 글(m:t)과 아는 설정만 옮기고, 그릴 수 없는 것이 섞였으면 None."""
    name = _read_math_name(element)
    if name == "r":  # 글자 run — 안에는 그림 · 개체도 들어갈 수 있다(w:pict …), 글만 옮긴다
        text = _make(x.M_T)
        text.text = "".join(part.text or "" for part in element.iter(x.M_T))
        return _make(element.tag, children=[text])
    if name not in _MATH_NAMES:
        return None
    parts: list[Element] = []
    for child in element:
        child_name = _read_math_name(child)
        if child_name == f"{name}Pr":
            parts.append(_make(child.tag, children=[_make(item.tag, {_M_VAL: value}) for item in child if (value := _read_math_setting(item)) is not None]))
        elif child_name.endswith("Pr") or not child_name and next(child.iter(x.M_T), None) is None:
            continue  # 그리개가 보지 않는 설정과, 수식 사이에 낀 글 없는 표지(책갈피 …)
        elif (part := _rebuild_math(child)) is not None:
            parts.append(part)
        else:
            return None
    return _make(element.tag, children=parts) if _MATH_NEEDS.get(name, set()) <= {_read_math_name(part) for part in parts} else None


def _read_math_name(element: Element) -> str:
    """수식 이름공간의 이름 — 다른 이름공간이면 ""."""
    space, _, name = element.tag.rpartition("}")
    return name if space == f"{{{x.M_NS}" else ""


def _read_math_setting(element: Element) -> str | None:
    kind, value = _MATH_SETTINGS.get(_read_math_name(element)), element.get(_M_VAL)
    if kind is None or value is None:
        return None
    is_fit = kind.fullmatch(value) is not None if isinstance(kind, re.Pattern) else value in kind
    return value if is_fit else None


def _read_math_text(element: Element) -> str:
    """수식의 글 — 글자만 이으면 1/2이 12로, 10의 -3승이 10-3으로 읽히니 사이의 뜻을 적는다."""
    name = x.get_local_name(element.tag)
    if name == "r":
        return "".join(text.text or "" for text in element.iter(x.M_T))
    parts = [(x.get_local_name(child.tag), _read_math_text(child)) for child in element if not x.get_local_name(child.tag).endswith("Pr")]
    if name == "f":
        return "/".join(f"({text})" for _, text in parts)
    text = "".join({"sup": "^", "sub": "_"}.get(part, "") + (f"({text})" if part in ("sup", "sub") else text) for part, text in parts if text)
    if name == "nary":
        symbol = element.find(f"{{{x.M_NS}}}naryPr/{{{x.M_NS}}}chr")
        return f"{symbol.get(_M_VAL, '∫') if symbol is not None else '∫'}{text}"
    return {"d": f"({text})", "rad": f"√({text})"}.get(name, text)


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
