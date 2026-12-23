"""짝 맞춤 — 두 언어의 블록 줄기를 번역 짝의 행으로 맞춘다(D58 · D59).

틀린 짝은 뒤의 어느 검사도 막지 못한다. 그래서 가장 그럴듯한 맞춤 하나를 고르지 않고, 가능한 맞춤을 모두 더해 "이 둘이 짝일 확률"을 내고 MIN_POSTERIOR를 넘는
것만 짝으로 한다 — 다섯 줄과 네 줄이 남아 어느 줄이 빠졌는지 모르는 곳은 비운다. 짝 없는 블록이나 근거가 약한 짝이 있는 조항은 통째로 "짝 확인"이다.
점수는 로그 가능도비다(0이면 짝이든 아니든 똑같이 나올 모습, +1이면 짝일 때 e배 잦은 모습). 무게는 사람이 옮긴 화면 문구 1,835쌍의 참 짝 · 아무 짝에서 재고, 문장부호와
빠진 수처럼 문구보다 문서에서 덜 고른 것은 낮춰 잡았다(2026-12-23). 그래도 모르는 자리가 남는다 — 얼마나 되는지는 설계 §13.2와 시험 test_pairing_limits.py에 있다.
"""

import heapq
import itertools
import math
import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from typing import NamedTuple

from app.word.bilingual import HANGUL_RE, LENGTH_BASE, LENGTH_RATE, count_letters, count_numbers, split_line, split_table
from app.word.blocks import Block, TableText
from app.word.clauses import APPENDIX_RE, MAX_HEADING_DEPTH, is_sentence
from app.word.flow import match_flow_boxes
from app.word.glossary import Words, compare_words, find_words, get_section
from app.word.text import Piece, detect_lang, read_plain

MIN_POSTERIOR = 0.6  # 짝으로 받는 확률 — 0.5보다 커야 두 짝이 엇갈리지 않는다. 올리면 틀린 짝이 줄고 "번역 없음"이 는다
GAP = -1.6  # 짝 없는 블록 하나의 점수 — 0에 가까울수록 번역이 자주 빠진다고 본다. 더 올리면 길이가 조금 어긋난 멀쩡한 짝도 풀린다
GAP_LINES = 3  # GAP이 그대로 맞는 구간의 줄 수 — 줄이 많으면 빠진 자리의 경우의 수도 그만큼 늘어, 로그로 더 눌러야 다 있는 긴 목록이 풀리지 않는다
SURE_POSTERIOR = 0.9  # 짝으로 받았어도 확률이 이보다 낮으면 다른 맞춤도 그럴듯했다는 뜻이라 그 조항을 확인하게 한다
CROSSED = 0.5  # 이웃한 두 짝을 맞바꾸는 쪽이 글 점수로 이만큼 더 나으면 줄의 차례가 언어마다 다를 수 있다 — 낮추면 뒤바뀐 줄을 더 잡고 멀쩡한 조항도 더 걸린다(시험 test_pairing_limits.py가 둘 다 잰다)
WEAK_SCORE = 0.0  # 글만 보면 짝이라고 할 근거가 없는 점수 — 차례 때문에 짝이 됐을 뿐이라, 양쪽에서 다른 줄이 하나씩 빠졌을 수 있어 그 조항도 확인하게 한다
ADJACENT = 3.0  # 한 줄씩 번갈아 쓴 문서에서 바로 뒤에 온 다른 언어 줄
OTHER_CLAUSE = 5.5  # 다른 조항에 든 두 글이 잃는 점수 — 길이 · 문장 꼴이 다 맞아도(2.4쯤) 짝이 못 되고, 수 · 이름이 같은 줄만 남는다(한쪽 제목의 번호를 읽지 못한 문서)
WORD_SCORES = {"same": 2.0, "mixed": 0.0, "other": -2.5, "alone": -0.8, "": 0.0}  # compare_words가 준 말마다 — 사람이 옮긴 문구 · 지어낸 문장의 참 짝에서 저마다 다른 낱말뿐인 것은 1 %가 안 되고(아무 짝은 대부분), 잰 값(+3, -4)보다 낮춰 잡았다
LIKENESS_CAP = 3.0  # 평균 글 점수를 낼 때 짝 하나의 한도 — 같은 문서 번호나 수가 든 몇 줄이 남남인 두 세트를 번역처럼 보이게 하지 않게
WINDOW = 120  # 닻 없는 긴 구간을 한 번에 맞추는 블록 수 — 견줄 칸이 제곱으로 늘지 않게 나눠 맞춘다
APPENDIX = 10_000  # 조항 번호로 나올 수 없는 큰 수 — 부록과 번호 없는 장은 모든 조항 뒤에 놓인다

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
    spelled: frozenset[str]  # 영어로 풀어 쓴 수("three" → 3)
    tokens: frozenset[str]  # 영문 낱말 · 이름 · 문서 번호(소문자로)
    has_code: bool  # 대문자로만 쓴 이름(QA · START · SOP-QA-0101)이 있다
    icons: tuple[str, ...]
    is_ko: bool
    is_sentence: bool
    sentences: int  # 문장 수
    ending: str  # 끝의 문장부호 — 없으면 ""
    words: Words  # 번역이 정해진 낱말(glossary.py)


