"""방언 검사 — 방언 밖 문법(D5) · 번호 목록 밖 Why · 잘못 쓴 아이콘 · 갈 곳이 없는 문서 안 링크, 그리고 파싱 중에 난 문서 머리 · 표 병합 이슈.
표지 중복 · 외톨이 표지 · 제목이 아닌 글에 남은 번호 없음 표시는 저장이 고치므로 내지 않는다."""

from collections.abc import Sequence

from markdown_it.token import Token

from app.dialect.flowchart.check import name_box
from app.dialect.link_labels import read_link_target
from app.dialect.links import build_unlink_fix, find_box_link, iter_linked_boxes, list_links
from app.dialect.markers import find_draft_marks
from app.dialect.tables import BR_RE
from app.dialect.tree import is_flowchart_fence, read_asset_id, read_fence_lang
from app.dialect.types import Issue, ParsedDocument, TextEdit

CELL_OPENS = ("th_open", "td_open")
LEFT_LINK_MARK = "(#b-"  # 링크로 읽히지 않은 문서 안 링크가 글에 남기는 것 — 괄호를 닫지 않았거나 "[5.3.2] (#b-…)"처럼 띄어 썼다
MAX_LABEL_CHARS = 40  # 문구에 보이는 이름표의 길이
EMPTY_LABEL = "—"


def check_dialect(parsed: ParsedDocument) -> list[Issue]:
    issues = list(parsed.issues)
    open_types: list[str] = []
    tokens = parsed.tokens
    for index, token in enumerate(tokens):
        if token.nesting == -1:
            open_types.pop()
            continue
        line = token.map[0] if token.map else 0
        kind = token.type
        if kind == "html_block":
            issues.append(Issue("raw_html", "block", line))
        elif kind == "code_block":
            issues.append(Issue("indented_code", "block", line))
        elif kind == "fence":
            if not is_flowchart_fence(token):  # 흐름도의 이슈는 읽을 때 parsed.issues에 이미 들어 있다
                issues.append(Issue("code_fence", "block", line, {"lang": read_fence_lang(token)}))
        elif kind == "container_why_open" and "ordered_list_open" not in open_types:
            issues.append(Issue("why_outside_list", "warn", line))
        elif kind == "inline":
            in_cell = index > 0 and tokens[index - 1].type in CELL_OPENS
            issues.extend(_check_inline(token.children or [], line, in_cell=in_cell))
        if token.nesting == 1:
            open_types.append(kind)
    issues.extend(_check_drafts(parsed))
    issues.extend(_check_links(parsed))
    return sorted(issues, key=lambda issue: issue.line)


def _check_links(parsed: ParsedDocument) -> list[Issue]:
    """가리킨 블록이 이 문서에 없는 링크 — 인쇄하면 눌리지 않고 번호도 더는 따라가지 않는다. 고침은 링크만 걷고 글을 남긴다. 흐름도 상자의 링크도 같다: args의 box는 그 상자의
    글, id는 그 상자(다른 흐름도 검사처럼)."""
    ids = {block.id for block in parsed.blocks}
    issues = [
        Issue("link_target_missing", "block", link.line, {"label": _shorten_label(link.label)}, link.block_id, build_unlink_fix(parsed, link))
        for link in list_links(parsed)
        if link.target is None or link.target not in ids
    ]
    for token, box in iter_linked_boxes(parsed):
        if box.link not in ids:
            line, fix = find_box_link(parsed, token, box)
            name, block_id = name_box(box), token.attrs.get("id")
            issues.append(Issue("link_target_missing", "block", line, {"label": name, "box": name, "id": box.id}, None if block_id is None else str(block_id), fix))
    return issues


def _shorten_label(label: str) -> str:
    text = " ".join(label.split())
    return (text if len(text) <= MAX_LABEL_CHARS else text[:MAX_LABEL_CHARS].rstrip() + "…") or EMPTY_LABEL


def _check_drafts(parsed: ParsedDocument) -> list[Issue]:
    """사람이 확인하지 않은 AI 초안 — 얼림을 막는다. 고침은 표지 안의 표시만 지운다(확인, D74)."""
    return [
        Issue("ai_draft", "block", block.line_start, block_id=block.id, fix=tuple(TextEdit(*mark, "") for mark in find_draft_marks(parsed, block)))
        for block in parsed.blocks
        if block.is_draft
    ]


def _check_inline(children: Sequence[Token], line: int, *, in_cell: bool) -> list[Issue]:
    """원시 HTML · 잘못 쓴 아이콘 · 글로 남은 문서 안 링크는 블록마다 하나, 자산이 아닌 그림은 그림마다 하나."""
    issues: list[Issue] = []
    has_raw = has_bad_icon = has_bad_link = False
    for child in _walk(children):
        if child.type == "html_inline" and not (in_cell and BR_RE.fullmatch(child.content)):
            has_raw = True
        elif child.type == "image" and read_asset_id(child.attrs.get("src")) is None:
            issues.append(Issue("image_not_asset", "block", line, {"src": str(child.attrs.get("src", ""))}))
        elif child.type == "text":
            has_bad_icon = has_bad_icon or ":icon[" in child.content
            has_bad_link = has_bad_link or LEFT_LINK_MARK in child.content
        elif child.type == "link_open" and read_link_target(f"#{child.attrs.get('href')}") is not None:  # "#"을 빠뜨린 주소 — 나무는 열 수 없는 주소로 보고 글만 그린다
            has_bad_link = True
    if has_raw:
        issues.insert(0, Issue("raw_html", "block", line))
    if has_bad_icon:
        issues.append(Issue("icon_malformed", "warn", line))
    if has_bad_link:
        issues.append(Issue("link_malformed", "warn", line))
    return issues


def _walk(tokens: Sequence[Token]) -> list[Token]:
    found: list[Token] = []
    for token in tokens:
        found.append(token)
        if token.children:
            found.extend(_walk(token.children))
    return found
