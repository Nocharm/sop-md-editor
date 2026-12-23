"""쓰기 — 블록을 방언 원문으로 쓰고, 쓴 글을 다시 해석해 화면에 보일 글이 블록의 글과 같은지 본다(D60).

이스케이프를 여기서 다 맞추려 하지 않는다. 방언 해석은 app.dialect 한 곳이니 그 파서로 되읽어, 다르게 읽힌 블록만 한 단계씩 서식을 덜고 더 이스케이프해
다시 쓴다(stage). 그래도 다르면 그 블록을 text_lost로 보고한다 — 번호 목록의 번호 · 제목 단계 · 표 모양과, 글자마다의 취소선 · 링크 주소도 함께 견준다(지운 글이
살아 있는 글로, 산 글이 지운 글로 읽히면 뜻이 뒤집힌다). 굵게 · 기울임은 모양일 뿐이라 견주지 않는다.

조항 번호는 원문에 적지 않는다(S9) — 앱이 센다. 적지 않은 Word의 번호는 Written.numbers로, 앱이 대신 보일 번호는 Written.shown으로 돌려준다: 누락 대조와 번호 대조가 본다.
번호가 원문에 남는 곳은 문서 안 링크의 이름표뿐이다(S13). Word의 번호로 쓰고 되읽어 견준 뒤, 다 쓴 원문에서 센 번호로 이름표만 바꿔 한 번 더 쓴다 — 누락 대조는 바꾸기 전의 나무를 본다.
"""

import itertools
import json
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import unquote

from app.dialect import DocTree, GridCell, TableGrid, build_doc_tree, check_dialect, format_marker, format_table, parse_document, validate_grid
from app.dialect.flowchart.labels import list_labels
from app.dialect.flowchart.mermaid import format_flowchart
from app.dialect.link_labels import index_labels
from app.dialect.numbers import StepNumbers, number_clauses
from app.dialect.positions import iter_visible_runs, read_visible_text
from app.dialect.tables import is_headless
from app.word.blocks import Block, CellText, TableText
from app.word.clauses import MAX_HEADING_DEPTH, format_parts
from app.word.links import write_numbers
from app.word.text import Finding, Piece, escape_all, escape_line_start, find_escapes, read_plain

MAX_TABLE_PAD = 40  # 표 열을 맞추는 칸 수(D57) — 더 긴 칸은 맞추지 않는다. 늘리면 긴 칸이 든 표의 원문이 몇 배로 분다
MAX_PASSES = 8  # 쓰고 되읽는 판 수 — 블록마다 다섯 단계라 보통 다섯 판 안에 끝난다. 다 쓰고도 다른 블록은 text_lost로 알린다
# 블록을 쓰는 단계 — 서식 그대로 · 취소선만 · 취소선 끝의 부호를 밖으로(뺀 부호는 strike_lost) · 서식 없이 모두 이스케이프(링크만 남긴다) · 링크와 목록 표시도 글로
FULL, STRIKE_ONLY, STRIKE_TRIMMED, PLAIN, FLAT = range(5)
INNER_LINK = "](#b-"  # 원문에 적힌 문서 안 링크
HEAD_JOINER = " / "  # 머리 행이 여럿인 표를 한 줄로 접을 때 · 캡션이 언어마다 있을 때
PLACE_WORDS = {"ko": ("도형", "그림을 넣으세요"), "en": ("Drawing", "Insert the picture here")}  # 그림 · 도형이 있던 자리에 두는 글
_MARKS = (("strike", "~~"), ("bold", "**"), ("italic", "*"))
_BRACKETS = {"(": ")", "[": "]", "{": "}", "<": ">", "“": "”", "‘": "’", "「": "」", "『": "』", "【": "】", "〔": "〕", "《": "》", "〈": "〉"}
_UNSAFE_URL_RE = re.compile(r"[\s<>\\]")
_LEAD_NUMBER_RE = re.compile(r"\d+(?:\.\d+)+(?=\.?\s)")
Shape = tuple[tuple[tuple[int, int], ...], ...]  # 표 — 줄마다 칸의 (colspan, rowspan)
Marks = tuple[tuple[str, bool, str], ...]  # 빈칸을 뺀 글을 (글, 취소선, 링크 주소)가 같은 조각으로


