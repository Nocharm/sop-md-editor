"""블록 표지 {#b-xxxx}(D1) — 표지 줄 지우기 · 제목 · 문단 끝 표지 떼기 · 블록과 외톨이 표지 모으기 · 표지 달기."""

import re
import secrets
from collections.abc import Callable, Mapping, Sequence

from markdown_it.rules_core import StateCore
from markdown_it.token import Token

from app.dialect.types import BlockKind, BlockRef, ParsedDocument, StrayMarker, TextEdit

BLOCK_ID_PATTERN = r"b-[a-z0-9]{4,12}"  # 읽을 때 4–12자 — 만들 때는 NEW_ID_LENGTH자
MARKER_LINE_RE = re.compile(r"^([ \t>]*)\{#(" + BLOCK_ID_PATTERN + r")\}[ \t]*$")
# 앞 공백까지 잡는 정규식은 공백 줄기의 첫 글자에서만 시작한다((?<![ \t])) — 없으면 긴 공백(4만 자)에서 시작 자리마다 끝까지 훑어 몇 초가 걸린다
TRAILING_MARKER_RE = re.compile(r"(?<![ \t])[ \t]*\{#(" + BLOCK_ID_PATTERN + r")\}[ \t]*\Z")
MARKER_RE = re.compile(r"(?<![ \t])[ \t]*\{#(" + BLOCK_ID_PATTERN + r")\}")  # 앞 공백까지 — 지울 자리
HEAD_RE = re.compile(r"[ \t>]*")  # 들여쓰기 · 인용 머리
ATX_CLOSING_RE = re.compile(r"(?<![ \t])[ \t]+#+\Z")
NEW_ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
NEW_ID_LENGTH = 4  # 36^4 ≈ 168만 — 한 원문 안에서만 겹치지 않으면 되고, 겹치면 다시 뽑는다

MarkerLines = Mapping[int, tuple[str, str]]  # 줄 → (머리, 표지 id)


def find_marker_lines(lines: Sequence[str]) -> dict[int, tuple[str, str]]:
    found: dict[int, tuple[str, str]] = {}
    for number, line in enumerate(lines):
        if "{#" in line and (matched := MARKER_LINE_RE.match(line)):
            found[number] = (matched.group(1), matched.group(2))
    return found


def erase_marker_lines(lines: Sequence[str], marker_lines: MarkerLines) -> str:
    """표지만 있는 줄에서 표지 글자만 지운다 — 줄 수와 머리가 그대로라 토큰의 줄 번호가 원문과 같다."""
    if not marker_lines:
        return "\n".join(lines)
    return "\n".join(marker_lines[n][0] if n in marker_lines else line for n, line in enumerate(lines))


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
            blocks.append(BlockRef(kind, str(block_id) if block_id is not None else None, start, end, marker))
        elif token.type in ("table_open", "fence") and token.map:
            start, end = token.map
            line_marker = marker_lines.get(start - 1)
            if line_marker is None:
                blocks.append(BlockRef(_get_kind(token), None, start, end, None))
                continue
            attached.add(start - 1)
            token.attrs["id"] = line_marker[1]
            span = (line_starts[start - 1], line_starts[start])
            blocks.append(BlockRef(_get_kind(token), line_marker[1], start, end, span))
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
        head, block_id = marker_lines[number]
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
        elif block.id in kept:
            edits.append(_build_renew(parsed, block, draw_id()))
        else:
            kept.add(block.id)
    edits.extend(TextEdit(stray.span[0], stray.span[1], "") for stray in parsed.strays)
    return sorted(edits, key=lambda edit: (edit.start, edit.end))


def _build_insert(parsed: ParsedDocument, block: BlockRef, new_id: str) -> TextEdit:
    marker = "{#" + new_id + "}"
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
    at = parsed.source.index("{#" + block.id + "}", *block.marker) + 2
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
