"""쓰기 — 블록을 방언 원문으로 쓰고, 쓴 글을 다시 해석해 화면에 보일 글이 블록의 글과 같은지 본다(D60).

이스케이프를 여기서 다 맞추려 하지 않는다. 방언 해석은 app.dialect 한 곳이니 그 파서로 되읽어, 다르게 읽힌 블록만 한 단계씩 서식을 덜고 더 이스케이프해
다시 쓴다(stage). 그래도 다르면 그 블록을 text_lost로 보고한다 — 번호 목록의 번호 · 제목 단계 · 표 모양도 함께 견준다.
"""

import itertools
import json
import re
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from typing import Any

from app.dialect import DocTree, GridCell, TableGrid, build_doc_tree, check_dialect, format_table, parse_document, validate_grid
from app.dialect.flowchart.labels import list_labels
from app.dialect.flowchart.mermaid import format_flowchart
from app.dialect.positions import read_visible_text
from app.word.blocks import Block, CellText, TableText
from app.word.clauses import MAX_HEADING_DEPTH, format_parts
from app.word.text import Finding, Piece, escape_all, escape_line_start, find_escapes, read_plain

MAX_TABLE_PAD = 40  # 표 열을 맞추는 칸 수(D57) — 더 긴 칸은 맞추지 않는다. 늘리면 긴 칸이 든 표의 원문이 몇 배로 분다
MAX_PASSES = 8  # 쓰고 되읽는 판 수 — 블록마다 네 단계라 보통 네 판 안에 끝난다. 다 쓰고도 다른 블록은 text_lost로 알린다
FULL, STRIKE_ONLY, PLAIN, FLAT = range(4)  # 블록을 쓰는 단계 — 서식 그대로 · 취소선만(지운 글이 살아 있는 글로 읽히면 뜻이 바뀐다) · 서식 없이 모두 이스케이프 · 목록 표시도 글로
HEAD_JOINER = " / "  # 머리 행이 여럿인 표를 한 줄로 접을 때 · 캡션이 언어마다 있을 때
PLACE_WORDS = {"ko": ("도형", "그림을 넣으세요"), "en": ("Drawing", "Insert the picture here")}  # 그림 · 도형이 있던 자리에 두는 글
_MARKS = (("strike", "~~"), ("bold", "**"), ("italic", "*"))
_BRACKETS = {"(": ")", "[": "]", "{": "}", "<": ">", "“": "”", "‘": "’", "「": "」", "『": "』", "【": "】", "〔": "〕", "《": "》", "〈": "〉"}
_UNSAFE_URL_RE = re.compile(r"[\s<>\\]")
Shape = tuple[tuple[tuple[int, int], ...], ...]  # 표 — 줄마다 칸의 (colspan, rowspan)


@dataclass(frozen=True)
class Written:
    source: str
    tree: DocTree  # source를 되읽은 나무 — 누락 대조가 이것을 본다
    findings: tuple[tuple[str, Finding], ...]  # (블록 표지, 까닭) — 되읽어 다른 블록 · 병합을 옮기지 못한 표


@dataclass(frozen=True)
class _Reading:
    """블록 하나가 화면에 보이는 꼴 — 쓰려던 것과 되읽은 것을 견준다."""

    kind: str  # heading1 ~ heading6 | para | figure | table | flowchart
    text: str
    marker: str = ""  # 목록 항목의 첫 블록이면 "-" 또는 "3."
    depth: int = 0  # 둘러싼 목록 수
    shape: Shape = ()


def write_source(meta: Mapping[str, str], items: Sequence[tuple[str, Block]], lang: str) -> Written:
    """(표지, 블록) 줄기 하나 → 원문. meta는 문서 머리 다섯 칸."""
    stages: dict[str, int] = {block_id: FULL for block_id, _ in items}
    for _ in range(MAX_PASSES):
        writer = _SourceWriter(lang, stages)
        source = _write_front_matter(meta, lang) + writer.write(items)
        parsed = parse_document(source)
        tree = build_doc_tree(parsed)
        broken = _find_broken(writer.readings, tree)
        for issue in check_dialect(parsed):
            if issue.severity == "block":
                broken.update(block.id for block in parsed.blocks if block.id and block.line_start <= issue.line < block.line_end)
        worse = {block_id: stages[block_id] + 1 for block_id in broken if stages.get(block_id, FLAT) < FLAT}
        if not worse:
            break
        stages.update(worse)
    texts = {block_id: writer.readings[block_id].text for block_id in sorted(broken) if block_id in writer.readings}
    lost = [(block_id, Finding("text_lost", text, len(text))) for block_id, text in texts.items() if text]
    lost.extend((block_id, Finding("strike_lost", read_plain(struck))) for block_id, block in items if stages[block_id] >= PLAIN and (struck := _pick_struck(block)))
    lost.extend(("", Finding("text_lost", value, len(value))) for name, value in meta.items() if parsed.front_matter.get(name, "") != value)
    return Written(source, tree, (*writer.findings, *lost))


