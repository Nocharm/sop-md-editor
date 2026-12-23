"""구조 나무 읽기 — docx를 문단(run 목록) · 표 · 그림 · 도형 · 각주 · 머리말/꼬리말 · 책갈피의 WordTree로 읽는다(방언 변환은 W2).

시제품 wordtree.py를 이 꼴로 옮겼다 — 출처: sop-archivist backend/app/sop/extract/docx_reader.py의 읽기 아랫단(2026-12-22 복사 후 수정).
추출기가 납작한 블록으로 펴며 잃던 것을 나무에 남긴다: 첨자 · Symbol 글꼴 글자(w:sym) · 굵게 · 기울임 · 지움 · 링크 · 목록 수준과 번호 형식 ·
각주 자리 · 숨긴 글 표시 · 도형 글 · 도형 연결선 양 끝 · 도형 묶음 속 사진 · 수식의 위 · 아래 첨자 · 필드의 결과 없는 값(양식 체크상자 등).
이 모듈의 실패 조건은 "글이나 수가 조용히 사라지거나 바뀐다"다 — 옮기지 못하는 것은 버리지 않고 자리 표시(Placeholder · UnknownGraphic)나 counts로 남긴다.
읽는 도중 어떤 입력에서도 재귀가 깊어지지 않는다 — XML 깊이는 package.parse_xml이 막고(MAX_XML_DEPTH), 넘쳐도 RecursionError는 거절로 바뀐다.
"""

import hashlib
import posixpath
import re
import struct
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import NamedTuple
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.drawing import A_XFRM, read_lone_shape, read_shape_drawing
from app.word.numbering import (
    Numbering,
    Style,
    list_format_layers,
    load_numbering,
    load_styles,
    read_para_style,
    read_symbol_font,
)
from app.word.package import Part, find_main_part, find_targets, load_part, open_package, parse_xml, read_entry
from app.word.revisions import accept_revisions
from app.word.text import SYMBOL_FONTS
from app.word.types import (
    ALT_CHUNK,
    INVALID_FORMAT,
    INVALID_XML,
    MAX_BOOKMARK_CHARS,
    MAX_BOOKMARKS_PER_PARAGRAPH,
    MAX_HREF_CHARS,
    MAX_PATH_CHARS,
    MAX_TITLE_CHARS,
    NOT_DOCX,
    TOO_DEEP,
    TOO_LARGE,
    Break,
    DrawingRef,
    ImageFile,
    ImageRef,
    Inline,
    Node,
    Note,
    NoteRef,
    Paragraph,
    Placeholder,
    RevisionSummary,
    Run,
    Table,
    TableCell,
    TableRow,
    TextBox,
    TreeCounts,
    UnknownGraphic,
    WordLimits,
    WordRejected,
    WordTree,
)

TOC_STYLE, TOC_FIELD, TOC_SDT, TOC_LEADER = "style", "field", "sdt", "leader"
TOC_GALLERY = "table of contents"  # 목차 구성 요소(w:sdt)의 docPartGallery 값
_TOC_FIELD_RE = re.compile(r"\s*TOC\b", re.IGNORECASE)  # 필드 코드 머리
_DOT_LEADER_RE = re.compile(r"[.·]{4,}|…{2,}")  # 타자로 친 점 끌기
_HALF_BOOKMARK_RE = re.compile(r"(eng|kor)(?:chap\d+)?", re.IGNORECASE)
_HALF_STYLE_RE = re.compile(r"\[(eng|kor)\]$", re.IGNORECASE)
MAX_FIELD_CODE_CHARS = 4096  # 필드 코드를 모아 읽는 길이 — 이름 · 주소 · 기호 번호를 읽기에 충분하다
_VML_EMU_PER_UNIT = {"pt": 12_700, "in": 914_400, "cm": 360_000, "mm": 36_000}
_VML_LENGTH_RE = re.compile(r"(?:^|;)\s*(width|height)\s*:\s*(\d+(?:\.\d+)?)\s*([a-z]*)\s*(?=;|$)", re.IGNORECASE)
MAX_EMU = 2_147_483_647  # 조작한 큰 크기는 크기 없음으로 본다
_REPLACEMENT_CHAR = chr(0xFFFD)
_BOX_CHECKED, _BOX_UNCHECKED = "☑", "☐"
_HIDDEN_MARKER_FIELDS = frozenset({"xe", "tc", "ta", "rd", "nocomp"})  # 색인 · 목차 항목 표시 — 화면에 아무것도 그리지 않는 필드
_CONTAINER_TAGS = x.BLOCK_TAGS | {x.W_BOOKMARK_START}  # 칸 · 본문 바로 아래에서 볼 것 — 문단 밖에서 시작하는 책갈피도 있다
_LIMIT_NOTE_KINDS = (("footnotes", x.W_FOOTNOTE, "footnote"), ("endnotes", x.W_ENDNOTE, "endnote"))
# 필드 코드 구간에서는 건너뛰는 글 · 그림 · 수식 요소 — 필드 표지(fldChar)와 감싸는 요소는 건너뛰지 않는다
_LEAF_TAGS = frozenset({
    x.W_T, x.M_T, x.M_OMATH, x.M_OMATH_PARA, x.W_TAB, x.W_PTAB, x.W_CR, x.W_NO_BREAK_HYPHEN, x.W_SOFT_HYPHEN, x.W_BR, x.W_SYM, x.SYMEX,
    x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE, x.W_DRAWING, x.W_PICT, x.W_OBJECT, x.W_TXBX_CONTENT,
})
# 숨긴 run에 들었으면 그 글과 함께 숨는 것 — 글(w:t …)은 표시를 달아 나무에 남기고, 이것은 빼고 센다
_HIDDEN_OBJECT_TAGS = frozenset({x.W_DRAWING, x.W_PICT, x.W_OBJECT, x.W_TXBX_CONTENT, x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE})
PAGE_FIELDS = frozenset({"page", "section", "sectionpages"})  # 쪽마다 값이 다른 필드 — 파일에는 마지막에 저장한 쪽의 것 하나뿐이다
_SYMBOL_CODE_RE = re.compile(r"symbol\s+(0x[0-9a-fA-F]+|\d+)", re.IGNORECASE)
_SYMBOL_FONT_RE = re.compile(r'\\f\s+(?:"([^"]+)"|(\S+))')
_HYPERLINK_TARGET_RE = re.compile(r'hyperlink\s+(?:\\[a-z]\s+)*(?:"([^"]*)"|([^\s\\]+))', re.IGNORECASE)
_HYPERLINK_PLACE_RE = re.compile(r'hyperlink\s+(?:""\s*)?\\l\s+(?:"([^"]*)"|([^\s\\]+))', re.IGNORECASE)  # 문서 안 이동 — 앞에 파일 이름이 있으면 딴 문서의 자리다
_REFERENCE_RE = re.compile(r'ref\s+"?([^\s"\\]+)"?(.*)', re.IGNORECASE | re.DOTALL)
_NUMBER_SWITCH_RE = re.compile(r"\\[rnw](?![a-z])", re.IGNORECASE)  # REF가 책갈피의 글 대신 문단 번호를 보이게 하는 스위치
_POSITION_SWITCH_RE = re.compile(r"\\p(?![a-z])", re.IGNORECASE)  # 번호 뒤에 "위" · "아래"를 덧붙이는 스위치


class LinkTo(NamedTuple):
    """링크가 가는 곳 — 꼴은 types.Run의 href · shows_number."""

    href: str
    shows_number: bool = False

    @property
    def outside(self) -> str | None:
        return None if self.href.startswith("#") else self.href


@dataclass(frozen=True)
class RunFormat:
    """run의 글자 서식 — 스타일까지 쌓은 결과(read_format)."""

    bold: bool = False
    italic: bool = False
    strike: bool = False
    double_strike: bool = False
    vert: str = ""
    font: str = ""
    hidden: bool = False
    underline: bool = False
    colored: bool = False

    @property
    def is_struck(self) -> bool:
        """지운 글인가 — 한 줄과 두 줄은 서로 끄지 않는 딴 서식이다(두 줄만 끈 run에도 한 줄이 남아 있다)."""
        return self.strike or self.double_strike


