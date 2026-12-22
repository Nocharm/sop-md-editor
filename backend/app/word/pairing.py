"""짝 맞춤 — 두 언어의 블록 줄기를 번역 짝의 행으로 맞춘다(D58 · D59).

틀린 짝은 뒤의 어느 검사도 막지 못한다. 그래서 가장 그럴듯한 맞춤 하나를 고르지 않고, 가능한 맞춤을 모두 더해 "이 둘이 짝일 확률"을 내고 MIN_POSTERIOR를 넘는
것만 짝으로 한다 — 다섯 줄과 네 줄이 남아 어느 줄이 빠졌는지 모르는 곳은 비운다. 짝 없는 블록이나 근거가 약한 짝이 있는 조항은 통째로 "짝 확인"이다.
점수는 로그 가능도비다(0이면 짝이든 아니든 똑같이 나올 모습, +1이면 짝일 때 e배 잦은 모습). 무게는 사람이 옮긴 화면 문구 1,835쌍의 참 짝 · 아무 짝에서 재고, 문장부호와
빠진 수처럼 문구보다 문서에서 덜 고른 것은 낮춰 잡았다(2026-12-23).
"""

import heapq
import itertools
import math
import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any

from app.word.bilingual import HANGUL_RE, LENGTH_BASE, LENGTH_RATE, count_letters, count_numbers, split_line, split_table
from app.word.blocks import Block, TableText
from app.word.clauses import MAX_HEADING_DEPTH, is_sentence
from app.word.text import Piece, detect_lang, read_plain

MIN_POSTERIOR = 0.6  # 짝으로 받는 확률 — 0.5보다 커야 두 짝이 엇갈리지 않는다. 올리면 틀린 짝이 줄고 "번역 없음"이 는다
GAP = -1.6  # 짝 없는 블록 하나의 점수 — 0에 가까울수록 번역이 자주 빠진다고 본다. 더 올리면 길이가 조금 어긋난 멀쩡한 짝도 풀린다
GAP_LINES = 3  # GAP이 그대로 맞는 구간의 줄 수 — 줄이 많으면 빠진 자리의 경우의 수도 그만큼 늘어, 로그로 더 눌러야 다 있는 긴 목록이 풀리지 않는다
WEAK_SCORE = 0.0  # 글만 보면 짝이라고 할 근거가 없는 점수 — 차례 때문에 짝이 됐을 뿐이라, 양쪽에서 다른 줄이 하나씩 빠졌을 수 있어 그 조항도 확인하게 한다
ADJACENT = 3.0  # 한 줄씩 번갈아 쓴 문서에서 바로 뒤에 온 다른 언어 줄
OTHER_CLAUSE = 5.5  # 다른 조항에 든 두 글이 잃는 점수 — 길이 · 문장 꼴이 다 맞아도(2.4쯤) 짝이 못 되고, 수 · 이름이 같은 줄만 남는다(한쪽 제목의 번호를 읽지 못한 문서)
WINDOW = 120  # 닻 없는 긴 구간을 한 번에 맞추는 블록 수 — 견줄 칸이 제곱으로 늘지 않게 나눠 맞춘다

_NUMBER_WORDS = {
    "once": "1", "twice": "2", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10", "twelve": "12",
}
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
_SENTENCE_END_RE = re.compile(r"[.!?](?=\s|$)")


@dataclass(frozen=True)
class Traits:
    """견줄 거리 — 블록마다 한 번만 읽는다."""

    text: str
    size: int  # 빈칸 뺀 글자 수
    numbers: Counter[str]
    tokens: frozenset[str]  # 영문 낱말 · 이름 · 문서 번호(소문자로)
    has_code: bool  # 대문자로만 쓴 이름(QA · START · SOP-QA-0101)이 있다
    icons: tuple[str, ...]
    is_ko: bool
    is_sentence: bool
    sentences: int  # 문장 수
    ending: str  # 끝의 문장부호 — 없으면 ""