def _pick_struck(block: Block) -> list[Piece]:
    lines = [block.pieces, *block.captions, *(line for row in (block.table.rows if block.table is not None else ()) for cell in row for line in cell.lines)]
    return [piece for line in lines for piece in line if piece.strike]


def _write_front_matter(meta: Mapping[str, str], lang: str) -> str:
    """문서 머리 — 값은 YAML 큰따옴표 글로(콜론 · 따옴표가 머리를 깨지 않게). 종류와 언어는 앱이 정한 낱말이라 그대로."""

    def quote(name: str) -> str:
        return json.dumps(meta.get(name, ""), ensure_ascii=False)

    lines = [f"doc_no: {quote('doc_no')}", f"title: {quote('title')}", f"type: {meta['type']}", f"lang: {lang}", f"rev: {quote('rev')}", f"dept: {quote('dept')}"]
    return "\n".join(["---", *lines, "---", "", ""])


# --- 되읽기 ---


def _fold_spaces(text: str) -> str:
    return " ".join(text.split())


def _find_broken(expected: Mapping[str, _Reading], tree: DocTree) -> set[str]:
    found = dict(_iter_readings(tree["blocks"], 0, ""))
    return {block_id for block_id, reading in expected.items() if found.get(block_id) != reading}


def _iter_readings(blocks: Sequence[dict[str, Any]], depth: int, marker: str) -> Iterator[tuple[str, _Reading]]:
    for index, block in enumerate(blocks):
        kind = block["t"]
        own = marker if index == 0 else ""
        if kind == "list":
            for number, item in enumerate(block["items"]):
                yield from _iter_readings(item["blocks"], depth + 1, f"{block['start'] + number}." if block["ordered"] else "-")
        elif "blocks" in block:
            yield from _iter_readings(block["blocks"], depth, own)
        elif block.get("id"):
            shape = tuple(tuple((cell["cs"], cell["rs"]) for cell in row["cells"]) for row in block["rows"]) if kind == "table" else ()
            name = f"heading{block['level']}" if kind == "heading" else kind
            yield block["id"], _Reading(name, _fold_spaces(read_visible_text(block)), own, depth, shape)


# --- 줄 안 ---


def write_inline(pieces: Sequence[Piece], lang: str, *, is_title: bool = False, stage: int = FULL) -> str:
    """조각들 → 인라인 원문. is_title(제목 · 표 머리 · 캡션)이면 스타일이 준 굵게와 통째 기울임을 뺀다 — 꼴은 앱이 정한다."""
    if stage >= PLAIN:
        return "".join(escape_all(piece.text) if piece.kind == "text" else _write_object(piece, lang) for piece in pieces)
    is_slanted = is_title and all(piece.italic for piece in pieces if piece.text.strip())
    keeps_bold, keeps_italic = stage == FULL and not is_title, stage == FULL and not is_slanted
    items = [replace(piece, bold=piece.bold and keeps_bold, italic=piece.italic and keeps_italic) for piece in pieces]
    for name, _ in _MARKS:
        if any(getattr(piece, name) for piece in items):
            items = _trim_mark(items, name)
    spots = frozenset(find_escapes(read_plain(items)))
    written: list[tuple[Piece, str]] = []
    offset = 0
    for piece in items:
        written.append((piece, _write_piece(piece, lang, offset, spots)))
        offset += len(piece.text)
    return _write_marked(written, _MARKS)


def _write_marked(written: Sequence[tuple[Piece, str]], marks: Sequence[tuple[str, str]]) -> str:
    if not marks:
        return "".join(text for _, text in written)
    (name, sign), *rest = marks
    out: list[str] = []
    for is_on, group in itertools.groupby(written, key=lambda item: bool(getattr(item[0], name))):
        text = _write_marked(list(group), rest)
        out.append(f"{sign}{text}{sign}" if is_on else text)
    return "".join(out)