@dataclass(frozen=True)
class Written:
    source: str
    tree: DocTree  # source를 되읽은 나무 — 누락 대조가 이것을 본다. 링크 이름표의 번호만은 Word의 것이다(source에는 앱이 센 번호)
    findings: tuple[tuple[str, Finding], ...]  # (블록 표지, 까닭) — 되읽어 다른 블록 · 병합을 옮기지 못한 표
    numbers: Mapping[str, str]  # 표지 → 원문에 적지 않은 Word의 조항 번호("5.3.4")
    shown: Mapping[str, str]  # 표지 → 화면에 붙는 번호 — 조항이 이어지는 것은 센 번호("5.3.3"), 그 밖의 번호 목록은 원문의 표시("2."). 번호 없음 제목과 그 아래의 제목은 없다


@dataclass(frozen=True)
class BlockReading:
    """블록 하나가 화면에 보이는 꼴 — 쓰려던 것과 되읽은 것을 견준다."""

    kind: str  # heading1 ~ heading6 | para | figure | table | flowchart
    text: str
    marker: str = ""  # 목록 항목의 첫 블록이면 "-" 또는 "3."
    depth: int = 0  # 둘러싼 목록 수
    shape: Shape = ()
    marks: Marks = ()


def write_source(meta: Mapping[str, str], items: Sequence[tuple[str, Block]], lang: str, *, steps: StepNumbers) -> Written:
    """(표지, 블록) 줄기 하나 → 원문. meta는 문서 머리 다섯 칸, steps는 이 문서가 쓸 규칙의 번호 목록 번호 — 원문은 어느 쪽이든 같고 shown만 다르다."""
    stages: dict[str, int] = {block_id: FULL for block_id, _ in items}
    for _ in range(MAX_PASSES):
        writer = _SourceWriter(lang, stages)
        source = _write_front_matter(meta, lang) + writer.write(items)
        parsed = parse_document(source)
        tree = build_doc_tree(parsed, steps=steps, follows_links=False)
        broken = _find_broken(writer.readings, tree)
        for issue in check_dialect(parsed):
            if issue.severity == "block":
                broken.update(block.id for block in parsed.blocks if block.id and block.line_start <= issue.line < block.line_end)
        worse = {block_id: stages[block_id] + 1 for block_id in broken if stages.get(block_id, FLAT) < FLAT}
        if not worse:
            break
        stages.update(worse)
    numbers = list(number_clauses(parsed, steps=steps))
    if INNER_LINK in source:
        labels = index_labels(numbers)
        source = _write_front_matter(meta, lang) + _SourceWriter(lang, stages).write([(block_id, write_numbers(block, labels)) for block_id, block in items])
    texts = {block_id: writer.readings[block_id].text for block_id in sorted(broken) if block_id in writer.readings}
    lost = [(block_id, Finding("text_lost", text, len(text))) for block_id, text in texts.items() if text]
    lost.extend(("", Finding("text_lost", value, len(value))) for name, value in meta.items() if parsed.front_matter.get(name, "") != value)
    shown = {block_id: reading.marker for block_id, reading in writer.readings.items() if reading.marker not in ("", "-")}
    shown.update((line.block_id, line.label) for line in numbers if line.block_id is not None)
    return Written(source, tree, (*writer.findings, *lost), writer.numbers, shown)


def _write_front_matter(meta: Mapping[str, str], lang: str) -> str:
    """문서 머리 — 값은 YAML 큰따옴표 글로(콜론 · 따옴표가 머리를 깨지 않게). 종류와 언어는 앱이 정한 낱말이라 그대로."""

    def quote(name: str) -> str:
        return json.dumps(meta.get(name, ""), ensure_ascii=False)

    lines = [f"doc_no: {quote('doc_no')}", f"title: {quote('title')}", f"type: {meta['type']}", f"lang: {lang}", f"rev: {quote('rev')}", f"dept: {quote('dept')}"]
    return "\n".join(["---", *lines, "---", "", ""])


# --- 되읽기 ---


def _fold_spaces(text: str) -> str:
    return " ".join(text.split())


def _find_broken(expected: Mapping[str, BlockReading], tree: DocTree) -> set[str]:
    found = read_blocks(tree)
    return {block_id for block_id, reading in expected.items() if found.get(block_id) != reading}


def read_blocks(tree: DocTree) -> dict[str, BlockReading]:
    """블록 표지 → 화면에 보이는 꼴, 문서 차례 — 원문을 고쳐 쓴 쪽이 다른 블록이 그대로인지 견줄 때도 쓴다(app.imports.swaps)."""
    return dict(_iter_readings(tree["blocks"], 0, ""))


