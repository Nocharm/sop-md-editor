"""블록 표지 {#b-xxxx}(D1) — 표지 줄 지우기 · 제목 · 문단 끝 표지 떼기 · 블록과 외톨이 표지 모으기 · 표지 달기."""

import re
import secrets
from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import replace
from typing import NamedTuple

from markdown_it.rules_core import StateCore
from markdown_it.token import Token

from app.dialect.types import BLOCK_ID_PATTERN, BlockKind, BlockRef, ParsedDocument, StrayMarker, TextEdit

DRAFT_MARK = " .ai-draft"  # 표지 안의 "AI 초안" 표시(D73) — attrs 꼴의 클래스라 pandoc · mdit attrs도 읽는다. 사람이 확인하면 이 글자만 지운다
NO_NUMBER_MARK = " .no-number"  # 표지 안의 "번호 없음" 표시(S9) — 제목에서만 뜻이 있어, 다른 블록에 남은 것은 저장이 지운다
# id 뒤의 표시는 이 둘뿐이고 저마다 한 번, 차례는 어느 쪽이 먼저든 된다. 다른 클래스가 든 것은 표지가 아니라 글이다 — 사람이 틀린 것을 본다
_CLASSES = "|".join(f"{re.escape(first)}(?:{re.escape(second)})?" for first, second in ((NO_NUMBER_MARK, DRAFT_MARK), (DRAFT_MARK, NO_NUMBER_MARK)))
_MARKER_BODY = r"\{#(?P<id>" + BLOCK_ID_PATTERN + r")(?P<classes>(?:" + _CLASSES + r")?)\}"  # 표시는 글자 그대로의 선택이라 선형
MARKER_LINE_RE = re.compile(r"^([ \t>]*)" + _MARKER_BODY + r"[ \t]*$")
# 앞 공백까지 잡는 정규식은 공백 줄기의 첫 글자에서만 시작한다((?<![ \t])) — 없으면 긴 공백(4만 자)에서 시작 자리마다 끝까지 훑어 몇 초가 걸린다
TRAILING_MARKER_RE = re.compile(r"(?<![ \t])[ \t]*" + _MARKER_BODY + r"[ \t]*\Z")
MARKER_RE = re.compile(r"(?<![ \t])[ \t]*" + _MARKER_BODY)  # 앞 공백까지 — 지울 자리
HEAD_RE = re.compile(r"[ \t>]*")  # 들여쓰기 · 인용 머리
ATX_CLOSING_RE = re.compile(r"(?<![ \t])[ \t]+#+\Z")
AFTER_MARKER_RES: Mapping[BlockKind, re.Pattern[str]] = {  # 블록 글에서 제 표지 뒤에 올 수 있는 것 — 제목은 닫는 #이나 setext 밑줄
    "heading": re.compile(r"[ \t]*(?:#+[ \t]*)?(?:\n[ \t>]*(?:=+|-+)[ \t]*)?\Z"),
    "paragraph": re.compile(r"[ \t]*\Z"),
}
BLOCK_OPENERS = ("|", "```", "~~~")  # 표 · 울타리의 첫 줄이 시작하는 글자 — 표지 줄이 그 줄에 붙었는지 본다
NEW_ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
NEW_ID_LENGTH = 4  # 36^4 ≈ 168만 — 한 원문 안에서만 겹치지 않으면 되고, 겹치면 다시 뽑는다


class MarkerLine(NamedTuple):
    head: str
    id: str
    is_draft: bool
    is_unnumbered: bool


MarkerLines = Mapping[int, MarkerLine]  # 줄 → 표지만 있는 줄


def find_marker_lines(lines: Sequence[str]) -> dict[int, MarkerLine]:
    return {number: found for number, line in enumerate(lines) if "{#" in line and (found := _read_marker_line(line)) is not None}