@dataclass(frozen=True)
class _Ctx:
    """지금 읽는 부분의 관계 — 그림 관계 id → zip 경로, 바깥 주소 관계 id → 주소 글."""

    targets: dict[str, str]
    externals: dict[str, str]


@dataclass(frozen=True)
class Leaf:
    """문단에서 화면에 보이는 조각 하나의 원래 요소 — 필드 코드 · 지운 글 · 고르지 않은 갈래는 여기 없다."""

    element: Element  # w:t · w:tab · w:drawing …, 결과 없이 닫힌 필드의 값이면 닫는 w:fldChar
    run: Element | None  # 그것이 든 w:r — 서식(w:rPr)이 여기 있다
    href: str | None  # 바깥 링크 주소
    fmt: RunFormat  # 그 run의 서식 — 숨김 · 취소선 · 첨자 · 기호 글꼴의 판정이 나무의 Run과 같다
    page_field: str  # 쪽마다 값이 다른 필드(PAGE_FIELDS)의 결과면 그 이름, 아니면 ""
    items: tuple[Inline, ...]  # 나무에 넣은 조각 — 앞 글에 이어 붙었거나 버린 꾸밈 도형이면 없다


@dataclass
class ParagraphTrace:
    """읽은 문단 하나와 그 요소 — 보기용 사본(view_copy)이 나무와 같은 판정으로 다시 쓴다."""

    element: Element  # w:p, 잠긴 캔버스의 글이면 a:p
    leaves: list[Leaf] = field(default_factory=list)
    is_hidden: bool = False  # 문단 기호까지 숨겨 Word에 줄째 보이지 않는다
    paragraph: Paragraph | None = None  # 다 읽은 뒤에 찬다


@dataclass(frozen=True)
class WordSources:
    """나무와 그것을 읽은 요소들 — 부분은 모두 변경 추적을 받아들인 모습이다."""

    tree: WordTree
    document: Part
    margins: tuple[Part, ...]  # 머리말 · 꼬리말
    notes: tuple[tuple[Note, Element], ...]
    paragraphs: tuple[ParagraphTrace, ...]  # Paragraph.index 차례
    hidden_row_ids: frozenset[int]  # Word에 보이지 않아 나무에 없는 표 행의 요소(w:tr) id
    styles: dict[str, Style]
    numbering: Numbering


@dataclass
class _ParaState:
    path: str
    base: dict[str, object]  # 문단 스타일의 글자 서식 바탕
    runs: list[Inline] = field(default_factory=list)
    bookmarks: list[str] = field(default_factory=list)
    boxes: int = 0  # 이 문단에서 읽은 글상자 수 — 글상자 안 문단 경로를 유일하게 한다
    run: Element | None = None  # 지금 읽는 w:r
    simple_field: str = ""  # 지금 읽는 w:fldSimple의 이름
    leaves: list[Leaf] | None = None  # 자취를 남기는 읽기에서만

    def add_bookmark(self, name: str) -> None:
        if name and len(self.bookmarks) < MAX_BOOKMARKS_PER_PARAGRAPH:
            self.bookmarks.append(name[:MAX_BOOKMARK_CHARS])


@dataclass
class _Field:
    """열려 있는 필드 하나 — 코드 구간(begin ~ separate)의 글은 화면에 안 보이는 코드라 건너뛴다."""

    phase: str = "code"  # code | result
    code: str = ""
    ff: Element | None = None  # 옛 양식 필드의 값(w:ffData)
    has_result: bool = False  # 결과 구간에 글 · 그림이 하나라도 나왔다
    # 아래 둘은 separate에서 코드를 한 번만 읽어 둔다(결과 run마다 다시 읽지 않는다)
    name: str = ""
    link: LinkTo | None = None


class _FieldStack:
    """필드 begin · separate · end를 따라가는 상태 — 나무 읽기와 누락 대조용 글 모으기가 같은 규칙으로 코드 구간을 건너뛴다."""

    def __init__(self) -> None:
        self.items: list[_Field] = []

    def in_code(self) -> bool:
        return any(item.phase == "code" for item in self.items)

    def begin(self, ff: Element | None) -> None:
        self.items.append(_Field(ff=ff))

    def separate(self) -> None:
        if self.items and self.items[-1].phase == "code":
            self.items[-1].phase = "result"
            self.items[-1].name = _field_name(self.items[-1].code)
            self.items[-1].link = _read_field_link(self.items[-1].code)

    def end(self) -> _Field | None:
        return self.items.pop() if self.items else None

    def add_code(self, text: str) -> None:
        if self.items and self.items[-1].phase == "code" and len(self.items[-1].code) < MAX_FIELD_CODE_CHARS:
            # 더한 뒤 자른다 — 한 조각이 상한을 넘게 길어도 코드는 상한까지만 든다
            self.items[-1].code = (self.items[-1].code + text[:MAX_FIELD_CODE_CHARS])[:MAX_FIELD_CODE_CHARS]

    def mark_result(self) -> None:
        for item in self.items:
            if item.phase == "result":
                item.has_result = True

    def get_link(self) -> LinkTo | None:
        return next((item.link for item in reversed(self.items) if item.phase == "result" and item.link is not None), None)

    def get_result_name(self) -> str:
        """지금 결과를 읽고 있는 가장 안쪽 필드의 이름."""
        return self.items[-1].name if self.items and self.items[-1].phase == "result" else ""

    def drop_unclosed(self) -> int:
        """문단이 끝났는데 코드 구간에 머문 필드를 버린다 — 코드는 문단을 넘지 않으므로 닫는 표지를 잃은 필드다. 버린 수."""
        dropped = 0
        while self.items and self.items[-1].phase == "code":
            self.items.pop()
            dropped += 1
        return dropped


@dataclass
class _Counts:
    hidden_chars: int = 0
    hidden_objects: int = 0
    comments: int = 0
    underline_runs: int = 0
    color_runs: int = 0
    equations: int = 0
    unknown_graphics: int = 0
    textboxes: int = 0
    fields: int = 0
    page_breaks: int = 0
    math_parts: int = 0
    unknown_fields: int = 0
    unclosed_fields: int = 0
    decorative_shapes: int = 0
    empty_tables: int = 0


def read_word(data: bytes, limits: WordLimits | None = None) -> WordTree:
    """docx 바이트 → 구조 나무. 받지 않는 파일은 WordRejected(code)를 던진다."""
    limits = limits or WordLimits()
    try:
        return read_sources(data, limits, keeps_trace=False).tree
    except RecursionError as error:
        raise WordRejected(TOO_DEEP, "recursion") from error


