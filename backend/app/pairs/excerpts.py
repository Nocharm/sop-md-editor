"""문단에서 보일 한 줄과 칠할 곳 — 점검 보고서의 항목이 두 언어의 글을 나란히 보일 때. 무엇이 어긋났는지는 check.py · verdicts.py가 이미 정했고, 여기는 같은 읽기(numbers.py · units.py)로
그것이 글의 어디인지만 찾는다. 표는 첫 칸들이 아니라 어긋난 칸이 든 줄을 보인다. 순수 — DB 없음."""

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import accumulate

from app.ai.check_replies import find_word_span
from app.dialect.link_labels import rewrite_label_numbers
from app.dialect.positions import read_visible_text
from app.pairs.check import Node, PairBlock, PairSide, _read_plain
from app.pairs.links import find_missing_links
from app.pairs.numbers import match_numbers, read_numbers
from app.pairs.units import compare_unit_groups, read_unit_groups, read_unit_spans

MAX_EXCERPT_CHARS = 300  # 항목 하나에 언어마다 보이는 글 — 올리면 항목 500개의 응답이 그만큼 커진다
LEAD_CHARS = 60  # 칠할 곳이 상한 뒤에 있으면 그 앞을 이만큼 함께 보인다 — 무엇의 수인지 읽을 만큼
CELL_JOINT, ROW_JOINT = " | ", " / "  # 표의 칸 · 줄 사이 — AI에 보내는 글(verdicts.format_check_text)과 같은 꼴
_JOINT_RE = re.compile(r" [|/] ")
_HIDDEN = "\0"  # 수로 치지 않을 글자의 자리 — 원문에 있을 수 없고 빈칸이 아니라, 낱말을 이어도 뒤의 자리가 밀리지 않는다

Span = tuple[int, int]
Marks = dict[str, list[Span]]  # 토막의 이름 → 칠할 자리
FindGaps = Callable[[str, str], tuple[list[Span], list[Span]]]  # 두 글 → 저마다 어긋난 자리


@dataclass(frozen=True)
class Excerpt:
    line: int  # 그 문단의 첫 줄
    text: str  # 보이는 글 한 줄, MAX_EXCERPT_CHARS까지
    marks: tuple[Span, ...] = ()


@dataclass(frozen=True)
class TextPart:
    """문단의 글 한 토막 — 표는 칸, 흐름도는 상자 · 화살표, 나머지는 문단 하나."""

    name: str  # 두 언어에서 짝을 짓는 이름 — 표는 보이는 칸의 차례, 흐름도는 상자 id · 화살표 이름
    row: int
    text: str
    counted: str  # 수를 읽을 글 — text에서 링크 이름표의 조항 번호만 같은 길이의 빈칸으로. 짝 검사는 그것을 수로 치지 않는다


def find_number_marks(text: str) -> list[Span]:
    """글에 든 수마다, 붙은 단위까지 — 한 문단 보기는 읽는 사람 눈에 수가 먼저 띄게 칠한다."""
    marks: list[Span] = []
    for start, end in sorted([(number.start, number.end) for number in read_numbers(text)] + [(span.start, span.end) for span in read_unit_spans(text)]):
        if marks and start <= marks[-1][1]:
            marks[-1] = (marks[-1][0], max(end, marks[-1][1]))
        else:
            marks.append((start, end))
    return marks


def find_text_gaps(code: str, ours: str, theirs: str) -> tuple[list[Span], list[Span]]:
    """맞댄 두 글에서 그 검사(pair_numbers · pair_units)가 말하는 자리."""
    return _GAP_FINDERS[code](ours, theirs)


def read_excerpts(
    sides: Mapping[str, PairSide], block_id: str, code: str = "", *, lang: str | None = None, words: Mapping[str, str] | None = None
) -> dict[str, Excerpt]:
    """그 문단이 있는 언어마다 보일 글. code는 항목의 검사 코드 — pair_numbers는 짝을 못 찾은 수, pair_units는 단위가 다른 값, typed_numbers는 lang 쪽의 적어 둔 번호, pair_links는 다른 언어에 없는 링크를 칠하고, words(번역 점검)는
    모델이 말한 낱말을 언어마다 칠한다. 그 밖의 코드는 칠하지 않는다."""
    blocks = {name: side.blocks[block_id] for name, side in sides.items() if block_id in side.blocks}
    parts = {name: list_parts(sides[name], block) for name, block in blocks.items()}
    marks: dict[str, Marks] = {name: {} for name in blocks}
    if words is not None:
        marks = {name: _find_word(parts[name], words.get(name, "")) for name in blocks}
    elif code in _GAP_FINDERS and len(blocks) == 2:
        first, second = blocks
        marks[first], marks[second] = _find_gaps(blocks[first], blocks[second], parts[first], parts[second], _GAP_FINDERS[code])
    elif code == "pair_links" and len(blocks) == 2:
        first, second = blocks
        marks[first], marks[second] = (_find_link_names(parts[name], blocks[name], blocks[other]) for name, other in ((first, second), (second, first)))
    elif code == "typed_numbers" and lang in blocks and blocks[lang].typed:
        marks[lang] = {parts[lang][0].name: [(0, len(blocks[lang].typed))]}
    return _build_excerpts(blocks, parts, marks, MAX_EXCERPT_CHARS)