def _write_piece(piece: Piece, lang: str, offset: int, spots: AbstractSet[int]) -> str:
    if piece.kind != "text":
        return _write_object(piece, lang)
    is_link = bool(piece.href)
    text = piece.text
    if spots or is_link:
        text = "".join("\\" + char if offset + index in spots or is_link and char in "[]" else char for index, char in enumerate(text))
    if not is_link or not text.strip():
        return text
    body = text.strip()
    address = _UNSAFE_URL_RE.sub(lambda found: f"%{ord(found.group()):02X}", piece.href)
    return text.replace(body, f"[{body}](<{address}>)", 1)


def _write_object(piece: Piece, lang: str) -> str:
    if piece.kind == "icon":
        return f":icon[{piece.key}]"
    return f"![](asset:{piece.key})" if piece.key else f"〔{PLACE_WORDS[lang][1]}〕"


def _is_punct(char: str) -> bool:
    return unicodedata.category(char)[0] in "PS"


def _is_word(char: str) -> bool:
    return bool(char) and not char.isspace() and not _is_punct(char)


def _trim_mark(pieces: Sequence[Piece], name: str) -> list[Piece]:
    """서식 끝의 빈칸과, 글자에 바로 붙은 문장부호를 서식 밖으로 — "**(주의)**는"은 CommonMark가 강조로 읽지 않아 "(**주의**)는"으로 쓴다."""
    out: list[Piece] = []
    groups = [(is_on, list(group)) for is_on, group in itertools.groupby(pieces, key=lambda piece: bool(getattr(piece, name)))]
    for index, (is_on, group) in enumerate(groups):
        if not is_on:
            out.extend(group)
            continue
        text = read_plain(group)
        before = read_plain(out)[-1:] if out and out[-1].kind == "text" else ""
        after = read_plain(groups[index + 1][1][:1])[:1] if index + 1 < len(groups) else ""
        start, end = 0, len(text)
        while start < end and (text[start].isspace() or _is_punct(text[start]) and _is_word(text[start - 1] if start else before)):
            start += 1
        while end > start and (text[end - 1].isspace() or _is_punct(text[end - 1]) and _is_word(text[end] if end < len(text) else after)):
            end -= 1
        if start < end < len(text) and _BRACKETS.get(text[start]) == text[end]:
            start += 1  # 닫는 괄호만 밖으로 나가면 "(**"가 짝을 잃는다
        elif 0 < start < end and _BRACKETS.get(text[start - 1]) == text[end - 1]:
            end -= 1
        offset = 0
        for piece in group:
            cuts = sorted({0, len(piece.text), *(min(max(spot - offset, 0), len(piece.text)) for spot in (start, end))})
            for left, right in itertools.pairwise(cuts):
                out.append(replace(piece, text=piece.text[left:right], **({} if start <= offset + left < end else {name: False})))
            offset += len(piece.text)
    return out


# --- 블록 ---


@dataclass
class _OpenItem:
    """열린 목록 항목 — indent는 그 안에 들 글의 들여쓰기."""

    indent: int
    sign: str  # "-" | "." | ")" — 번호 목록을 새로 셀 때 표시를 바꿔 앞 목록과 가른다
    number: int