def read_sources(data: bytes, limits: WordLimits, *, keeps_trace: bool = True) -> WordSources:
    """docx 바이트 → 나무와 그것을 읽은 요소들. keeps_trace가 아니면 문단의 자취를 남기지 않는다(나무만 쓰는 읽기의 메모리)."""
    with open_package(data, limits) as archive:
        main = find_main_part(archive, limits)
        if main not in archive.NameToInfo:
            raise WordRejected(NOT_DOCX)
        document = load_part(archive, main, limits, max_bytes=limits.max_document_xml_bytes)
        rels = document.relationships
        headers = [load_part(archive, name, limits) for name in find_targets(rels, "header")]
        footers = [load_part(archive, name, limits) for name in find_targets(rels, "footer")]
        note_parts = [
            (kind, tag, load_part(archive, name, limits))
            for rel_kind, tag, kind in _LIMIT_NOTE_KINDS
            for name in find_targets(rels, rel_kind)[:1]
        ]
        roots = [part.root for part in (document, *headers, *footers, *(item[2] for item in note_parts))]
        _check_alt_chunk(roots)
        referring = roots[: 1 + len(headers) + len(footers)]
        references_before = _list_note_references(referring)
        summary = [0, 0, 0, 0]
        for root in roots:
            counts = accept_revisions(root)
            summary = [a + b for a, b in zip(summary, (counts.insertions, counts.deletions, counts.moves, counts.format_changes), strict=True)]
        # 참조가 지운 글에 들어 있던 주석은 수락하면 문서에서 사라진다 — 읽지 않는다(참조가 원래 없던 주석은 그대로 읽는다)
        references_after = _list_note_references(referring)
        dropped_notes = {tag: references_before[tag] - references_after[tag] for tag in (x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE)}

        styles = load_styles(archive, rels, limits)
        numbering = load_numbering(archive, rels, styles, limits)
        reader = _Reader(archive, limits, styles, numbering, keeps_trace=keeps_trace)
        body = document.root.find(x.W_BODY)
        if body is None:
            raise WordRejected(INVALID_FORMAT, "no_body")
        reader.toc_ids = _find_toc_paragraphs(body)
        body_nodes = reader.read_container(body, f"{document.label}/body", _ctx_of(document))
        raw_texts = reader.list_raw_texts(body)
        header_nodes = tuple(reader.read_container(p.root, p.label, _ctx_of(p)) for p in headers)
        footer_nodes = tuple(reader.read_container(p.root, p.label, _ctx_of(p)) for p in footers)
        notes: list[tuple[Note, Element]] = []
        for kind, tag, part in note_parts:
            reference = x.W_FOOTNOTE_REFERENCE if tag == x.W_FOOTNOTE else x.W_ENDNOTE_REFERENCE
            for note, note_path in x.iter_tagged(part.root, part.label, {tag}):
                note_id = note.get(x.W_ID, "")
                if note.get(x.W_TYPE) in x.SEPARATOR_NOTE_TYPES or note_id in dropped_notes[reference]:
                    continue
                notes.append((Note(kind, note_id, reader.read_container(note, note_path, _ctx_of(part))), note))
        tree = WordTree(
            body=body_nodes, headers=header_nodes, footers=footer_nodes, notes=tuple(note for note, _ in notes),
            images=tuple(reader.images.values()), counts=TreeCounts(**vars(reader.counts)),
            revisions=RevisionSummary(*summary), has_language_halves=_has_language_halves(body, styles),
            core_title=_read_core_title(archive, limits), raw_texts=tuple(raw_texts), hidden_rows=tuple(reader.hidden_rows),
        )
        return WordSources(tree, document, (*headers, *footers), tuple(notes), tuple(reader.traces), frozenset(reader.hidden_row_ids), styles, numbering)


def _ctx_of(part: Part) -> _Ctx:
    return _Ctx(part.get_rel_targets(), part.get_rel_externals())


def _check_alt_chunk(roots: Iterable[Element]) -> None:
    """altChunk(다른 문서를 끼운 것)와 subDoc(마스터 문서의 하위 문서)은 받지 않는다 — 그 글이 이 파일 안에 없다."""
    if any(element.tag in (x.W_ALT_CHUNK, x.W_SUB_DOC) for root in roots for element in root.iter()):
        raise WordRejected(ALT_CHUNK)


def _list_note_references(roots: Iterable[Element]) -> dict[str, set[str]]:
    """주석 참조 종류마다 본문 · 머리말 · 꼬리말이 가리키는 주석 id."""
    found: dict[str, set[str]] = {x.W_FOOTNOTE_REFERENCE: set(), x.W_ENDNOTE_REFERENCE: set()}
    for root in roots:
        for element in root.iter():
            bucket = found.get(element.tag)
            if bucket is not None and element.get(x.W_ID) is not None:
                bucket.add(element.get(x.W_ID, ""))
    return found


def _read_core_title(archive: zipfile.ZipFile, limits: WordLimits) -> str:
    """docProps/core.xml의 제목 — 문서 글이 아니라 곁 정보라 이 부분만 깨졌으면 제목 없이 읽는다."""
    content = read_entry(archive, x.CORE_PART, limits.max_xml_part_bytes)
    if content is None:
        return ""
    try:
        root = parse_xml(content, limits)
    except WordRejected as error:
        if error.code in (INVALID_XML, TOO_DEEP) or (error.code == TOO_LARGE and error.what == "elements"):
            return ""
        raise
    return next((el.text or "" for el in root.iter() if el.tag == x.DC_TITLE), "")[:MAX_TITLE_CHARS]


def _has_language_halves(body: Element, styles: dict[str, Style]) -> bool:
    """본문에 한글 절반과 영어 절반을 가르는 강한 신호가 둘 다 있는지 — 절반 책갈피 한 쌍, 또는 절반마다 따로 쓴 문단 스타일 한 쌍."""
    bookmarks = {
        match.group(1).lower()
        for element in body.iter(x.W_BOOKMARK_START)
        if (match := _HALF_BOOKMARK_RE.fullmatch(element.get(x.W_NAME, ""))) is not None
    }
    if len(bookmarks) == 2:
        return True
    style_halves: set[str] = set()
    for element in body.iter(x.W_PSTYLE):
        style_id = element.get(x.W_VAL, "")
        style = styles.get(style_id)
        match = _HALF_STYLE_RE.search((style.name if style is not None and style.name else style_id).strip())
        if match is not None:
            style_halves.add(match.group(1).lower())
    return len(style_halves) == 2


@dataclass
class _TocField:
    code: str = ""
    in_result: bool = False
    is_toc: bool = False
    paragraphs: set[int] = field(default_factory=set)


def _find_toc_paragraphs(body: Element) -> dict[int, set[str]]:
    """본문에서 목차 안에 든 문단 요소 id → 까닭 — TOC 필드의 결과 글이 든 문단("field"), 목차 구성 요소 안 문단("sdt").

    필드 까닭은 그 필드의 end를 만났을 때만 확정한다 — 닫는 표지를 잃은 TOC 필드가 뒤 본문 전체를 목차로 만들지 않게.
    """
    found: dict[int, set[str]] = {}
    for sdt in body.iter(x.W_SDT):
        gallery = sdt.find(f"{x.W_SDT_PR}/{x.W_DOC_PART_OBJ}/{x.W_DOC_PART_GALLERY}")
        if gallery is not None and gallery.get(x.W_VAL, "").strip().lower() == TOC_GALLERY:
            for paragraph in sdt.iter(x.W_P):
                found.setdefault(id(paragraph), set()).add(TOC_SDT)
    # 필드는 begin … (코드) … separate … (결과) … end로 문단을 넘어 이어지고 결과 안에 다른 필드(HYPERLINK · PAGEREF)를 품는다
    open_fields: list[_TocField] = []
    paragraph: Element | None = None
    for element in body.iter():
        tag = element.tag
        if tag == x.W_P:
            paragraph = element
        elif tag == x.W_FLD_CHAR:
            kind = element.get(x.W_FLD_CHAR_TYPE)
            if kind == "begin":
                open_fields.append(_TocField())
            elif kind == "separate" and open_fields:
                state = open_fields[-1]
                state.in_result, state.is_toc = True, _TOC_FIELD_RE.match(state.code) is not None
            elif kind == "end" and open_fields:
                state = open_fields.pop()
                if state.is_toc:
                    for paragraph_id in state.paragraphs:
                        found.setdefault(paragraph_id, set()).add(TOC_FIELD)
        elif tag == x.W_INSTR_TEXT and open_fields and not open_fields[-1].in_result:
            open_fields[-1].code = f"{open_fields[-1].code}{element.text or ''}"[:MAX_FIELD_CODE_CHARS]
        elif tag == x.W_T and paragraph is not None:
            for state in open_fields:
                if state.is_toc:
                    state.paragraphs.add(id(paragraph))
    return found


def _fit_path(path: str) -> str:
    """xml 경로를 길이 상한에 맞춘다 — 넘치면 첫 조각(부분 이름)과 끝을 남기고 가운데를 "/…/"로 줄인다."""
    if len(path) <= MAX_PATH_CHARS:
        return path
    head = path.split("/", 1)[0] + "/…/"
    return head + path[len(path) - (MAX_PATH_CHARS - len(head)) :]