def _read_marker_line(line: str) -> MarkerLine | None:
    found = MARKER_LINE_RE.match(line)
    return MarkerLine(found.group(1), found["id"], DRAFT_MARK in found["classes"], NO_NUMBER_MARK in found["classes"]) if found is not None else None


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
        if _has_draft_marker([content]):
            token.meta["ai_draft"] = True  # 문단에 든 표지 가운데 하나라도 초안이면 초안 — 두 문단이 붙어도 표시가 조용히 사라지지 않게
        trailing = TRAILING_MARKER_RE.search(content)
        if trailing:
            token.attrs["id"] = trailing["id"]
            if token.type == "heading_open" and NO_NUMBER_MARK in trailing["classes"]:
                token.meta["no_number"] = True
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
                StrayMarker(m["id"], (line_starts[n] + m.start(), line_starts[n] + m.end()), n) for n, m in found
            )
            is_draft, is_unnumbered = bool(token.meta.get("ai_draft")), bool(token.meta.get("no_number"))
            blocks.append(BlockRef(kind, str(block_id) if block_id is not None else None, start, end, marker, is_draft, is_unnumbered))
        elif token.type in ("table_open", "fence") and token.map:
            start, end = token.map
            line_marker = marker_lines.get(start - 1)
            # 빈 줄 없이 아래에 붙은 초안 문단은 표의 줄이 되고 표지는 칸의 글이 된다 — 글이 표에 있는 동안은 표가 초안이다
            is_draft = (line_marker is not None and line_marker.is_draft) or (token.type == "table_open" and _has_draft_marker(lines[start:end]))
            if is_draft:
                token.meta["ai_draft"] = True
            if line_marker is None:
                blocks.append(BlockRef(_get_kind(token), None, start, end, None, is_draft))
                continue
            attached.add(start - 1)
            token.attrs["id"] = line_marker.id
            span = (line_starts[start - 1], line_starts[start])
            blocks.append(BlockRef(_get_kind(token), line_marker.id, start, end, span, is_draft))
    strays.extend(_find_line_strays(lines, line_starts, marker_lines, attached))
    strays.sort(key=lambda stray: stray.span[0])
    return tuple(blocks), tuple(strays)


def _has_draft_marker(lines: Sequence[str]) -> bool:
    return any(DRAFT_MARK in line and any(DRAFT_MARK in found["classes"] for found in MARKER_RE.finditer(line)) for line in lines)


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
        head, block_id = marker_lines[number].head, marker_lines[number].id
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


def ensure_block_ids(parsed: ParsedDocument, *, make_id: Callable[[], str] = new_block_id, moved: Set[str] = frozenset()) -> list[TextEdit]:
    """블록마다 표지 하나 — 없는 블록에 넣고, 같은 표지의 둘째부터 새로 바꾸고, 외톨이를 지운다. 제목이던 글이 문단이 되어 뜻을 잃은 번호 없음 표시도 지운다. 홀로 남은 초안
    표지만은 닿아 있는 표지 없는 블록에 주거나, 없으면 그 자리에 둔다 — 글이 다른 데로 옮겨 간 초안(moved, 그 id들)의 것은 옮겨 간 글에만 주고 두지 않는다. 오름차순 · 겹치지 않음."""
    used = {block.id for block in parsed.blocks if block.id}
    taken = used | {stray.id for stray in parsed.strays}
    lone_drafts = _find_lone_drafts(parsed)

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
            touching = (line for line in (block.line_start - 1, block.line_end) if line in lone_drafts and (block.is_draft or lone_drafts[line].id not in moved))
            left = next((lone_drafts.pop(line) for line in touching), None)
            if left is None:
                edits.append(_build_insert(parsed, block, draw_id()))
            else:  # 표의 윗줄들이나 문단의 끝 줄만 지우고 남은 글 — 바로 위나 아래 줄의 표지가 그 글의 것이다
                owner = replace(block, is_draft=True, is_unnumbered=left.is_unnumbered and block.kind == "heading")
                edits.append(_build_insert(parsed, owner, draw_id() if left.id in used else left.id))
                used.add(left.id)
        elif block.id in kept:
            edits.append(_build_renew(parsed, block, draw_id()))
        else:
            kept.add(block.id)
            if block.is_draft and block.marker is not None and not _holds_own_mark(parsed, block):  # 붙은 문단의 표시를 남은 표지로 옮긴다
                edits.append(build_draft_edit(parsed, block))
            if block.kind != "heading" and (mark := _find_mark(parsed, block, NO_NUMBER_MARK)) is not None:
                edits.append(TextEdit(*mark, ""))
    waiting = {left.id: line for line, left in lone_drafts.items() if left.id not in used and left.id not in moved}  # 같은 표지가 둘이면 하나만
    edits.extend(TextEdit(*stray.span, "") for stray in parsed.strays if waiting.get(stray.id) != stray.line)
    return sorted(edits, key=lambda edit: (edit.start, edit.end))


