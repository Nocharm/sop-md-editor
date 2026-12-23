"""OOXML 이름공간 · 요소 이름 · 작은 읽기 도구 — 출처: sop-archivist backend/app/sop/extract/docx_reader.py 윗부분 (2026-12-22 복사 후 수정)."""

import re
from collections.abc import Iterable, Iterator
from xml.etree.ElementTree import Element

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
V_NS = "urn:schemas-microsoft-com:vml"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
DC_NS = "http://purl.org/dc/elements/1.1/"


def w(local: str) -> str:
    return f"{{{W_NS}}}{local}"


DOCUMENT_PART = "word/document.xml"
CORE_PART = "docProps/core.xml"

W_BODY, W_P, W_TBL, W_TR, W_TC = w("body"), w("p"), w("tbl"), w("tr"), w("tc")
W_PPR, W_RPR, W_PSTYLE, W_NUM_PR, W_NUM_ID, W_OUTLINE_LVL, W_IND = (
    w("pPr"), w("rPr"), w("pStyle"), w("numPr"), w("numId"), w("outlineLvl"), w("ind"),
)
W_ILVL, W_NUM, W_ABSTRACT_NUM, W_ABSTRACT_NUM_ID, W_LVL = (
    w("ilvl"), w("num"), w("abstractNum"), w("abstractNumId"), w("lvl"),
)
W_START, W_NUM_FMT, W_LVL_TEXT, W_SUFF, W_NUM_STYLE_LINK = (
    w("start"), w("numFmt"), w("lvlText"), w("suff"), w("numStyleLink"),
)
W_NUM_ID_ATTR = w("numId")
W_LVL_OVERRIDE, W_START_OVERRIDE = w("lvlOverride"), w("startOverride")
W_TBL_PR, W_TBL_GRID, W_GRID_COL, W_TBL_PR_EX = w("tblPr"), w("tblGrid"), w("gridCol"), w("tblPrEx")
W_TR_PR, W_TC_PR, W_GRID_BEFORE, W_GRID_SPAN, W_V_MERGE, W_TBL_HEADER, W_HIDDEN = (
    w("trPr"), w("tcPr"), w("gridBefore"), w("gridSpan"), w("vMerge"), w("tblHeader"), w("hidden"),
)
W_SECT_PR, W_SDT_PR, W_SDT_END_PR, W_CUSTOM_XML_PR = w("sectPr"), w("sdtPr"), w("sdtEndPr"), w("customXmlPr")
W_T, W_TAB, W_PTAB, W_BR, W_CR = w("t"), w("tab"), w("ptab"), w("br"), w("cr")
W_LAST_PAGE_BREAK = w("lastRenderedPageBreak")  # Word가 마지막에 쪽을 나눈 자리 — 보기용 사본만 쓴다
W_NO_BREAK_HYPHEN, W_SOFT_HYPHEN, W_SYM = w("noBreakHyphen"), w("softHyphen"), w("sym")
W_INSTR_TEXT, W_DEL_TEXT, W_DEL_INSTR_TEXT = w("instrText"), w("delText"), w("delInstrText")
W_TXBX_CONTENT = w("txbxContent")
W_DRAWING, W_PICT, W_OBJECT = w("drawing"), w("pict"), w("object")
W_INS, W_DEL, W_MOVE_FROM, W_MOVE_TO, W_ALT_CHUNK = w("ins"), w("del"), w("moveFrom"), w("moveTo"), w("altChunk")
W_MOVE_FROM_RANGE_START, W_MOVE_TO_RANGE_START = w("moveFromRangeStart"), w("moveToRangeStart")
W_CELL_INS, W_CELL_DEL = w("cellIns"), w("cellDel")
W_ID, W_FOOTNOTE_REFERENCE, W_ENDNOTE_REFERENCE = w("id"), w("footnoteReference"), w("endnoteReference")
W_STYLE, W_NAME, W_BASED_ON, W_FOOTNOTE, W_ENDNOTE = w("style"), w("name"), w("basedOn"), w("footnote"), w("endnote")
W_VAL, W_TYPE, W_CHAR, W_STYLE_ID, W_FONT = w("val"), w("type"), w("char"), w("styleId"), w("font")
W_BOOKMARK_START, W_BOOKMARK_END, W_ANCHOR = w("bookmarkStart"), w("bookmarkEnd"), w("anchor")
W_SDT, W_DOC_PART_OBJ, W_DOC_PART_GALLERY = w("sdt"), w("docPartObj"), w("docPartGallery")
W_FLD_CHAR, W_FLD_CHAR_TYPE, W_TABS, W_LEADER, W_W = w("fldChar"), w("fldCharType"), w("tabs"), w("leader"), w("w")
W_R, W_HYPERLINK, W_VERT_ALIGN, W_VANISH, W_B, W_I = w("r"), w("hyperlink"), w("vertAlign"), w("vanish"), w("b"), w("i")
W_U, W_STRIKE, W_DSTRIKE, W_RSTYLE, W_RFONTS, W_COLOR = w("u"), w("strike"), w("dstrike"), w("rStyle"), w("rFonts"), w("color")
W_HIGHLIGHT, W_COMMENT_REF = w("highlight"), w("commentReference")
MC_ALTERNATE_CONTENT, MC_CHOICE, MC_FALLBACK = f"{{{MC_NS}}}AlternateContent", f"{{{MC_NS}}}Choice", f"{{{MC_NS}}}Fallback"
A_BLIP, A_SRC_RECT, A_GRAPHIC_DATA = f"{{{A_NS}}}blip", f"{{{A_NS}}}srcRect", f"{{{A_NS}}}graphicData"
A_T, A_P, A_R_TAG, A_RPR, A_BR = f"{{{A_NS}}}t", f"{{{A_NS}}}p", f"{{{A_NS}}}r", f"{{{A_NS}}}rPr", f"{{{A_NS}}}br"
WPS_CNV_SP_PR = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}cNvSpPr"
WPS_WSP_TAG = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}wsp"
M_E, M_SUP, M_SUB, M_NUM, M_DEN = f"{{{M_NS}}}e", f"{{{M_NS}}}sup", f"{{{M_NS}}}sub", f"{{{M_NS}}}num", f"{{{M_NS}}}den"
M_R_TAG, M_S_SUP, M_S_SUB, M_S_SUB_SUP = f"{{{M_NS}}}r", f"{{{M_NS}}}sSup", f"{{{M_NS}}}sSub", f"{{{M_NS}}}sSubSup"
V_IMAGEDATA, M_T = f"{{{V_NS}}}imagedata", f"{{{M_NS}}}t"
WP_INLINE, WP_ANCHOR, WP_EXTENT = f"{{{WP_NS}}}inline", f"{{{WP_NS}}}anchor", f"{{{WP_NS}}}extent"
R_EMBED, R_ID, R_LINK = f"{{{R_NS}}}embed", f"{{{R_NS}}}id", f"{{{R_NS}}}link"
PKG_RELATIONSHIP = f"{{{PKG_REL_NS}}}Relationship"
DC_TITLE = f"{{{DC_NS}}}title"
SYMEX_NS = "http://schemas.microsoft.com/office/word/2015/wordml/symex"
SYMEX = f"{{{SYMEX_NS}}}symEx"
W_FF_DATA, W_CHECK_BOX, W_DD_LIST, W_TEXT_INPUT, W_LIST_ENTRY, W_RESULT = w("ffData"), w("checkBox"), w("ddList"), w("textInput"), w("listEntry"), w("result")
W_DEFAULT, W_CHECKED, W_SUB_DOC, W_POSITION = w("default"), w("checked"), w("subDoc"), w("position")
W_FLD_SIMPLE = w("fldSimple")
W_LVL_RESTART, W_IS_LGL = w("lvlRestart"), w("isLgl")
W_HEADER_REF, W_FOOTER_REF, W_PG_SZ, W_PG_MAR, W_COLS, W_TITLE_PG = w("headerReference"), w("footerReference"), w("pgSz"), w("pgMar"), w("cols"), w("titlePg")
W_PAGE_BREAK_BEFORE, W_FRAME_PR, W_TBLP_PR, W_TBL_STYLE = w("pageBreakBefore"), w("framePr"), w("tblpPr"), w("tblStyle")
M_OMATH, M_OMATH_PARA = f"{{{M_NS}}}oMath", f"{{{M_NS}}}oMathPara"
ROOT_RELS_PART = "_rels/.rels"

