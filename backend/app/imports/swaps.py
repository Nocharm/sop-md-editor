"""원문의 그림 · 아이콘 표시 바꾸기 — 들여온 초안에 사람이 고른 것(잇기 · 새 아이콘 · 보통 그림 · 빼기)과 쓰지 못하는 그림을 얹는다(D61 · D62).

읽은 초안은 그대로 두고 물을 때마다 처음부터 얹는다 — 고름을 몇 번 바꿔도 Word를 다시 읽지 않는다. 표시만 갈리고 글과 번호는 그대로여야 한다. 위험한 것은 빼기다:
뒤 글이 줄 머리로 와 목록이나 제목으로 읽히거나, 앞뒤 수가 붙어 다른 수가 되거나, 문단이 사라져 두 목록이 하나로 이어지며 번호가 밀린다(순수 — app.dialect · app.word만).
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

from app.dialect import ICON_KEY_PATTERN, BlockRef, ParsedDocument, TextEdit, apply_edits, build_doc_tree, format_table, parse_document
from app.dialect.positions import read_visible_text
from app.word.markdown import MAX_TABLE_PAD, PLACE_WORDS
from app.word.text import EMPTY_TITLE, escape_line_start

# 초안의 표시 둘 — 글 사이의 그림은 늘 이름표가 비어 있다(app.word.markdown이 그렇게 쓴다). 캡션 있는 그림은 블록 하나라 따로 본다
_TOKEN_RE = re.compile(r":icon\[(" + ICON_KEY_PATTERN + r")\]|!\[\]\(asset:(a-[a-z0-9]{8})\)")
_LEAD_RE = re.compile(r"[ \t>]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)*(?:#{1,6}[ \t]+)?")  # 들여쓰기 · 목록 표시 · 제목 표시
_NUMBER_RE = re.compile(r"(?:\d+(?:\.\d+)*\.?)?")  # 글 없이 번호만 남은 제목
_DROP = "\x00"  # 뺀 표시의 자리 — NUL은 원문에 올 수 없다
_STAND_IN = "·"  # 빈칸으로 닫으면 서식이 달리 읽히는 드문 자리에 두는 글자 — 아이콘 표시와 같은 문장부호라 앞뒤 서식이 그대로 읽힌다


@dataclass(frozen=True)
class Swap:
    kind: Literal["icon", "image", "drop", "missing"]  # missing — 쓰지 못하는 그림의 자리에 "그림을 넣으세요"
    value: str = ""  # icon이면 사전 열쇠, image면 자산 id


@dataclass(frozen=True)
class Swapped:
    source: str
    missing: Mapping[str, int]  # "그림을 넣으세요"를 둔 블록 표지 → 자리 수


def swap_media(source: str, lang: str, swaps: Mapping[str, Swap]) -> Swapped:
    """swaps의 열쇠는 "icon:<열쇠>" · "asset:<id>". 없는 것은 그대로 둔다."""
    if not swaps:  # 바꿀 것이 없는 문서가 흔하다 — 긴 원문을 한 번 덜 해석한다
        return Swapped(source, {})
    swapper = _Swapper(parse_document(source), lang, swaps)
    swapper.visit(build_doc_tree(swapper.parsed)["blocks"])
    return Swapped(apply_edits(source, swapper.list_edits()), dict(swapper.missing))


class _Swapper:
    def __init__(self, parsed: ParsedDocument, lang: str, swaps: Mapping[str, Swap]) -> None:
        self.parsed = parsed
        self.word = f"〔{PLACE_WORDS[lang][1]}〕"
        self.swaps = swaps
        self.missing: Counter[str] = Counter()
        self._refs: dict[int, BlockRef] = {block.line_start: block for block in parsed.blocks}
        self._grids = {token.map[0]: token.meta["grid"] for token in parsed.tokens if token.type == "table_open" and token.map}
        self._edits: list[TextEdit] = []
        self._gone: set[int] = set()  # 통째로 빼는 줄

    def visit(self, blocks: Sequence[dict[str, Any]], *, is_item: bool = False) -> None:
        left, before = len(blocks), ""  # 남을 블록 수 · 바로 앞에 남은 블록의 종류
        for index, block in enumerate(blocks):
            for item in block.get("items", ()):
                self.visit(item["blocks"], is_item=True)
            self.visit(block.get("blocks", ()))
            after = blocks[index + 1]["t"] if index + 1 < len(blocks) else ""
            # 항목의 첫 글을 지우면 번호가 밀리고, 두 목록 사이를 지우면 한 목록으로 이어진다 — 그런 자리와 상자의 하나 남은 글에는 "—"를 둔다
            can_remove = left > 1 and not (is_item and index == 0) and not before == after == "list"
            if block["t"] in ("heading", "para", "figure", "table") and self._rewrite(block, can_remove=can_remove and block["t"] == "para"):
                left -= 1
            else:
                before = block["t"]

    def list_edits(self) -> list[TextEdit]:
        starts, size = self.parsed.line_starts, len(self.parsed.source)
        return [*self._edits, *(TextEdit(starts[line], starts[line + 1] if line + 1 < len(starts) else size, "") for line in self._gone)]

    def _rewrite(self, block: dict[str, Any], *, can_remove: bool) -> bool:
        """블록 하나를 고쳐 쓴다 — 아이콘뿐이던 문단을 통째로 뺐으면 True."""
        ref, lines, starts = self._refs[block["line"]], self.parsed.lines, self.parsed.line_starts
        lead = _LEAD_RE.match(lines[ref.line_start]) if block["t"] != "table" else None
        start = starts[ref.line_start] + (lead.end() if lead else 0)
        end = ref.marker[0] if ref.marker is not None and lead else starts[ref.line_end - 1] + len(lines[ref.line_end - 1])
        text = self.parsed.source[start:end]
        if _TOKEN_RE.search(text) is None and block["t"] != "figure":
            return False
        block_id = block["id"] or ""
        if block["t"] == "table":
            new = self._write_table(ref, block_id)
        elif block["t"] == "figure":
            new = self._write_figure(text, block["asset"], block_id)
        else:
            new = self._write_line(text, block_id, is_heading=block["t"] == "heading")
        if not new and can_remove:
            self._remove_lines(ref)
            return True
        if new != text:
            self._edits.append(TextEdit(start, end, new or EMPTY_TITLE))
        return False

    def _write_line(self, text: str, block_id: str, *, is_heading: bool) -> str:
        new, starts_bare = _close_gaps(self._swap_tokens(text, block_id))
        if is_heading:
            return f"{new} {EMPTY_TITLE}".strip() if new != text and _NUMBER_RE.fullmatch(new) else new  # 번호만 남으면 방언이 조항으로 읽지 않는다
        return escape_line_start(new) if starts_bare else new

    def _write_figure(self, text: str, asset_id: str | None, block_id: str) -> str:
        tail = f"](asset:{asset_id})"
        swap = self.swaps.get(f"asset:{asset_id}")
        if not text.endswith(tail):
            return text
        caption, _ = _close_gaps(self._swap_tokens(text[2 : -len(tail)], block_id))
        if swap is not None and swap.kind == "missing":
            self.missing[block_id] += 1
            return f"{self.word} {caption}".strip()
        return f"![{caption}](asset:{swap.value if swap is not None else asset_id})"

    def _write_table(self, ref: BlockRef, block_id: str) -> str:
        """격자로 고쳐 다시 쓴다 — 표시의 길이가 바뀌어도 열이 맞고, 칸 글이 표의 문법으로 읽히지 않게."""
        grid = self._grids[ref.line_start]
        rows = tuple(tuple(cell if cell.covered else replace(cell, text=self._write_cell(cell.text, block_id)) for cell in row) for row in grid.rows)
        first = self.parsed.lines[ref.line_start]
        return format_table(replace(grid, rows=rows), indent=first[: len(first) - len(first.lstrip(" \t>"))], max_pad=MAX_TABLE_PAD)

    def _write_cell(self, text: str, block_id: str) -> str:
        lines = [(line, _close_gaps(self._swap_tokens(line, block_id))[0]) for line in text.split("\n")]
        new = "\n".join(shown for line, shown in lines if shown or not line.strip())  # 아이콘뿐이던 줄은 줄째 뺀다
        return f"\\{new.strip()}" if new.strip() == "^^" else new  # 그대로 두면 위 칸과 합치는 표시로 읽힌다

    def _swap_tokens(self, text: str, block_id: str) -> str:
        def write(found: re.Match[str]) -> str:
            icon_key, asset_id = found.groups()
            swap = self.swaps.get(f"icon:{icon_key}" if icon_key else f"asset:{asset_id}")
            if swap is None:
                return found.group()
            if swap.kind == "icon":
                return f":icon[{swap.value}]"
            if swap.kind == "image":
                return f"![](asset:{swap.value})"
            if swap.kind == "drop":
                return _DROP
            self.missing[block_id] += 1
            return self.word

        return _TOKEN_RE.sub(write, text)

    def _remove_lines(self, ref: BlockRef) -> None:
        """문단의 줄과 옆의 빈 줄 하나 — 이미 뺀 빈 줄은 두 번 세지 않는다."""
        self._gone.update(range(ref.line_start, ref.line_end))
        lines = self.parsed.lines
        for line in (ref.line_end, ref.line_start - 1):
            if 0 <= line < len(lines) and not lines[line].strip() and line not in self._gone:
                self._gone.add(line)
                return


def _close_gaps(text: str) -> tuple[str, bool]:
    """뺀 자리를 빈칸 하나로 닫는다 — (글, 뺀 표시로 시작했나). 붙여 닫으면 "10"과 "6"이 106이 되고 맞붙은 서식(**가****나**)이 글로 읽힌다."""
    if _DROP not in text:
        return text, False
    parts = [part.strip(" ") for part in text.split(_DROP)]
    closed = " ".join(filter(None, parts))
    if _read_inline(closed) != _read_inline(text.replace(_DROP, ":icon[x]")):  # 낱말 안의 밑줄처럼 아이콘과 맞닿아 있던 글자의 뜻이 바뀌었다
        closed = text.replace(_DROP, _STAND_IN)
    return closed, not parts[0]


def _read_inline(text: str) -> str:
    """줄 안 글이 화면에 보일 글(빈칸 빼고) — 제목으로 해석해 줄 머리의 목록 · 인용 표시에 걸리지 않게 한다. 끝 표지는 닫는 #으로 읽히는 것을 막는다."""
    [block] = build_doc_tree(parse_document(f"# {text} {{#b-0000}}"))["blocks"]
    return "".join(read_visible_text(block).split())