def _find_lone_drafts(parsed: ParsedDocument) -> dict[int, MarkerLine]:
    """홀로 한 줄에 남은 초안 표지 — 줄 → 그 표지. 글만 지운 자리다: 지워 버리면 지운 글을 되돌리거나(Ctrl+Z) 거기 새로 쓴 글이 표시도 두 언어의 짝도 없이 저장된다."""
    return {stray.line: found for stray in parsed.strays if (found := _read_marker_line(parsed.lines[stray.line])) is not None and found.is_draft}


def split_glued_markers(parsed: ParsedDocument) -> list[TextEdit]:
    """표 · 울타리 위의 표지 줄이 그 첫 줄에 붙었으면(첫 줄 맨 앞의 Backspace) 줄을 다시 나누는 고침 — 두면 표는 문단이 되어 표지 글자가 칸에 남고, 울타리는
    여는 줄을 잃어 닫는 줄이 문서 끝까지를 코드로 연다."""
    edits: list[TextEdit] = []
    for stray in parsed.strays:
        start, line = parsed.line_starts[stray.line], parsed.lines[stray.line]
        before, after = line[: stray.span[0] - start], line[stray.span[1] - start :]
        if HEAD_RE.fullmatch(before) and after.lstrip(" \t").startswith(BLOCK_OPENERS):
            head = HEAD_RE.match(line)
            edits.append(TextEdit(stray.span[1], stray.span[1] + len(after) - len(after.lstrip(" \t")), "\n" + (head.group() if head else "")))
    return edits


def find_draft_mark(parsed: ParsedDocument, block: BlockRef) -> tuple[int, int] | None:
    """그 블록 표지 안 " .ai-draft"의 자리. 표시가 없으면 None — 다른 표지의 표시로 초안인 블록(붙인 문단)도 None이라, 지울 자리는 find_draft_marks로."""
    return _find_mark(parsed, block, DRAFT_MARK)


def _find_mark(parsed: ParsedDocument, block: BlockRef, mark: str) -> tuple[int, int] | None:
    """그 블록 표지 안에서 표시(DRAFT_MARK · NO_NUMBER_MARK)의 자리 — 표지의 자리에는 표지뿐이라 글자로 찾는다."""
    at = parsed.source.find(mark, *block.marker) if block.marker is not None else -1
    return (at, at + len(mark)) if at >= 0 else None


def find_draft_marks(parsed: ParsedDocument, block: BlockRef) -> list[tuple[int, int]]:
    """그 블록을 초안으로 만드는 " .ai-draft"의 자리 모두 — 사람이 확인하면 이 글자만 지운다. 붙인 문단은 저장하기 전까지 표지가 둘이고 표에는 아래에 붙은 문단의
    표지가 들 수 있어, 하나만 지우면 초안으로 남는다."""
    own = find_draft_mark(parsed, block) if block.kind in ("table", "fence") else None
    marks = [own] if own is not None else []
    if block.kind != "fence":  # 울타리 안의 글은 표지처럼 생겨도 코드다
        end = parsed.line_starts[block.line_end - 1] + len(parsed.lines[block.line_end - 1])
        inside = [found for found in MARKER_RE.finditer(parsed.source, parsed.line_starts[block.line_start], end) if DRAFT_MARK in found["classes"]]
        starts = [found.start("classes") + found["classes"].index(DRAFT_MARK) for found in inside]
        marks += [(start, start + len(DRAFT_MARK)) for start in starts]
    return marks


def _holds_own_mark(parsed: ParsedDocument, block: BlockRef) -> bool:
    """표시가 제자리에 있는지 — 표 안에 든 표지는 옮기지 않는다. 그 문단을 다시 떼면(되돌리기 · 빈 줄) 표지와 함께 제 글로 돌아가고, 옮기면 표에 헛표시만 남는다."""
    return find_draft_mark(parsed, block) is not None or (block.kind == "table" and bool(find_draft_marks(parsed, block)))