def read_value_excerpts(sides: Mapping[str, PairSide], block_id: str, values: Collection[tuple[str, str | None]], *, limit: int) -> dict[str, Excerpt]:
    """그 값((수, 단위 묶음) — read_unit_spans의 꼴)이 선 곳을 언어마다 — 표는 그 값이 든 줄을 두 언어 모두."""
    blocks = {name: side.blocks[block_id] for name, side in sides.items() if block_id in side.blocks}
    parts = {name: list_parts(sides[name], block) for name, block in blocks.items()}
    marks: dict[str, Marks] = {name: {} for name in blocks}
    for name, found in parts.items():
        for part in found:
            spans = [(span.start, span.end) for span in read_unit_spans(part.counted) if (span.value, span.label) in values]
            if spans:
                marks[name][part.name] = spans
    return _build_excerpts(blocks, parts, marks, limit)


def _build_excerpts(blocks: Mapping[str, PairBlock], parts: Mapping[str, Sequence[TextPart]], marks: Mapping[str, Marks], limit: int) -> dict[str, Excerpt]:
    """두 언어의 모양이 같으면 어느 쪽이든 칠한 토막을 함께 보인다."""
    is_paired = len(blocks) == 2 and are_paired(*blocks.values())
    every = {name for found in marks.values() for name in found}
    return {lang: _build_excerpt(block.ref.line_start, parts[lang], marks[lang], every if is_paired else set(marks[lang]), limit) for lang, block in blocks.items()}


def list_parts(side: PairSide, block: PairBlock) -> list[TextPart]:
    """문단의 토막마다 보이는 글(한 줄로)."""
    node = side.nodes.get(block.ref.line_start)
    has_links = block.addressed is not None
    if block.table is not None and node is not None:
        cells = [(row, {"t": "para", "c": cell["c"]}) for row, cells in enumerate(node["rows"]) for cell in cells["cells"]]
        return [_build_part(str(at), row, read_visible_text(cell), read_visible_text(_hide_numbers(cell)) if has_links else None) for at, (row, cell) in enumerate(cells)]
    if block.chart is not None:
        return [_build_part(name, at, text.text) for at, (name, text) in enumerate(block.texts.items()) if text.is_written]
    hidden = f"{block.typed} {_read_plain(_hide_numbers(node), block.typed)}" if has_links and node is not None else None
    return [_build_part("", 0, f"{block.typed} {block.plain}", hidden)]


def _build_part(name: str, row: int, text: str, hidden: str | None = None) -> TextPart:
    shown = _join_words(text)
    return TextPart(name, row, shown, shown if hidden is None else _join_words(hidden).replace(_HIDDEN, " "))


def _hide_numbers(node: Node) -> Node:
    return rewrite_label_numbers(node, lambda number, _: _HIDDEN * len(number))


def _join_words(text: str) -> str:
    return " ".join(text.split())


def are_paired(block: PairBlock, partner: PairBlock) -> bool:
    """토막이 이름으로 하나씩 맞는가 — 모양이 다른 표는 칸의 차례가 어긋난다."""
    return block.kind == partner.kind and block.table == partner.table


def _find_gaps(block: PairBlock, partner: PairBlock, ours: Sequence[TextPart], theirs: Sequence[TextPart], find: FindGaps) -> tuple[Marks, Marks]:
    """맞는 토막끼리 견줘 어긋난 곳을 — 표는 검사가 칸을 모아 견주지만, 값이 어긋난 칸은 칸끼리 봐야 안다. 칸끼리는 어긋나지 않으면(값이 다른 칸에 있거나, 단위가 옆 칸에 있음) 검사처럼 모아서 본다."""
    mine: Marks = {}
    other: Marks = {}
    if are_paired(block, partner):
        partners = {part.name: _hide_typed_number(partner, part.counted) for part in theirs}
        for part in ours:
            text = _hide_typed_number(block, part.counted)
            if part.name in partners and text != partners[part.name]:
                left, right = find(text, partners[part.name])
                mine.update({part.name: left} if left else {})
                other.update({part.name: right} if right else {})
    if mine or other or block.chart is not None:
        return mine, other
    left, right = find(*(_hide_typed_number(one, " ".join(part.counted for part in parts)) for one, parts in ((block, ours), (partner, theirs))))
    return _split_spans(ours, left), _split_spans(theirs, right)


def _hide_typed_number(block: PairBlock, text: str) -> str:
    """제목에 사람이 적어 둔 조항 번호를 같은 길이의 빈칸으로 — 짝 검사는 그것을 수로 치지 않는다."""
    return " " * len(block.typed) + text[len(block.typed) :]


