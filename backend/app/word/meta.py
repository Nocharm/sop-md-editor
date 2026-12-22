"""문서 머리 — 문서 번호 · 제목 · 종류 · 판 · 부서를 머리말 → 표지 표 → 본문 앞 줄 → 파일 이름 차례로 읽는다.

어디서 읽었는지(origin)를 함께 남긴다 — 사람이 미리보기에서 보고 고친다. 파일 속성의 제목은 다른 문서를 베껴 쓰며 옛 제목이 남는 일이 흔해 맨 뒤에 본다.
"""

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from app.word.clauses import is_sentence, read_mark
from app.word.draft import DraftField
from app.word.tables import Cell, build_grid, fold_name
from app.word.text import clean_text, detect_lang, read_node_text
from app.word.types import Node, Paragraph, Table, WordTree

COVER_NODES = 20  # 본문 앞에서 표지로 보는 노드 수(문단 · 표)
TITLE_JOINER = " / "  # 제목이 언어마다 한 줄일 때 잇는 글 — 두 언어 문서면 convert.py가 도로 가른다
MAX_TITLE_LINE_CHARS = 150

_DOC_NO_RE = re.compile(r"(?<![A-Za-z0-9-])(?:SOP|WI)(?:-[A-Z0-9]{1,8})*-\d{1,6}(?![A-Za-z0-9])")
_ANY_NO_RE = re.compile(r"[A-Z]{2,6}(?:-[A-Z0-9]{1,8})*-\d{1,6}")
_REV_RE = re.compile(r"(?:\bVer(?:sion)?|\bRev(?:ision)?|버전|개정\s*번호|(?<![가-힣])판)\s*(?:No)?\s*[:.]?\s*(\d{1,3}(?:\.\d{1,3})?)(?![\d.])", re.IGNORECASE)
_FILE_REV_RE = re.compile(r"(?<![A-Za-z0-9])(?:v|ver|rev|r)\.?\s?(\d{1,3}(?:\.\d{1,3})?)(?![\d.A-Za-z])", re.IGNORECASE)
_REV_VALUE_RE = re.compile(r"\d{1,3}(?:\.\d{1,3})?|[A-Z]")
_WI_WORDS_RE = re.compile(r"\bWI\b|Work\s*Instruction|작업\s*지[침시]서?", re.IGNORECASE)
_SOP_WORDS_RE = re.compile(r"\bSOP\b|Standard\s*Operating\s*Procedure|표준\s*작업\s*절차서?", re.IGNORECASE)
TITLE_STYLES = ("title", "제목")
_LABELS = {
    "doc_no": frozenset({"documentno", "docno", "documentnumber", "문서번호", "sopno", "sop번호", "wino", "절차서번호"}),
    "rev": frozenset({"ver", "version", "rev", "revision", "revno", "revisionno", "판", "판번호", "버전", "개정번호"}),
    "title": frozenset({"title", "documenttitle", "제목", "문서제목", "문서명", "절차서명"}),
    "dept": frozenset({"담당부서", "주관부서", "소관부서", "작성부서", "발행부서", "owningdepartment", "ownerdepartment", "responsibledepartment"}),
}
_OTHER_LABELS = frozenset({"recordno", "sectionno", "descriptionofchange", "변경번호", "변경내용"})  # 변경 요약 표의 다른 이름표 — 그 옆의 Title은 변경 제목이다
_COVER_LABELS = frozenset({  # 표지 표의 다른 이름표 — 값이 아니고, 이름표가 아래로 놓였는지 옆으로 놓였는지도 알려 준다
    "시행일", "시행일자", "제정일", "제정일자", "개정일", "개정일자", "발효일", "발효일자", "적용일", "적용일자", "작성", "작성자", "검토", "검토자", "승인", "승인자", "페이지", "쪽", "쪽수",
    "문서종류", "보안등급", "관리번호", "effectivedate", "issuedate", "revisiondate", "date", "author", "writtenby", "preparedby", "reviewer", "reviewedby", "approver", "approvedby", "page", "pages",
})
_ALL_LABELS = frozenset().union(*_LABELS.values()) | _OTHER_LABELS | _COVER_LABELS


@dataclass(frozen=True)
class _Found:
    value: str
    origin: str