def _has_dot_tab(paragraph: Element) -> bool:
    """문단이 점 끌기 탭 위치를 직접 정했는지(w:tabs/w:tab w:leader="dot")."""
    p_pr = paragraph.find(x.W_PPR)
    tabs = p_pr.find(x.W_TABS) if p_pr is not None else None
    return tabs is not None and any(tab.get(x.W_LEADER) == "dot" for tab in tabs)


def _read_field_link(code: str) -> LinkTo | None:
    """필드가 가는 곳 — HYPERLINK의 바깥 주소나 문서 안 자리(\\l), 상호 참조(REF)의 책갈피. PAGEREF는 쪽 번호라 앱에 갈 곳이 없다("#"). 그 밖의 필드와 딴 문서 안의 자리는 None."""
    stripped = code.strip()
    name = _field_name(stripped)
    if name == "pageref":
        return LinkTo("#")
    if name == "ref":
        found = _REFERENCE_RE.match(stripped)
        if found is None:
            return None
        shows_number = _NUMBER_SWITCH_RE.search(found.group(2)) is not None and _POSITION_SWITCH_RE.search(found.group(2)) is None
        return _to_bookmark(found.group(1), shows_number=shows_number)
    if name != "hyperlink":
        return None
    if re.search(r"\\l\b", stripped) is not None:
        place = _HYPERLINK_PLACE_RE.match(stripped)
        return _to_bookmark(place.group(1) or place.group(2) or "") if place is not None else None
    match = _HYPERLINK_TARGET_RE.match(stripped)
    target = (match.group(1) or match.group(2) or "") if match is not None else ""
    return LinkTo(target[:MAX_HREF_CHARS]) if target else None


def _read_hyperlink(element: Element, ctx: _Ctx) -> LinkTo | None:
    """하이퍼링크 요소(w:hyperlink) — 바깥 주소가 있으면 그것, 없으면 문서 안의 책갈피."""
    address, anchor = ctx.externals.get(element.get(x.R_ID, "")), element.get(x.W_ANCHOR, "")
    return LinkTo(address) if address else _to_bookmark(anchor) if anchor else None


def _to_bookmark(name: str, *, shows_number: bool = False) -> LinkTo:
    return LinkTo(f"#{name[:MAX_BOOKMARK_CHARS]}", shows_number)


def _field_name(code: str) -> str:
    stripped = code.strip()
    return stripped.split(None, 1)[0].lower() if stripped else ""


def _symbol_char(number: int) -> str | None:
    if number <= 0 or number > 0x10FFFF or 0xD800 <= number <= 0xDFFF:
        return None
    return chr(number)


def read_sym(element: Element) -> str:
    """기호 글꼴의 글자(w:sym) — 저장할 수 없는 코드(NUL · 짝 없는 서로게이트)는 U+FFFD, 코드가 아니면 거절."""
    try:
        code = int(element.get(x.W_CHAR, ""), 16)
        char = chr(code)
    except (ValueError, OverflowError) as error:
        raise WordRejected(INVALID_FORMAT, "sym") from error
    return _REPLACEMENT_CHAR if code == 0 or 0xD800 <= code <= 0xDFFF else char


def read_symex(element: Element) -> str | None:
    """Word 2016+ 기호(이모지 · 글꼴 밖 기호)의 글자 — Choice에는 w:t가 없고 글자 코드만 있다. 읽지 못하면 None."""
    return _symbol_char(_hex_or_zero(element.get(f"{{{x.SYMEX_NS}}}char", "")))


def read_field_fallback(item: _Field) -> Inline | None:
    """결과 없이 닫힌 필드가 화면에 보이던 값 — 옛 양식 체크상자 · 드롭다운 · 입력, SYMBOL, EQ. 못 알아보는 필드는 자리 표시.

    색인 항목처럼 원래 아무것도 안 그리는 필드와 코드도 없는 빈 필드는 None.
    """
    ff = item.ff
    if ff is not None:
        box = ff.find(x.W_CHECK_BOX)
        if box is not None:
            checked, default = box.find(x.W_CHECKED), box.find(x.W_DEFAULT)
            return Run(_BOX_CHECKED if x.is_on(checked if checked is not None else default) else _BOX_UNCHECKED)
        dropdown = ff.find(x.W_DD_LIST)
        if dropdown is not None:
            entries = [entry.get(x.W_VAL, "") for entry in dropdown.findall(x.W_LIST_ENTRY)]
            chosen = x.read_int(dropdown.find(x.W_RESULT), 0)
            return Run(entries[chosen]) if chosen < len(entries) and entries[chosen] else Placeholder("field", "formdropdown")
        text_input = ff.find(x.W_TEXT_INPUT)
        if text_input is not None:
            default_text = text_input.find(x.W_DEFAULT)
            value = default_text.get(x.W_VAL, "") if default_text is not None else ""
            return Run(value) if value else None
    name = _field_name(item.code)
    if not name or name in _HIDDEN_MARKER_FIELDS:
        return None
    if name == "symbol":
        match = _SYMBOL_CODE_RE.match(item.code.strip())
        if match is not None:
            raw = match.group(1)
            number = int(raw, 16) if raw.lower().startswith("0x") else int(raw) if len(raw) <= 7 else 0
            font_match = _SYMBOL_FONT_RE.search(item.code)
            font = SYMBOL_FONTS.get((font_match.group(1) or font_match.group(2) or "").lower(), "") if font_match is not None else ""
            if font and 0 < number < 256:
                return Run(chr(0xF000 + number), font=font, is_symbol=True)
            char = _symbol_char(number)
            if char is not None:
                return Run(char)
    if name == "eq":
        inner = item.code[item.code.find("(") + 1 : item.code.rfind(")")] if "(" in item.code and ")" in item.code else ""
        return Placeholder("field", "eq", re.sub(r"\\[a-z]\([^)]*\)|\\[a-z]", "", inner.replace(",", "")).strip() or inner.replace(",", "").strip())
    return Placeholder("field", name)


def _read_rpr(rpr: Element) -> dict[str, object]:
    """w:rPr 하나에서 적힌 것만 — 안 적힌 것은 키가 없다(스타일 · 상위 값이 남는다)."""
    props: dict[str, object] = {}
    for tag, key in ((x.W_B, "bold"), (x.W_I, "italic"), (x.W_STRIKE, "strike"), (x.W_DSTRIKE, "double_strike"), (x.W_VANISH, "hidden")):
        node = rpr.find(tag)
        if node is not None:
            props[key] = x.is_on(node)
    vert, position = rpr.find(x.W_VERT_ALIGN), rpr.find(x.W_POSITION)
    if vert is not None or position is not None:
        # 글자를 올리거나 내려(반 포인트, 1.5pt 이상) 첨자를 흉내 낸 것 — vertAlign이 없거나 제자리여도 10⁶이 106이 되지 않게
        raised = x.parse_int(position.get(x.W_VAL)) if position is not None else 0
        script = {"superscript": "sup", "subscript": "sub"}.get(vert.get(x.W_VAL, ""), "") if vert is not None else ""
        props["vert"] = script or ("sup" if raised >= 3 else "sub" if raised <= -3 else "")
    under = rpr.find(x.W_U)
    if under is not None:
        props["underline"] = under.get(x.W_VAL, "single") != "none"
    color, light = rpr.find(x.W_COLOR), rpr.find(x.W_HIGHLIGHT)
    if color is not None or light is not None:
        props["colored"] = (color is not None and color.get(x.W_VAL, "auto").lower() not in ("auto", "000000")) or light is not None
    font = read_symbol_font(rpr)
    if font is not None:
        props["font"] = font  # 일반 글꼴을 직접 주면 스타일에서 물려받은 Symbol을 이긴다
    return props