@dataclass(eq=False)
class Strand:
    """줄기의 한 칸 — 블록과 그 언어. 이웃한 칸의 tie가 같으면(0 빼고) 서로의 번역임을 이미 안다(한 줄을 가른 둘 · 두 열 표의 한 행 · 같은 번호의 제목)."""

    block: Block
    lang: str  # ko | en | ""(두 언어가 함께 쓴다)
    tie: int = 0
    is_guess: bool = False  # 한 줄에 두 언어인지가 짐작이다("장비 Instrument X") — 갈랐으면 그 조항을 확인하게 한다
    clause: tuple[int, ...] = ()  # 이 블록이 든 조항이나 부록(read_section) — 세트 둘이면 제 세트 안에서. 번호 없는 장에 들었으면 () — 다른 언어의 어느 장인지 모른다
    place: tuple[int, ...] = ()  # 두 언어에 다 남은 블록을 한 줄로 세울 자리 — 세트 둘이면 조항의 차례, 한 줄기에 섞인 문서면 Word의 차례

    @cached_property
    def traits(self) -> Traits:
        text = read_block_plain(self.block)
        names = _TOKEN_RE.findall(text)
        tokens = frozenset(map(str.casefold, names))
        is_ko = HANGUL_RE.search(text) is not None
        return Traits(
            text=text, size=count_letters(text), numbers=count_numbers(text), spelled=frozenset(_NUMBER_WORDS[token] for token in tokens & _NUMBER_WORDS.keys()), tokens=tokens,
            has_code=any(map(str.isupper, names)),
            icons=tuple(piece.key for piece in self.block.pieces if piece.kind == "icon"), is_ko=is_ko, is_sentence=is_sentence(text),
            sentences=max(len(_SENTENCE_END_RE.findall(text)), 1), ending=text[-1:] if text[-1:] in ".:;?!" else "", words=find_words(text, is_ko=is_ko),
        )


@dataclass
class Row:
    """번역 짝 한 줄 — 한쪽이 None이면 번역이 없다."""

    en: Block | None
    ko: Block | None
    is_shared: bool = False  # Word에 하나뿐인 블록을 두 원문에 함께 넣었다
    is_weak: bool = False  # 차례로만 짝이 됐거나(WEAK_SCORE), 짐작으로 가른 한 줄 · 표다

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


def read_section(block: Block) -> tuple[int, ...]:
    """두 언어에서 같은 자리의 이름 — 조항 번호, "부록 1" · "Appendix 1"은 (APPENDIX, 1). 없으면 ()."""
    if block.parts or block.kind != "heading":
        return block.parts
    found = APPENDIX_RE.match(read_block_plain(block))
    label = found.group(1) if found is not None else None
    return (APPENDIX, int(label) if label.isdigit() else ord(label.upper()) - ord("A") + 1) if label else ()


def opens_section(block: Block) -> bool:
    """사람이 한 덩이로 볼 자리의 제목인가 — 조항마다, 그리고 부록 · 번호 없는 장."""
    return bool(block.parts) or block.kind == "heading" and block.level == 1