def _iter_readings(blocks: Sequence[dict[str, Any]], depth: int, marker: str) -> Iterator[tuple[str, BlockReading]]:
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
            yield block["id"], BlockReading(name, _fold_spaces(read_visible_text(block)), own, depth, shape, _fold_marks(_iter_marked(block)))


def _iter_marked(block: dict[str, Any]) -> Iterator[tuple[str, bool, str]]:
    """화면 글을 (글, 취소선, 링크 주소)로 — 주소가 곧 글인 링크는 방언이 주소를 ""로 주므로 글이 주소다."""
    for link, group in itertools.groupby(iter_visible_runs(block), key=lambda run: next((value for name, value in run[1] if name == "link"), False)):
        runs = list(group)
        address = "" if link is False else str(link) or "".join(text for text, _ in runs)
        yield from ((text, any(name == "strike" for name, _ in marks), address) for text, marks in runs)


def _fold_marks(runs: Iterable[tuple[str, bool, str]]) -> Marks:
    kept = [("".join(text.split()), struck, _fold_address(address)) for text, struck, address in runs]
    return tuple(("".join(text for text, _, _ in group), *key) for key, group in itertools.groupby((run for run in kept if run[0]), key=lambda run: run[1:]))


def _fold_address(address: str) -> str:
    """같은 주소의 다른 표기 — 원문에 적을 때 글자를 바꾸고(% 표기) 파서가 다시 바꾼다."""
    return unquote(address).casefold().removeprefix("mailto:")


# --- 줄 안 ---


def write_inline(pieces: Sequence[Piece], lang: str, *, is_title: bool = False, stage: int = FULL) -> str:
    """조각들 → 인라인 원문. is_title(제목 · 표 머리 · 캡션)이면 스타일이 준 굵게와 통째 기울임을 뺀다 — 꼴은 앱이 정한다."""
    return _write_prepared(_prepare_pieces(pieces, is_title=is_title, stage=stage), lang, stage)


def _prepare_pieces(pieces: Sequence[Piece], *, is_title: bool, stage: int) -> list[Piece]:
    """이 단계에서 쓸 서식만 남긴 조각들 — 글자는 하나도 더하거나 빼지 않는다."""
    if stage >= PLAIN:
        return [replace(piece, bold=False, italic=False, strike=False, href=piece.href if stage == PLAIN else "") for piece in pieces]
    is_slanted = is_title and all(piece.italic for piece in pieces if piece.text.strip())
    keeps_bold, keeps_italic = stage == FULL and not is_title, stage == FULL and not is_slanted
    items = [replace(piece, bold=piece.bold and keeps_bold, italic=piece.italic and keeps_italic) for piece in pieces]
    if not any(piece.href or piece.bold or piece.italic or piece.strike for piece in items):
        return items
    out: list[Piece] = []
    groups = [list(group) for _, group in itertools.groupby(items, key=lambda piece: piece.href)]  # 링크 안팎의 서식은 따로 닫힌다 — ~~지운 [글](…)~~은 읽히지 않는다
    for index, group in enumerate(groups):
        after = groups[index + 1] if index + 1 < len(groups) else []
        edges = (")" if index and groups[index - 1][0].href else read_plain(out[-1:])[-1:], "[" if after and after[0].href else read_plain(after[:1])[:1])
        for name, _ in _MARKS:
            if any(getattr(piece, name) for piece in group):
                group = _trim_mark(group, name, ("[", "]") if group[0].href else edges, trims_punct=name != "strike" or stage == STRIKE_TRIMMED)
        out.extend(group)
    return out


def _write_prepared(pieces: Sequence[Piece], lang: str, stage: int) -> str:
    spots = frozenset() if stage >= PLAIN else frozenset(find_escapes(read_plain(pieces)))
    written: list[tuple[Piece, str]] = []
    offset = 0
    for piece in pieces:
        text = piece.text
        if piece.kind != "text":
            text = _write_object(piece, lang)
        elif stage >= PLAIN:
            text = escape_all(text)
        elif spots or piece.href:
            text = "".join("\\" + char if offset + index in spots or piece.href and char in "[]" else char for index, char in enumerate(text))
        written.append((piece, text))
        offset += len(piece.text)
    out: list[str] = []
    for href, group in itertools.groupby(written, key=lambda item: item[0].href):
        text = _write_marked(list(group), _MARKS)
        body = text.strip()
        if href and body:
            address = href if href.startswith("#") else f"<{_UNSAFE_URL_RE.sub(lambda found: f'%{ord(found.group()):02X}', href)}>"  # 문서 안 링크는 앱이 쓰는 꼴 그대로
            start = text.index(body)
            text = f"{text[:start]}[{body}]({address}){text[start + len(body) :]}"
        out.append(text)
    return "".join(out)