def _split_spans(parts: Sequence[TextPart], spans: Sequence[Span]) -> Marks:
    """빈칸 하나로 이은 글의 자리를 토막마다의 자리로 — 수와 단위가 두 칸에 나뉘어 있으면 두 칸을 모두 칠한다."""
    starts = [0, *accumulate(len(part.text) + 1 for part in parts)]
    marks: Marks = {}
    for part, base in zip(parts, starts, strict=False):
        inside = [(max(start, base) - base, min(end, base + len(part.text)) - base) for start, end in spans if start < base + len(part.text) and end > base]
        if inside:
            marks[part.name] = inside
    return marks


def _find_number_gaps(ours: str, theirs: str) -> tuple[list[Span], list[Span]]:
    mine, other = read_numbers(ours), read_numbers(theirs)
    found = match_numbers([number.value for number in mine], [number.value for number in other])
    return [(mine[at].start, mine[at].end) for at in found.left], [(other[at].start, other[at].end) for at in found.right]


def _find_unit_gaps(ours: str, theirs: str) -> tuple[list[Span], list[Span]]:
    left, right = compare_unit_groups(read_unit_groups(ours), read_unit_groups(theirs))
    return _find_values(ours, left), _find_values(theirs, right)


def _find_values(text: str, values: Sequence[str]) -> list[Span]:
    """"30 min"처럼 부른 값이 적힌 곳 — 여러 번 나오면 어느 것이 틀렸는지는 모르니 모두."""
    return [(span.start, span.end) for span in read_unit_spans(text) if f"{span.value} {span.label}" in values]


def _find_link_names(parts: Sequence[TextPart], block: PairBlock, partner: PairBlock) -> Marks:
    """partner에 없는 링크의 이름표가 선 곳 — 같은 이름이 여럿이면 첫 자리."""
    marks: Marks = {}
    for _, name in find_missing_links(partner.links, block.links, block.link_names):
        spot = next(((part, at) for part in parts if (at := part.text.find(name)) >= 0), None)
        if spot is not None and (span := (spot[1], spot[1] + len(name))) not in marks.setdefault(spot[0].name, []):
            marks[spot[0].name] = sorted([*marks[spot[0].name], span])
    return marks


_GAP_FINDERS: dict[str, FindGaps] = {"pair_numbers": _find_number_gaps, "pair_units": _find_unit_gaps}


def _find_word(parts: Sequence[TextPart], word: str) -> Marks:
    """모델이 말한 낱말이 처음 서는 곳 — 칸을 건너는 낱말("30 | 분")이면 이어진 칸마다."""
    for pieces in ([word], _JOINT_RE.split(word)) if word else ():
        for at in range(len(parts) - len(pieces) + 1):
            spans = [find_word_span(piece, part.text) for piece, part in zip(pieces, parts[at:], strict=False)]
            if None not in spans:
                return {part.name: [span] for part, span in zip(parts[at:], spans, strict=False) if span is not None}
    return {}


def _build_excerpt(line: int, parts: Sequence[TextPart], marks: Marks, shown: set[str], limit: int) -> Excerpt:
    """shown은 어긋난 토막(두 언어 어느 쪽이든) — 있으면 그 토막이 든 줄을, 그것이 상한을 넘으면 그 토막만. 빈 칸은 보이지 않는다."""
    rows = {part.row for part in parts if part.name in shown}
    chosen = [part for part in parts if part.text and (part.row in rows or not rows)]
    text, spans = _join_parts(chosen, marks, limit)
    if len(text) > limit and rows:
        text, spans = _join_parts([part for part in chosen if part.name in shown], marks, limit)
    return Excerpt(line, *_cut_text(text, spans, limit))


def _join_parts(parts: Sequence[TextPart], marks: Marks, limit: int) -> tuple[str, list[Span]]:
    pieces: list[str] = []
    spans: list[Span] = []
    size = 0
    for at, part in enumerate(parts):
        if at:
            pieces.append(CELL_JOINT if part.row == parts[at - 1].row else ROW_JOINT)
            size += len(pieces[-1])
        spans.extend((size + start, size + end) for start, end in sorted(marks.get(part.name, ())))
        pieces.append(part.text)
        size += len(part.text)
        if size > limit and not marks:  # 칠할 곳이 없으면 앞머리만 쓴다 — 큰 표를 다 잇지 않는다
            break
    return "".join(pieces), spans


def _cut_text(text: str, spans: Sequence[Span], limit: int) -> tuple[str, tuple[Span, ...]]:
    """상한까지 — 첫 번째 칠할 곳이 그 뒤에 있으면 그 앞에서부터 보인다. 자른 쪽에는 줄임표."""
    if len(text) <= limit:
        return text, tuple(spans)
    start = 0
    if spans and spans[0][1] >= limit:
        start = max(0, spans[0][0] - min(LEAD_CHARS, limit // 2))
        start = text.find(" ", start, spans[0][0]) + 1 or start  # 낱말 가운데서 시작하지 않게
    lead = "…" if start else ""
    body = text[start : start + limit - len(lead)]
    is_cut = start + len(body) < len(text)
    end = start + len(body) - is_cut
    shift = len(lead) - start
    kept = tuple((low + shift, min(high, end) + shift) for low, high in spans if low < end)
    return lead + text[start:end] + ("…" if is_cut else ""), kept
