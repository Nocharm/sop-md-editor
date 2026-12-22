"""원문의 그림 · 아이콘 표시 바꾸기 — 들여온 초안에 사람이 고른 것(잇기 · 새 아이콘 · 보통 그림 · 빼기)과 쓰지 못하는 그림을 얹는다(D61 · D62).

읽은 초안은 그대로 두고 물을 때마다 처음부터 얹는다 — 고름을 몇 번 바꿔도 Word를 다시 읽지 않는다. 표시만 갈리고 글과 번호는 그대로여야 한다. 위험한 것이 둘이다.
빼기: 뒤 글이 줄 머리로 오거나 앞 글자와 빈칸으로 떨어져("-〔아이콘〕글" → "- 글") 목록 · 제목으로 읽히고, 앞뒤 수가 붙어 다른 수가 되고, 문단이 사라져 두 목록이 이어지며 번호가 밀린다.
Why: 목록 뒤의 문단을 항목 안으로 옮기면 뒤 목록이 앞 목록에 이어진다. 그래서 바꾼 원문을 늘 되읽어 다른 블록까지 그대로인지 견준다 — 달라졌으면 그 블록은 표시 자리에
글자를 두고 다시 바꾸고, 그래도 다르면 알린다(순수 — app.dialect · app.word만).
"""

import itertools
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from typing import Any, Literal

from app.dialect import ICON_KEY_PATTERN, BlockRef, ParsedDocument, TextEdit, apply_edits, build_doc_tree, format_table, parse_document
from app.dialect.positions import read_visible_text
from app.word.blocks import is_why_paragraph
from app.word.markdown import MAX_TABLE_PAD, PLACE_WORDS, BlockReading, read_blocks
from app.word.text import EMPTY_TITLE, escape_line_start

# 초안의 표시 둘 — 글 사이의 그림은 늘 이름표가 비어 있다(app.word.markdown이 그렇게 쓴다). 캡션 있는 그림은 블록 하나라 따로 본다
_TOKEN_RE = re.compile(r":icon\[(" + ICON_KEY_PATTERN + r")\]|!\[\]\(asset:(a-[a-z0-9]{8})\)")
_LEAD_RE = re.compile(r"[ \t>]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)*(?:#{1,6}[ \t]+)?")  # 들여쓰기 · 목록 표시 · 제목 표시
_SIGN_RE = re.compile(r"[ \t]*\d{1,9}([.)])")  # 번호 항목의 표시 — 다르면 이어 붙어 있어도 다른 목록이다
_NUMBER_RE = re.compile(r"(?:\d+(?:\.\d+)*\.?)?")  # 글 없이 번호만 남은 제목
_DROP = "\x00"  # 뺀 표시의 자리 — NUL은 원문에 올 수 없다
_STAND_IN = "·"  # 빈칸으로 닫으면 달리 읽히는 드문 자리에 두는 글자 — 아이콘 표시와 같은 문장부호라 앞뒤가 그대로 읽힌다
_PLACED_RE = re.compile("|".join([EMPTY_TITLE, _STAND_IN, *(f"〔{''.join(word.split())}〕" for _, word in PLACE_WORDS.values())]))  # 우리가 두는 글(빈칸을 뺀 꼴)


@dataclass(frozen=True)
class Swap:
    kind: Literal["icon", "image", "drop", "missing"]  # missing — 쓰지 못하는 그림의 자리에 "그림을 넣으세요"
    value: str = ""  # icon이면 사전 열쇠, image면 자산 id


@dataclass(frozen=True)
class Swapped:
    source: str
    uses: Mapping[str, Mapping[str, int]]  # 표시("icon:<열쇠>" · "asset:<id>") → 놓였던 블록 표지 → 수. 상자가 된 Why 표시는 세지 않는다(그림이 남지 않는다)
    broken: Mapping[str, str]  # 끝내 달리 읽히는 블록 표지 → 원래 글 — 있으면 꼭 볼 것으로 알린다