def _write_marked(written: Sequence[tuple[Piece, str]], marks: Sequence[tuple[str, str]]) -> str:
    if not marks:
        return "".join(text for _, text in written)
    (name, sign), *rest = marks
    out: list[str] = []
    for is_on, group in itertools.groupby(written, key=lambda item: bool(getattr(item[0], name))):
        text = _write_marked(list(group), rest)
        out.append(f"{sign}{text}{sign}" if is_on else text)
    return "".join(out)


def _write_object(piece: Piece, lang: str) -> str:
    if piece.kind == "icon":
        return f":icon[{piece.key}]"
    return f"![](asset:{piece.key})" if piece.key else f"〔{PLACE_WORDS[lang][1]}〕"


def _is_punct(char: str) -> bool:
    return unicodedata.category(char)[0] in "PS"


def _is_word(char: str) -> bool:
    return bool(char) and not char.isspace() and not _is_punct(char)


def _trim_mark(pieces: Sequence[Piece], name: str, edges: tuple[str, str], *, trims_punct: bool) -> list[Piece]:
    """서식 끝의 빈칸과, 글자에 바로 붙은 문장부호를 서식 밖으로 — "**(주의)**는"은 CommonMark가 강조로 읽지 않아 "(**주의**)는"으로 쓴다. edges는 이 조각들 바로
    앞뒤의 글자. trims_punct가 아니면 부호는 서식 안에 둔다(취소선은 부호가 빠지면 뜻이 바뀐다)."""
    out: list[Piece] = []
    groups = [(is_on, list(group)) for is_on, group in itertools.groupby(pieces, key=lambda piece: bool(getattr(piece, name)))]
    for index, (is_on, group) in enumerate(groups):
        if not is_on:
            out.extend(group)
            continue
        text = read_plain(group)
        before = read_plain(out[-1:])[-1:] if out else edges[0]
        after = read_plain(groups[index + 1][1][:1])[:1] if index + 1 < len(groups) else edges[1]

        def is_loose(char: str, neighbor: str) -> bool:
            return char.isspace() or trims_punct and _is_punct(char) and _is_word(neighbor)

        start, end = 0, len(text)
        while start < end and is_loose(text[start], text[start - 1] if start else before):
            start += 1
        while end > start and is_loose(text[end - 1], text[end] if end < len(text) else after):
            end -= 1
        if trims_punct and start < end < len(text) and _BRACKETS.get(text[start]) == text[end]:
            start += 1  # 닫는 괄호만 밖으로 나가면 "(**"가 짝을 잃는다
        elif trims_punct and 0 < start < end and _BRACKETS.get(text[start - 1]) == text[end - 1]:
            end -= 1
        offset = 0
        for piece in group:
            cuts = sorted({0, len(piece.text), *(min(max(spot - offset, 0), len(piece.text)) for spot in (start, end))})
            for left, right in itertools.pairwise(cuts):
                out.append(replace(piece, text=piece.text[left:right], **({} if start <= offset + left < end else {name: False})))
            if not piece.text:
                out.append(piece)  # 아이콘 · 그림
            offset += len(piece.text)
    return out


def _escape_lead_number(body: str, level: int) -> str:
    """제목 글이 그 단계의 조항 번호 꼴로 시작하면("7.1" 옆의 "2.5 배 농축") 점을 이스케이프한다 — 사람이 적은 번호로 읽혀(typed_numbers) 한 번에 지워지지 않게."""
    found = _LEAD_NUMBER_RE.match(body)
    return body.replace(".", "\\.", 1) if found is not None and found.group().count(".") + 1 == level else body