def read_head(tree: WordTree, file_name: str) -> tuple[DraftField, ...]:
    """머리 다섯 칸 — 찾지 못한 칸은 빈 값(종류는 SOP로 본다)."""
    headers = [node for part in tree.headers for node in part]
    cover = tree.body[:COVER_NODES]
    header_text = " ".join(filter(None, map(_read_live, headers)))
    stem = re.sub(r"[\s_]+", " ", clean_text(re.sub(r"\.docx$", "", file_name.rsplit("/", 1)[-1], flags=re.IGNORECASE))).strip()
    core_title = clean_text(tree.core_title).strip()
    line_no, line_title = _read_title_line(cover)
    doc_no = _pick(
        _wrap(_find(_DOC_NO_RE, header_text), "header"), _wrap(_read_labeled(headers, "doc_no"), "header"), _wrap(_read_labeled(cover, "doc_no"), "cover"),
        _wrap(line_no, "line"), _wrap(_find(_DOC_NO_RE, stem), "file_name"), _wrap(_find(_DOC_NO_RE, core_title), "core"),
    )
    rev = _pick(
        _wrap(_find(_REV_RE, header_text), "header"), _wrap(_read_labeled(headers, "rev"), "header"), _wrap(_read_labeled(cover, "rev"), "cover"),
        _wrap(_find(_FILE_REV_RE, stem), "file_name"),
    )
    title = _pick(
        _wrap(_read_styled_title(cover), "title"), _wrap(_read_labeled(headers, "title"), "header"), _wrap(_read_labeled(cover, "title"), "cover"),
        _wrap(line_title if line_no == doc_no.value else "", "line"), _wrap(_clean_file_title(stem), "file_name"), _wrap(core_title, "core"),
    )
    dept = _pick(_wrap(_read_labeled(headers, "dept"), "header"), _wrap(_read_labeled(cover, "dept"), "cover"))
    kind = _read_kind(doc_no, header_text, stem)
    found = {"doc_no": doc_no, "title": title, "type": kind, "rev": rev, "dept": dept}
    return tuple(DraftField(name, item.value, item.origin, lang="") for name, item in found.items())


def list_head_texts(fields: Sequence[DraftField]) -> list[str]:
    """머리 칸이 대신하는 본문 앞 줄의 글 — 문서 번호 · 제목 · 둘을 이은 줄. 언어마다 한 줄씩 적은 제목은 줄마다."""
    values = {field.name: field.value for field in fields}
    doc_no, title = values["doc_no"], values["title"]
    titles = dict.fromkeys([title, *title.split(TITLE_JOINER)])
    return [doc_no, *(text for item in titles for text in (item, f"{doc_no} {item}", f"{item} {doc_no}"))]


def _wrap(value: str, origin: str) -> _Found:
    return _Found(value, origin if value else "")


def _pick(*items: _Found) -> _Found:
    return next((item for item in items if item.value), _Found("", ""))


def _find(pattern: re.Pattern[str], text: str) -> str:
    found = pattern.search(text)
    return "" if found is None else found.group(1) if pattern.groups else found.group()


def _read_kind(doc_no: _Found, header_text: str, stem: str) -> _Found:
    if doc_no.value.startswith(("SOP", "WI")):
        return _Found("WI" if doc_no.value.startswith("WI") else "SOP", doc_no.origin)
    for text, origin in ((header_text, "header"), (stem, "file_name")):
        if _WI_WORDS_RE.search(text):
            return _Found("WI", origin)
        if _SOP_WORDS_RE.search(text):
            return _Found("SOP", origin)
    return _Found("SOP", "")


def _clean_file_title(stem: str) -> str:
    return re.sub(r"\s+", " ", _FILE_REV_RE.sub(" ", _DOC_NO_RE.sub(" ", stem))).strip(" -_.·()[]")


def _read_live(node: Node) -> str:
    """머리 칸에 옮길 글 — 지운 글(취소선)은 값이 아니다."""
    return read_node_text(node, is_live=True)


def _iter_paragraphs(nodes: Sequence[Node]) -> Iterator[Paragraph]:
    """표지의 문단 — 본문을 감싼 틀(한 칸짜리 행) 안까지."""
    for node in nodes:
        if isinstance(node, Paragraph):
            yield node
        else:
            for row in node.rows:
                if len(row.cells) == 1:
                    yield from _iter_paragraphs(row.cells[0].nodes)