@dataclass(eq=False)
class Strand:
    """줄기의 한 칸 — 블록과 그 언어. 이웃한 칸의 tie가 같으면(0 빼고) 서로의 번역임을 이미 안다(한 줄을 가른 둘 · 두 열 표의 한 행 · 같은 번호의 제목)."""

    block: Block
    lang: str  # ko | en | ""(두 언어가 함께 쓴다)
    tie: int = 0
    is_guess: bool = False  # 한 줄에 두 언어인지가 짐작이다("장비 Instrument X") — 갈랐으면 그 조항을 확인하게 한다
    clause: tuple[int, ...] = ()  # 이 블록이 든 조항 — 세트 둘이면 제 세트 안에서

    @cached_property
    def traits(self) -> Traits:
        text = read_block_plain(self.block)
        tokens = _TOKEN_RE.findall(text)
        return Traits(
            text=text, size=count_letters(text), numbers=count_numbers(text), tokens=frozenset(token.casefold() for token in tokens), has_code=any(map(str.isupper, tokens)),
            icons=tuple(piece.key for piece in self.block.pieces if piece.kind == "icon"), is_ko=HANGUL_RE.search(text) is not None, is_sentence=is_sentence(text),
            sentences=max(len(_SENTENCE_END_RE.findall(text)), 1), ending=text[-1:] if text[-1:] in ".:;?!" else "",
        )


@dataclass
class Row:
    """번역 짝 한 줄 — 한쪽이 None이면 번역이 없다."""

    en: Block | None
    ko: Block | None
    is_shared: bool = False  # Word에 하나뿐인 블록을 두 원문에 함께 넣었다
    is_weak: bool = False  # 차례로만 짝이 됐거나(WEAK_SCORE), 짐작으로 가른 한 줄이다

    @property
    def is_open(self) -> bool:
        return self.en is None or self.ko is None

    def get(self, lang: str) -> Block | None:
        return self.en if lang == "en" else self.ko

    def list_own_blocks(self) -> list[Block]:
        """Word에 있던 블록 — 두 원문에 함께 넣은 것은 하나로 센다."""
        return [block for block in ((self.ko,) if self.is_shared else (self.en, self.ko)) if block is not None]


def iter_lines(block: Block) -> Iterator[Sequence[Piece]]:
    """블록의 글줄 — 제목 · 문단 글, 캡션마다, 표는 칸의 줄마다."""
    yield block.pieces
    yield from block.captions
    if block.table is not None:
        yield from (line for row in block.table.rows for cell in row for line in cell.lines)


def read_block_plain(block: Block) -> str:
    """블록의 글 — 표는 칸의 줄마다 한 줄, 도형 자리는 도형 안 글."""
    return ("\n" if block.table is not None else " ").join(filter(None, [*map(read_plain, iter_lines(block)), *block.texts])).strip()


def list_open_clauses(rows: Sequence[Row]) -> list[tuple[int, int]]:
    """다시 볼 조항 — (조항 제목의 행, 짝 없는 블록과 약한 짝의 수). 틀린 짝은 짝 없는 블록과 같은 조항에 몰리므로 조항째 본다(D59). 첫 조항 앞이면 그 블록의 행."""
    heads = [index for index, row in enumerate(rows) if any(block is not None and block.parts for block in (row.en, row.ko))]
    out: list[tuple[int, int]] = []
    for start, end in itertools.pairwise([-1, *heads, len(rows)]):
        spots = [index for index in range(max(start, 0), end) if rows[index].is_open or rows[index].is_weak]
        if spots:
            out.append((spots[0] if start < 0 else start, len(spots)))
    return out


# --- 점수 ---


def score_pair(en: Strand, ko: Strand, *, can_inherit: bool = False) -> float | None:
    """둘이 번역 짝일 로그 가능도비 — None이면 짝일 수 없다. can_inherit는 번호 · 목록 표시 없는 줄이 있는 줄의 번역일 수 있는 자리인지."""
    value = _score_kind(en, ko, can_inherit=can_inherit)
    is_apart = bool(en.clause and ko.clause) and en.clause != ko.clause and not (en.block.parts or ko.block.parts)
    return value - OTHER_CLAUSE if value is not None and is_apart else value