def swap_media(source: str, lang: str, swaps: Mapping[str, Swap]) -> Swapped:
    """swaps의 열쇠는 "icon:<열쇠>" · "asset:<id>". 없는 것은 그대로 둔다."""
    if not swaps:  # 바꿀 것이 없는 문서가 흔하다 — 긴 원문을 한 번 덜 해석한다
        return Swapped(source, {}, {})
    parsed = parse_document(source)
    tree = build_doc_tree(parsed)
    before = read_blocks(tree)
    careful: AbstractSet[str] = frozenset()
    while True:
        swapper = _Swapper(parsed, lang, swaps, careful)
        swapper.visit(tree["blocks"])
        swapped = apply_edits(source, swapper.list_edits())
        changed = _find_changed(before, read_blocks(build_doc_tree(parse_document(swapped))), swapper)
        if not changed or careful == before.keys():
            return Swapped(swapped, swapper.uses, {block_id: before[block_id].text for block_id in changed})
        careful = changed if not careful else before.keys()  # 까닭이 다른 블록에 있을 수 있다(열린 울타리가 뒤를 삼킨다) — 두 번째에도 다르면 모두 조심한다


def _find_changed(before: Mapping[str, BlockReading], after: Mapping[str, BlockReading], swapper: "_Swapper") -> AbstractSet[str]:
    """일부러 빼거나 옮긴 것 말고 달라진 블록 — 사라졌거나 종류 · 글 · 번호 · 깊이 · 표 모양 · 취소선이 다르다."""

    def is_kept(block_id: str, reading: BlockReading) -> bool:
        found = after.get(block_id)
        if found is None:
            return block_id in swapper.removed and not reading.text
        return (found.depth == reading.depth or block_id in swapper.moved) and _fold_reading(found) == _fold_reading(reading)

    return {block_id for block_id, reading in before.items() if not is_kept(block_id, reading)}


def _fold_reading(reading: BlockReading) -> tuple[object, ...]:
    """견줄 것만 — 빈칸 · 우리가 두는 글자와, 그림 문단인지 글 문단인지는 표시를 바꾸면 달라진다."""
    runs = ((_PLACED_RE.sub("", text), *marks) for text, *marks in reading.marks)
    marks = tuple(("".join(run[0] for run in group), *key) for key, group in itertools.groupby((run for run in runs if run[0]), key=lambda run: run[1:]))
    kind = "para" if reading.kind == "figure" else reading.kind
    return kind, _PLACED_RE.sub("", "".join(reading.text.split())), reading.marker, reading.shape, marks


