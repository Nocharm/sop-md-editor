"""블록 표지 {#b-xxxx}(D1) — 표지 줄 지우기 · 제목 · 문단 끝 표지 떼기 · 블록과 외톨이 표지 모으기 · 표지 달기."""

import re
import secrets
from collections.abc import Callable, Mapping, Sequence, Set
from typing import NamedTuple

from markdown_it.rules_core import StateCore
from markdown_it.token import Token

from app.dialect.types import BlockKind, BlockRef, ParsedDocument, StrayMarker, TextEdit

BLOCK_ID_PATTERN = r"b-[a-z0-9]{4,12}"  # 읽을 때 4–12자 — 만들 때는 NEW_ID_LENGTH자
DRAFT_MARK = " .ai-draft"  # 표지 안의 "AI 초안" 표시(D73) — attrs 꼴의 클래스라 pandoc · mdit attrs도 읽는다. 사람이 확인하면 이 글자만 지운다
_MARKER_BODY = r"\{#(" + BLOCK_ID_PATTERN + r")(" + re.escape(DRAFT_MARK) + r")?\}"  # 1 = id, 2 = 표시(있을 때만) — 표시는 글자 그대로라 선형
MARKER_LINE_RE = re.compile(r"^([ \t>]*)" + _MARKER_BODY + r"[ \t]*$")
# 앞 공백까지 잡는 정규식은 공백 줄기의 첫 글자에서만 시작한다((?<![ \t])) — 없으면 긴 공백(4만 자)에서 시작 자리마다 끝까지 훑어 몇 초가 걸린다
TRAILING_MARKER_RE = re.compile(r"(?<![ \t])[ \t]*" + _MARKER_BODY + r"[ \t]*\Z")
MARKER_RE = re.compile(r"(?<![ \t])[ \t]*" + _MARKER_BODY)  # 앞 공백까지 — 지울 자리
HEAD_RE = re.compile(r"[ \t>]*")  # 들여쓰기 · 인용 머리
ATX_CLOSING_RE = re.compile(r"(?<![ \t])[ \t]+#+\Z")
NEW_ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
NEW_ID_LENGTH = 4  # 36^4 ≈ 168만 — 한 원문 안에서만 겹치지 않으면 되고, 겹치면 다시 뽑는다


class MarkerLine(NamedTuple):
    head: str
    id: str
    is_draft: bool


MarkerLines = Mapping[int, MarkerLine]  # 줄 → 표지만 있는 줄


def find_marker_lines(lines: Sequence[str]) -> dict[int, MarkerLine]:
    found: dict[int, MarkerLine] = {}
    for number, line in enumerate(lines):
        if "{#" in line and (matched := MARKER_LINE_RE.match(line)):
            found[number] = MarkerLine(matched.group(1), matched.group(2), matched.group(3) is not None)
    return found


def erase_marker_lines(lines: Sequence[str], marker_lines: MarkerLines) -> str:
    """표지만 있는 줄에서 표지 글자만 지운다 — 줄 수와 머리가 그대로라 토큰의 줄 번호가 원문과 같다."""
    if not marker_lines:
        return "\n".join(lines)
    return "\n".join(marker_lines[n].head if n in marker_lines else line for n, line in enumerate(lines))


def strip_inline_markers(state: StateCore) -> None:
    """core 규칙(block 뒤 · inline 앞) — 제목 · 문단 글 끝 표지를 여는 토큰 attrs["id"]로, 나머지 표지는 글에서 뺀다."""
    tokens = state.tokens
    for index, token in enumerate(tokens):
        if token.type not in ("heading_open", "paragraph_open"):
            continue
        inline = tokens[index + 1]
        content = inline.content
        if "{#" not in content:
            continue
        if DRAFT_MARK in content and any(found.group(2) for found in MARKER_RE.finditer(content)):
            token.meta["ai_draft"] = True  # 문단에 든 표지 가운데 하나라도 초안이면 초안 — 두 문단이 붙어도 표시가 조용히 사라지지 않게
        trailing = TRAILING_MARKER_RE.search(content)
        if trailing:
            token.attrs["id"] = trailing.group(1)
            content = content[: trailing.start()]
        inline.content = MARKER_RE.sub("", content)