def _find_faded(before: Sequence[Piece], after: Sequence[Piece]) -> Iterator[str]:
    """취소선이 하나라도 빠진 지운 글들 — before는 Word의 조각, after는 같은 글자를 쓸 서식으로 나눈 조각."""
    kept = [piece.strike or char.isspace() for piece in after for char in piece.text]
    offset = 0
    for is_struck, group in itertools.groupby(before, key=lambda piece: piece.strike):
        text = read_plain(list(group))
        if is_struck and not all(kept[offset : offset + len(text)]):
            yield text.strip()
        offset += len(text)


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
        self.readings: dict[str, BlockReading] = {}
        self.numbers: dict[str, str] = {}  # Written.numbers
        self.findings: list[tuple[str, Finding]] = []
        self._lines: list[str] = []
        self._stack: list[_OpenItem] = []
        self._is_after_item = False
        self._runs: list[tuple[str, bool, str]] = []  # 지금 블록이 화면에 보일 (글, 취소선, 링크 주소)
        self._lost: list[Finding] = []  # 지금 블록이 이 단계에서 잃은 서식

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
        self._runs, self._lost = [], []
        kind, lines, text, shape = self._render(block_id, block, stage)
        self.findings.extend((block_id, finding) for finding in self._lost)
        if opens_why:
            self._lines.extend([f"{lead}:::why"])
        rest = lead if not is_item else " " * self._stack[-1].indent
        if kind in ("table", "flowchart"):
            self._lines.append(lead + format_marker(block_id))
            self._lines.extend(lead + line for line in lines)
        else:
            self._lines.append(f"{lead}{lines[0]} {format_marker(block_id, is_unnumbered=block.is_unnumbered)}")
            self._lines.extend(rest + line for line in lines[1:])
        if closes_why:
            self._lines.append(f"{lead}:::")
        self._is_after_item = is_item
        self.readings[block_id] = BlockReading(kind, _fold_spaces(text), marker, depth, shape, _fold_marks(self._runs))

    def _write_line(self, pieces: Sequence[Piece], stage: int, *, is_title: bool = False) -> str:
        """줄 하나를 쓴다 — 되읽을 때 견줄 서식과, 이 단계에서 남기지 못한 취소선 · 링크를 함께 적어 둔다."""
        kept = _prepare_pieces(pieces, is_title=is_title, stage=stage)
        self._runs.extend((self._read_shown([piece]), piece.strike, piece.href) for piece in kept)
        self._lost.extend(Finding("strike_lost", text) for text in _find_faded(pieces, kept))
        if stage == FLAT:
            links = {piece.href: piece.text for piece in reversed(pieces) if piece.href}
            self._lost.extend(Finding("link_plain", text) if href.startswith("#") else Finding("link_lost", href) for href, text in reversed(links.items()))
        return _write_prepared(kept, self.lang, stage)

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
            alt = self._write_line(caption, max(stage, PLAIN) if has_bracket else stage, is_title=True)
            return "figure", [f"![{alt}](asset:{block.image.key})"], self._read_shown(caption), ()
        if block.kind == "place" and block.flow is not None:
            # 읽은 글은 그림에 쓰이는 차례(상자 → 화살표)다 — 되읽은 흐름도(read_visible_text)와 같은 규칙
            shown = "\n".join(label.text for label in list_labels(block.flow))
            self._runs.append((shown, False, ""))  # 되읽은 쪽의 서식 견줌(_iter_marked)도 상자 · 화살표 글을 한 덩이로 준다
            return "flowchart", ["```mermaid", *format_flowchart(block.flow).split("\n"), "```"], shown, ()
        if block.kind == "place":
            word, missing = PLACE_WORDS[self.lang]
            text = f"〔{word}: {HEAD_JOINER.join(block.texts)}〕" if block.texts else f"〔{missing}〕"
            return "para", [self._write_line([Piece("text", text)], stage)], text, ()
        number = format_parts(block.parts)
        is_heading = block.kind == "heading" and len(block.parts) <= MAX_HEADING_DEPTH
        label = "" if is_heading or not block.marker or stage < FLAT else number or f"{block.value}." if block.marker == "1" else "•"
        if number and not label:
            self.numbers[block_id] = number
        self._runs.append((label, False, ""))
        text = self._read_shown(block.pieces)
        body = self._write_line(block.pieces, stage, is_title=block.kind == "heading")
        if is_heading:
            level = max(1, min(block.level, MAX_HEADING_DEPTH))
            return f"heading{level}", [f"{'#' * level} {_escape_lead_number(body, level)}"], text, ()
        if label:
            text, body = f"{label} {text}", f"{label} {body}"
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
        if is_headless(grid):  # 빈 머리 줄은 원문에만 있고 그리지 않는다 — 나무에도 없다
            shown, shape = shown[1:], shape[1:]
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
        text = "\n".join(filter(None, (self._write_line(line, stage, is_title=is_title) for line in cell.lines)))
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