BLOCK_TAGS = frozenset({W_P, W_TBL})
ROW_TAGS = frozenset({W_TR})
CELL_TAGS = frozenset({W_TC})
# 글자가 없는 속성 요소 — 특히 w:pPr 안의 w:tabs/w:tab(탭 위치 정의)을 탭 글자로 읽지 않으려고 건너뛴다
PROPERTY_TAGS = frozenset({
    W_PPR, W_RPR, W_SECT_PR, W_SDT_PR, W_SDT_END_PR, W_CUSTOM_XML_PR, W_TBL_PR, W_TBL_GRID, W_TBL_PR_EX, W_TR_PR, W_TC_PR,
})
# 화면에 보이는 원문이 아닌 글자 — 필드 코드와 지운 글
INLINE_SKIP_TAGS = PROPERTY_TAGS | {W_INSTR_TEXT, W_DEL_TEXT, W_DEL_INSTR_TEXT}
RUN_CHARS = {W_TAB: "\t", W_PTAB: "\t", W_CR: "\n", W_NO_BREAK_HYPHEN: "-", W_SOFT_HYPHEN: ""}
SEPARATOR_NOTE_TYPES = frozenset({"separator", "continuationSeparator"})

_OFF_VALUES = frozenset({"0", "false", "off"})  # 켜고 끄는 속성(w:b · w:tblHeader …)의 "끔" 값 — 값이 없으면 켬이다
_URL_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