def collect_blocks(
    tokens: Sequence[Token], lines: Sequence[str], line_starts: Sequence[int], marker_lines: MarkerLines
) -> tuple[tuple[BlockRef, ...], tuple[StrayMarker, ...]]:
    """표지를 갖는 블록(제목 · 문단 · 표 · 울타리)과 외톨이 표지. 표 · 울타리 토큰 attrs["id"]도 여기서 단다."""
    blocks: list[BlockRef] = []
    strays: list[StrayMarker] = []
    attached: set[int] = set()
    for token in tokens:
        if token.type in ("heading_open", "paragraph_open") and token.map:
            kind: BlockKind = "heading" if token.type == "heading_open" else "paragraph"
            start, end = token.map
            text_end = end - 1 if _is_setext(token) else end
            found = [(n, m) for n in range(start, text_end) if "{#" in lines[n] for m in MARKER_RE.finditer(lines[n])]
            block_id = token.attrs.get("id")
            marker = None
            if block_id is not None and found:
                n, matched = found.pop()  # 글 끝 표지는 마지막 글 줄의 마지막 표지다
                marker = (line_starts[n] + matched.start(), line_starts[n] + matched.end())
            strays.extend(
                StrayMarker(m.group(1), (line_starts[n] + m.start(), line_starts[n] + m.end()), n) for n, m in found
            )
            is_draft = bool(token.meta.get("ai_draft"))
            blocks.append(BlockRef(kind, str(block_id) if block_id is not None else None, start, end, marker, is_draft))
        elif token.type in ("table_open", "fence") and token.map:
            start, end = token.map
            line_marker = marker_lines.get(start - 1)
            if line_marker is None:
                blocks.append(BlockRef(_get_kind(token), None, start, end, None))
                continue
            attached.add(start - 1)
            token.attrs["id"] = line_marker.id
            if line_marker.is_draft:
                token.meta["ai_draft"] = True
            span = (line_starts[start - 1], line_starts[start])
            blocks.append(BlockRef(_get_kind(token), line_marker.id, start, end, span, line_marker.is_draft))
    strays.extend(_find_line_strays(lines, line_starts, marker_lines, attached))
    strays.sort(key=lambda stray: stray.span[0])
    return tuple(blocks), tuple(strays)


def _is_setext(token: Token) -> bool:
    return token.type == "heading_open" and token.markup in ("=", "-")


def _get_kind(token: Token) -> BlockKind:
    return "table" if token.type == "table_open" else "fence"


def _find_line_strays(
    lines: Sequence[str], line_starts: Sequence[int], marker_lines: MarkerLines, attached: set[int]
) -> list[StrayMarker]:
    """표나 울타리 앞이 아닌 표지 줄 — 줄째 지워도 블록 짜임이 그대로일 때만(옆 줄이 같은 빈 줄) 줄째, 아니면
    표지 글자만 지운다. 지우면 두 문단이 하나로 붙는 경우를 막아 저장 한 번에 표지가 끝나게 한다."""
    strays: list[StrayMarker] = []
    removed: set[int] = set()
    blanked: dict[int, str] = {}
    for number in sorted(marker_lines):
        if number in attached:
            continue
        head, block_id, _ = marker_lines[number]
        keep = head if ">" in head else ""
        start = line_starts[number]
        prev = number - 1
        while prev in removed:
            prev -= 1
        prev_text = blanked.get(prev, lines[prev]) if prev >= 0 else None
        has_next = number + 1 < len(lines)
        next_text = lines[number + 1] if has_next and number + 1 not in marker_lines else None
        if has_next and any(text is not None and _is_blank_as(text, keep) for text in (prev_text, next_text)):
            removed.add(number)
            strays.append(StrayMarker(block_id, (start, line_starts[number + 1]), number))
        else:
            blanked[number] = keep
            strays.append(StrayMarker(block_id, (start + len(keep), start + len(lines[number])), number))
    return strays


def _is_blank_as(line: str, head: str) -> bool:
    """머리만 있는 빈 줄끼리 — 같은 빈 줄이 둘이면 하나를 지워도 짜임이 같다."""
    return HEAD_RE.fullmatch(line) is not None and _remove_spaces(line) == _remove_spaces(head)


def _remove_spaces(text: str) -> str:
    return text.replace(" ", "").replace("\t", "")


def new_block_id() -> str:
    return "b-" + "".join(secrets.choice(NEW_ID_ALPHABET) for _ in range(NEW_ID_LENGTH))


def ensure_block_ids(parsed: ParsedDocument, *, make_id: Callable[[], str] = new_block_id) -> list[TextEdit]:
    """블록마다 표지 하나 — 없는 블록에 넣고, 같은 표지의 둘째부터 새로 바꾸고, 외톨이를 지운다. 오름차순 · 겹치지 않음."""
    taken = {block.id for block in parsed.blocks if block.id} | {stray.id for stray in parsed.strays}

    def draw_id() -> str:
        made = make_id()
        while made in taken:
            made = make_id()
        taken.add(made)
        return made

    kept: set[str] = set()
    edits: list[TextEdit] = []
    for block in parsed.blocks:
        if block.id is None:
            edits.append(_build_insert(parsed, block, draw_id()))
            continue
        if block.id in kept:
            edits.append(_build_renew(parsed, block, draw_id()))
        else:
            kept.add(block.id)
        if block.is_draft and block.marker is not None and find_draft_mark(parsed, block) is None:  # 붙은 문단의 표시를 남은 표지로 옮긴다
            at = parsed.source.index("}", *block.marker)
            edits.append(TextEdit(at, at, DRAFT_MARK))
    edits.extend(TextEdit(stray.span[0], stray.span[1], "") for stray in parsed.strays)
    return sorted(edits, key=lambda edit: (edit.start, edit.end))