def remove_draft_marks(source: str) -> str:
    """다른 언어로 베낄 글에서 초안 표시를 뗀다 — 베낀 글은 AI가 쓴 글이 아니라 번역할 원문이다(D74). 원문 전체의 확인은 build_confirm_edits로."""
    return MARKER_RE.sub(lambda found: found.group().replace(DRAFT_MARK, ""), source) if DRAFT_MARK in source else source


def add_draft_mark(block_text: str, kind: BlockKind) -> str:
    """블록 글(표지째)의 표지 안에 초안 표시를 단다 — 표 · 울타리는 위 표지 줄, 제목 · 문단은 글 안의 마지막 표지(collect_blocks와 같다 — 제목은 그 뒤에
    닫는 #이나 밑줄이 온다). 표지가 없거나 표지 뒤에 글이 이어지면 ValueError."""
    if kind in ("table", "fence"):
        head, newline, rest = block_text.partition("\n")
        found = MARKER_LINE_RE.match(head)
        if found is None:
            raise ValueError("a table or fence block text must start with its marker line")
        return _insert_draft_mark(head, found) + newline + rest
    markers = list(MARKER_RE.finditer(block_text))
    if not markers or AFTER_MARKER_RES[kind].match(block_text, markers[-1].end()) is None:
        raise ValueError("a heading or paragraph block text must end with its marker")
    return _insert_draft_mark(block_text, markers[-1])


def _insert_draft_mark(text: str, marker: re.Match[str]) -> str:
    at = marker.end("classes")
    return text if DRAFT_MARK in marker["classes"] else text[:at] + DRAFT_MARK + text[at:]


def build_draft_edit(parsed: ParsedDocument, block: BlockRef) -> TextEdit:
    """원문에 있는 블록의 표지에 초안 표시를 다는 고침 — 표지 안에 끼우기만 해서, 그 사이 옆에 친 글과 닿아 버려지지 않는다."""
    if block.marker is None:
        raise ValueError("a block without a marker cannot carry the draft mark")
    at = parsed.source.index("}", *block.marker)
    return TextEdit(at, at, DRAFT_MARK)


def build_number_edit(parsed: ParsedDocument, block: BlockRef, *, is_unnumbered: bool) -> TextEdit:
    """원문에 있는 제목의 번호 없음 표시를 달거나 떼는 고침 — 표지 안만 고쳐 제목의 글도, 초안 표시도 그대로다."""
    if block.marker is None or block.id is None or block.kind != "heading" or block.is_unnumbered is is_unnumbered:
        raise ValueError("only a heading whose marker says otherwise can be switched")
    mark = _find_mark(parsed, block, NO_NUMBER_MARK)
    if mark is not None:
        return TextEdit(*mark, "")
    at = parsed.source.index(block.id, *block.marker) + len(block.id)
    return TextEdit(at, at, NO_NUMBER_MARK)


def build_confirm_edits(parsed: ParsedDocument, block_ids: Set[str] | None = None) -> list[TextEdit]:
    """초안 표시를 지우는 고침(확인) — block_ids가 None이면 모두, 아니면 사람이 확인한 블록만."""
    drafts = (block for block in parsed.blocks if block.is_draft and (block_ids is None or block.id in block_ids))
    return [TextEdit(*mark, "") for block in drafts for mark in find_draft_marks(parsed, block)]


def format_marker(block_id: str, *, is_draft: bool = False, is_unnumbered: bool = False) -> str:
    """표지 글자 — 표지를 새로 적는 곳은 모두 이것으로. 손으로 이으면 표시가 하나 늘 때마다 그곳에서 사라진다."""
    return "{#" + block_id + (NO_NUMBER_MARK if is_unnumbered else "") + (DRAFT_MARK if is_draft else "") + "}"