class _Swapper:
    def __init__(self, parsed: ParsedDocument, lang: str, swaps: Mapping[str, Swap], careful: AbstractSet[str]) -> None:
        self.parsed = parsed
        self.word = f"〔{PLACE_WORDS[lang][1]}〕"
        self.swaps = swaps
        self.careful = careful  # 빼는 표시마다 자리에 글자를 두고, 상자로 만들지 않을 블록
        self.uses: defaultdict[str, Counter[str]] = defaultdict(Counter)
        self.removed: set[str] = set()  # 아이콘뿐이라 통째로 뺀 문단
        self.moved: set[str] = set()  # 앞 목록의 항목 안으로 옮긴 Why 문단
        self._refs: dict[int, BlockRef] = {block.line_start: block for block in parsed.blocks}
        self._grids = {token.map[0]: token.meta["grid"] for token in parsed.tokens if token.type == "table_open" and token.map}
        self._edits: list[TextEdit] = []
        self._gone: set[int] = set()  # 통째로 빼는 줄
        self._signs: dict[int, str] = {}  # 표시를 바꾼 번호 목록(첫 줄) → 바꾼 표시

    def visit(self, blocks: Sequence[dict[str, Any]], *, is_item: bool = False, in_numbered: bool = False, in_box: bool = False) -> None:
        for block in blocks:
            for item in block.get("items", ()):
                self.visit(item["blocks"], is_item=True, in_numbered=in_numbered or block["ordered"], in_box=in_box)
            self.visit(block.get("blocks", ()), in_box=True)
        kinds = [block["t"] for block in blocks]
        if not in_box:
            self._box_whys(blocks, kinds, is_item=is_item, in_numbered=in_numbered)
        afters = [""] * len(kinds)  # 블록마다 바로 뒤에 남는 블록의 종류
        for index in range(len(kinds) - 2, -1, -1):
            afters[index] = kinds[index + 1] or afters[index + 1]
        left, before = sum(map(bool, kinds)), ""  # 남을 블록 수 · 바로 앞에 남은 블록의 종류
        for index, (block, kind, after) in enumerate(zip(blocks, kinds, afters, strict=True)):
            # 항목의 첫 글을 지우면 번호가 밀리고, 두 목록 사이를 지우면 한 목록으로 이어진다 — 그런 자리와 상자의 하나 남은 글에는 "—"를 둔다
            can_remove = left > 1 and not (is_item and index == 0) and not before == after == "list"
            if kind in ("heading", "para", "figure", "table") and self._rewrite(block, can_remove=can_remove and kind == "para"):
                left -= 1
            else:
                before = kind or before

    def list_edits(self) -> list[TextEdit]:
        starts, size = self.parsed.line_starts, len(self.parsed.source)
        return [*self._edits, *(TextEdit(starts[line], starts[line + 1] if line + 1 < len(starts) else size, "") for line in self._gone)]

    # --- 블록 하나 ---

    def _rewrite(self, block: dict[str, Any], *, can_remove: bool) -> bool:
        """블록 하나를 고쳐 쓴다 — 아이콘뿐이던 문단을 통째로 뺐으면 True."""
        ref, start, end, text = self._find_text(block)
        if _TOKEN_RE.search(text) is None and block["t"] != "figure":
            return False
        block_id = block["id"] or ""
        self._count_uses(text, block_id)
        if block["t"] == "table":
            new = self._write_table(ref, block_id)
        elif block["t"] == "figure":
            new = self._write_figure(text, block["asset"], block_id)
        else:
            new = self._write_line(text, block_id, is_heading=block["t"] == "heading")
        if not new and can_remove:
            self._remove_lines(ref)
            self.removed.add(block_id)
            return True
        if new != text:
            self._edits.append(TextEdit(start, end, new or EMPTY_TITLE))
        return False

    def _find_text(self, block: dict[str, Any]) -> tuple[BlockRef, int, int, str]:
        """(블록, 고칠 글의 처음과 끝, 그 글) — 줄 머리의 표시와 블록 표지는 뺀다."""
        ref, lines, starts = self._refs[block["line"]], self.parsed.lines, self.parsed.line_starts
        lead = _LEAD_RE.match(lines[ref.line_start]) if block["t"] != "table" else None
        start = starts[ref.line_start] + (lead.end() if lead else 0)
        end = ref.marker[0] if ref.marker is not None and lead else starts[ref.line_end - 1] + len(lines[ref.line_end - 1])
        return ref, start, end, self.parsed.source[start:end]

    def _count_uses(self, text: str, block_id: str) -> None:
        for found in _TOKEN_RE.finditer(text):
            self.uses[_name_token(found)][block_id] += 1

    def _write_line(self, text: str, block_id: str, *, is_heading: bool = False) -> str:
        new = _close_gaps(self._swap_tokens(text, block_id))
        if new == text:
            return text
        if is_heading:
            return f"{new} {EMPTY_TITLE}".strip() if _NUMBER_RE.fullmatch(new) else new  # 번호만 남으면 방언이 조항으로 읽지 않는다
        return escape_line_start(new)

    def _write_figure(self, text: str, asset_id: str | None, block_id: str) -> str:
        tail = f"](asset:{asset_id})"
        swap = self.swaps.get(f"asset:{asset_id}")
        if not text.endswith(tail):
            return text
        if len(text) > len("![") + len(tail):  # 캡션이 없는 그림은 글 사이의 그림과 같은 표시라 이미 셌다
            self.uses[f"asset:{asset_id}"][block_id] += 1
        caption = _close_gaps(self._swap_tokens(text[len("![") : -len(tail)], block_id))
        if swap is not None and swap.kind == "missing":
            return f"{self.word} {caption}".strip()
        return f"![{caption}](asset:{swap.value if swap is not None else asset_id})"

    def _write_table(self, ref: BlockRef, block_id: str) -> str:
        """격자로 고쳐 다시 쓴다 — 표시의 길이가 바뀌어도 열이 맞고, 칸 글이 표의 문법으로 읽히지 않게."""
        grid = self._grids[ref.line_start]
        rows = tuple(tuple(cell if cell.covered else replace(cell, text=self._write_cell(cell.text, block_id)) for cell in row) for row in grid.rows)
        first = self.parsed.lines[ref.line_start]
        return format_table(replace(grid, rows=rows), indent=first[: len(first) - len(first.lstrip(" \t>"))], max_pad=MAX_TABLE_PAD)

    def _write_cell(self, text: str, block_id: str) -> str:
        lines = [(line, _close_gaps(self._swap_tokens(line, block_id))) for line in text.split("\n")]
        new = "\n".join(shown for line, shown in lines if shown or not line.strip())  # 아이콘뿐이던 줄은 줄째 뺀다
        return f"\\{new.strip()}" if new.strip() == "^^" else new  # 그대로 두면 위 칸과 합치는 표시로 읽힌다

    def _swap_tokens(self, text: str, block_id: str) -> str:
        def write(found: re.Match[str]) -> str:
            swap = self.swaps.get(_name_token(found))
            if swap is None:
                return found.group()
            if swap.kind == "icon":
                return f":icon[{swap.value}]"
            if swap.kind == "image":
                return f"![](asset:{swap.value})"
            if swap.kind == "missing":
                return self.word
            return _STAND_IN if block_id in self.careful else _DROP

        return _TOKEN_RE.sub(write, text)

    def _remove_lines(self, ref: BlockRef) -> None:
        """문단의 줄과 옆의 빈 줄 하나 — 이미 뺀 빈 줄은 두 번 세지 않는다."""
        self._gone.update(range(ref.line_start, ref.line_end))
        lines = self.parsed.lines
        for line in (ref.line_end, ref.line_start - 1):
            if 0 <= line < len(lines) and not lines[line].strip() and line not in self._gone:
                self._gone.add(line)
                return

    # --- Why 상자 ---

    def _box_whys(self, blocks: Sequence[dict[str, Any]], kinds: list[str], *, is_item: bool, in_numbered: bool) -> None:
        """번호 항목 안에서 Why로 시작하는 문단을 :::why 상자로, 잇단 문단은 한 상자로(D55) — 처음부터 아는 아이콘이었으면 읽기가 그렇게 뒀다. 목록 바로 뒤의 문단은 그
        마지막 항목 안으로 옮긴다: 모르는 아이콘이라 목록 밖에 뒀지만 읽기가 Why를 두는 자리는 거기다. kinds에는 상자가 된 것을 "box", 옮겨 간 것을 ""로 적는다."""
        host: dict[str, Any] | None = None  # 바로 앞의 목록
        index = 1 if is_item else 0  # 항목의 첫 글은 항목 자신이다
        while index < len(blocks):
            indent = None if in_numbered or host is None else self._find_item_indent(host)
            end = index
            while end < len(blocks) and self._starts_why(blocks[end], in_numbered_item=in_numbered or indent is not None):
                end += 1
            if end == index:
                host = blocks[index] if kinds[index] == "list" else None
                index += 1
                continue
            self._write_box(blocks[index:end], indent)
            kinds[index:end] = ["box" if indent is None else ""] * (end - index)
            if indent is not None and host is not None:
                self.moved.update(block["id"] for block in blocks[index:end])
                self._part_numbers(host, blocks, end)
            index = end

    def _starts_why(self, block: dict[str, Any], *, in_numbered_item: bool) -> bool:
        if block["t"] != "para" or block["id"] in self.careful:
            return False
        ref, _, _, text = self._find_text(block)
        token = _TOKEN_RE.match(text)
        swap = self.swaps.get(_name_token(token)) if token is not None else None
        if token is None or swap is None or swap.kind != "icon" or ref.line_end - ref.line_start > 1:
            return False
        return is_why_paragraph(swap.value, has_rest=bool(self._write_line(text[token.end() :], block["id"])), in_numbered_item=in_numbered_item)

    def _find_item_indent(self, host: dict[str, Any]) -> int | None:
        """목록의 마지막 항목(그 안의 목록까지 내려가) 안에 들 글의 들여쓰기 — 거기까지 번호 목록이 하나도 없으면 None."""
        is_numbered = host["ordered"]
        while (last := host["items"][-1]["blocks"]) and last[-1]["t"] == "list":
            host = last[-1]
            is_numbered = is_numbered or host["ordered"]
        lead = _LEAD_RE.match(self.parsed.lines[last[0]["line"]]) if last else None
        return lead.end() if lead is not None and is_numbered else None

    def _write_box(self, run: Sequence[dict[str, Any]], indent: int | None) -> None:
        """잇단 문단들 앞뒤에 상자의 줄을 — indent가 있으면 그만큼 들여 앞 목록의 항목 안으로, 없으면 제자리에."""
        lines, starts = self.parsed.lines, self.parsed.line_starts
        lead, stop = "", 0
        for number, block in enumerate(run):
            ref, start, end, text = self._find_text(block)
            line, rest = starts[ref.line_start], _TOKEN_RE.sub("", text, count=1)
            lead = self.parsed.source[line:start] if indent is None else " " * indent
            self._count_uses(rest, block["id"])
            opening = f"{lead}:::why\n" if number == 0 else ""
            self._edits.append(TextEdit(line, end, f"{opening}{lead}{escape_line_start(self._write_line(rest.strip(' '), block['id']))}"))
            stop = line + len(lines[ref.line_start])
        self._edits.append(TextEdit(stop, stop, f"\n{lead}:::"))

    def _part_numbers(self, host: dict[str, Any], blocks: Sequence[dict[str, Any]], index: int) -> None:
        """사이의 문단을 옮기고 나면 앞뒤 번호 목록이 하나로 이어진다 — 번호가 이어지지 않는 목록이면 뒤 목록의 표시를 . ↔ )로 바꿔 가른다(app.word.markdown이 붙은 두 목록을
        쓰는 방법과 같다). 바꾼 목록에 또 붙은 목록이 있으면 그것도 본다."""
        while index < len(blocks) and host["ordered"] and blocks[index]["t"] == "list" and blocks[index]["ordered"]:
            block, sign = blocks[index], self._read_sign(host)
            if self._read_sign(block) != sign or block["start"] == host["start"] + len(host["items"]):
                return
            self._signs[block["line"]] = sign = ")" if sign == "." else "."
            spots = (self.parsed.line_starts[line] + found.start(1) for line, found in self._find_signs(block))
            self._edits.extend(TextEdit(spot, spot + 1, sign) for spot in spots)
            host, index = block, index + 1

    def _read_sign(self, block: dict[str, Any]) -> str:
        """번호 목록의 표시 — 앞의 상자를 옮기며 바꿨으면 바꾼 것."""
        return self._signs.get(block["line"]) or next((found[1] for _, found in self._find_signs(block)), "")

    def _find_signs(self, block: dict[str, Any]) -> list[tuple[int, re.Match[str]]]:
        """번호 목록의 항목마다 (줄, 그 줄 머리의 번호와 표시)."""
        lines = [item["blocks"][0]["line"] for item in block["items"] if item["blocks"]]
        return [(line, found) for line in lines if (found := _SIGN_RE.match(self.parsed.lines[line])) is not None]


def _name_token(found: re.Match[str]) -> str:
    icon_key, asset_id = found.groups()
    return f"icon:{icon_key}" if icon_key else f"asset:{asset_id}"


def _close_gaps(text: str) -> str:
    """뺀 자리를 빈칸 하나로 닫는다 — 붙여 닫으면 "10"과 "6"이 106이 되고 맞붙은 서식(**가****나**)이 글로 읽힌다."""
    if _DROP not in text:
        return text
    closed = " ".join(filter(None, (part.strip(" ") for part in text.split(_DROP))))
    if _read_inline(closed) != _read_inline(text.replace(_DROP, ":icon[x]")):  # 낱말 안의 밑줄처럼 아이콘과 맞닿아 있던 글자의 뜻이 바뀌었다
        return text.replace(_DROP, _STAND_IN)
    return closed


def _read_inline(text: str) -> str:
    """줄 안 글이 화면에 보일 글(빈칸 빼고) — 제목으로 해석해 줄 머리의 목록 · 인용 표시에 걸리지 않게 한다. 끝 표지는 닫는 #으로 읽히는 것을 막는다."""
    [block] = build_doc_tree(parse_document(f"# {text} {{#b-0000}}"))["blocks"]
    return "".join(read_visible_text(block).split())