class _SourceWriter:
    def __init__(self, lang: str, stages: Mapping[str, int]) -> None:
        self.lang = lang
        self.stages = stages
        self.readings: dict[str, _Reading] = {}
        self.findings: list[tuple[str, Finding]] = []
        self._lines: list[str] = []
        self._stack: list[_OpenItem] = []
        self._is_after_item = False

    def write(self, items: Sequence[tuple[str, Block]]) -> str:
        for index, (block_id, block) in enumerate(items):
            before = items[index - 1][1] if index else None
            after = items[index + 1][1] if index + 1 < len(items) else None
            self._write_block(block_id, block, opens_why=block.is_why and not (before and before.is_why), closes_why=block.is_why and not (after and after.is_why))
        return "\n".join(self._lines) + "\n"

    def _write_block(self, block_id: str, block: Block, *, opens_why: bool, closes_why: bool) -> None:
        stage = self.stages[block_id]
        is_item = bool(block.marker) and stage < FLAT
        lead, marker = self._open_item(block) if is_item else (self._close_items(block), "")
        depth = len(self._stack)
        kind, lines, text, shape = self._render(block_id, block, stage)
        if opens_why:
            self._lines.extend([f"{lead}:::why"])
        rest = lead if not is_item else " " * self._stack[-1].indent
        if kind in ("table", "flowchart"):
            self._lines.append(f"{lead}{{#{block_id}}}")
            self._lines.extend(lead + line for line in lines)
        else:
            self._lines.append(f"{lead}{lines[0]} {{#{block_id}}}")
            self._lines.extend(rest + line for line in lines[1:])
        if closes_why:
            self._lines.append(f"{lead}:::")
        self._is_after_item = is_item
        self.readings[block_id] = _Reading(kind, _fold_spaces(text), marker, depth, shape)

    def _open_item(self, block: Block) -> tuple[str, str]:
        """목록 항목을 연다 — (줄 머리, 보이는 표시). 번호가 앞 항목을 잇지 않으면 표시를 . ↔ )로 바꿔 새 목록으로 만든다(번호는 값 그대로)."""
        depth = min(block.depth, len(self._stack) + 1)
        before = self._stack[depth - 1] if depth <= len(self._stack) else None
        del self._stack[depth - 1 :]
        indent = self._stack[-1].indent if self._stack else 0
        if block.marker == "-":
            sign, token, shown = "-", "- ", "-"
        else:
            continues = before is not None and before.sign != "-" and before.number + 1 == block.value
            sign = before.sign if before is not None and continues else ")" if before is not None and before.sign == "." else "."
            token, shown = f"{block.value}{sign} ", f"{block.value}."
        starts_inside = before is None and bool(self._stack) and block.marker == "1" and block.value != 1  # 1이 아닌 번호는 앞 글에 붙은 채로 목록을 열지 못한다
        if self._lines and self._lines[-1] and (not self._is_after_item or starts_inside):
            self._lines.append("")
        self._stack.append(_OpenItem(indent + len(token), sign, block.value))
        return " " * indent + token, shown

    def _close_items(self, block: Block) -> str:
        del self._stack[min(block.depth, len(self._stack)) :]
        if self._lines and self._lines[-1]:
            self._lines.append("")
        return " " * self._stack[-1].indent if self._stack else ""

    def _render(self, block_id: str, block: Block, stage: int) -> tuple[str, list[str], str, Shape]:
        """(되읽을 종류, 표지 없는 줄들, 보일 글, 표 모양)."""
        if block.kind == "table" and block.table is not None:
            return self._render_table(block_id, block.table, stage)
        if block.kind == "figure" and block.image is not None:
            caption = [piece for index, pieces in enumerate(block.captions) for piece in ([Piece("text", HEAD_JOINER)] if index else []) + list(pieces)]
            has_bracket = any(char in "[]" for char in read_plain(caption))  # 이름표를 일찍 닫는 글자 — 캡션에서는 드물어 통째로 이스케이프한다
            alt = write_inline(caption, self.lang, is_title=True, stage=max(stage, PLAIN) if has_bracket else stage)
            return "figure", [f"![{alt}](asset:{block.image.key})"], self._read_shown(caption), ()
        if block.kind == "place" and block.flow is not None:
            # 읽은 글은 그림에 쓰이는 차례(상자 → 화살표)다 — 되읽은 흐름도(read_visible_text)와 같은 규칙
            shown = "\n".join(label.text for label in list_labels(block.flow))
            return "flowchart", ["```mermaid", *format_flowchart(block.flow).split("\n"), "```"], shown, ()
        if block.kind == "place":
            word, missing = PLACE_WORDS[self.lang]
            text = f"〔{word}: {HEAD_JOINER.join(block.texts)}〕" if block.texts else f"〔{missing}〕"
            return "para", [write_inline([Piece("text", text)], self.lang, stage=stage)], text, ()
        text = self._read_shown(block.pieces)
        body = write_inline(block.pieces, self.lang, is_title=block.kind == "heading", stage=stage)
        number = format_parts(block.parts)
        if block.kind == "heading" and len(block.parts) <= MAX_HEADING_DEPTH:
            level = max(1, min(block.level, MAX_HEADING_DEPTH))
            return f"heading{level}", [" ".join(filter(None, ["#" * level, number, body]))], f"{number} {text}", ()
        if block.marker and stage == FLAT:
            label = f"{block.value}." if block.marker == "1" else "•"
            text, body = f"{label} {text}", f"{label} {body}"
        elif number:
            text, body = f"{number} {text}", f"{number} {body}"
        return "para", [escape_line_start(body)], text, ()

    def _render_table(self, block_id: str, table: TableText, stage: int) -> tuple[str, list[str], str, Shape]:
        width = len(table.rows[0])
        head = [] if table.is_headerless else table.rows[: table.header_rows]
        body = table.rows[len(head) :]
        rows = [self._write_head(head, width, stage)] + [self._write_row(row, stage) for row in body]
        shown = [list(map(self._read_cell, _fold_head(head, width)))] + [[self._read_cell(cell) for cell in row if not cell.is_covered] for row in body]
        grid = TableGrid(("",) * width, tuple(rows), 1)
        if validate_grid(grid):  # 겹친 병합 — 병합을 풀고 글만 지킨다
            self.findings.append((block_id, Finding("table_reshaped", shown[0][0] if shown[0] else "")))
            grid = TableGrid(grid.aligns, tuple(tuple(GridCell(cell.text) for cell in row) for row in grid.rows), 1)
            shown = [[*shown[0], *[""] * (width - len(shown[0]))]] + [[self._read_cell(cell) for cell in row] for row in body]
        shape = tuple(tuple((cell.colspan, cell.rowspan) for cell in row if not cell.covered) for row in grid.rows)
        text = "\n".join("\t".join(row) for row in shown)
        return "table", format_table(grid, max_pad=MAX_TABLE_PAD).split("\n"), text, shape

    def _write_head(self, head: Sequence[Sequence[CellText]], width: int, stage: int) -> tuple[GridCell, ...]:
        if len(head) == 1:
            return self._write_row(head[0], stage, is_title=True)
        return tuple(GridCell(self._write_cell(cell, stage, is_title=True)) for cell in _fold_head(head, width))

    def _write_row(self, row: Sequence[CellText], stage: int, *, is_title: bool = False) -> tuple[GridCell, ...]:
        return tuple(
            GridCell("", covered=True) if cell.is_covered else GridCell(self._write_cell(cell, stage, is_title=is_title), cell.colspan, cell.rowspan) for cell in row
        )

    def _write_cell(self, cell: CellText, stage: int, *, is_title: bool) -> str:
        text = "\n".join(filter(None, (write_inline(line, self.lang, is_title=is_title, stage=stage) for line in cell.lines)))
        return "\\^^" if text.strip() == "^^" else text  # 그대로 두면 위 칸과 합치는 표시로 읽힌다

    def _read_cell(self, cell: CellText) -> str:
        return "\n".join(map(self._read_shown, cell.lines))

    def _read_shown(self, pieces: Sequence[Piece]) -> str:
        """조각들이 화면에 보일 글 — 못 쓰는 그림 자리에는 글이 들어간다."""
        return "".join(_write_object(piece, self.lang) if piece.kind == "image" and not piece.key else piece.text for piece in pieces)


def _fold_head(head: Sequence[Sequence[CellText]], width: int) -> list[CellText]:
    """여러 줄 머리를 열마다 한 칸으로("온도 / 하한") — 파이프 표의 머리는 한 행이다. 머리가 없으면 빈 칸들."""
    if len(head) == 1:
        return [cell for cell in head[0] if not cell.is_covered]
    owners: dict[tuple[int, int], CellText] = {}
    for row_index, row in enumerate(head):
        for col_index, cell in enumerate(row):
            if not cell.is_covered:
                owners.update({(row_index + down, col_index + right): cell for down in range(cell.rowspan) for right in range(cell.colspan)})
    out: list[CellText] = []
    for col in range(width):
        seen = [owners[(row, col)] for row in range(len(head)) if (row, col) in owners and owners[(row, col)] is not owners.get((row - 1, col))]
        filled = [[piece for line in cell.lines for piece in [*line, Piece("text", " ")]][:-1] for cell in seen if cell.lines]
        out.append(CellText((tuple(piece for index, pieces in enumerate(filled) for piece in ([Piece("text", HEAD_JOINER)] if index else []) + pieces),)))
    return out