def _build_insert(parsed: ParsedDocument, block: BlockRef, new_id: str) -> TextEdit:
    marker = format_marker(new_id, is_draft=block.is_draft, is_unnumbered=block.is_unnumbered)
    if block.kind in ("table", "fence"):
        head = HEAD_RE.match(parsed.lines[block.line_start])
        at = parsed.line_starts[block.line_start]
        return TextEdit(at, at, (head.group() if head else "") + marker + "\n")
    is_setext = block.kind == "heading" and block.line_end - block.line_start > 1  # ATX 제목은 늘 한 줄
    last = block.line_end - (2 if is_setext else 1)
    line = parsed.lines[last]
    if block.kind == "heading" and not is_setext and (closing := ATX_CLOSING_RE.search(line.rstrip(" \t"))):
        line = line[: closing.start()]  # "## 제목 ##"의 닫는 #보다 앞에 — 뒤에 두면 #이 제목 글이 된다
    at = parsed.line_starts[last] + len(line)  # 끝의 빈칸 뒤에 — 앞에 두면, 빈칸까지 치고 멈춘 사람의 커서가 표지 너머에 남아 다음 낱말이 앞 낱말에 붙는다
    return TextEdit(at, at, marker if line.endswith((" ", "\t")) else " " + marker)


def _build_renew(parsed: ParsedDocument, block: BlockRef, new_id: str) -> TextEdit:
    """표지를 통째로 바꾼다 — id 글자만 바꾸면, 붙여 넣은 블록을 저장 뒤에 되돌릴 때(Ctrl+Z) 서버가 넣은 글자 "b-xxxx"만 원문에 남는다."""
    if block.marker is None or block.id is None:
        raise ValueError("a block without a marker cannot be renewed")
    at = parsed.source.index("{#" + block.id, *block.marker)
    return TextEdit(at, parsed.source.index("}", at) + 1, format_marker(new_id, is_draft=block.is_draft, is_unnumbered=block.is_unnumbered))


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


def compose_edits(length: int, first: Sequence[TextEdit], second: Sequence[TextEdit]) -> list[TextEdit]:
    """글(length자)에 first를 얹고, 그 글에 second를 얹은 것과 같은 고침 — 자리는 처음 글 기준, 오름차순. 저장이 표지를 단 글을 다시 보고 더 고쳐도 편집기는 보낸 글
    위에 한 번에 얹는다."""
    pieces: list[_Piece] = []  # first를 얹은 글
    pos = 0
    for edit in sorted(first, key=lambda e: (e.start, e.end)):
        pieces += [_Piece(pos, edit.start), _Piece(edit.end, edit.end, edit.text)]
        pos = edit.end
    pieces.append(_Piece(pos, length))

    waiting = sorted(second, key=lambda e: (e.start, e.end))[::-1]
    left: list[_Piece] = []  # 거기서 second가 바꾼 만큼 도려내고 끼운 것
    at = 0
    for piece in pieces:
        taken = 0  # 이 조각에서 내보냈거나 지운 글자 수
        while waiting and waiting[-1].start <= at + piece.size:
            edit = waiting.pop()
            left += [piece.cut(taken, max(edit.start - at, taken)), _Piece(piece.end, piece.end, edit.text)]
            taken = min(edit.end - at, piece.size)
            if edit.end > at + piece.size:  # 지울 글이 다음 조각까지 이어진다
                waiting.append(TextEdit(edit.start, edit.end, ""))
                break
        left.append(piece.cut(taken, piece.size))
        at += piece.size

    edits: list[TextEdit] = []
    pos, added = 0, ""
    for piece in left:
        if piece.text is not None:
            added += piece.text
        elif piece.size:
            if added or piece.start > pos:
                edits.append(TextEdit(pos, piece.start, added))
            pos, added = piece.end, ""
    if added or length > pos:
        edits.append(TextEdit(pos, length, added))
    return edits


class _Piece(NamedTuple):
    """고친 글의 조각 — text가 None이면 처음 글의 [start, end), 아니면 넣은 글."""

    start: int
    end: int
    text: str | None = None

    @property
    def size(self) -> int:
        return self.end - self.start if self.text is None else len(self.text)

    def cut(self, low: int, high: int) -> "_Piece":
        return _Piece(self.start + low, self.start + high) if self.text is None else _Piece(self.start, self.end, self.text[low:high])
