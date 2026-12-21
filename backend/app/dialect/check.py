"""방언 검사 — 방언 밖 문법(D5) · 번호 목록 밖 Why · 잘못 쓴 아이콘, 그리고 파싱 중에 난 문서 머리 · 표 병합 이슈.
표지 중복 · 외톨이 표지는 저장이 고치므로 내지 않는다."""

from collections.abc import Sequence

from markdown_it.token import Token

from app.dialect.tables import BR_RE
from app.dialect.tree import FLOWCHART_LANG, read_asset_id
from app.dialect.types import Issue, ParsedDocument

CELL_OPENS = ("th_open", "td_open")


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
            info = token.info.strip()
            lang = info.split(maxsplit=1)[0] if info else ""
            if lang == FLOWCHART_LANG:
                issues.append(Issue("flowchart_pending", "block", line))
            else:
                issues.append(Issue("code_fence", "block", line, {"lang": lang}))
        elif kind == "container_why_open" and "ordered_list_open" not in open_types:
            issues.append(Issue("why_outside_list", "warn", line))
        elif kind == "inline":
            in_cell = index > 0 and tokens[index - 1].type in CELL_OPENS
            issues.extend(_check_inline(token.children or [], line, in_cell=in_cell))
        if token.nesting == 1:
            open_types.append(kind)
    return sorted(issues, key=lambda issue: issue.line)


def _check_inline(children: Sequence[Token], line: int, *, in_cell: bool) -> list[Issue]:
    """원시 HTML · 잘못 쓴 아이콘은 블록마다 하나, 자산이 아닌 그림은 그림마다 하나."""
    issues: list[Issue] = []
    has_raw = has_bad_icon = False
    for child in _walk(children):
        if child.type == "html_inline" and not (in_cell and BR_RE.fullmatch(child.content)):
            has_raw = True
        elif child.type == "image" and read_asset_id(child.attrs.get("src")) is None:
            issues.append(Issue("image_not_asset", "block", line, {"src": str(child.attrs.get("src", ""))}))
        elif child.type == "text" and ":icon[" in child.content:
            has_bad_icon = True
    if has_raw:
        issues.insert(0, Issue("raw_html", "block", line))
    if has_bad_icon:
        issues.append(Issue("icon_malformed", "warn", line))
    return issues


def _walk(tokens: Sequence[Token]) -> list[Token]:
    found: list[Token] = []
    for token in tokens:
        found.append(token)
        if token.children:
            found.extend(_walk(token.children))
    return found