def read_base(run_props: Iterable[Element]) -> dict[str, object]:
    """문단 스타일 사슬(부모 → 자기)의 글자 서식 — 문단 안 모든 run의 바탕."""
    base: dict[str, object] = {}
    for rpr in run_props:
        base.update(_read_rpr(rpr))
    return base


def read_format(layers: Iterable[Element], base: Mapping[str, object] = MappingProxyType({})) -> RunFormat:
    """서식 층(w:rPr — numbering.list_format_layers)을 바탕 위에 차례로 얹은 것 — 뒤의 것이 이긴다."""
    return RunFormat(**{**base, **read_base(layers)})  # type: ignore[arg-type] -- 키 이름이 RunFormat 칸과 같다


class _Reader:
    def __init__(self, archive: zipfile.ZipFile, limits: WordLimits, styles: dict[str, Style], numbering: Numbering, *, keeps_trace: bool) -> None:
        self.archive = archive
        self.limits = limits
        self.styles = styles
        self.numbering = numbering
        self.counts = _Counts()
        self.images: dict[str, ImageFile] = {}
        self.image_bytes = 0
        self.toc_ids: dict[int, set[str]] = {}
        self.fields = _FieldStack()
        self.nodes = 0
        self.keeps_trace = keeps_trace
        self.traces: list[ParagraphTrace] = []
        self.paragraph_count = 0
        self.shown_count = 0  # 지금까지 읽은 문단 · 표 행 가운데 Word에 보이는 것 — 숨긴 행 안에 보이는 것이 있는지 본다
        self.hidden_rows: list[TableRow] = []
        self.hidden_row_ids: set[int] = set()
        self.loose_bookmarks: list[str] = []  # 문단 밖에서 시작한 책갈피 — 바로 다음 문단의 것이다

    def _bump(self) -> None:
        self.nodes += 1
        if self.nodes > self.limits.max_tree_nodes:
            raise WordRejected(TOO_LARGE, "nodes", self.limits.max_tree_nodes)

    def _open_paragraph(self, element: Element) -> tuple[int, ParagraphTrace | None]:
        """문단 하나를 읽기 시작한다 — (읽은 차례, 자취). 안에 든 문단을 읽기 전에 불러야 차례가 화면에 놓인 차례다."""
        self.paragraph_count += 1
        trace = ParagraphTrace(element) if self.keeps_trace else None
        if trace is not None:
            self.traces.append(trace)
        return self.paragraph_count, trace

    # --- 글 안 ---

    def _text_reader(self, state: _ParaState, ctx: _Ctx) -> Callable[[Element], tuple[Node, ...]]:
        """글상자 · 도형 안 글을 읽는 함수 — 이 문단 경로 아래 txbx[n]으로 경로를 유일하게 한다."""

        def read(content: Element) -> tuple[Node, ...]:
            state.boxes += 1
            self.counts.textboxes += 1
            return self.read_container(content, f"{state.path}/txbx[{state.boxes}]", ctx)

        return read

    def _append(self, state: _ParaState, item: Inline) -> None:
        self._bump()
        state.runs.append(item)
        self.fields.mark_result()

    def _walk(self, parent: Element, fmt: RunFormat, link: LinkTo | None, state: _ParaState, ctx: _Ctx) -> None:
        for child in parent:
            tag = child.tag
            if tag == x.W_INSTR_TEXT:
                self.fields.add_code(child.text or "")
                continue
            if tag == x.W_FLD_CHAR:
                self._read_field_char(child, state, fmt)
                continue
            if tag in x.INLINE_SKIP_TAGS:
                continue
            if tag in _LEAF_TAGS and self.fields.in_code():
                self.fields.mark_result()  # 안쪽 필드의 결과가 바깥 필드의 코드 구간에 있어도 그 안쪽 필드는 결과가 있는 것이다
                continue  # 필드 코드 구간 — 화면에 안 보이는 글(안쪽 필드의 결과도)
            if fmt.hidden and (tag in _HIDDEN_OBJECT_TAGS or tag == x.W_BR):
                self.counts.hidden_objects += tag != x.W_BR
                continue
            start = len(state.runs)
            if tag == x.W_R:
                own = read_format(list_format_layers(child.find(x.W_RPR), self.styles), state.base)
                if own.hidden:
                    self.counts.hidden_chars += sum(len(t.text or "") for t in child.iter(x.W_T))
                self.counts.underline_runs += own.underline
                self.counts.color_runs += own.colored
                outer, state.run = state.run, child
                self._walk(child, own, link, state, ctx)
                state.run = outer
            elif tag == x.W_HYPERLINK:
                self._walk(child, fmt, _read_hyperlink(child, ctx) or link, state, ctx)
            elif tag == x.W_FLD_SIMPLE:
                instr = child.get(x.w("instr"), "")
                outer_field, state.simple_field = state.simple_field, _field_name(instr)
                self._walk(child, fmt, _read_field_link(instr) or link, state, ctx)
                state.simple_field = outer_field
            elif tag == x.MC_ALTERNATE_CONTENT:
                picked = x.pick_alternative(child)
                if picked is not None:
                    self._walk(picked, fmt, link, state, ctx)
            elif tag == x.W_TXBX_CONTENT:
                self._append(state, TextBox(self._text_reader(state, ctx)(child)))
            elif tag in (x.M_OMATH, x.M_OMATH_PARA):
                self.counts.equations += 1
                self._read_math(child, "", fmt, link, state)
            elif tag in (x.W_T, x.M_T):
                self._add_text(state, child.text or "", fmt, link)
            elif tag in x.RUN_CHARS:
                self._add_text(state, x.RUN_CHARS[tag], fmt, link)
            elif tag == x.W_BR:
                kind = child.get(x.W_TYPE, "")
                if kind in ("page", "column"):
                    self.counts.page_breaks += kind == "page"
                    self._append(state, Break(kind))
                else:
                    self._append(state, Break("line"))
            elif tag == x.W_SYM:
                self._add_symbol(state, child, fmt, link)
            elif tag == x.SYMEX:
                self._add_symex(state, child, fmt, link)
            elif tag in (x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE):
                kind = "footnote" if tag == x.W_FOOTNOTE_REFERENCE else "endnote"
                self._append(state, NoteRef(kind, child.get(x.W_ID, "")))
            elif tag == x.W_COMMENT_REF:
                self.counts.comments += 1
            elif tag == x.W_BOOKMARK_START:
                state.add_bookmark(child.get(x.W_NAME, ""))
            elif tag == x.W_DRAWING:
                self._read_drawing(child, state, ctx)
            elif tag in (x.W_PICT, x.W_OBJECT):
                self._read_vml(child, state, ctx)
            else:
                self._walk(child, fmt, link, state, ctx)
            if state.leaves is not None and (tag in _LEAF_TAGS or tag == x.W_LAST_PAGE_BREAK):
                field_name = state.simple_field or self.fields.get_result_name()
                page_field = field_name if field_name in PAGE_FIELDS else ""
                shown = link or self.fields.get_link()
                state.leaves.append(Leaf(child, state.run, shown.outside if shown is not None else None, fmt, page_field, tuple(state.runs[start:])))

    def _read_field_char(self, element: Element, state: _ParaState, fmt: RunFormat) -> None:
        kind = element.get(x.W_FLD_CHAR_TYPE)
        if kind == "begin":
            self.counts.fields += 1
            self.fields.begin(element.find(x.W_FF_DATA))
        elif kind == "separate":
            self.fields.separate()
        elif kind == "end":
            finished = self.fields.end()
            if finished is not None and not finished.has_result and not self.fields.in_code():  # 바깥 필드의 코드 구간 안이면 보이지 않는다
                fallback = read_field_fallback(finished)
                if fallback is None:
                    return
                if fmt.hidden:
                    self.counts.hidden_objects += 1
                    return
                self.counts.unknown_fields += isinstance(fallback, Placeholder)
                self._append(state, fallback)
                if state.leaves is not None:
                    name = _field_name(finished.code)
                    state.leaves.append(Leaf(element, state.run, None, fmt, name if name in PAGE_FIELDS else "", (fallback,)))

    def _add_text(self, state: _ParaState, text: str, fmt: RunFormat, link: LinkTo | None, *, is_symbol: bool = False) -> None:
        if not text:
            return
        self.fields.mark_result()
        out = state.runs
        link = link or self.fields.get_link()
        run = Run(
            text=text, bold=fmt.bold, italic=fmt.italic, strike=fmt.is_struck, vert=fmt.vert, font=fmt.font, is_symbol=is_symbol,
            href=link.href if link is not None else None, shows_number=link is not None and link.shows_number, hidden=fmt.hidden, underline=fmt.underline, colored=fmt.colored,
        )
        last = out[-1] if out else None
        if isinstance(last, Run) and replace(last, text="") == replace(run, text=""):
            out[-1] = replace(last, text=last.text + text)
        else:
            self._bump()
            out.append(run)

    def _add_symbol(self, state: _ParaState, element: Element, fmt: RunFormat, link: LinkTo | None) -> None:
        font = SYMBOL_FONTS.get(element.get(x.W_FONT, "").lower(), fmt.font)
        self._add_text(state, read_sym(element), replace(fmt, font=font), link, is_symbol=True)

    def _add_symex(self, state: _ParaState, element: Element, fmt: RunFormat, link: LinkTo | None) -> None:
        char = read_symex(element)
        if char is None:
            self.counts.unknown_graphics += 1
            self._append(state, UnknownGraphic("symex"))
        else:
            self._add_text(state, char, fmt, link)

    # --- 수식 ---

    def _read_math(self, node: Element, vert: str, fmt: RunFormat, link: LinkTo | None, state: _ParaState) -> None:
        """수식 → 글. 위 · 아래 첨자(sSup · sSub · sSubSup)는 첨자 run으로, 분수 같은 못 옮기는 것은 Placeholder로 남긴다."""
        for child in node:
            tag = child.tag
            if tag == x.M_R_TAG:
                text = "".join(t.text or "" for t in child.iter(x.M_T))
                own = read_format(list_format_layers(child.find(x.W_RPR), self.styles), state.base)  # 기울임은 수식의 꾸밈이라 옮기지 않는다 — 지운 것과 숨긴 것만
                self.counts.hidden_chars += len(text) if own.hidden else 0
                self._add_text(state, text, replace(fmt, vert=vert or fmt.vert, strike=own.is_struck, double_strike=False, hidden=own.hidden), link)
            elif tag in (x.M_OMATH, x.M_OMATH_PARA, x.M_E, x.M_SUP, x.M_SUB):
                self._read_math(child, vert, fmt, link, state)
            elif tag in (x.M_S_SUP, x.M_S_SUB, x.M_S_SUB_SUP):
                for part in child:
                    if part.tag == x.M_E:
                        self._read_math(part, vert, fmt, link, state)
                    elif part.tag == x.M_SUP:
                        self._read_math(part, "sup", fmt, link, state)
                    elif part.tag == x.M_SUB:
                        self._read_math(part, "sub", fmt, link, state)
            elif x.get_local_name(tag).endswith("Pr"):
                continue  # 수식 속성(m:rPr · m:fPr …)
            else:
                self.counts.math_parts += 1
                self._append(state, Placeholder("math", x.get_local_name(tag), _flatten_math(child)))

    # --- 그림 · 도형 ---

    def _register_image(self, part: str | None) -> bool:
        """그림 파일을 나무에 올린다 — 파일이 있으면 True."""
        if part is None:
            return False
        if part in self.images:
            return True
        try:
            data = read_entry(self.archive, part, self.limits.max_image_bytes - self.image_bytes)
        except WordRejected as error:
            if error.code == TOO_LARGE:
                raise WordRejected(TOO_LARGE, "images", self.limits.max_image_bytes) from error
            raise
        if data is None:
            return False
        self.image_bytes += len(data)
        kind, px = describe_image(part, data)
        self.images[part] = ImageFile(part, kind, len(data), hashlib.sha256(data).hexdigest(), px, data)
        return True

    def _emit_picture(
        self, state: _ParaState, ctx: _Ctx, rid_embed: str, rid_link: str, *, size: tuple[int | None, int | None],
        is_cropped: bool = False, is_turned: bool = False, is_anchor: bool = False, is_ole: bool = False,
    ) -> None:
        part = ctx.targets.get(rid_embed)
        ref = ImageRef(part=part, cx=size[0], cy=size[1], is_cropped=is_cropped, is_anchor=is_anchor, is_ole=is_ole, is_turned=is_turned)
        if self._register_image(part):
            self._append(state, ref)
        elif part is None and (rid_embed in ctx.externals or rid_link in ctx.externals):
            self._append(state, replace(ref, is_linked=True))
        else:
            # 관계가 없거나 가리키는 파일이 꾸러미에 없다 — 그림이 있었다는 표시를 남긴다
            self.counts.unknown_graphics += 1
            self._append(state, UnknownGraphic("image_missing"))

    def _read_drawing(self, child: Element, state: _ParaState, ctx: _Ctx) -> None:
        read_text = self._text_reader(state, ctx)
        shapes = read_shape_drawing(child, ctx.targets, read_text)
        if shapes is not None:
            for shape in shapes.shapes:
                self._register_image(shape.part)  # 묶음 속 사진도 그림 목록에 올린다
                self.counts.unknown_graphics += shape.geom.startswith("unknown:")
            self._append(state, DrawingRef(shapes))
            return
        uri = next((n.get("uri", "") for n in child.iter(x.A_GRAPHIC_DATA)), "")
        blips = x.find_outside_textboxes(child, x.A_BLIP)
        size = _read_figure_size(child) if len(blips) == 1 else (None, None)
        is_anchor = any(n.tag == x.WP_ANCHOR for n in child)
        is_turned = len(blips) == 1 and _is_turned(child)
        for blip, blip_parent in blips:
            crop = blip_parent.find(x.A_SRC_RECT) if blip_parent is not None else None
            is_cropped = crop is not None and any(x.parse_int(crop.get(key)) != 0 for key in "ltrb")
            self._emit_picture(state, ctx, blip.get(x.R_EMBED, ""), blip.get(x.R_LINK, ""), size=size, is_cropped=is_cropped, is_turned=is_turned, is_anchor=is_anchor)
        emitted = bool(blips)
        if uri.endswith("wordprocessingShape"):
            wsp = next((n for n in child.iter() if n.tag == x.WPS_WSP_TAG), None)
            cnv = wsp.find(x.WPS_CNV_SP_PR) if wsp is not None else None
            if cnv is not None and cnv.get("txBox", "") in ("1", "true"):
                for box in x.find_outer_textboxes(child):
                    self._append(state, TextBox(read_text(box)))
                    emitted = True
            else:
                lone, is_decorative = read_lone_shape(child, read_text)
                if lone is not None:
                    self._append(state, DrawingRef(lone))
                    emitted = True
                elif is_decorative:
                    self.counts.decorative_shapes += 1  # 글도 연결선도 없는 꾸밈 도형 — 버리고 센다
                    emitted = True
        elif uri.endswith("lockedCanvas"):
            nodes = self._read_drawingml_text(child)
            if nodes:
                self.counts.textboxes += 1
                self._append(state, TextBox(nodes))
            emitted = True
        else:
            for box in x.find_outer_textboxes(child):
                self._append(state, TextBox(read_text(box)))
                emitted = True
        if not emitted:
            self.counts.unknown_graphics += 1
            self._append(state, UnknownGraphic(uri.rsplit("/", 1)[-1] or "drawing"))

    def _read_drawingml_text(self, root: Element) -> tuple[Node, ...]:
        """DrawingML 글(잠긴 캔버스의 a:p · a:r · a:t) → 문단 — 글상자와 같은 Paragraph로."""
        paragraphs: list[Node] = []
        for number, para in enumerate((p for p in root.iter() if p.tag == x.A_P), start=1):
            index, trace = self._open_paragraph(para)
            runs: list[Inline] = []
            for node in para:
                if node.tag == x.A_R_TAG:
                    text = "".join(t.text or "" for t in node if t.tag == x.A_T)
                    rpr = node.find(x.A_RPR)
                    baseline = x.parse_int(rpr.get("baseline")) if rpr is not None else 0
                    if text:
                        is_bold, is_struck = (rpr is not None and rpr.get(name) in values for name, values in (("b", ("1", "true")), ("strike", ("sngStrike", "dblStrike"))))
                        runs.append(Run(text, bold=is_bold, strike=is_struck, vert="sup" if baseline > 0 else "sub" if baseline < 0 else ""))
                elif node.tag == x.A_BR:
                    runs.append(Break("line"))
            self._bump()
            paragraph = Paragraph(runs=tuple(runs), path=f"lockedCanvas/p[{number}]", index=index)
            if trace is not None:
                trace.paragraph = paragraph
            paragraphs.append(paragraph)
        return tuple(paragraphs)

    def _read_vml(self, child: Element, state: _ParaState, ctx: _Ctx) -> None:
        read_text = self._text_reader(state, ctx)
        images = x.find_outside_textboxes(child, x.V_IMAGEDATA)
        for image, image_parent in images:
            size = (None, None)
            style = image_parent.get("style") if image_parent is not None else None
            if style and "width" in style:
                size = _read_vml_size(style)
            elif len(images) == 1:
                size = _read_figure_size(child)
            self._emit_picture(state, ctx, image.get(x.R_ID, ""), "", size=size, is_ole=child.tag == x.W_OBJECT)
        boxes = x.find_outer_textboxes(child)
        for box in boxes:
            self._append(state, TextBox(read_text(box), is_vml=True))
        if not images and not boxes:
            self.counts.unknown_graphics += 1
            self._append(state, UnknownGraphic("vml"))

    # --- 문단 · 표 ---

    def read_container(self, parent: Element, path: str, ctx: _Ctx) -> tuple[Node, ...]:
        saved, self.fields = self.fields, _FieldStack()  # 필드는 칸 · 글상자 안에서 닫힌다 — 바깥 필드 상태는 따로 둔다
        try:
            nodes: list[Node] = []
            for item, item_path in x.iter_tagged(parent, path, _CONTAINER_TAGS):
                if item.tag == x.W_BOOKMARK_START:
                    if len(self.loose_bookmarks) < MAX_BOOKMARKS_PER_PARAGRAPH:
                        self.loose_bookmarks.append(item.get(x.W_NAME, ""))
                elif item.tag == x.W_P:
                    nodes.append(self.read_paragraph(item, item_path, ctx))
                else:
                    table = self.read_table(item, item_path, ctx)
                    if table is not None:
                        nodes.append(table)
            return tuple(nodes)
        finally:
            self.fields = saved

    def read_paragraph(self, element: Element, path: str, ctx: _Ctx) -> Paragraph:
        self._bump()
        index, trace = self._open_paragraph(element)
        style = read_para_style(element, self.styles)
        # 번호는 글 안 상자(같은 목록의 문단이 들어 있을 수 있다)를 읽기 전에 센다 — 문서 순서가 Word의 번호 순서다
        number = self.numbering.describe(style.number) if style.number is not None else None
        base = read_base(style.run_props)
        state = _ParaState(_fit_path(path), base, leaves=trace.leaves if trace is not None else None)
        for name in self.loose_bookmarks:
            state.add_bookmark(name)
        self.loose_bookmarks = []
        self._walk(element, read_format((), base), None, state, ctx)
        self.counts.unclosed_fields += self.fields.drop_unclosed()
        is_hidden = all(isinstance(run, Run) and run.hidden for run in state.runs) and self._is_mark_hidden(element, base)
        self.shown_count += not is_hidden
        if number is not None and is_hidden:
            number = replace(number, label="")  # Word는 번호를 세지만 줄은 보이지 않는다(장 번호만 넘기는 숨긴 제목)
        text = "".join(run.text for run in state.runs if isinstance(run, Run))
        reasons = set(self.toc_ids.get(id(element), ()))
        if style.is_toc:
            reasons.add(TOC_STYLE)
        if _DOT_LEADER_RE.search(text) is not None or ("\t" in text and _has_dot_tab(element)):
            reasons.add(TOC_LEADER)
        paragraph = Paragraph(
            runs=tuple(state.runs), path=_fit_path(path), index=index, style_name=style.name, heading_level=style.heading_level,
            is_caption=style.is_caption,
            toc_reasons=tuple(r for r in (TOC_STYLE, TOC_FIELD, TOC_SDT, TOC_LEADER) if r in reasons),
            number=number, bookmarks=tuple(state.bookmarks),
        )
        if trace is not None:
            trace.paragraph, trace.is_hidden = paragraph, is_hidden
        return paragraph

    def _is_mark_hidden(self, paragraph: Element, base: Mapping[str, object]) -> bool:
        """문단 기호까지 숨겼는가 — 글만 숨긴 문단은 빈 줄과 번호가 보인다."""
        p_pr = paragraph.find(x.W_PPR)
        return read_format(list_format_layers(p_pr.find(x.W_RPR) if p_pr is not None else None, self.styles), base).hidden

    def read_table(self, table: Element, path: str, ctx: _Ctx) -> Table | None:
        grid = table.find(x.W_TBL_GRID)
        widths = tuple(x.read_int(column, 0, x.W_W) for column in grid.findall(x.W_GRID_COL)) if grid is not None else ()
        rows: list[TableRow] = []
        cut: dict[int, str | None] = {}  # 뺀 행이 세로 병합을 끊은 열 → 그 칸의 병합 — 바로 아래 칸이 물려받는다. 그냥 빼면 더 위의 딴 칸에 붙는다
        for row, row_path in x.iter_tagged(table, path, x.ROW_TAGS):
            pr = row.find(x.W_TR_PR)
            shown_before = self.shown_count
            col = x.read_int(pr.find(x.W_GRID_BEFORE) if pr is not None else None, 0)
            cells: list[TableCell] = []
            for cell, cell_path in x.iter_tagged(row, row_path, x.CELL_TAGS):
                self._bump()
                tc = cell.find(x.W_TC_PR)
                span = max(1, x.read_int(tc.find(x.W_GRID_SPAN) if tc is not None else None, 1))
                merge = tc.find(x.W_V_MERGE) if tc is not None else None
                v_merge = None if merge is None else ("restart" if merge.get(x.W_VAL) == "restart" else "continue")
                if tc is not None and merge is not None and v_merge == "continue" and col in cut:
                    v_merge = cut[col]
                    if v_merge is None:  # 요소도 고친다 — 보기용 사본이 이것을 옮긴다
                        tc.remove(merge)
                    else:
                        merge.set(x.W_VAL, v_merge)
                cut.pop(col, None)
                cells.append(TableCell(col, span, v_merge, self.read_container(cell, cell_path, ctx)))
                col += span
            made = TableRow(tuple(cells), x.is_on(pr.find(x.W_TBL_HEADER) if pr is not None else None))
            if self.shown_count == shown_before and pr is not None and x.is_on(pr.find(x.W_HIDDEN)):
                # Word는 행을 숨겨도(w:hidden) 안에 보이는 글이 하나라도 있으면 그 행을 보인다(ISO 29500-1 §17.4.20) — 표시만 보고 빼면 보이던 글을 잃는다
                self.hidden_rows.append(made)
                self.hidden_row_ids.add(id(row))
                cut.update((cell.col, cell.v_merge) for cell in cells if cell.v_merge != "continue")
                continue
            self.shown_count += 1
            rows.append(made)
        if not rows:
            self.counts.empty_tables += 1  # 행이 모두 지워졌거나 숨은 표 — 노드를 내지 않고 센다
            return None
        return Table(widths, tuple(rows), _fit_path(path))

    # --- 누락 대조 ---

    def list_raw_texts(self, body: Element) -> list[str]:
        """누락 대조용 — 나무 읽기와 다른 길로 모은 문단 글: 문단마다 글 요소를 모두 잇는다(갈래는 하나만, 숨긴 run과 필드 코드 구간은 빼고).
        w:sym · 줄 안 바꿈 하이픈 · Word 2016+ 기호 · 수식 글 · 필드의 결과 없는 값을 담는다(첨자는 글자 그대로 — 서식은 나무에서 본다).
        여기 있는데 방언 원문에 없으면 잃은 글이다."""
        out: list[str] = []

        def visit_paragraph(paragraph: Element, base: dict[str, object]) -> str:
            pieces: list[str] = []
            visit(paragraph, pieces, base)
            self.fields.drop_unclosed()  # 코드 구간에서 끝난 필드는 버린다(나무 읽기와 같다)
            return "".join(pieces)

        def visit(node: Element, bucket: list[str], base: dict[str, object]) -> None:
            for child in node:
                tag = child.tag
                if tag == x.W_INSTR_TEXT:
                    self.fields.add_code(child.text or "")
                elif tag == x.W_FLD_CHAR:
                    kind = child.get(x.W_FLD_CHAR_TYPE)
                    if kind == "begin":
                        self.fields.begin(child.find(x.W_FF_DATA))
                    elif kind == "separate":
                        self.fields.separate()
                    elif kind == "end":
                        finished = self.fields.end()
                        if finished is not None and not finished.has_result and not self.fields.in_code():
                            fallback = read_field_fallback(finished)
                            if isinstance(fallback, Run | Placeholder) and fallback.text:
                                bucket.append(fallback.text)
                                self.fields.mark_result()
                elif tag in x.INLINE_SKIP_TAGS:
                    continue
                elif tag in (x.W_P, x.A_P):
                    para_base = read_base(read_para_style(child, self.styles).run_props) if tag == x.W_P else base
                    text = visit_paragraph(child, para_base)
                    if text.strip():
                        out.append(text)
                elif tag in (x.W_TC, x.W_TXBX_CONTENT):
                    saved, self.fields = self.fields, _FieldStack()
                    visit(child, bucket, base)
                    self.fields = saved
                elif tag == x.MC_ALTERNATE_CONTENT:
                    picked = x.pick_alternative(child)
                    if picked is not None:
                        visit(picked, bucket, base)
                elif tag in (x.W_R, x.M_R_TAG) and read_format(list_format_layers(child.find(x.W_RPR), self.styles), base).hidden:
                    continue
                elif self.fields.in_code() and tag in _LEAF_TAGS:
                    self.fields.mark_result()
                    continue
                elif tag in (x.W_T, x.M_T, x.A_T):
                    bucket.append(child.text or "")
                    self.fields.mark_result()
                elif tag in (x.W_TAB, x.W_PTAB, x.W_BR, x.W_CR):
                    bucket.append(" ")
                elif tag == x.W_NO_BREAK_HYPHEN:
                    bucket.append("-")
                elif tag == x.W_SYM:
                    bucket.append(_raw_sym_char(child))
                    self.fields.mark_result()
                elif tag == x.SYMEX:
                    bucket.append(read_symex(child) or "")
                    self.fields.mark_result()
                else:
                    visit(child, bucket, base)

        saved_fields, self.fields = self.fields, _FieldStack()
        try:
            visit(body, [], {})
        finally:
            self.fields = saved_fields
        return out