def list_open_clauses(rows: Sequence[Row], *, may_shift: bool = False) -> list[tuple[int, int]]:
    """다시 볼 조항 — (조항 제목의 행, 짝 없는 블록과 약한 짝의 수). 틀린 짝은 짝 없는 블록과 같은 조항에 몰리므로 조항째 본다(D59). 첫 조항 앞이면 그 블록의 행.

    may_shift면(세트 둘) 번호가 밀렸을 수 있는 조항도 통째로 본다(_find_shifted) — 틀린 짝인데 빈자리도 약한 짝도 없을 수 있다.
    """
    heads = [index for index, row in enumerate(rows) if any(block is not None and opens_section(block) for block in (row.en, row.ko))]
    shifted = _find_shifted(rows) if may_shift else set()
    out: list[tuple[int, int]] = []
    for start, end in itertools.pairwise([-1, *heads, len(rows)]):
        parts = next((block.parts for block in (rows[start].en, rows[start].ko) if block is not None and block.parts), ()) if start >= 0 else ()
        is_shifted = any(parts[: depth + 1] in shifted for depth in range(len(parts)))
        spots = [index for index in range(max(start, 0), end) if rows[index].is_open or rows[index].is_weak or is_shifted and not rows[index].is_shared]
        if spots:
            out.append((spots[0] if start < 0 else start, len(spots)))
    return out


def _find_shifted(rows: Sequence[Row]) -> set[tuple[int, ...]]:
    """번호가 밀렸을 수 있는 조항 — 한 언어에 조항이 하나 없으면 Word가 그 뒤의 번호를 당겨, 번호가 같은 남의 조항끼리 짝이 된다.

    같은 장 안에서 두 언어의 마지막 번호가 다르거나, 번호가 같은 두 제목의 뜻이 다르면("2 범위" · "2 Responsibilities") 그 장의 조항이 모두 그렇다. 뜻이 같은 제목
    ("1 목적" · "1 Purpose")까지는 밀리지 않았다.
    """
    titles: dict[tuple[int, ...], dict[str, Block]] = {}
    for row in rows:
        for lang, block in (("en", row.en), ("ko", row.ko)):
            if block is not None and block.parts:
                titles.setdefault(block.parts, {}).setdefault(lang, block)
    out: set[tuple[int, ...]] = set()
    for _, group in itertools.groupby(sorted(titles, key=lambda parts: (parts[:-1], parts[-1])), key=lambda parts: parts[:-1]):
        waiting: list[tuple[int, ...]] = []  # 아직 뜻으로 확인하지 못한 조항
        is_off = False
        for parts in group:
            meaning = _compare_titles(titles[parts]["en"], titles[parts]["ko"]) if len(titles[parts]) == 2 else 0
            if meaning > 0:
                out.update(waiting if is_off else ())
                waiting, is_off = [], False
                continue
            waiting.append(parts)
            is_off = is_off or meaning < 0
        out.update(waiting if is_off or waiting and len(titles[waiting[-1]]) == 1 else ())
    return out


def _compare_titles(en: Block, ko: Block) -> int:
    """두 제목의 뜻 — 1(같은 장 이름) · -1(다른 장 이름이거나 낱말이 어긋난다) · 0(모른다)."""
    texts = [read_block_plain(block) for block in (en, ko)]
    sections = [get_section(text) for text in texts]
    if all(sections):
        return 1 if sections[0] == sections[1] else -1
    return -1 if compare_words(find_words(texts[1], is_ko=True), find_words(texts[0], is_ko=False)) == "other" else 0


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
        return shape + _score_numbers(en.traits, ko.traits) + _score_tokens(en.traits, ko.traits) + min(_score_words(en.traits, ko.traits), 0.0)  # 표에는 글이 많아 같은 낱말 하나쯤은 흔하다
    if a.kind == "figure":
        is_same = a.image is not None and b.image is not None and a.image.key == b.image.key
        return (3.0 if is_same else -0.5) + _score_numbers(en.traits, ko.traits)
    if a.kind == "place":
        is_same = _read_flow_shape(a) == _read_flow_shape(b)  # 모양이 다른 두 흐름도에서는 어느 상자가 어느 상자인지 모른다 — 잘못 이으면 예/아니오가 뒤바뀐다
        return 0.5 + _score_numbers(en.traits, ko.traits) if is_same else None
    value = _score_text(en.traits, ko.traits)
    if a.kind == "heading":
        value += _score_section(a, b)
        if a.parts and b.parts:
            return value + 6.0 if a.parts == b.parts else None
        if a.parts or b.parts:
            return value if can_inherit else value - 1.0
        return value - 0.5 * min(abs(a.level - b.level), 2)
    if a.marker != b.marker:
        return value - (1.0 if a.marker and b.marker else 0.0 if can_inherit else 1.5)
    return value + (0.6 - 0.7 * (a.depth != b.depth) - 0.4 * (a.value != b.value) if a.marker else 0.2)