def get_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def is_on(element: Element | None) -> bool:
    """켜고 끄는 속성 요소 — 요소가 있고 값이 "끔"이 아니면 켬이다."""
    return element is not None and element.get(W_VAL, "true") not in _OFF_VALUES


def is_digits(value: str, max_length: int = 9) -> bool:
    """ASCII 숫자만 — str.isdigit()은 위 첨자 ² 같은 글자도 참이라 int()가 날 예외를 낸다. 자릿수 상한은 조작한 긴 숫자 글자용."""
    return value.isascii() and value.isdigit() and len(value) <= max_length


def read_int(element: Element | None, default: int, attribute: str = W_VAL) -> int:
    value = element.get(attribute, "") if element is not None else ""
    return int(value) if is_digits(value) else default


def parse_int(value: str | None) -> int:
    """속성값 → 정수, 정수가 아니거나 너무 길면 0 — 조작한 값이 예외로 번지지 않게."""
    if value is None or len(value) > 12 or not value.isascii():
        return 0
    try:
        return int(value)
    except ValueError:
        return 0


def is_external_target(target: str) -> bool:
    """관계 대상이 바깥 주소(http: · file: …)인가 — 이런 대상은 zip 안 경로로 풀지도, 열지도 않는다."""
    return _URL_SCHEME_RE.match(target) is not None


def pick_alternative(alternate_content: Element) -> Element | None:
    """Choice와 Fallback은 같은 내용을 두 번 담으므로 첫 Choice만 — Choice가 없을 때만 Fallback(글이 빠지지 않게)."""
    choice = alternate_content.find(MC_CHOICE)
    return choice if choice is not None else alternate_content.find(MC_FALLBACK)


def iter_tagged(parent: Element, path: str, wanted: Iterable[str]) -> Iterator[tuple[Element, str]]:
    """parent 아래 wanted 요소를 문서 순서로 — 목록에 없는 감싸는 요소(sdt · customXml …)는 모두 안으로 내려간다.

    경로 조각은 "태그[같은 태그 형제 중 1부터 순번]". mc:AlternateContent는 한 갈래만 읽는다(pick_alternative).
    """
    counts: dict[str, int] = {}
    for child in parent:
        tag = child.tag
        if not isinstance(tag, str):
            continue
        counts[tag] = counts.get(tag, 0) + 1
        child_path = f"{path}/{get_local_name(tag)}[{counts[tag]}]"
        if tag in wanted:
            yield child, child_path
        elif tag == MC_ALTERNATE_CONTENT:
            alternative = pick_alternative(child)
            if alternative is not None:
                yield from iter_tagged(alternative, f"{child_path}/{get_local_name(alternative.tag)}[1]", wanted)
        elif tag not in PROPERTY_TAGS:
            yield from iter_tagged(child, child_path, wanted)


def find_outer_textboxes(root: Element) -> list[Element]:
    """root 아래 w:txbxContent 가운데 가장 바깥 것만 — 안쪽 글상자는 바깥 글상자를 읽을 때 따라 읽힌다(글이 두 번 나오지 않게).
    mc:AlternateContent는 한 갈래(Choice)만 본다."""
    found: list[Element] = []
    for node, _parent in _walk_outside_textboxes(root):
        if node.tag == W_TXBX_CONTENT:
            found.append(node)
    return found


def find_outside_textboxes(root: Element, tag: str) -> list[tuple[Element, Element | None]]:
    """root 아래 tag 요소(와 그 부모) — 글상자 안은 들여다보지 않고(그 안 그림은 글상자를 읽을 때 읽힌다) AlternateContent는 한 갈래만 본다."""
    return [(node, parent) for node, parent in _walk_outside_textboxes(root) if node.tag == tag]


def _walk_outside_textboxes(root: Element) -> Iterator[tuple[Element, Element | None]]:
    stack: list[tuple[Element, Element | None]] = [(root, None)]
    while stack:
        node, parent = stack.pop()
        yield node, parent
        if node.tag == W_TXBX_CONTENT:
            continue
        if node.tag == MC_ALTERNATE_CONTENT:
            picked = pick_alternative(node)
            children = [picked] if picked is not None else []
        else:
            children = list(node)
        stack.extend((child, node) for child in reversed(children) if isinstance(child.tag, str))  # 거꾸로 쌓아야 꺼낼 때 문서 순서가 된다