def _raw_sym_char(element: Element) -> str:
    code = _hex_or_zero(element.get(x.W_CHAR, ""))
    return _REPLACEMENT_CHAR if code == 0 or 0xD800 <= code <= 0xDFFF or code > 0x10FFFF else chr(code)


def _hex_or_zero(value: str) -> int:
    try:
        return int(value, 16)
    except ValueError:
        return 0


def _flatten_math(element: Element) -> str:
    """수식 조각의 글 — 분수는 "분자/분모", 나머지는 안의 글을 이은 것."""
    if element.tag.endswith("}f"):
        num, den = element.find(x.M_NUM), element.find(x.M_DEN)
        return f"{''.join(t.text or '' for t in num.iter(x.M_T)) if num is not None else ''}/{''.join(t.text or '' for t in den.iter(x.M_T)) if den is not None else ''}"
    return "".join(t.text or "" for t in element.iter(x.M_T))


def _is_turned(figure: Element) -> bool:
    """그림 하나를 담은 요소에서 — 돌리거나 뒤집어 놓았는가."""
    frame = next(figure.iter(A_XFRM), None)
    return frame is not None and (x.parse_int(frame.get("rot")) % 21_600_000 != 0 or any(frame.get(flip) in ("1", "true") for flip in ("flipH", "flipV")))  # 1/60000도