def _read_flow_shape(block: Block) -> tuple[Counter[str], int] | None:
    """흐름도의 모양 — (갈래마다의 상자 수, 화살표 수). 흐름도로 읽지 못한 도형이면 None."""
    return None if block.flow is None else (Counter(box.kind for box in block.flow.boxes), len(block.flow.arrows))


def _score_section(en: Block, ko: Block) -> float:
    """흔한 장 이름 — 뜻이 같으면 짝이고, 다르면 아니다."""
    first, second = (get_section(read_block_plain(block)) for block in (en, ko))
    return 0.0 if not first or not second else 2.5 if first == second else -4.0


def _score_text(en: Traits, ko: Traits) -> float:
    value = _score_numbers(en, ko) + _score_tokens(en, ko) + _score_words(en, ko) + _score_length(en, ko)
    value += -1.2 if en.is_sentence != ko.is_sentence else 0.5 if en.ending == ko.ending else -0.3
    value += 0.2 if en.sentences == ko.sentences else -1.0
    if en.icons or ko.icons:
        value += 1.5 if en.icons == ko.icons else -2.0
    return value + (3.0 if en.text == ko.text and en.size > 1 else 0.0)


def _score_numbers(en: Traits, ko: Traits) -> float:
    if en.numbers == ko.numbers:
        return 3.0 if ko.numbers else 0.1
    spelled = [number for number in en.spelled if number in ko.numbers and number not in en.numbers]  # "3년"은 "three years"로 옮긴다
    en_numbers = en.numbers + Counter(spelled) if spelled else en.numbers
    if not en_numbers or not ko.numbers:
        return -2.0
    if en_numbers.keys().isdisjoint(ko.numbers):
        return -4.0
    return 5.0 * (en_numbers & ko.numbers).total() / max(en_numbers.total(), ko.numbers.total()) - 2.0


def _score_tokens(en: Traits, ko: Traits) -> float:
    """국문에 쓴 영어 이름("START" · "Instrument X")은 영문에도 있다 — 국문 세트의 영어 줄("Key Point")이면 거의 같은 글이어야 한다."""
    if not ko.tokens:
        return -1.0 if en.has_code else 0.0
    shared = len(ko.tokens & en.tokens) / len(ko.tokens)
    if not ko.is_ko:
        return 7.0 * shared - 4.0
    return (5.2 * shared - 2.2) * (1.0 if len(ko.tokens) == 1 else 1.5)


def _score_words(en: Traits, ko: Traits) -> float:
    """번역이 정해진 낱말 — 같은 것이 두 글에 다 있으면 짝이고, 저마다 다른 것이 있으면("펌프" · "valve") 아니다."""
    return WORD_SCORES[compare_words(ko.words, en.words)] if ko.is_ko and not en.is_ko else 0.0


def _is_doubtful(en: Strand, ko: Strand, value: float) -> bool:
    """차례 때문에 짝이 됐을 뿐인가 — 같은 낱말은 짝을 찾을 때만 치고 여기서는 뺀다. 한 조항의 줄들은 같은 물건을 말하기 쉬워("시료를 확인한다" · "Record the sample lot") 그것만으로는
    확실하지 않다."""
    bonus = max(_score_words(en.traits, ko.traits), 0.0) if en.block.kind in ("heading", "para") else 0.0  # 표 · 도형의 점수에는 처음부터 없다
    return value - bonus < WEAK_SCORE


def _is_at_odds(en: Traits, ko: Traits) -> bool:
    """수나 낱말이 어긋나는가 — 길이가 맞고 이웃해도 번역일 수 없다."""
    return _score_numbers(en, ko) < 0 or _score_words(en, ko) == WORD_SCORES["other"]


def _score_length(en: Traits, ko: Traits) -> float:
    if not en.size or not ko.size:
        return 0.0
    expected = LENGTH_BASE + LENGTH_RATE * ko.size if ko.is_ko and not en.is_ko else ko.size
    spread = max(0.2, 0.4 - 0.004 * ko.size)  # 번역의 길이 비(로그)가 흩어지는 정도 — 짧은 글일수록 크다
    others = 0.8  # 아무 글끼리의 흩어짐
    ratio = math.log(en.size / expected)
    return max(math.log(others / spread) - ratio * ratio / 2 * (1 / spread**2 - 1 / others**2), -4.0)