def _score_kind(en: Strand, ko: Strand, *, can_inherit: bool) -> float | None:
    a, b = en.block, ko.block
    if a.kind != b.kind:
        is_title_line = {a.kind, b.kind} == {"heading", "para"} and not (a.marker or b.marker) and bool(a.parts) != bool(b.parts)
        return _score_text(en.traits, ko.traits) - 0.5 if can_inherit and is_title_line else None
    if a.kind == "table":
        shape = 2.0 if _read_shape(a.table) == _read_shape(b.table) else -2.0
        return shape + _score_numbers(en.traits, ko.traits) + _score_tokens(en.traits, ko.traits)
    if a.kind == "figure":
        is_same = a.image is not None and b.image is not None and a.image.key == b.image.key
        return (3.0 if is_same else -0.5) + _score_numbers(en.traits, ko.traits)
    if a.kind == "place":
        return 0.5 + _score_numbers(en.traits, ko.traits)
    value = _score_text(en.traits, ko.traits)
    if a.kind == "heading":
        if a.parts and b.parts:
            return value + 6.0 if a.parts == b.parts else None
        if a.parts or b.parts:
            return value if can_inherit else value - 1.0
        return value - 0.5 * min(abs(a.level - b.level), 2)
    if a.marker != b.marker:
        return value - (1.0 if a.marker and b.marker else 0.0 if can_inherit else 1.5)
    return value + (0.6 - 0.7 * (a.depth != b.depth) - 0.4 * (a.value != b.value) if a.marker else 0.2)


def _score_text(en: Traits, ko: Traits) -> float:
    value = _score_numbers(en, ko) + _score_tokens(en, ko) + _score_length(en, ko)
    value += -1.2 if en.is_sentence != ko.is_sentence else 0.5 if en.ending == ko.ending else -0.3
    value += 0.2 if en.sentences == ko.sentences else -1.0
    if en.icons or ko.icons:
        value += 1.5 if en.icons == ko.icons else -2.0
    return value + (3.0 if en.text == ko.text and en.size > 1 else 0.0)


def _score_numbers(en: Traits, ko: Traits) -> float:
    if not en.numbers and not ko.numbers:
        return 0.1
    spelled = {_NUMBER_WORDS[token] for token in en.tokens & _NUMBER_WORDS.keys()}
    en_numbers = en.numbers + Counter(number for number in spelled if number in ko.numbers and number not in en.numbers)  # "3년"은 "three years"로 옮긴다
    if not en_numbers or not ko.numbers:
        return -2.0
    shared = (en_numbers & ko.numbers).total() / max(en_numbers.total(), ko.numbers.total())
    return 5.0 * shared - 2.0 if shared else -4.0


def _score_tokens(en: Traits, ko: Traits) -> float:
    """국문에 쓴 영어 이름("START" · "Instrument X")은 영문에도 있다 — 국문 세트의 영어 줄("Key Point")이면 거의 같은 글이어야 한다."""
    if not ko.tokens:
        return -1.0 if en.has_code else 0.0
    shared = len(ko.tokens & en.tokens) / len(ko.tokens)
    if not ko.is_ko:
        return 7.0 * shared - 4.0
    return (5.2 * shared - 2.2) * (1.0 if len(ko.tokens) == 1 else 1.5)


def _score_length(en: Traits, ko: Traits) -> float:
    if not en.size or not ko.size:
        return 0.0
    expected = LENGTH_BASE + LENGTH_RATE * ko.size if ko.is_ko and not en.is_ko else ko.size
    spread = max(0.2, 0.4 - 0.004 * ko.size)  # 번역의 길이 비(로그)가 흩어지는 정도 — 짧은 글일수록 크다
    others = 0.8  # 아무 글끼리의 흩어짐
    ratio = math.log(en.size / expected)
    return max(math.log(others / spread) - ratio * ratio / 2 * (1 / spread**2 - 1 / others**2), -4.0)


def _read_shape(table: TableText | None) -> tuple[object, ...]:
    """표 모양 — 짝 검사(pair_table_size · pair_table_merge)가 보는 것과 같다."""
    if table is None:
        return ()
    return table.header_rows, table.is_headerless, tuple(tuple((cell.colspan, cell.rowspan, cell.is_covered) for cell in row) for row in table.rows)


# --- 맞춤 ---

Score = Callable[[int, int], float | None]


