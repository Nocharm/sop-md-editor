"""구조 나무 읽기 — docx를 문단(run 목록) · 표 · 그림 · 도형 · 각주 · 머리말/꼬리말 · 책갈피의 WordTree로 읽는다(방언 변환은 W2).

시제품 wordtree.py를 이 꼴로 옮겼다 — 출처: sop-archivist backend/app/sop/extract/docx_reader.py의 읽기 아랫단(2026-12-22 복사 후 수정).
추출기가 납작한 블록으로 펴며 잃던 것을 나무에 남긴다: 첨자 · Symbol 글꼴 글자(w:sym) · 굵게 · 기울임 · 지움 · 링크 · 목록 수준과 번호 형식 ·
각주 자리 · 숨긴 글 표시 · 도형 연결선 양 끝 · 도형 묶음 속 사진.
읽는 도중 어떤 입력에서도 재귀가 깊어지지 않는다 — XML 깊이는 package.parse_xml이 막고(MAX_XML_DEPTH), 넘쳐도 RecursionError는 거절로 바뀐다.
"""

import hashlib
import posixpath
import re
import struct
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, replace
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.drawing import read_shape_drawing
from app.word.numbering import (
    Numbering,
    Style,
    iter_style_chain,
    load_numbering,
    load_styles,
    read_para_style,
)
from app.word.package import Part, find_targets, load_part, open_package, parse_xml, read_entry
from app.word.revisions import accept_revisions
from app.word.types import (
    ALT_CHUNK,
    INVALID_FORMAT,
    MAX_BOOKMARK_CHARS,
    MAX_BOOKMARKS_PER_PARAGRAPH,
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

SYMBOL_FONTS = {"symbol": "symbol", "wingdings": "wingdings", "wingdings 2": "wingdings2", "wingdings 3": "wingdings3", "webdings": "webdings"}
TOC_STYLE, TOC_FIELD, TOC_SDT, TOC_LEADER = "style", "field", "sdt", "leader"
TOC_GALLERY = "table of contents"  # 목차 구성 요소(w:sdt)의 docPartGallery 값
_TOC_FIELD_RE = re.compile(r"\s*TOC\b", re.IGNORECASE)  # 필드 코드 머리
_DOT_LEADER_RE = re.compile(r"[.·]{4,}|…{2,}")  # 타자로 친 점 끌기
_HALF_BOOKMARK_RE = re.compile(r"(eng|kor)(?:chap\d+)?", re.IGNORECASE)
_HALF_STYLE_RE = re.compile(r"\[(eng|kor)\]$", re.IGNORECASE)
MAX_FIELD_CODE_CHARS = 255  # 필드 코드를 읽어 TOC인지만 가른다 — 앞머리면 된다
_VML_EMU_PER_UNIT = {"pt": 12_700, "in": 914_400, "cm": 360_000, "mm": 36_000}
_VML_LENGTH_RE = re.compile(r"(?:^|;)\s*(width|height)\s*:\s*(\d+(?:\.\d+)?)\s*([a-z]*)\s*(?=;|$)", re.IGNORECASE)
MAX_EMU = 2_147_483_647  # 조작한 큰 크기는 크기 없음으로 본다
_REPLACEMENT_CHAR = chr(0xFFFD)
_LIMIT_NOTE_KINDS = (("footnotes", x.W_FOOTNOTE, "footnote"), ("endnotes", x.W_ENDNOTE, "endnote"))


@dataclass(frozen=True)
class _Fmt:
    """지금 읽는 run의 글자 서식."""

    bold: bool = False
    italic: bool = False
    strike: bool = False
    vert: str = ""
    font: str = ""
    hidden: bool = False
    underline: bool = False
    colored: bool = False


@dataclass(frozen=True)
class _Ctx:
    """지금 읽는 부분의 관계 — 그림 관계 id → zip 경로, 바깥 주소 관계 id → 주소 글."""

    targets: dict[str, str]
    externals: dict[str, str]


@dataclass
class _ParaState:
    runs: list[Inline]
    bookmarks: list[str]


@dataclass
class _Counts:
    hidden_chars: int = 0
    comments: int = 0
    underline_runs: int = 0
    color_runs: int = 0
    equations: int = 0
    unknown_graphics: int = 0
    textboxes: int = 0
    fields: int = 0
    page_breaks: int = 0


def read_word(data: bytes, limits: WordLimits | None = None) -> WordTree:
    """docx 바이트 → 구조 나무. 받지 않는 파일은 WordRejected(code)를 던진다."""
    limits = limits or WordLimits()
    try:
        return _read_word(data, limits)
    except RecursionError as error:
        raise WordRejected(TOO_DEEP, "recursion") from error


def _read_word(data: bytes, limits: WordLimits) -> WordTree:
    with open_package(data, limits) as archive:
        try:
            archive.getinfo(x.DOCUMENT_PART)
        except KeyError as error:
            raise WordRejected(NOT_DOCX) from error
        document = load_part(archive, x.DOCUMENT_PART, limits)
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
        reader = _Reader(archive, limits, styles, load_numbering(archive, rels, styles, limits))
        body = document.root.find(x.W_BODY)
        if body is None:
            raise WordRejected(INVALID_FORMAT, "no_body")
        reader.toc_ids = _find_toc_paragraphs(body)
        body_nodes = reader.read_container(body, f"{document.label}/body", _ctx_of(document))
        raw_texts = reader.list_raw_texts(body)
        header_nodes = tuple(reader.read_container(p.root, p.label, _ctx_of(p)) for p in headers)
        footer_nodes = tuple(reader.read_container(p.root, p.label, _ctx_of(p)) for p in footers)
        notes: list[Note] = []
        for kind, tag, part in note_parts:
            reference = x.W_FOOTNOTE_REFERENCE if tag == x.W_FOOTNOTE else x.W_ENDNOTE_REFERENCE
            for note, note_path in x.iter_tagged(part.root, part.label, {tag}):
                note_id = note.get(x.W_ID, "")
                if note.get(x.W_TYPE) in x.SEPARATOR_NOTE_TYPES or note_id in dropped_notes[reference]:
                    continue
                notes.append(Note(kind, note_id, reader.read_container(note, note_path, _ctx_of(part))))
        title = _read_core_title(archive, limits)
        return WordTree(
            body=body_nodes, headers=header_nodes, footers=footer_nodes, notes=tuple(notes),
            images=tuple(reader.images.values()), counts=TreeCounts(**vars(reader.counts)),
            revisions=RevisionSummary(*summary), has_language_halves=_has_language_halves(body, styles),
            core_title=title, raw_texts=tuple(raw_texts),
        )


def _ctx_of(part: Part) -> _Ctx:
    return _Ctx(part.get_rel_targets(), part.get_rel_externals())


def _check_alt_chunk(roots: Iterable[Element]) -> None:
    """altChunk는 다른 문서를 끼운 것이라 받지 않는다."""
    if any(element.tag == x.W_ALT_CHUNK for root in roots for element in root.iter()):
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
    content = read_entry(archive, x.CORE_PART, limits.max_xml_part_bytes)
    if content is None:
        return ""
    root = parse_xml(content, limits)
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


def _find_toc_paragraphs(body: Element) -> dict[int, set[str]]:
    """본문에서 목차 안에 든 문단 요소 id → 까닭 — TOC 필드의 결과 글이 든 문단("field"), 목차 구성 요소 안 문단("sdt")."""
    found: dict[int, set[str]] = {}
    for sdt in body.iter(x.W_SDT):
        gallery = sdt.find(f"{x.W_SDT_PR}/{x.W_DOC_PART_OBJ}/{x.W_DOC_PART_GALLERY}")
        if gallery is not None and gallery.get(x.W_VAL, "").strip().lower() == TOC_GALLERY:
            for paragraph in sdt.iter(x.W_P):
                found.setdefault(id(paragraph), set()).add(TOC_SDT)
    # 필드는 begin … (코드) … separate … (결과) … end로 문단을 넘어 이어지고 결과 안에 다른 필드(HYPERLINK · PAGEREF)를 품는다
    open_fields: list[list[object]] = []  # [코드 글, 결과가 시작됐는지, TOC인지]
    paragraph: Element | None = None
    for element in body.iter():
        tag = element.tag
        if tag == x.W_P:
            paragraph = element
        elif tag == x.W_FLD_CHAR:
            kind = element.get(x.W_FLD_CHAR_TYPE)
            if kind == "begin":
                open_fields.append(["", False, False])
            elif kind == "separate" and open_fields:
                state = open_fields[-1]
                state[1], state[2] = True, _TOC_FIELD_RE.match(str(state[0])) is not None
            elif kind == "end" and open_fields:
                open_fields.pop()
        elif tag == x.W_INSTR_TEXT and open_fields and not open_fields[-1][1]:
            open_fields[-1][0] = f"{open_fields[-1][0]}{element.text or ''}"[:MAX_FIELD_CODE_CHARS]
        elif tag == x.W_T and paragraph is not None and any(state[2] for state in open_fields):
            found.setdefault(id(paragraph), set()).add(TOC_FIELD)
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


class _Reader:
    def __init__(self, archive: zipfile.ZipFile, limits: WordLimits, styles: dict[str, Style], numbering: Numbering) -> None:
        self.archive = archive
        self.limits = limits
        self.styles = styles
        self.numbering = numbering
        self.counts = _Counts()
        self.images: dict[str, ImageFile] = {}
        self.image_bytes = 0
        self.toc_ids: dict[int, set[str]] = {}

    # --- 글자 서식 ---

    def _read_rpr(self, rpr: Element | None) -> dict[str, object]:
        """w:rPr 하나에서 적힌 것만 — 안 적힌 것은 키가 없다(스타일 · 상위 값이 남는다)."""
        props: dict[str, object] = {}
        if rpr is None:
            return props
        for tag, key in ((x.W_B, "bold"), (x.W_I, "italic"), (x.W_STRIKE, "strike"), (x.W_DSTRIKE, "strike"), (x.W_VANISH, "hidden")):
            node = rpr.find(tag)
            if node is not None:
                props[key] = x.is_on(node)
        vert = rpr.find(x.W_VERT_ALIGN)
        if vert is not None:
            props["vert"] = {"superscript": "sup", "subscript": "sub"}.get(vert.get(x.W_VAL, ""), "")
        under = rpr.find(x.W_U)
        if under is not None:
            props["underline"] = under.get(x.W_VAL, "single") != "none"
        color, light = rpr.find(x.W_COLOR), rpr.find(x.W_HIGHLIGHT)
        if color is not None or light is not None:
            props["colored"] = (color is not None and color.get(x.W_VAL, "auto").lower() not in ("auto", "000000")) or light is not None
        fonts = rpr.find(x.W_RFONTS)
        if fonts is not None:
            name = (fonts.get(x.w("ascii")) or fonts.get(x.w("hAnsi")) or "").lower()
            if name in SYMBOL_FONTS:
                props["font"] = SYMBOL_FONTS[name]
        return props

    def _read_fmt(self, rpr: Element | None) -> _Fmt:
        """글자 스타일(basedOn 사슬)의 서식 위에 run에 직접 준 서식을 얹는다."""
        props: dict[str, object] = {}
        style = rpr.find(x.W_RSTYLE) if rpr is not None else None
        chain = [item for item in iter_style_chain(style.get(x.W_VAL) if style is not None else None, self.styles) if item.kind == "character"]
        for item in reversed(chain[:10]):
            props.update(self._read_rpr(item.rpr))
        props.update(self._read_rpr(rpr))
        return _Fmt(**props)  # type: ignore[arg-type] -- 키 이름이 _Fmt 칸과 같다

    # --- 글 안 ---

    def _walk(self, parent: Element, fmt: _Fmt, href: str | None, state: _ParaState, ctx: _Ctx) -> None:
        for child in parent:
            tag = child.tag
            if tag in x.INLINE_SKIP_TAGS:
                self.counts.fields += tag == x.W_INSTR_TEXT
                continue
            if tag == x.W_R:
                own = self._read_fmt(child.find(x.W_RPR))
                if own.hidden:
                    self.counts.hidden_chars += sum(len(t.text or "") for t in child.iter(x.W_T))
                self.counts.underline_runs += own.underline
                self.counts.color_runs += own.colored
                self._walk(child, own, href, state, ctx)
            elif tag == x.W_HYPERLINK:
                self._walk(child, fmt, ctx.externals.get(child.get(x.R_ID, "")) or href, state, ctx)
            elif tag == x.MC_ALTERNATE_CONTENT:
                picked = x.pick_alternative(child)
                if picked is not None:
                    self._walk(picked, fmt, href, state, ctx)
            elif tag == x.W_TXBX_CONTENT:
                self.counts.textboxes += 1
                state.runs.append(TextBox(self.read_container(child, "textbox", ctx)))
            elif tag in (x.W_T, x.M_T):
                self.counts.equations += tag == x.M_T
                self._add_text(state.runs, child.text or "", fmt, href)
            elif tag in x.RUN_CHARS:
                self._add_text(state.runs, x.RUN_CHARS[tag], fmt, href)
            elif tag == x.W_BR:
                kind = child.get(x.W_TYPE, "")
                if kind in ("page", "column"):
                    self.counts.page_breaks += kind == "page"
                    state.runs.append(Break(kind))
                else:
                    state.runs.append(Break("line"))
            elif tag == x.W_SYM:
                self._add_symbol(state.runs, child, fmt, href)
            elif tag in (x.W_FOOTNOTE_REFERENCE, x.W_ENDNOTE_REFERENCE):
                kind = "footnote" if tag == x.W_FOOTNOTE_REFERENCE else "endnote"
                state.runs.append(NoteRef(kind, child.get(x.W_ID, "")))
            elif tag == x.W_COMMENT_REF:
                self.counts.comments += 1
            elif tag == x.W_BOOKMARK_START:
                name = child.get(x.W_NAME, "")[:MAX_BOOKMARK_CHARS]
                if name and len(state.bookmarks) < MAX_BOOKMARKS_PER_PARAGRAPH:
                    state.bookmarks.append(name)
            elif tag == x.W_DRAWING:
                self._read_drawing(child, state, ctx)
            elif tag in (x.W_PICT, x.W_OBJECT):
                self._read_vml(child, state, ctx)
            else:
                self._walk(child, fmt, href, state, ctx)

    def _add_text(self, out: list[Inline], text: str, fmt: _Fmt, href: str | None) -> None:
        if not text:
            return
        run = Run(
            text=text, bold=fmt.bold, italic=fmt.italic, strike=fmt.strike, vert=fmt.vert, font=fmt.font,
            href=href, hidden=fmt.hidden, underline=fmt.underline, colored=fmt.colored,
        )
        last = out[-1] if out else None
        if isinstance(last, Run) and replace(last, text="") == replace(run, text=""):
            out[-1] = replace(last, text=last.text + text)
        else:
            out.append(run)

    def _add_symbol(self, out: list[Inline], element: Element, fmt: _Fmt, href: str | None) -> None:
        try:
            code = int(element.get(x.W_CHAR, ""), 16)
            char = chr(code)
        except (ValueError, OverflowError) as error:
            raise WordRejected(INVALID_FORMAT, "sym") from error
        if code == 0 or 0xD800 <= code <= 0xDFFF:
            char = _REPLACEMENT_CHAR  # NUL · 짝 없는 서로게이트는 저장할 수 없다
        font = SYMBOL_FONTS.get(element.get(x.W_FONT, "").lower(), fmt.font)
        run = Run(
            text=char, bold=fmt.bold, italic=fmt.italic, strike=fmt.strike, vert=fmt.vert, font=font, is_symbol=True,
            href=href, hidden=fmt.hidden, underline=fmt.underline, colored=fmt.colored,
        )
        last = out[-1] if out else None
        if isinstance(last, Run) and replace(last, text="") == replace(run, text=""):
            out[-1] = replace(last, text=last.text + char)
        else:
            out.append(run)

    def _read_drawing(self, child: Element, state: _ParaState, ctx: _Ctx) -> None:
        shapes = read_shape_drawing(child, ctx.targets)
        if shapes is not None:
            for shape in shapes.shapes:
                self._register_image(shape.part)  # 묶음 속 사진도 그림 목록에 올린다
            state.runs.append(DrawingRef(shapes))
            return
        blip = next((n for n in child.iter() if n.tag == x.A_BLIP), None)
        if blip is not None:
            embed, link = blip.get(x.R_EMBED, ""), blip.get(x.R_LINK, "")
            part = ctx.targets.get(embed)
            crop = next((n for n in child.iter() if n.tag == x.A_SRC_RECT), None)
            is_cropped = crop is not None and any(x.parse_int(crop.get(key)) != 0 for key in "ltrb")
            self._register_image(part)
            width, height = _read_figure_size(child)
            state.runs.append(
                ImageRef(
                    part=part, cx=width, cy=height, is_cropped=is_cropped,
                    is_anchor=any(n.tag == x.WP_ANCHOR for n in child),
                    is_linked=part is None and (embed in ctx.externals or link in ctx.externals),
                )
            )
            return
        boxes = x.find_outer_textboxes(child)
        for box in boxes:
            self.counts.textboxes += 1
            state.runs.append(TextBox(self.read_container(box, "textbox", ctx)))
        if not boxes:
            uri = next((n.get("uri", "") for n in child.iter(x.A_GRAPHIC_DATA)), "")
            if uri.endswith("wordprocessingShape"):
                return  # 글 없는 도형 하나(선 · 네모 표시) — 꾸밈
            self.counts.unknown_graphics += 1
            state.runs.append(UnknownGraphic(uri.rsplit("/", 1)[-1]))

    def _read_vml(self, child: Element, state: _ParaState, ctx: _Ctx) -> None:
        width, height = _read_figure_size(child)
        image = next((n for n in child.iter() if n.tag == x.V_IMAGEDATA), None)
        rid = image.get(x.R_ID, "") if image is not None else ""
        part = ctx.targets.get(rid)
        if image is not None:
            self._register_image(part)
            state.runs.append(
                ImageRef(part=part, cx=width, cy=height, is_ole=child.tag == x.W_OBJECT, is_linked=part is None and rid in ctx.externals)
            )
        boxes = x.find_outer_textboxes(child)
        for box in boxes:
            self.counts.textboxes += 1
            state.runs.append(TextBox(self.read_container(box, "textbox", ctx), is_vml=True))
        if image is None and not boxes:
            self.counts.unknown_graphics += 1
            state.runs.append(UnknownGraphic("vml"))

    def _register_image(self, part: str | None) -> None:
        if part is None or part in self.images:
            return
        try:
            data = read_entry(self.archive, part, self.limits.max_image_bytes - self.image_bytes)
        except WordRejected as error:
            if error.code == TOO_LARGE:
                raise WordRejected(TOO_LARGE, "images", self.limits.max_image_bytes) from error
            raise
        if data is None:
            return
        self.image_bytes += len(data)
        kind, px = describe_image(part, data)
        self.images[part] = ImageFile(part, kind, len(data), hashlib.sha256(data).hexdigest(), px, data)

    # --- 문단 · 표 ---

    def read_container(self, parent: Element, path: str, ctx: _Ctx) -> tuple[Node, ...]:
        nodes: list[Node] = []
        for item, item_path in x.iter_tagged(parent, path, x.BLOCK_TAGS):
            nodes.append(self.read_paragraph(item, item_path, ctx) if item.tag == x.W_P else self.read_table(item, item_path, ctx))
        return tuple(nodes)

    def read_paragraph(self, element: Element, path: str, ctx: _Ctx) -> Paragraph:
        style = read_para_style(element, self.styles)
        # 번호는 글 안 상자(같은 목록의 문단이 들어 있을 수 있다)를 읽기 전에 센다 — 문서 순서가 Word의 번호 순서다
        number = self.numbering.describe(style.number) if style.number is not None else None
        state = _ParaState([], [])
        self._walk(element, _Fmt(), None, state, ctx)
        text = "".join(run.text for run in state.runs if isinstance(run, Run))
        reasons = set(self.toc_ids.get(id(element), ()))
        if style.is_toc:
            reasons.add(TOC_STYLE)
        if _DOT_LEADER_RE.search(text) is not None or ("\t" in text and _has_dot_tab(element)):
            reasons.add(TOC_LEADER)
        return Paragraph(
            runs=tuple(state.runs), path=_fit_path(path), style_name=style.name, heading_level=style.heading_level,
            is_caption=style.is_caption,
            toc_reasons=tuple(r for r in (TOC_STYLE, TOC_FIELD, TOC_SDT, TOC_LEADER) if r in reasons),
            number=number, bookmarks=tuple(state.bookmarks),
        )

    def read_table(self, table: Element, path: str, ctx: _Ctx) -> Table:
        grid = table.find(x.W_TBL_GRID)
        widths = tuple(x.read_int(column, 0, x.W_W) for column in grid.findall(x.W_GRID_COL)) if grid is not None else ()
        rows: list[TableRow] = []
        for row, row_path in x.iter_tagged(table, path, x.ROW_TAGS):
            pr = row.find(x.W_TR_PR)
            col = x.read_int(pr.find(x.W_GRID_BEFORE) if pr is not None else None, 0)
            cells: list[TableCell] = []
            for cell, cell_path in x.iter_tagged(row, row_path, x.CELL_TAGS):
                tc = cell.find(x.W_TC_PR)
                span = max(1, x.read_int(tc.find(x.W_GRID_SPAN) if tc is not None else None, 1))
                merge = tc.find(x.W_V_MERGE) if tc is not None else None
                v_merge = None if merge is None else ("restart" if merge.get(x.W_VAL) == "restart" else "continue")
                cells.append(TableCell(col, span, v_merge, self.read_container(cell, cell_path, ctx)))
                col += span
            rows.append(TableRow(tuple(cells), x.is_on(pr.find(x.W_TBL_HEADER) if pr is not None else None)))
        return Table(widths, tuple(rows), _fit_path(path))

    # --- 누락 대조 ---

    def list_raw_texts(self, body: Element) -> list[str]:
        """누락 대조용 — 나무 읽기와 다른 길로 모은 문단 글: 문단마다 w:t를 모두 잇는다(갈래는 하나만, 숨긴 run은 빼고).
        여기 있는데 방언 원문에 없으면 잃은 글이다."""
        out: list[str] = []

        def visit(node: Element, bucket: list[str]) -> None:
            for child in node:
                tag = child.tag
                if tag == x.W_P:
                    own: list[str] = []
                    visit(child, own)
                    if "".join(own).strip():
                        out.append("".join(own))
                elif tag == x.MC_ALTERNATE_CONTENT:
                    picked = x.pick_alternative(child)
                    if picked is not None:
                        visit(picked, bucket)
                elif tag == x.W_R and self._read_fmt(child.find(x.W_RPR)).hidden:
                    continue
                elif tag in (x.W_T, x.M_T):
                    bucket.append(child.text or "")
                elif tag in (x.W_TAB, x.W_BR, x.W_CR):
                    bucket.append(" ")
                else:
                    visit(child, bucket)

        visit(body, [])
        return out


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
    if value is None or not value.isdigit() or len(value) > 12:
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