def _read_figure_size(figure: Element) -> tuple[int | None, int | None]:
    """그림 요소의 크기(EMU) (폭, 높이) — DrawingML은 감싼 wp:inline · wp:anchor의 wp:extent, VML(w:pict · w:object)은
    v:shape 등의 style에 적힌 width · height. 읽지 못한 값은 None."""
    if figure.tag == x.W_DRAWING:
        for holder in figure:
            if holder.tag in (x.WP_INLINE, x.WP_ANCHOR):
                extent = holder.find(x.WP_EXTENT)
                if extent is None:
                    break
                return _read_emu(extent.get("cx")), _read_emu(extent.get("cy"))
        return None, None
    for element in figure.iter():
        style = element.get("style") if isinstance(element.tag, str) and element.tag.startswith(f"{{{x.V_NS}}}") else None
        if style and "width" in style:
            return _read_vml_size(style)
    return None, None


def _read_emu(value: str | None) -> int | None:
    if value is None or not x.is_digits(value, 12):
        return None
    emu = int(value)
    return emu if emu <= MAX_EMU else None


def _read_vml_size(style: str) -> tuple[int | None, int | None]:
    """VML style("width:28.35pt;height:28.35pt")의 폭 · 높이를 EMU로 — pt × 12,700 등. 모르는 단위는 None."""
    size: dict[str, int | None] = {"width": None, "height": None}
    for match in _VML_LENGTH_RE.finditer(style[:2000]):
        per_unit = _VML_EMU_PER_UNIT.get(match.group(3).lower())
        if per_unit is None:
            continue
        emu = round(float(match.group(2)) * per_unit)
        size[match.group(1).lower()] = emu if emu <= MAX_EMU else None
    return size["width"], size["height"]


