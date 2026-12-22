"""한 줄 · 한 칸에 든 두 언어 — "목적 (Purpose)" · "밸브를 닫는다. Close the valve." · "로터 Rotor"를 국문과 영문으로 가른다(D58).

가른 두 글을 이으면 원래 글이다 — 빠지는 것은 사이의 가름표(빗금 · 세로줄 · 괄호)뿐이고, 아니면 가르지 않는다. 이름 · 단위가 낀 한국어 줄("START 단추" ·
"세척제 (Ethanol 70 %)")을 가르면 국문 원문에서 글이 빠지므로 애매한 꼴은 is_sure를 끈다 — 쓰는 쪽(languages.py)이 문서 전체의 꼴을 보고 정한다.
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.word.blocks import CellText, TableText
from app.word.clauses import is_sentence
from app.word.text import Piece, read_plain, tidy_pieces

MIN_SENTENCE_WORDS = 3  # 문장 뒤에 이어진 영문이 번역 문장일 수 있는 낱말 수 — 줄이면 문장 끝의 이름("… Instrument X")을 떼어 간다
MIN_SENTENCE_HANGUL = 4  # 그 앞 국문의 한글 수 — "그림 1. Rotor position"의 "그림"은 문장이 아니다
TABLE_SHARE = 0.6  # 한글이 든 칸 가운데 두 언어가 함께 든 칸의 비율 — 이보다 적으면 한 언어 표에 영어 이름이 섞인 것이다
MIN_GUESSED_CELLS = 3  # "로터 Rotor"처럼 이어 쓴 칸은 이만큼 모여야 믿는다 — "제조사 Maker X" 하나로는 번역인지 이름인지 모른다
MAX_STARTS = 5  # 영문이 시작할 수 있는 자리를 몇 곳까지 보나 — 대문자 이름이 수천 개 이어진 줄에서 제곱으로 느려지지 않게
LENGTH_BASE, LENGTH_RATE = 2.5, 1.75  # 국문 n자의 영문은 약 2.5 + 1.75n자(빈칸 뺌) — 사람이 옮긴 화면 문구 1,835쌍에서 쟀다
_LENGTH_RANGE = (0.3, 3.5)  # 그 기대 길이의 몇 배까지 번역으로 보나 — 짧은 제목("책임 (Responsibilities)" 2.7배)까지 들어온다

HANGUL_RE = re.compile(r"[가-힣ㄱ-ㆎ]")
_WORD_RE = re.compile(r"(?<![A-Za-z])(?!(?:bar|rpm|mins?|max|psig?|ppm|ppb|mol|hrs|secs?)(?![A-Za-z]))(?:[A-Z][a-z]{2,}|[a-z]{3,})(?![A-Za-z])")  # 보통 꼴의 영어 낱말 — SOP · pH · 단위는 아니다
_LATIN_TOKEN_RE = re.compile(r"(?<!\S)[A-Za-z]\S*")
_UNIT_BEFORE_RE = re.compile(r"\d\s$")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_SENTENCE_BREAK_RE = re.compile(r"[.!?。…][\"'”’)\]]*(?=\s)")
_PARTICLE_RE = re.compile(r"[가-힣](?:은|는|을|를|의|에|에서|으로|와|과|및|또는|등)$")  # 이 말로 끝난 국문은 뒤의 영문 이름까지가 한 구절이다("제조사의 User Manual")
_SEPARATORS = frozenset("/|()（）")  # 가르며 빠져도 되는 글자
Spans = tuple[tuple[int, int], ...]
Lines = tuple[tuple[Piece, ...], ...]


@dataclass(frozen=True)
class SplitLine:
    ko: list[Piece]
    en: list[Piece]
    is_sure: bool  # 꼴만으로 번역 짝이 확실하다 — 아니면 문서 · 표의 다른 줄도 같은 꼴일 때만 쓴다


def count_letters(text: str) -> int:
    """빈칸을 뺀 글자 수."""
    return len("".join(text.split()))


def count_words(text: str) -> int:
    return sum(1 for _ in _WORD_RE.finditer(text))


def count_numbers(text: str) -> Counter[str]:
    return Counter(_NUMBER_RE.findall(text))


def split_line(pieces: Sequence[Piece]) -> SplitLine | None:
    """줄 하나를 (국문, 영문)으로 — 두 언어가 아니면 None. 글 앞의 아이콘은 두 쪽에 다 둔다."""
    text = read_plain(pieces)
    found = _find_parts(text)
    if found is None:
        return None
    ko, en, is_sure = found
    out = SplitLine(_cut_pieces(pieces, ko), _cut_pieces(pieces, en), is_sure)
    lost = Counter("".join(text.split())) - Counter("".join((read_plain(out.ko) + read_plain(out.en)).split()))
    return out if lost.keys() <= _SEPARATORS else None


def _find_parts(text: str) -> tuple[Spans, Spans, bool] | None:
    """(국문 자리들, 영문 자리들, 확실한가) — 표시로 가른 것(빗금 · 괄호) → 문장 단위 → 그냥 이어 쓴 것 차례로 본다."""
    if HANGUL_RE.search(text) is None or _WORD_RE.search(text) is None:
        return None
    return _find_marked(text) or _find_sentences(text) or _find_joined(text)


def _find_marked(text: str) -> tuple[Spans, Spans, bool] | None:
    first, last = _find_hangul_ends(text)
    cuts: list[tuple[int, int, int]] = []  # (앞글의 끝, 뒷글의 시작, 뒷글의 끝)
    after = next((at for at in range(last + 1, len(text)) if text[at] in "/|"), None)
    before = next((at for at in range(first - 1, -1, -1) if text[at] in "/|"), None)
    cuts.extend((at, at + 1, len(text)) for at in (after, before) if at is not None)
    if (opened := _find_last_bracket(text)) is not None:
        cuts.append((opened[0], opened[0] + 1, opened[1]))
    for end, start, stop in cuts:
        left, right = text[:end], text[start:stop]
        if end > last and _WORD_RE.search(text, last + 1, end) is None and _is_alike(left, right):
            return ((0, end),), ((start, stop),), True
        if start <= first and _WORD_RE.search(text, start, first) is None and _is_alike(right, left):
            return ((start, stop),), ((0, end),), True
    return None


def _find_hangul_ends(text: str) -> tuple[int, int]:
    spots = [found.start() for found in HANGUL_RE.finditer(text)]
    return spots[0], spots[-1]


def _find_last_bracket(text: str) -> tuple[int, int] | None:
    """글 끝까지 가는 괄호의 (여는 자리, 닫는 자리) — "목적 (Purpose)". 괄호 뒤에 글이 더 있으면 낱말 풀이라 가르지 않는다."""
    close = len(text.rstrip(" .:")) - 1
    if close < 0 or text[close] not in ")）":
        return None
    depth = 0
    for at in range(close, -1, -1):
        depth += (text[at] in ")）") - (text[at] in "(（")
        if depth == 0:
            return (at, close) if at else None
    return None


def _find_sentences(text: str) -> tuple[Spans, Spans, bool] | None:
    """문장마다 한 언어인 글 — 국문 문장들 뒤에 영문 문장들이거나, 한 문장씩 번갈아."""
    ends = [found.end() for found in _SENTENCE_BREAK_RE.finditer(text)]
    runs: list[tuple[bool, int, int]] = []  # (국문인가, 시작, 끝) — 같은 언어가 이어지면 한 덩이
    for start, end in zip([0, *ends], [*ends, len(text)], strict=True):
        is_ko = HANGUL_RE.search(text, start, end) is not None
        if not is_ko and _WORD_RE.search(text, start, end) is None or runs and runs[-1][0] == is_ko:
            if runs:  # 숫자 · 기호뿐인 토막은 앞 문장의 것이다
                runs[-1] = (runs[-1][0], runs[-1][1], end)
            continue
        runs.append((is_ko, start, end))
    if len(runs) < 2 or len(runs) % 2:
        return None
    ko, en = (tuple((start, end) for flag, start, end in runs if flag is is_ko) for is_ko in (True, False))
    ko_text, en_text = (" ".join(text[start:end] for start, end in spans) for spans in (ko, en))
    is_long = count_words(en_text) >= MIN_SENTENCE_WORDS and len(HANGUL_RE.findall(ko_text)) >= MIN_SENTENCE_HANGUL
    return (ko, en, True) if is_long and _is_alike(ko_text, en_text) else None


def _find_joined(text: str) -> tuple[Spans, Spans, bool] | None:
    """가름표 없이 이어 쓴 두 글 — "로터 Rotor" · "표시가 0인 상태 The display shows 0"."""
    first, last = _find_hangul_ends(text)
    tail = text[last + 1 :]
    if _WORD_RE.search(tail) is not None and not tail.lstrip().startswith(":"):  # "사용 장비: Instrument X"는 이름표와 값이다
        starts: list[int] = []
        for found in _LATIN_TOKEN_RE.finditer(text, last + 1):
            is_word = _WORD_RE.search(found.group()) is not None
            if is_word or not _UNIT_BEFORE_RE.search(text, max(found.start() - 2, 0), found.start()):  # "시료 5 mL Sample 5 mL"의 mL은 국문의 단위다
                starts.append(found.start())
            if is_word:
                break
        cut = next((at for at in starts[:MAX_STARTS] if count_numbers(text[:at]) == count_numbers(text[at:])), starts[0] if starts else None)
        if cut is not None and not _PARTICLE_RE.search(text[: last + 1]) and _is_alike(text[:cut], text[cut:]):
            is_sure = is_sentence(text[:cut].strip()) and count_words(text[cut:]) >= MIN_SENTENCE_WORDS
            return ((0, cut),), ((cut, len(text)),), is_sure
    head = text[:first]
    if head.endswith(" ") and all(_WORD_RE.fullmatch(word) for word in head.split()) and not is_sentence(text) and _is_alike(text[first:], head):
        return ((first, len(text)),), ((0, first),), False
    return None


def _is_alike(ko: str, en: str) -> bool:
    """서로의 번역일 수 있나 — 영문에 보통 낱말이 있고, 수와 영어 이름이 어긋나지 않고, 길이가 크게 다르지 않다."""
    if HANGUL_RE.search(ko) is None or HANGUL_RE.search(en) is not None or _WORD_RE.search(en) is None:
        return False
    ko_numbers, en_numbers = count_numbers(ko), count_numbers(en)
    if en_numbers - ko_numbers or ko_numbers - en_numbers and count_words(en) < MIN_SENTENCE_WORDS:  # "2회"는 "twice"로 옮기지만 "24시간/day"는 번역이 아니다
        return False
    if is_sentence(ko.strip()) and len(ko.split()) > len(en.split()) == 1:  # "노즐을 점검한다 (daily)" — 문장을 한 낱말로 옮기지 않는다
        return False
    names, words = ({word.casefold() for word in _WORD_RE.findall(text)} for text in (ko, en))
    if len(names & words) * 2 < len(names):  # 국문에 쓴 영어 이름은 영문에도 있다
        return False
    ratio = count_letters(en) / (LENGTH_BASE + LENGTH_RATE * count_letters(ko))
    return _LENGTH_RANGE[0] <= ratio <= _LENGTH_RANGE[1]


def _cut_pieces(pieces: Sequence[Piece], spans: Spans) -> list[Piece]:
    out: list[Piece] = []
    for index, (start, end) in enumerate(spans):
        at = 0
        if out:
            out.append(Piece("text", " "))
        for piece in pieces:
            size = len(piece.text)
            if piece.kind != "text":
                if index == 0 and at == 0 or 0 < at and start <= at < end:
                    out.append(piece)
                continue
            left, right = max(start - at, 0), min(end - at, size)
            if left < right:
                out.append(replace(piece, text=piece.text[left:right]))
            at += size
    return tidy_pieces(out)


# --- 표 ---


def split_table(table: TableText) -> tuple[TableText, TableText] | None:
    """칸마다 두 언어인 표 → 모양이 같은 (국문 표, 영문 표). 한 언어뿐인 칸(수 · 이름)은 두 표에 그대로 — 한글 칸의 대부분이 두 언어일 때만 가른다."""
    halves = [[_split_cell(cell) for cell in row] for row in table.rows]
    with_hangul = sum(HANGUL_RE.search(" ".join(map(read_plain, cell.lines))) is not None for row in table.rows for cell in row)
    both = [half for row in halves for half in row if half is not None]
    if not both or len(both) < TABLE_SHARE * with_hangul or len(both) < MIN_GUESSED_CELLS and not all(is_sure for _, _, is_sure in both):
        return None

    def build(side: int) -> TableText:
        rows = tuple(
            tuple(cell if half is None else replace(cell, lines=half[side]) for cell, half in zip(row, half_row, strict=True))
            for row, half_row in zip(table.rows, halves, strict=True)
        )
        return replace(table, rows=rows)

    return build(0), build(1)


def _split_cell(cell: CellText) -> tuple[Lines, Lines, bool] | None:
    """칸 하나의 (국문 줄들, 영문 줄들, 확실한가) — 줄마다 한 언어이거나, 한 줄에 둘이다. 숫자 · 그림뿐인 줄은 두 쪽에."""
    ko: list[tuple[Piece, ...]] = []
    en: list[tuple[Piece, ...]] = []
    counts: Counter[str] = Counter()
    has_guess = False
    for line in cell.lines:
        text = read_plain(line)
        parts = split_line(line)
        if parts is not None:
            ko.append(tuple(parts.ko))
            en.append(tuple(parts.en))
            counts.update(("ko", "en", "both"))
            has_guess = has_guess or not parts.is_sure
        elif HANGUL_RE.search(text) is not None:
            ko.append(line)
            counts["ko"] += 1
        elif _WORD_RE.search(text) is not None:
            en.append(line)
            counts["en"] += 1
        else:
            ko.append(line)
            en.append(line)
    if not counts["ko"] or counts["ko"] != counts["en"]:
        return None
    ko_text, en_text = (" ".join(map(read_plain, side)) for side in (ko, en))
    if not _is_alike(ko_text, en_text):
        return None
    has_guess = has_guess or counts["both"] < counts["ko"] and count_words(en_text) < MIN_SENTENCE_WORDS  # "제조사" 아래 줄의 "Eppendorf"는 값일 수 있다
    return tuple(ko), tuple(en), not has_guess