def cut_doc_no(text: str) -> str:
    """제목 줄에서 앞에 붙은 문서 번호와 그 뒤의 가름표를 뗀 글 — "SOP-QA-0101 -20 °C 보관"의 줄표는 영하라서 남긴다."""
    found = _DOC_NO_RE.match(text)
    return re.sub(r"^(?:[\s:·–—]|-(?!\s?\d))+", "", text[found.end() :]).rstrip(" -:·–—") if found is not None else text


def _read_styled_title(cover: Sequence[Node]) -> str:
    """제목 스타일이 걸린 문단들 — 앞에 붙은 문서 번호는 그 칸으로 가므로 뗀다."""
    texts = [_read_live(node) for node in _iter_paragraphs(cover) if node.style_name.casefold() in TITLE_STYLES]
    titles = [title for text in texts for title in cut_doc_no(text).split(TITLE_JOINER)]  # "저울 사용 / Balance use" 다음 쪽의 "Balance use"를 또 잇지 않게
    return TITLE_JOINER.join(dict.fromkeys(filter(None, titles)))


def _read_title_line(cover: Sequence[Node]) -> tuple[str, str]:
    """본문 앞의 "SOP-QA-0101 저울 사용" 줄 — (문서 번호, 제목). 같은 번호의 줄이 언어마다 하나씩이면 제목을 잇는다. 첫 조항 뒤의 같은 꼴은 참조 줄이다."""
    number = ""
    titles: dict[str, str] = {}  # 언어 → 제목
    for node in _iter_paragraphs(cover):
        text = _read_live(node)
        mark = read_mark(text, node.number, is_styled=node.heading_level is not None)
        if mark is not None and mark.kind == "clause":
            break
        found = _DOC_NO_RE.match(text)
        if found and number in ("", found.group()) and len(text) <= MAX_TITLE_LINE_CHARS and not is_sentence(text):
            title = cut_doc_no(text)
            if title and detect_lang(title) not in titles:
                number = found.group()
                titles[detect_lang(title)] = title
    return number, TITLE_JOINER.join(titles.values())


def _read_labeled(nodes: Sequence[Node], name: str) -> str:
    """이름표 칸의 값 — 이름표가 옆으로 늘어선 표는 바로 아래 칸, 아래로 늘어선 표("제목 | 저울 사용")는 오른쪽 칸이 먼저다."""
    for node in nodes:
        if not isinstance(node, Table):
            continue
        grid = build_grid(node)
        labels = [cell for cell in grid.cells if fold_name(cell.text) in _ALL_LABELS]
        downs, acrosses = Counter(cell.col for cell in labels), Counter(cell.row for cell in labels)
        for cell in labels:
            if fold_name(cell.text) in _LABELS[name] and (name != "title" or not _has_other_label(grid.rows[cell.row])):
                below = next((other for other in _get_row(grid.rows, cell.row + 1) if other.col <= cell.col < other.col + other.colspan), None)
                right = next((other for other in grid.rows[cell.row] if other.col > cell.col), None)
                down, across = downs[cell.col], acrosses[cell.row]
                runs_down = down > across or down == across and grid.n_cols == 2  # 이름표가 이름표 하나뿐인 표는 두 칸짜리(이름 | 값)만 아래로 본다
                for other in (right, below) if runs_down else (below, right):
                    value = " ".join(filter(None, map(_read_live, other.nodes))) if other is not None else ""
                    if _is_value(value, name):
                        return value
        inner = [child for cell in grid.cells if len(grid.rows[cell.row]) == 1 for child in cell.nodes]
        if value := _read_labeled(inner, name):
            return value
    return ""


def _get_row(rows: Sequence[list[Cell]], index: int) -> list[Cell]:
    return rows[index] if index < len(rows) else []


def _has_other_label(row: Sequence[Cell]) -> bool:
    return any(fold_name(cell.text) in _OTHER_LABELS for cell in row)


def _is_value(text: str, name: str) -> bool:
    if not text or fold_name(text) in _ALL_LABELS or len(text) > MAX_TITLE_LINE_CHARS:
        return False
    if name == "doc_no":
        return _ANY_NO_RE.fullmatch(text) is not None
    return name != "rev" or _REV_VALUE_RE.fullmatch(text) is not None