def is_same_table(a: Strand, b: Strand) -> bool:
    """모양이 같고 수와 낱말이 어긋나지 않는 두 표인가 — 같은 표를 두 언어로 적은 것일 수 있다."""
    en, ko = (b.traits, a.traits) if a.traits.is_ko else (a.traits, b.traits)
    return _read_shape(a.block.table) == _read_shape(b.block.table) and not _is_at_odds(en, ko)


def _read_shape(table: TableText | None) -> tuple[object, ...]:
    """표 모양 — 짝 검사(pair_table_size · pair_table_merge)가 보는 것과 같다."""
    if table is None:
        return ()
    return table.header_rows, table.is_headerless, tuple(tuple((cell.colspan, cell.rowspan, cell.is_covered) for cell in row) for row in table.rows)


def measure_likeness(rows: Sequence[Row]) -> float:
    """짝지은 제목 · 문단이 글만 보아 얼마나 번역 같은가 — 짝의 평균 글 점수. 번호가 같다는 것은 빼고, 뜻이 같은 흔한 장 이름("목적" · "Purpose")은 어느 두 문서에나
    있으니 세지 않으며, 두 세트에 똑같이 쓴 글은 짝 하나만큼만(LIKENESS_CAP) 센다."""
    values: list[float] = []
    for row in rows:
        if row.en is None or row.ko is None or row.is_shared or row.en.kind not in ("heading", "para"):
            continue
        section = _score_section(row.en, row.ko) if row.en.kind == "heading" else 0.0
        if section <= 0:
            values.append(min(_score_text(Strand(row.en, "en").traits, Strand(row.ko, "ko").traits) + section, LIKENESS_CAP))
    return sum(values) / len(values) if values else 0.0


# --- 맞춤 ---

Score = Callable[[int, int], float | None]


class Match(NamedTuple):
    row: int
    col: int
    chance: float  # 짝일 확률