def describe_image(part: str, data: bytes) -> tuple[str, tuple[int, int] | None]:
    """그림 파일의 종류와 픽셀 크기 — 머리 바이트로 가른다(확장자는 믿지 않는다)."""
    if data.startswith(b"\x89PNG") and len(data) >= 24:
        return "png", struct.unpack(">II", data[16:24])
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg", _read_jpeg_size(data)
    if data[:4] == b"GIF8" and len(data) >= 10:
        return "gif", struct.unpack("<HH", data[6:10])
    if data[:2] == b"BM" and len(data) >= 26:
        width, height = struct.unpack("<ii", data[18:26])
        return "bmp", (abs(width), abs(height))
    if data[40:44] == b" EMF":
        return "emf", None
    if data[:4] in (b"\xd7\xcd\xc6\x9a", b"\x01\x00\x09\x00"):
        return "wmf", None
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff", None
    return posixpath.splitext(part)[1].lstrip(".").lower()[:10] or "unknown", None


def _read_jpeg_size(data: bytes) -> tuple[int, int] | None:
    """JPEG 마커를 훑어 SOF의 (가로, 세로) — 한 번에 1바이트 이상 나아가므로 입력 길이로 끝난다."""
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker == 0xFF:
            index += 1
        elif marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            index += 2
        elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[index + 5 : index + 9])
            return width, height
        else:
            index += 2 + struct.unpack(">H", data[index + 2 : index + 4])[0]
    return None
