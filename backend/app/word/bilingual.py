"""한 줄 · 한 칸에 든 두 언어 — "목적 / Purpose" · "밸브를 닫는다. Close the valve." · "로터 Rotor"를 국문과 영문으로 가른다(D58).

이름 · 단위가 낀 한국어 줄("START 단추" · "세척제 (Ethanol)")을 잘못 가르면 값이 국문 원문에서 빠지고 영문에만 남는데, 뒤의 어느 검사도 그것을 모른다. 그래서
가른 두 글을 이으면 원래 글이어야 하고(빠지는 것은 사이의 가름표뿐), 괄호 속이 이름일 수 있으면 바깥 글은 괄호째 그대로 두며, 번역이 확실하지 않은 꼴은
is_sure를 끈다 — 쓰는 쪽(languages.py)이 문서 전체의 꼴을 보고 쓸지 정하고, 썼으면 그 조항을 사람에게 보인다.
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.word.blocks import CellText, TableText
from app.word.clauses import is_sentence
from app.word.glossary import get_section
from app.word.text import DOC_NO_LINE_RE, Piece, detect_lang, read_plain, tidy_pieces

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
_TERM_RE = re.compile(r"[A-Za-z0-9]+(?:[.,]\d+)*")
_UNIT_BEFORE_RE = re.compile(r"\d\s$")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_SENTENCE_BREAK_RE = re.compile(r"[.!?。…][\"'”’)\]]*(?:\s*[(（][^()（）]*[)）])?(?=\s)")  # 문장 뒤 괄호의 이름("필터를 끼운다. (Kleenpak)")은 그 문장의 것이다
_PARTICLE_RE = re.compile(  # 이 말로 끝난 국문은 뒤의 영문 이름까지가 한 구절이다("제조사의 User Manual") — "정의 Definitions" · "결과 Results"는 이름씨다
    r"[가-힣](?:은|는|을|를|에|에서|으로|와|및|또는|등|(?<!(?<!\S)[정주회동합유])의|(?<!(?<!\S)[결효통초경성부])과)$"
)
_CAPTION_RE = re.compile(r"\s*[<\[(]?\s*(?:그림|사진|표|Figure|Fig|Photo|Table)\s*[.\-]?\s*(\d+(?:[.\-]\d+)*)", re.IGNORECASE)
_SEPARATORS = frozenset("/|()（）")  # 가르며 빠져도 되는 글자
_CLOSERS = {")": "(", "）": "（", "]": "[", "”": "“", "’": "‘", "」": "「"}
Spans = tuple[tuple[int, int], ...]
Lines = tuple[tuple[Piece, ...], ...]


@dataclass(frozen=True)
class SplitLine:
    ko: list[Piece]
    en: list[Piece]
    is_sure: bool = True  # 꼴만으로 번역 짝이 확실하다 — 아니면 문서 · 표의 다른 줄도 같은 꼴일 때만 쓰고, 쓴 자리를 사람이 본다
    is_ko_first: bool = True
    keeps_all: bool = False  # 괄호 속이 번역이 아니라 이름 · 값일 수 있어("세척제 (Ethanol)") 바깥 글은 괄호째 그대로다


@dataclass(frozen=True)
class _Parts:
    """줄 안의 자리 — 조각을 자르기 전."""

    ko: Spans
    en: Spans
    is_sure: bool = True
    keeps_all: bool = False


def count_letters(text: str) -> int:
    """빈칸을 뺀 글자 수."""
    return len("".join(text.split()))


def count_words(text: str) -> int:
    return sum(1 for _ in _WORD_RE.finditer(text))


def count_numbers(text: str) -> Counter[str]:
    return Counter(_NUMBER_RE.findall(text))


def split_line(pieces: Sequence[Piece]) -> SplitLine | None:
    """줄 하나를 (국문, 영문)으로 — 두 언어가 아니면 None. 한쪽 글 속에 있지 않은 아이콘(줄 앞 · 줄 끝 · 두 글 사이)은 두 쪽에 다 둔다."""
    text = read_plain(pieces)
    found = _find_parts(text)
    if found is None:
        return None
    ko, en = _cut_pieces(pieces, text, found.ko, found.en), _cut_pieces(pieces, text, found.en, found.ko)
    lost = Counter("".join(text.split())) - Counter("".join((read_plain(ko) + read_plain(en)).split()))
    if not lost.keys() <= _SEPARATORS:
        return None
    return SplitLine(ko, en, found.is_sure, is_ko_first=found.ko[-1] < found.en[-1] or found.keeps_all and found.ko[0][0] == 0, keeps_all=found.keeps_all)


def _find_parts(text: str) -> _Parts | None:
    """두 언어의 자리 — 줄 앞에 하나뿐인 문서 번호("SOP-QA-0004 기록 관리 / Record management")는 두 언어가 함께 쓴다."""
    found = _find_spans(text)
    lead = DOC_NO_LINE_RE.match(text) if found is None else None
    rest = _find_spans(text[lead.end() :]) if lead is not None else None
    if lead is None or rest is None:
        return found
    ko, en = (((0, lead.end()), *((start + lead.end(), end + lead.end()) for start, end in spans)) for spans in (rest.ko, rest.en))
    return replace(rest, ko=ko, en=en)


def _find_spans(text: str) -> _Parts | None:
    """표시로 가른 것(빗금 · 괄호) → 문장 단위 → 그냥 이어 쓴 것 차례로 본다."""
    if HANGUL_RE.search(text) is None or _WORD_RE.search(text) is None:
        return None
    return _find_marked(text) or _find_sentences(text) or _find_joined(text)


def _find_marked(text: str) -> _Parts | None:
    first, last = _find_hangul_ends(text)
    is_open = _list_open_places(text)
    after = next((at for at in range(last + 1, len(text)) if text[at] in "/|" and not is_open[at]), None)
    before = next((at for at in range(first - 1, -1, -1) if text[at] in "/|" and not is_open[at]), None)
    cuts = [(at, at + 1, len(text)) for at in (after, before) if at is not None]  # (앞글의 끝, 뒷글의 시작, 뒷글의 끝)
    if (opened := _find_last_bracket(text)) is not None:
        cuts.append((opened[0], opened[0] + 1, opened[1]))
    for end, start, stop in cuts:
        left, right = text[:end], text[start:stop]
        is_ko_first = end > last and _repeats(text[last + 1 : end], right)
        if not is_ko_first and not (start <= first and _repeats(text[start:first], left)):
            continue
        ko, en = (left, right) if is_ko_first else (right, left)
        is_marked = text[end] in "/|"
        if not _is_alike(ko, en) or not is_marked and is_sentence(ko.strip()) != is_sentence(en.strip()):  # "로터를 끼운다 (Fixed angle)" — 문장 뒤의 이름이다
            continue
        outer: Spans = ((0, end),)
        is_sure = is_marked or _is_translation(ko, en)
        if not is_sure:
            outer = ((0, len(text)),)
        return _Parts(outer, ((start, stop),), is_sure, not is_sure) if is_ko_first else _Parts(((start, stop),), outer, is_sure, not is_sure)
    return None


def _is_translation(ko: str, en: str) -> bool:
    """괄호 속이 이름이나 값이 아니라 번역임이 확실한가 — 둘 다 문장이거나, 같은 번호의 캡션이거나, 흔한 장 이름이다."""
    if is_sentence(ko.strip()) and is_sentence(en.strip()) and count_words(en) >= MIN_SENTENCE_WORDS:
        return True
    captions = [found.group(1) for text in (ko, en) if (found := _CAPTION_RE.match(text))]
    return len(captions) == 2 and captions[0] == captions[1] or _is_same_section(ko, en)


def _is_same_section(ko: str, en: str) -> bool:
    return get_section(ko) == get_section(en) != 0


def _repeats(own: str, other: str) -> bool:
    """국문에 딸린 이름 · 값("탱크 세척 (Buffer Tank)"의 Buffer Tank)이 모두 다른 쪽 글에도 있나."""
    return _count_terms(own) <= _count_terms(other)


def _count_terms(text: str) -> Counter[str]:
    return Counter(term.casefold() for term in _TERM_RE.findall(text))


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


def _find_sentences(text: str) -> _Parts | None:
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
    return _Parts(ko, en) if is_long and _is_alike(ko_text, en_text) else None


def _find_joined(text: str) -> _Parts | None:
    """가름표 없이 이어 쓴 두 글 — "로터 Rotor" · "표시가 0인 상태 The display shows 0"."""
    first, last = _find_hangul_ends(text)
    tail = text[last + 1 :]
    if _WORD_RE.search(tail) is not None and not tail.lstrip().startswith(":"):  # "사용 장비: Instrument X"는 이름표와 값이다
        cut = _find_english_start(text, last + 1)
        if cut is not None and (not _PARTICLE_RE.search(text[: last + 1]) or _is_phrase(text[cut:])) and _is_alike(text[:cut], text[cut:]):
            is_sure = is_sentence(text[:cut].strip()) and count_words(text[cut:]) >= MIN_SENTENCE_WORDS or _is_translation(text[:cut], text[cut:])
            return _Parts(((0, cut),), ((cut, len(text)),), is_sure)
    head = text[:first]
    if head.endswith(" ") and all(_WORD_RE.fullmatch(word) for word in head.split()) and not is_sentence(text) and _is_alike(text[first:], head):
        return _Parts(((first, len(text)),), ((0, first),), _is_same_section(text[first:], head))
    return None


def _is_phrase(en: str) -> bool:
    """이름이 아니라 풀어 쓴 영문인가 — "The subject matter expert shall:"처럼 소문자 낱말이 이어진다. "User Manual"은 이름이다."""
    words = _WORD_RE.findall(en)
    return len(words) >= MIN_SENTENCE_WORDS and sum(word.islower() for word in words) >= 2


def _find_english_start(text: str, begin: int) -> int | None:
    """국문 뒤에 이어 쓴 영문이 시작하는 자리 — 국문에 딸린 이름 · 값("시료 A, B Sample A, B" · "보관 (Cold Room) Storage (Cold Room)")은 영문에도 있으므로, 그런 것까지
    국문에 넣는 가장 뒤의 자리다. 괄호 · 따옴표 안에서는 자르지 않는다."""
    is_open = _list_open_places(text)
    starts: list[int] = []
    for found in _LATIN_TOKEN_RE.finditer(text, begin):
        at = found.start()
        is_unit = _UNIT_BEFORE_RE.search(text, max(at - 2, 0), at) is not None and _WORD_RE.search(found.group()) is None
        if not is_open[at] and not is_unit:  # "시료 5 mL Sample 5 mL"의 mL은 국문의 단위다
            starts.append(at)
            if len(starts) == MAX_STARTS:
                break
    return next((at for at in reversed(starts) if _WORD_RE.search(text, at) and _repeats(text[begin:at], text[at:])), starts[0] if starts else None)


def _list_open_places(text: str) -> list[bool]:
    """자리마다 그 앞에 닫히지 않은 괄호나 따옴표가 있는지."""
    opened: Counter[str] = Counter()
    out: list[bool] = []
    for char in text:
        out.append(opened.total() > 0)
        if char == '"':
            opened[char] ^= 1
        elif char in _CLOSERS.values():
            opened[char] += 1
        elif char in _CLOSERS and opened[_CLOSERS[char]]:
            opened[_CLOSERS[char]] -= 1
    return out


def _is_alike(ko: str, en: str) -> bool:
    """서로의 번역일 수 있나 — 영문에 보통 낱말이 있고, 수와 영어 이름이 어긋나지 않고, 길이가 크게 다르지 않다."""
    if HANGUL_RE.search(ko) is None or HANGUL_RE.search(en) is not None or _WORD_RE.search(en) is None:
        return False
    if _is_same_section(ko, en):  # "적용 범위 (Scope) / Scope"
        return True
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


def _cut_pieces(pieces: Sequence[Piece], text: str, spans: Spans, others: Spans) -> list[Piece]:
    """spans의 글 — 아이콘 · 그림은 다른 쪽 글(others) 속에 있지 않으면 넣는다."""
    out: list[Piece] = []
    at, index, last = 0, 0, 0
    for piece in pieces:
        if piece.kind != "text":
            if _is_within(text, at, spans) or not _is_within(text, at, others):
                if out and out[-1].kind == "text" and not out[-1].text.endswith(" ") and text[at - 1 : at] == " ":
                    out.append(Piece("text", " "))
                out.append(piece)
            continue
        end = at + len(piece.text)
        while index < len(spans) and spans[index][1] <= at:
            index += 1
        for number in range(index, len(spans)):
            left, right = max(spans[number][0], at), min(spans[number][1], end)
            if left >= end:
                break
            if left < right:
                if number != last:  # 떨어져 있던 두 문장이 붙지 않게
                    out.append(Piece("text", " "))
                    last = number
                out.append(replace(piece, text=text[left:right]))
        at = end
    return tidy_pieces(out)


def _is_within(text: str, at: int, spans: Spans) -> bool:
    """그 자리가 한 글의 앞뒤 낱말 사이인가."""
    return any(start < at < end and bool(text[start:at].strip()) and bool(text[at:end].strip()) for start, end in spans)


# --- 표 ---


@dataclass(frozen=True)
class _CellHalves:
    ko: Lines
    en: Lines
    is_sure: bool
    is_ko_first: bool
    is_evidence: bool  # 칸마다 두 언어로 쓴 표라는 근거가 되나 — 괄호 속 이름뿐인 칸("용매 (Ethanol)")은 한 언어 표에도 흔하다


def split_table(table: TableText) -> tuple[TableText, TableText, bool] | None:
    """칸마다 두 언어인 표 → 모양이 같은 (국문 표, 영문 표, 확실한가). 한 언어뿐인 칸(수 · 이름)은 두 표에 그대로 — 한글 칸의 대부분이 두 언어일 때만 가른다."""
    halves = [[_split_cell(cell) for cell in row] for row in table.rows]
    with_hangul = sum(HANGUL_RE.search(" ".join(map(read_plain, cell.lines))) is not None for row in table.rows for cell in row)
    both = [half for row in halves for half in row if half is not None and half.is_evidence]
    if not both or len(both) < TABLE_SHARE * with_hangul or len(both) < MIN_GUESSED_CELLS and not all(half.is_sure for half in both):
        return None
    is_ko_first = sum(half.is_ko_first for half in both) * 2 >= len(both)
    kept = [[half if half is not None and (half.is_sure or half.is_ko_first is is_ko_first) else None for half in row] for row in halves]  # "Filter 교체"는 차례가 반대다 — 한 언어 칸

    def build(side: str) -> TableText:
        rows = tuple(
            tuple(cell if half is None else replace(cell, lines=getattr(half, side)) for cell, half in zip(row, half_row, strict=True))
            for row, half_row in zip(table.rows, kept, strict=True)
        )
        return replace(table, rows=rows)

    return build("ko"), build("en"), all(half.is_sure for row in kept for half in row if half is not None)


def _split_cell(cell: CellText) -> _CellHalves | None:
    """칸 하나를 가른 것 — 줄마다 한 언어이거나, 한 줄에 둘이다. 숫자 · 그림뿐인 줄은 두 쪽에."""
    ko: list[tuple[Piece, ...]] = []
    en: list[tuple[Piece, ...]] = []
    counts: Counter[str] = Counter()
    splits: list[SplitLine] = []
    for line in cell.lines:
        text = read_plain(line)
        parts = split_line(line)
        if parts is not None:
            ko.append(tuple(parts.ko))
            en.append(tuple(parts.en))
            splits.append(parts)
        elif HANGUL_RE.search(text) is not None:
            ko.append(line)
            counts["ko"] += 1
        elif _WORD_RE.search(text) is not None:
            en.append(line)
            counts["en"] += 1
        else:
            ko.append(line)
            en.append(line)
    if not splits and not counts["ko"] or counts["ko"] != counts["en"]:
        return None
    ko_text, en_text = (" ".join(map(read_plain, side)) for side in (ko, en))
    if not _is_alike(ko_text, en_text):
        return None
    is_name = counts["ko"] > 0 and count_words(en_text) < MIN_SENTENCE_WORDS  # "제조사" 아래 줄의 "Eppendorf"는 값일 수 있다 — 국문 칸은 통째로 둔다
    is_ko_first = splits[0].is_ko_first if splits else detect_lang(read_plain(cell.lines[0])) == "ko"
    is_sure = not is_name and all(parts.is_sure for parts in splits)
    return _CellHalves(cell.lines if is_name else tuple(ko), tuple(en), is_sure, is_ko_first, is_evidence=counts["ko"] > 0 or not all(parts.keeps_all for parts in splits))