def align(n: int, m: int, score: Score) -> list[Match]:
    """앞 n개와 뒤 m개의 짝 — 차례를 지키며, 짝일 확률이 MIN_POSTERIOR를 넘는 것만."""
    out: list[Match] = []
    i = j = 0
    while i < n and j < m:
        height, width = min(WINDOW, n - i), min(WINDOW, m - j)
        is_last = height == n - i and width == m - j
        found = _align_window([[score(i + row, j + col) for col in range(width)] for row in range(height)])
        kept = [Match(i + row, j + col, chance) for row, col, chance in found if is_last or row < height * 3 // 4 and col < width * 3 // 4]  # 창 끝의 짝은 다음 창에서 다시 본다
        out.extend(kept)
        if is_last:
            break
        ends = (kept[-1].row + 1, kept[-1].col + 1) if kept else (i, j)
        i, j = ends if ends[0] - i > height // 4 else (max(ends[0], i + height // 2), max(ends[1], j + width // 2))  # 애매한 곳에서 한 칸씩 가지 않게
    return out


def _align_window(scores: Sequence[Sequence[float | None]]) -> list[Match]:
    height, width = len(scores), len(scores[0])
    gap = GAP - max(math.log(min(height, width) / GAP_LINES), 0.0)
    odds = [[0.0 if value is None else math.exp(value - 2 * gap) for value in row] for row in scores]
    ahead, ahead_logs = _sum_matchings(odds)
    behind, behind_logs = _sum_matchings([row[::-1] for row in odds[::-1]])
    out: list[Match] = []
    for row in range(height):
        factor = math.exp(ahead_logs[row] + behind_logs[height - 1 - row] - ahead_logs[height]) / ahead[height][width]
        for col in range(width):
            chance = ahead[row][col] * odds[row][col] * behind[height - 1 - row][width - 1 - col] * factor
            if chance > MIN_POSTERIOR:
                out.append(Match(row, col, chance))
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


def _build_rows(en: Sequence[Strand], ko: Sequence[Strand], matches: Sequence[Match], score: Score) -> list[Row]:
    """짝 사이에 짝 없는 블록을 제자리(place)에 끼운 행들 — 제 조항의 제목 뒤에 있어야 그 조항을 다시 보게 한다. score는 약한 짝을 가릴 점수."""
    out: list[Row] = []
    unsure = {index for index, match in enumerate(matches) if match.chance < SURE_POSTERIOR}
    for index, (first, second) in enumerate(itertools.pairwise(matches)):
        if _is_crossed([en[first.row], en[second.row]], [ko[first.col], ko[second.col]]):
            unsure |= {index, index + 1}
    i = j = 0
    for index, (row, col, _) in enumerate([*matches, Match(len(en), len(ko), 1.0)]):
        left, right = [(strand.place, Row(strand.block, None)) for strand in en[i:row]], [(strand.place, Row(None, strand.block)) for strand in ko[j:col]]
        out.extend(item for _, item in heapq.merge(left, right, key=lambda pair: pair[0]))
        if row < len(en):
            out.append(Row(en[row].block, ko[col].block, is_weak=index in unsure or _is_doubtful(en[row], ko[col], score(row, col) or 0.0)))
        i, j = row + 1, col + 1
    return out


def _is_crossed(en: Sequence[Strand], ko: Sequence[Strand]) -> bool:
    """이웃한 두 짝을 맞바꾸는 쪽이 더 번역 같은가 — 차례를 지키는 맞춤은 한 언어에서 뒤바뀐 두 줄을 모른다. 번호는 자리에 붙는 것이라 보지 않는다."""
    if any(strand.block.kind not in ("heading", "para") or strand.block.parts for strand in (*en, *ko)):
        return False
    kept, swapped = (sum(_score_text(a.traits, b.traits) for a, b in zip(en, side, strict=True)) for side in (ko, ko[::-1]))
    return swapped - kept > CROSSED


def _set_clauses(strands: Sequence[Strand]) -> None:
    clause: tuple[int, ...] = ()
    place: tuple[int, ...] = ()
    for strand in strands:
        if section := read_section(strand.block):
            clause = place = section
        elif opens_section(strand.block):
            clause, place = (), (*place, APPENDIX)
        strand.clause, strand.place = clause, place


# --- 세트 둘 ---


def pair_sets(en: Sequence[Strand], ko: Sequence[Strand]) -> list[Row]:
    """앞뒤로 나뉜 두 세트 — 번호가 같은 제목을 닻으로 자르고 그 사이마다 맞춘다. 제목 번호가 한 세트에만 있으면 다른 세트가 물려받는다."""
    sides = (en, ko)
    has_numbers = [any(strand.block.parts for strand in side) for side in sides]
    lacks_numbers = has_numbers[0] != has_numbers[1] and all(any(strand.block.kind == "heading" for strand in side) for side in sides)
    for side in sides:
        _set_clauses(side)
    heads = [[index for index, strand in enumerate(side) if read_section(strand.block)] for side in sides]
    numbers = [[side[index].clause for index in spots] for side, spots in zip(sides, heads, strict=True)]
    anchors = align(len(numbers[0]), len(numbers[1]), lambda row, col: 6.0 if numbers[0][row] == numbers[1][col] else None)
    rows: list[Row] = []
    i = j = 0
    for row, col in [*((heads[0][row], heads[1][col]) for row, col, _ in anchors), (len(en), len(ko))]:
        left, right = en[i:row], ko[j:col]
        is_front = bool(anchors) and i == j == 0

        def score(a: int, b: int, left: Sequence[Strand] = left, right: Sequence[Strand] = right, is_front: bool = is_front) -> float | None:
            if is_front and left[a].traits.is_sentence != right[b].traits.is_sentence and left[a].block.kind != "table":
                return None  # 첫 조항 앞에는 문서 제목과 머리 문장이 있다 — 한 세트의 제목을 다른 세트의 머리 문장과 짝짓지 않게
            return score_pair(left[a], right[b], can_inherit=lacks_numbers)

        rows.extend(_build_rows(left, right, align(len(left), len(right), score), score))
        if row < len(en):
            rows.append(Row(en[row].block, ko[col].block))
        i, j = row + 1, col + 1
    for item in rows:
        if lacks_numbers:
            inherit_marks(item)
        _match_shapes(item)
    return rows


def _match_shapes(row: Row) -> None:
    """짝 검사가 같아야 한다고 보는 것 — 번호 없는 제목의 단계(어느 쪽이 맞는지 알 수 없어 앞에 온 언어의 것으로)와 흐름도 상자의 id(Word에는 두 언어를 잇는 이름이 없다)."""
    en, ko = row.en, row.ko
    if en is None or ko is None:
        return
    if en.kind == ko.kind == "heading" and not en.parts and not ko.parts:
        en.level = ko.level = min((en, ko), key=lambda block: block.order).level
    if en.flow is not None and ko.flow is not None:
        en.flow = match_flow_boxes(ko.flow, en.flow)
        links = [Counter((arrow.source, arrow.target) for arrow in flow.arrows) for flow in (en.flow, ko.flow)]
        row.is_weak = row.is_weak or links[0] != links[1]  # 상자 수는 같아도 이음이 다르다 — id를 맞게 이었는지 모른다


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
    for strand in strands:
        strand.place = (strand.block.order,)
    groups = group_neighbors(strands, lead)
    both = [group for group in groups if not group.is_tied and group.pick("en") and group.pick("ko")]
    is_by_line = sum(len(group.lines) == 2 for group in both) * 2 >= len(both)  # 한 줄씩 번갈아 쓴 문서 — 줄 수가 다르면 바로 이웃한 둘이 짝이다
    rows: list[Row] = []
    for group in groups:
        made = _pair_group(group, lead, is_by_line=is_by_line)
        for item in made:
            inherit_marks(item)
            _match_shapes(item)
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

    def score_alone(row: int, col: int) -> float | None:
        first, second = (en[row].block, ko[col].block) if lead == "en" else (ko[col].block, en[row].block)
        is_new_clause = bool(lead) and bool(second.parts or second.marker) and not (first.parts or first.marker)  # 번호는 앞선 언어의 줄에 있다 — 뒤 줄에만 있으면 번역이 아니라 새 조항이다
        return score_pair(en[row], ko[col], can_inherit=not is_new_clause and ((row, col) == near or len(en) == len(ko) and row == col))

    def score(row: int, col: int) -> float | None:
        value = score_alone(row, col)
        return value + ADJACENT if value is not None and (row, col) == near and is_by_line else value

    def score_evidence(row: int, col: int) -> float | None:
        """바로 이웃했다는 것도 근거지만, 수나 낱말이 어긋나면 그것으로는 모자란다 — 국문에만 있는 줄과 영문에만 있는 줄이 이웃했을 수 있다."""
        return score_alone(row, col) if _is_at_odds(en[row].traits, ko[col].traits) else score(row, col)

    if group.is_tied and len(en) == len(ko) == 1 and (value := score_alone(0, 0)) is not None:
        is_row = en[0].tie > 0  # 두 열 표의 한 행 — "영점 | The display shows 0 g"처럼 이름과 풀이가 나란한 표도 두 열로 보인다
        return [Row(en[0].block, ko[0].block, is_weak=en[0].is_guess or is_row and _is_doubtful(en[0], ko[0], value))]
    return _build_rows(en, ko, align(len(en), len(ko), score), score_evidence)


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
            target.kind, target.parts, target.level, target.label = "heading", source.parts, min(len(source.parts), MAX_HEADING_DEPTH), source.label
            target.is_auto_numbered = True
        elif source.marker and not target.marker and source.kind == target.kind == "para":
            target.marker, target.value, target.label = source.marker, source.value, source.label
            target.depth, target.list_key, target.scope = source.depth, source.list_key, source.scope
            target.is_auto_numbered = True


# --- 함께 쓰는 블록 ---


def share_block(block: Block) -> Row:
    """하나뿐인 블록을 두 원문에 — 칸마다 두 언어인 표와 언어마다 있는 캡션은 그 언어의 글만 남기고, 한 언어뿐이면 번역할 뼈대로 그대로 둔다(D23과 같은 뜻)."""
    en, ko = replace(block, findings=[], inserted=[], is_copy=True), replace(block)  # 까닭은 한 번만 알린다
    halves = split_table(block.table) if block.table is not None else None
    if halves is not None:
        ko.table, en.table, _ = halves
    ko.captions, en.captions = _pick_captions(block.captions, "ko"), _pick_captions(block.captions, "en")
    return Row(en, ko, is_shared=True, is_weak=halves is not None and not halves[2])


def _pick_captions(captions: list[list[Piece]], lang: str) -> list[list[Piece]]:
    picked: list[list[Piece]] = []
    for caption in captions:
        parts = split_line(caption)
        if parts is not None and parts.is_sure:  # "그림 1. 로터 (Fixed angle)"의 이름을 떼지 않는다 — 두 쪽에 다 둔다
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