def find_draft_mark(parsed: ParsedDocument, block: BlockRef) -> tuple[int, int] | None:
    """그 블록 표지 안 " .ai-draft"의 자리 — 사람이 확인하면 이 글자만 지운다. 표시가 없으면 None."""
    if block.marker is None:
        return None
    at = parsed.source.find(DRAFT_MARK + "}", *block.marker)
    return (at, at + len(DRAFT_MARK)) if at >= 0 else None


def remove_draft_marks(source: str) -> str:
    """다른 언어로 베낄 글에서 초안 표시를 뗀다 — 베낀 글은 AI가 쓴 글이 아니라 번역할 원문이다(D74). 원문 전체의 확인은 build_confirm_edits로."""
    return MARKER_RE.sub(lambda found: found.group().replace(DRAFT_MARK, ""), source) if DRAFT_MARK in source else source


def add_draft_mark(block_text: str, kind: BlockKind) -> str:
    """블록 글(표지째)의 표지 안에 초안 표시를 단다 — 표 · 울타리는 위 표지 줄, 제목 · 문단은 글 끝 표지. 표지가 없으면 ValueError."""
    if kind in ("table", "fence"):
        head, newline, rest = block_text.partition("\n")
        found = MARKER_LINE_RE.match(head)
        if found is None:
            raise ValueError("a table or fence block text must start with its marker line")
        return head[: found.end(2)] + DRAFT_MARK + head[found.end(2) :] + newline + rest if found.group(3) is None else block_text
    found = TRAILING_MARKER_RE.search(block_text)
    if found is None:
        raise ValueError("a heading or paragraph block text must end with its marker")
    return block_text if found.group(2) else block_text[: found.end(1)] + DRAFT_MARK + block_text[found.end(1) :]


def build_confirm_edits(parsed: ParsedDocument, block_ids: Set[str] | None = None) -> list[TextEdit]:
    """초안 표시를 지우는 고침(확인) — block_ids가 None이면 모두, 아니면 사람이 확인한 블록만."""
    marks = (find_draft_mark(parsed, block) for block in parsed.blocks if block.is_draft and (block_ids is None or block.id in block_ids))
    return [TextEdit(*mark, "") for mark in marks if mark is not None]


def _build_insert(parsed: ParsedDocument, block: BlockRef, new_id: str) -> TextEdit:
    marker = "{#" + new_id + (DRAFT_MARK if block.is_draft else "") + "}"
    if block.kind in ("table", "fence"):
        head = HEAD_RE.match(parsed.lines[block.line_start])
        at = parsed.line_starts[block.line_start]
        return TextEdit(at, at, (head.group() if head else "") + marker + "\n")
    is_setext = block.kind == "heading" and block.line_end - block.line_start > 1  # ATX 제목은 늘 한 줄
    last = block.line_end - (2 if is_setext else 1)
    line = parsed.lines[last].rstrip(" \t")
    if block.kind == "heading" and not is_setext and (closing := ATX_CLOSING_RE.search(line)):
        line = line[: closing.start()]  # "## 제목 ##"의 닫는 #보다 앞에 — 뒤에 두면 #이 제목 글이 된다
    at = parsed.line_starts[last] + len(line)
    return TextEdit(at, at, " " + marker)


def _build_renew(parsed: ParsedDocument, block: BlockRef, new_id: str) -> TextEdit:
    if block.marker is None or block.id is None:
        raise ValueError("a block without a marker cannot be renewed")
    at = parsed.source.index("{#" + block.id, *block.marker) + 2  # 뒤에 초안 표시가 붙을 수 있다
    return TextEdit(at, at + len(block.id), new_id)


def apply_edits(source: str, edits: Sequence[TextEdit]) -> str:
    parts: list[str] = []
    pos = 0
    for edit in sorted(edits, key=lambda e: (e.start, e.end)):
        if edit.start < pos or edit.end < edit.start or edit.end > len(source):
            raise ValueError(f"edit {edit.start}-{edit.end} overlaps another or falls outside the text (length {len(source)})")
        parts.append(source[pos : edit.start])
        parts.append(edit.text)
        pos = edit.end
    parts.append(source[pos:])
    return "".join(parts)