def align(n: int, m: int, score: Score) -> list[tuple[int, int]]:
    """앞 n개와 뒤 m개의 짝 — 차례를 지키며, 짝일 확률이 MIN_POSTERIOR를 넘는 것만."""
    out: list[tuple[int, int]] = []
    i = j = 0
    while i < n and j < m:
        height, width = min(WINDOW, n - i), min(WINDOW, m - j)
        is_last = height == n - i and width == m - j
        found = _align_window([[score(i + row, j + col) for col in range(width)] for row in range(height)])
        kept = [(i + row, j + col) for row, col in found if is_last or row < height * 3 // 4 and col < width * 3 // 4]  # 창 끝의 짝은 다음 창에서 다시 본다
        out.extend(kept)
        if is_last:
            break
        ends = (kept[-1][0] + 1, kept[-1][1] + 1) if kept else (i, j)
        i, j = ends if ends[0] - i > height // 4 else (max(ends[0], i + height // 2), max(ends[1], j + width // 2))  # 애매한 곳에서 한 칸씩 가지 않게
    return out


def _align_window(scores: Sequence[Sequence[float | None]]) -> list[tuple[int, int]]:
    height, width = len(scores), len(scores[0])
    gap = GAP - max(math.log(min(height, width) / GAP_LINES), 0.0)
    odds = [[0.0 if value is None else math.exp(value - 2 * gap) for value in row] for row in scores]
    ahead, ahead_logs = _sum_matchings(odds)
    behind, behind_logs = _sum_matchings([row[::-1] for row in odds[::-1]])
    out: list[tuple[int, int]] = []
    for row in range(height):
        factor = math.exp(ahead_logs[row] + behind_logs[height - 1 - row] - ahead_logs[height]) / ahead[height][width]
        for col in range(width):
            if ahead[row][col] * odds[row][col] * behind[height - 1 - row][width - 1 - col] * factor > MIN_POSTERIOR:
                out.append((row, col))
    return out


def _sum_matchings(odds: Sequence[Sequence[float]]) -> tuple[list[list[float]], list[float]]:
    """앞 i개와 앞 j개를 맞추는 모든 방법의 무게를 더한 표와, 행마다의 로그 배율(긴 구간에서 수가 넘치지 않게).

    i번째가 짝 없는 방법과 j번째가 짝 없는 방법을 더하면 둘 다 짝 없는 방법이 두 번 세어지니 한 번 빼고, 둘이 짝인 방법을 더한다.
    """
    rows, logs = [[1.0] * (len(odds[0]) + 1)], [0.0]
    for line in odds:
        above = rows[-1]
        row = [above[0]]
        for col, weight in enumerate(line):
            row.append(above[col + 1] + row[col] + (weight - 1.0) * above[col])
        top = max(row)
        rows.append([value / top for value in row])
        logs.append(logs[-1] + math.log(top))
    return rows, logs


def _build_rows(en: Sequence[Strand], ko: Sequence[Strand], pairs: Sequence[tuple[int, int]], score: Score, place: Callable[[Strand], Any]) -> list[Row]:
    """짝 사이에 짝 없는 블록을 제자리에 끼운 행들 — place는 두 언어에 다 남은 것을 한 줄로 세울 자리다(제 조항의 제목 뒤에 있어야 그 조항을 다시 보게 한다)."""
    out: list[Row] = []
    i = j = 0
    for row, col in [*pairs, (len(en), len(ko))]:
        left, right = [(place(strand), Row(strand.block, None)) for strand in en[i:row]], [(place(strand), Row(None, strand.block)) for strand in ko[j:col]]
        out.extend(item for _, item in heapq.merge(left, right, key=lambda pair: pair[0]))
        if row < len(en):
            out.append(Row(en[row].block, ko[col].block, is_weak=(score(row, col) or 0.0) < WEAK_SCORE))
        i, j = row + 1, col + 1
    return out


def _set_clauses(strands: Sequence[Strand]) -> None:
    clause: tuple[int, ...] = ()
    for strand in strands:
        clause = strand.clause = strand.block.parts or clause


# --- 세트 둘 ---


def pair_sets(en: Sequence[Strand], ko: Sequence[Strand]) -> list[Row]:
    """앞뒤로 나뉜 두 세트 — 번호가 같은 제목을 닻으로 자르고 그 사이마다 맞춘다. 제목 번호가 한 세트에만 있으면 다른 세트가 물려받는다."""
    sides = (en, ko)
    heads = [[index for index, strand in enumerate(side) if strand.block.parts] for side in sides]
    lacks_numbers = any(not mine and theirs and any(strand.block.kind == "heading" for strand in side) for mine, theirs, side in zip(heads, heads[::-1], sides, strict=True))
    for side in sides:
        _set_clauses(side)
    numbers = [[side[index].block.parts for index in spots] for side, spots in zip(sides, heads, strict=True)]
    anchors = align(len(numbers[0]), len(numbers[1]), lambda row, col: 6.0 if numbers[0][row] == numbers[1][col] else None)
    rows: list[Row] = []
    i = j = 0
    for row, col in [*((heads[0][row], heads[1][col]) for row, col in anchors), (len(en), len(ko))]:
        left, right = en[i:row], ko[j:col]
        is_front = bool(anchors) and i == j == 0

        def score(a: int, b: int, left: Sequence[Strand] = left, right: Sequence[Strand] = right, is_front: bool = is_front) -> float | None:
            if is_front and left[a].traits.is_sentence != right[b].traits.is_sentence and left[a].block.kind != "table":
                return None  # 첫 조항 앞에는 문서 제목과 머리 문장이 있다 — 한 세트의 제목을 다른 세트의 머리 문장과 짝짓지 않게
            return score_pair(left[a], right[b], can_inherit=lacks_numbers)

        rows.extend(_build_rows(left, right, align(len(left), len(right), score), score, lambda strand: strand.clause))
        if row < len(en):
            rows.append(Row(en[row].block, ko[col].block))
        i, j = row + 1, col + 1
    if lacks_numbers:
        for item in rows:
            inherit_marks(item)
    return rows


# --- 연달아 · 두 열 ---


@dataclass
class Group:
    """번갈아 쓴 문서의 한 토막 — 앞선 언어의 줄들과 그 번역 줄들."""

    lines: list[Strand]
    shared: list[tuple[int, Strand]]  # 두 언어가 함께 쓰는 블록 — (앞에 온 줄의 수, 블록)
    is_tied: bool = False

    def pick(self, lang: str) -> list[Strand]:
        return [strand for strand in self.lines if strand.lang == lang]


def group_neighbors(strands: Sequence[Strand], lead: str) -> list[Group]:
    """앞선 언어의 줄이 다시 시작할 때마다 새 토막 — 이미 아는 짝(tie)은 저마다 한 토막이다."""
    out = [Group([], [])]
    for strand in strands:
        last = out[-1].lines[-1] if out[-1].lines else None
        if not strand.lang:
            out[-1].shared.append((len(out[-1].lines), strand))
            continue
        is_same = last is not None and strand.tie != 0 and last.tie == strand.tie
        if not is_same and (strand.tie or out[-1].is_tied or last is not None and strand.lang == lead != last.lang):
            out.append(Group([], [], bool(strand.tie)))
        out[-1].lines.append(strand)
    return out


def pair_neighbors(strands: Sequence[Strand], lead: str) -> list[Row]:
    """한 줄기에 번갈아 있는 두 언어 — 토막 안에서만 맞춘다. 하나뿐인 표 · 그림은 두 언어가 함께 쓴다."""
    _set_clauses(strands)
    groups = group_neighbors(strands, lead)
    both = [group for group in groups if not group.is_tied and group.pick("en") and group.pick("ko")]
    is_by_line = sum(len(group.lines) == 2 for group in both) * 2 >= len(both)  # 한 줄씩 번갈아 쓴 문서 — 줄 수가 다르면 바로 이웃한 둘이 짝이다
    rows: list[Row] = []
    for group in groups:
        made = _pair_group(group, lead, is_by_line=is_by_line)
        for item in made:
            inherit_marks(item)
        _share_leftovers(made)
        spots = {id(block): index for index, item in enumerate(made) for block in (item.en, item.ko)}
        shared: dict[int, list[Row]] = {}
        for count, strand in group.shared:
            shared.setdefault(spots.get(id(group.lines[count - 1].block), 0) if count else -1, []).append(share_block(strand.block))
        for index, item in enumerate([None, *made], start=-1):
            rows.extend([*([item] if item is not None else []), *shared.get(index, [])])
    return rows


def _pair_group(group: Group, lead: str, *, is_by_line: bool) -> list[Row]:
    en, ko = group.pick("en"), group.pick("ko")
    texts = [[index for index, strand in enumerate(side) if strand.block.kind in ("heading", "para")] for side in (en, ko)]
    near = None  # 앞선 언어의 마지막 줄과 바로 뒤의 첫 번역 줄
    if all(texts) and lead:
        near = (texts[0][-1], texts[1][0]) if lead == "en" else (texts[0][0], texts[1][-1])

    def score(row: int, col: int) -> float | None:
        first, second = (en[row].block, ko[col].block) if lead == "en" else (ko[col].block, en[row].block)
        is_new_clause = bool(lead) and bool(second.parts or second.marker) and not (first.parts or first.marker)  # 번호는 앞선 언어의 줄에 있다 — 뒤 줄에만 있으면 번역이 아니라 새 조항이다
        can_inherit = not is_new_clause and ((row, col) == near or len(en) == len(ko) and row == col)
        value = score_pair(en[row], ko[col], can_inherit=can_inherit)
        return value + ADJACENT if value is not None and (row, col) == near and is_by_line else value

    if group.is_tied and len(en) == len(ko) == 1 and score(0, 0) is not None:
        return [Row(en[0].block, ko[0].block, is_weak=en[0].is_guess)]
    return _build_rows(en, ko, align(len(en), len(ko), score), score, lambda strand: strand.block.order)


def inherit_marks(row: Row) -> None:
    """번호 · 목록 표시 · 줄 앞 아이콘이 없는 번역 줄에 짝의 것을 — Word에는 앞선 언어 줄에만 있다. 보이는 번호가 그 줄의 글에 없었으니 자동 번호와 같다."""
    if row.en is None or row.ko is None:
        return
    for source, target in ((row.en, row.ko), (row.ko, row.en)):
        icons = list(itertools.takewhile(lambda piece: piece.kind == "icon", source.pieces))
        rest = source.pieces[len(icons) :]
        if icons and target.pieces and all(piece.kind == "text" for piece in [*rest, *target.pieces]):
            target.pieces = [*icons, *([Piece("text", " ")] if read_plain(rest).startswith(" ") else []), *target.pieces]
        if source.parts and not target.parts and target.kind in ("heading", "para"):
            target.kind, target.parts, target.level = "heading", source.parts, min(len(source.parts), MAX_HEADING_DEPTH)
            target.is_auto_numbered = True
        elif source.marker and not target.marker and source.kind == target.kind == "para":
            target.marker, target.value, target.depth, target.list_key, target.scope = source.marker, source.value, source.depth, source.list_key, source.scope
            target.is_auto_numbered = True
        elif source.kind == target.kind == "heading" and not source.parts and not target.parts:
            target.level = row.en.level  # 단계가 다르면 짝 검사가 막는다


# --- 함께 쓰는 블록 ---


def share_block(block: Block) -> Row:
    """하나뿐인 블록을 두 원문에 — 칸마다 두 언어인 표와 언어마다 있는 캡션은 그 언어의 글만 남기고, 한 언어뿐이면 번역할 뼈대로 그대로 둔다(D23과 같은 뜻)."""
    en, ko = replace(block, findings=[], inserted=[]), replace(block)  # 까닭은 한 번만 알린다
    halves = split_table(block.table) if block.table is not None else None
    if halves is not None:
        ko.table, en.table = halves
    ko.captions, en.captions = _pick_captions(block.captions, "ko"), _pick_captions(block.captions, "en")
    return Row(en, ko, is_shared=True)


def _pick_captions(captions: list[list[Piece]], lang: str) -> list[list[Piece]]:
    picked: list[list[Piece]] = []
    for caption in captions:
        parts = split_line(caption)
        if parts is not None:
            picked.append(parts.ko if lang == "ko" else parts.en)
        elif detect_lang(read_plain(caption)) in (lang, ""):
            picked.append(caption)
    return picked or captions


def _share_leftovers(rows: list[Row]) -> None:
    """짝 없이 남은 표 · 그림 — 다른 언어에 같은 것이 남지 않았으면 하나를 두 언어가 함께 쓴 것이다. 둘 다 남았으면 모양이 다른 번역이라 비워 둔다."""
    left = Counter((row.en is None, block.kind) for row in rows if row.is_open and (block := row.en or row.ko) is not None)
    for index, row in enumerate(rows):
        block = row.en or row.ko
        if row.is_open and block is not None and block.kind in ("table", "figure", "place") and not left[(row.en is not None, block.kind)]:
            rows[index] = share_block(block)
