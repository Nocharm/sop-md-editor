"""단위 읽기 — 블록 글의 "수 + 붙은 단위"를 읽어 같은 수에 붙은 단위가 두 언어에서 다른지 본다(D82 pair_units).
순수 — stdlib만. 단위 묶음 · 한글 단위 이음말 · 범위로 퍼지는 단위는 sop-archivist v1 `sop/checks.py`(2026-12-22 읽음)의 단위 부분을 옮겼다 — 숫자 · 부정 견주기는 가져오지 않았다(숫자는 numbers.py, 부정은 헛경고가 많아 규칙으로 쓰지 않는다)."""

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import NamedTuple

UNIT_CACHE_SIZE = 8192  # 블록 글 → 읽은 단위 — 타자마다 안 바뀐 블록을 다시 읽지 않는다(20만 자 두 언어에서 첫 검사 150 ms → 그 뒤 몇 ms). 올리면 기억이 늘고 내리면 큰 문서에서 다시 읽는다
MAX_CACHED_CHARS = 400  # 이보다 긴 블록 글(큰 표)은 캐시에 두지 않는다 — 값(수마다 꾸러미)이 글보다 커서, 고칠 때마다 쌓이면 수백 MB가 된다
MAX_SHOWN_UNITS = 5  # 문구에 쪽마다 보이는 "수 단위" 개수 — 넘으면 "…"를 붙인다(pair_numbers와 같게)
EMPTY_VALUE = "—"  # 보일 것이 없을 때 — 문구가 비지 않게(check.py와 같은 글자)
INVISIBLE_CHARS = "".join(chr(code) for code in (0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF))

UnitGroups = Mapping[str, Counter[str]]  # 수 → 그 수에 붙은 단위 꾸러미(단위가 하나도 없는 수는 없다)

# 같은 뜻 단위 묶음 — 키는 문구에 보이는 표준 표기, 값은 같은 뜻 철자. 철자는 NFKC로 접힌 글자와 맞춘다(℃ → °C, ㎖ → ml, µ → μ).
# 영어 낱말(minutes · hours · seconds)과 한글(분 · 시간 · 초)은 같은 묶음. 마이크로 기호(U+00B5)와 그리스 뮤(U+03BC)는 눈으로 구별이 안 돼 이스케이프로 적는다.
_UNIT_GROUPS: dict[str, tuple[str, ...]] = {
    "℃": ("℃", "°C", "ºC", "degrees c", "degree c", "degrees celsius", "degree celsius"),
    "mL": ("mL", "ml", "milliliter", "milliliters", "millilitre", "millilitres"),
    "µL": ("\u00b5L", "uL", "\u03bcL", "ul", "\u03bcl", "microliter", "microliters", "microlitre", "microlitres"),
    "L": ("L", "liter", "liters", "litre", "litres"),
    "rpm": ("rpm",),
    "g": ("g", "gram", "grams", "×g", "× g", "xg", "x g"),  # 원심력(3,000 × g)은 "3,000 g"로도 적는다 — 무게와 갈라 보면 헛경고가 된다
    "mg": ("mg", "milligram", "milligrams"),
    "µg": ("\u00b5g", "ug", "\u03bcg", "microgram", "micrograms"),
    "ng": ("ng", "nanogram", "nanograms"),
    "kg": ("kg", "kilogram", "kilograms"),
    "min": ("min", "mins", "minute", "minutes", "분"),
    "h": ("h", "hr", "hrs", "hour", "hours", "시간"),
    "sec": ("sec", "secs", "second", "seconds", "s", "초"),
    "day": ("day", "days", "일"),
    "week": ("week", "weeks", "주"),
    "%": ("%", "percent"),
    "bar": ("bar", "bars"),
    "psi": ("psi", "psig"),
    "kPa": ("kPa", "kilopascal", "kilopascals"),
    "MPa": ("MPa", "megapascal", "megapascals"),
    "mM": ("mM",),
    "µM": ("\u00b5M", "uM", "\u03bcM"),
    "nM": ("nM",),
}
# 한글 단위(분 · 시간 · 초 · 일 · 주) 뒤에는 끝 · 한글 아닌 글자 · 아래 이음말만 온다 — 그 밖의 한글이 이어지면 다른 낱말이다
# ("5.2 일반 사항"의 일, "6.1 분석"의 분, "10 mL 초과"의 초). "의"는 앞이 주가 아닐 때만 — "7.1 주의 사항"의 주를 단위로 읽지 않게.
# "과"는 앞이 초가 아닐 때만 — "5분과 10분"은 단위지만 "10초과"는 넘는다는 낱말이다.
_HANGUL_CHARS = "\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3"  # 자모 · 호환 자모 · 완성형 음절
_HANGUL_RE = re.compile(f"[{_HANGUL_CHARS}]")
_HANGUL_UNIT_CONTINUATIONS = (
    "간", "동안", "이내", "이상", "이하", "미만", "후", "전", "마다", "씩", "에", "에서",
    "을", "를", "이", "가", "은", "는", "로", "으로", "까지", "부터", "정도", "째",
    "내", "당", "경", "와", "(?<!초)과", "보다", "만", "쯤", "도", "(?<!주)의", "인", "일", "임", "뒤", "안", "더", "여", "짜리", "초과",
)
_HANGUL_UNIT_END = f"(?=$|[^{_HANGUL_CHARS}]|{'|'.join(_HANGUL_UNIT_CONTINUATIONS)})"
# 부호 · 앞점 소수가 붙는 자리 — 앞이 이 글자(또는 글 처음)일 때만 "-20"의 -가 부호다. 숫자 사이 하이픈("2-8")은 범위, 글자 뒤 하이픈("Step-2")은 이름이다.
_SIGN_CONTEXT = r"\s(\[{~∼〜≈≤≥<>=:;,/^"
_THOUSANDS_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", re.ASCII)  # 세 자리 묶음 쉼표만 지운다 — "1,5"는 그대로
_INVISIBLE_TABLE = {ord(char): None for char in INVISIBLE_CHARS}
_DASH_TABLE = {ord(char): "-" for char in "‐‑‒–−"}  # 하이픈 · en dash · 마이너스를 하나로 — 부호와 범위 판정이 같은 글자를 보게
_SUPERSCRIPT_RUN_RE = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+")
_SUPERSCRIPT_TABLE = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_FOLD_PIECE_RE = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+|.[\u0300-\u036f\u1160-\u11ff]*", re.DOTALL)  # 따로 접어도 되는 조각 — 지수 한 줄, 글자와 거기 붙는 부호 · 풀린 자모
_UNIT_GAP_CHARS = " \t\n\r\f\v-‐‑‒–−\u00a0\u202f"  # 수와 단위 사이("15-mL")
# 범위 "2-8 ℃" · "4 to 8 °C", 택일 "5 or 10 mL", 늘어놓기 "1, 2 and 5 mL", 허용 오차 "37 ± 2 °C"의 앞 수는 뒤 수의 단위를 함께 쓴다
MAX_RANGE_GAP = 32  # 두 수 사이가 이보다 멀면 범위로 보지 않는다 — 긴 공백에서 정규식이 되돌지 않게
_RANGE_GAP_RE = re.compile(r"\s*(?:[-~∼〜±]|,(?:\s*(?i:to|and|or))?|(?i:to|and|or)|내지|또는|혹은|및)\s*", re.ASCII)


def _is_caseless(spelling: str) -> bool:
    """rpm · PSI · Min처럼 대문자로도 쓰는 영어 낱말 철자. L · g · h · mL · kPa · MPa는 대소문자가 뜻을 가른다(G 게이지, mPa)."""
    core = spelling.replace(" ", "")
    return core.isascii() and core.isalpha() and core.islower() and (len(core) >= 3 or core == "hr")


def _build_unit_lookup() -> dict[str, str]:
    """NFKC로 접은 철자 → 표준 표기. 대소문자를 가리지 않는 철자는 소문자 키로 둔다."""
    lookup: dict[str, str] = {}
    for label, spellings in _UNIT_GROUPS.items():
        for spelling in spellings:
            key = unicodedata.normalize("NFKC", spelling)
            lookup[key.lower() if _is_caseless(spelling) else key] = label
    return lookup


def _build_unit_matchers() -> dict[str, re.Pattern[str]]:
    """첫 글자 → 그 글자로 시작하는 단위 철자 정규식 — 긴 철자가 먼저, 라틴 철자 뒤에 라틴 글자가 이어지면 다른 낱말이고 한글 철자는 뒤 글자를 가린다.
    첫 글자로 미리 나누는 까닭: 수마다 백 가지 철자를 차례로 대 보면 20만 자에서 짝 검사가 타자마다 80 ms가 됐다."""
    entries = {
        unicodedata.normalize("NFKC", spelling): _is_caseless(spelling)
        for spellings in _UNIT_GROUPS.values()
        for spelling in spellings
    }
    groups: dict[str, list[str]] = {}
    for key in sorted(entries, key=lambda found: (-len(found), found)):
        body = re.escape(key)
        if entries[key]:
            body = f"(?i:{body})"
        if key[-1].isascii() and key[-1].isalpha():
            body += "(?![A-Za-z])"
        elif _HANGUL_RE.match(key[-1]):
            body += _HANGUL_UNIT_END
        starts = {key[0], key[0].lower(), key[0].upper()} if entries[key] else {key[0]}
        for start in starts:
            groups.setdefault(start, []).append(body)
    return {start: re.compile("|".join(bodies), re.ASCII) for start, bodies in groups.items()}


_UNIT_LOOKUP = _build_unit_lookup()
_UNIT_ORDER = {label: index for index, label in enumerate(_UNIT_GROUPS)}
_UNIT_MATCHERS = _build_unit_matchers()
# 수 한 덩이. 부호는 앞이 _SIGN_CONTEXT일 때만. 그 바로 뒤(공백 또는 하이픈 하나: "15-mL tube", "5-minute")의 단위는 _find_unit이 읽는다.
_NUMBER_RE = re.compile(
    "(?P<num>(?:(?<![^" + _SIGN_CONTEXT + "])-)?"
    r"(?:\d+(?:[.,]\d+)*|(?<![^" + _SIGN_CONTEXT + r"\-])\.\d+))",
    re.ASCII,
)
_GAP_RE = re.compile(r"-|\s*", re.ASCII)


def _fold_text(text: str) -> str:
    """호환 글자(전각 숫자 · ㎖ · ℃)와 보이지 않는 글자 · 대시 종류를 접는다. 위 첨자 지수는 NFKC가 숫자로 뭉개기 전에 ^로 바꾼다."""
    if text.isascii():  # 접을 글자가 모두 ASCII 밖이다
        return text
    marked = _SUPERSCRIPT_RUN_RE.sub(lambda found: "^" + found.group().translate(_SUPERSCRIPT_TABLE), text)
    return unicodedata.normalize("NFKC", marked).translate(_INVISIBLE_TABLE).translate(_DASH_TABLE)


def _normalize_number(token: str) -> str:
    sign, body = ("-", token[1:]) if token.startswith("-") else ("", token)
    if body.startswith("."):
        body = "0" + body
    elif _THOUSANDS_RE.fullmatch(body):
        body = body.replace(",", "")
    return sign + body


def read_unit_values(text: str) -> list[tuple[str, str | None]]:
    """글 차례대로 (수, 바로 붙은 단위 묶음 또는 None) — 단위는 범위 · 택일 · 허용 오차의 앞 수로 퍼진다."""
    tokens, labels = _scan_units(text)
    return [(_normalize_number(token), label) for token, label in zip(tokens, labels, strict=True)]


class UnitSpan(NamedTuple):
    """글에 나온 수 하나와 그 자리, 붙은 단위."""

    value: str  # 견주는 꼴 — read_unit_groups의 열쇠("30.0"도 "30")
    label: str | None  # 단위 묶음(compare_unit_groups가 견주는 것), 단위가 없으면 None
    start: int
    end: int  # 붙은 단위의 끝 — 단위가 없거나 뒤 수에서 퍼진 것이면 수의 끝
    unit: str  # 글에 적힌 단위("분" · "minutes") — 퍼진 것이면 뒤 수의 것


def read_unit_spans(text: str) -> list[UnitSpan]:
    """read_unit_values와 같은 읽기에 자리까지 — 어긋난 값을 칠하고 적힌 단위를 보일 때. 접은 글은 원래 글과 글자 수가 달라(㎖ → ml) 조각마다 온 자리를 적어 두고 되짚는다. 되짚지 못하는
    글이면 빈 목록이다(칠하지 않을 뿐, 견주는 값은 그대로다)."""
    folded, starts, ends = _fold_with_places(text)
    tokens, labels, places = _scan_folded(folded)
    spans: list[UnitSpan] = []
    unit = ""
    for token, label, (start, number_end, unit_end) in reversed(list(zip(tokens, labels, places, strict=True))):
        if unit_end > number_end:
            unit = text[ends[number_end - 1] : ends[unit_end - 1]].strip(_UNIT_GAP_CHARS)
        spans.append(UnitSpan(_format_value(_normalize_number(token)), label, starts[start], ends[unit_end - 1], unit if label is not None else ""))
    return spans[::-1]


def _fold_with_places(text: str) -> tuple[str, Sequence[int], Sequence[int]]:
    """(접은 글, 그 글자마다 온 조각의 처음, 끝) — 조각을 따로 접어 이은 것이 통째로 접은 것과 다르면 빈 글."""
    if text.isascii():
        return text, range(len(text)), range(1, len(text) + 1)
    pieces: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    for found in _FOLD_PIECE_RE.finditer(text):
        piece = _fold_text(found.group())
        pieces.append(piece)
        starts.extend([found.start()] * len(piece))
        ends.extend([found.end()] * len(piece))
    folded = "".join(pieces)
    return (folded, starts, ends) if folded == _fold_text(text) else ("", (), ())


def _scan_units(text: str) -> tuple[list[str], list[str | None]]:
    tokens, labels, _ = _scan_folded(_fold_text(text))
    return tokens, labels


def _scan_folded(folded: str) -> tuple[list[str], list[str | None], list[tuple[int, int, int]]]:
    """(수 덩이, 단위 묶음, 덩이마다 수 시작 · 수 끝 · 단위 끝 — 단위가 없으면 수 끝)."""
    spans: list[tuple[int, int, int]] = []
    tokens: list[str] = []
    labels: list[str | None] = []
    position = 0
    while (found := _NUMBER_RE.search(folded, position)) is not None:
        unit_end, label = _find_unit(folded, found.end())
        tokens.append(found.group("num"))
        labels.append(label)
        spans.append((found.start(), found.end(), unit_end))
        position = unit_end
    for index in range(len(tokens) - 2, -1, -1):  # 뒤에서부터 — "2 - 5 - 8 ℃"처럼 이어진 범위도 단위가 앞으로 퍼진다
        if labels[index] is None and labels[index + 1] is not None:
            start, end, following = spans[index][0], spans[index][2], spans[index + 1][0]
            if folded[start - 1 : start] == "-" and "," in folded[end : min(following, end + MAX_RANGE_GAP)]:  # "2025-03-10, 2-8 ℃" — 날짜의 끝 마디는 늘어놓기의 앞 수가 아니다
                continue
            if following - end <= MAX_RANGE_GAP and _RANGE_GAP_RE.fullmatch(folded, end, following):
                labels[index] = labels[index + 1]
    return tokens, labels, spans


def _find_unit(text: str, start: int) -> tuple[int, str | None]:
    """수 바로 뒤(공백 또는 하이픈 하나)의 단위 — (읽은 끝, 단위 묶음). 없으면 (start, None)."""
    gap = _GAP_RE.match(text, start)
    begin = gap.end() if gap is not None else start
    matcher = _UNIT_MATCHERS.get(text[begin : begin + 1])
    found = matcher.match(text, begin) if matcher is not None else None
    if found is None:
        return start, None
    return found.end(), _look_up_unit(found.group())


def _look_up_unit(raw: str) -> str:
    return _UNIT_LOOKUP.get(raw) or _UNIT_LOOKUP[raw.lower()]


def find_unit_mismatches(mine: str, other: str) -> tuple[list[str], list[str]]:
    """글 둘에서 바로 — 블록 색인이 있으면 read_unit_groups를 한 번만 부르고 compare_unit_groups를 쓴다."""
    return compare_unit_groups(read_unit_groups(mine), read_unit_groups(other))


def compare_unit_groups(mine_values: UnitGroups, other_values: UnitGroups) -> tuple[list[str], list[str]]:
    """같은 수에 붙은 단위가 두 쪽에서 다른 것을 쪽마다 "수 단위"로(글 차례) — 없으면 둘 다 빈 목록."""
    shown_mine: list[str] = []
    shown_other: list[str] = []
    for value, units in mine_values.items():
        theirs = other_values.get(value)
        if theirs is None:
            continue
        only_mine, only_other = find_unit_gap(units, theirs)
        shown_mine.extend(f"{value} {label}" for label in only_mine)
        shown_other.extend(f"{value} {label}" for label in only_other)
    return shown_mine, shown_other


def find_unit_gap(units: Counter[str], theirs: Counter[str]) -> tuple[list[str], list[str]]:
    """같은 수의 두 꾸러미에서 서로 다른 단위. 같은 수가 여러 번 나오면(24시간 … 24시간) 서로 맞는 것을 뺀 나머지만 보고, **두 쪽 모두에 남을 때만** 다르다고 한다 —
    한쪽에서 단위를 못 읽었으면("10 밀리리터", 단위 없음) 남는 것이 한쪽뿐이라 견주지 않는 것이 된다."""
    if units == theirs:
        return [], []
    only_mine, only_other = units - theirs, theirs - units
    return (_order_units(only_mine), _order_units(only_other)) if only_mine and only_other else ([], [])


def read_unit_groups(text: str) -> UnitGroups:
    """수 → 그 수에 붙은 단위 꾸러미 — 단위가 하나도 없는 수는 뺀다. 짧은 글은 캐시한다(돌려준 값은 고치지 않는다)."""
    if len(text) > MAX_CACHED_CHARS:
        return _group_units_by_value(text)
    return _group_cached(text)


@lru_cache(maxsize=UNIT_CACHE_SIZE)
def _group_cached(text: str) -> dict[str, Counter[str]]:
    return _group_units_by_value(text)


def _group_units_by_value(text: str) -> dict[str, Counter[str]]:
    tokens, labels = _scan_units(text)
    grouped: dict[str, Counter[str]] = {}
    for token, label in zip(tokens, labels, strict=True):
        if label is not None:
            grouped.setdefault(_format_value(_normalize_number(token)), Counter())[label] += 1
    return grouped


def _format_value(token: str) -> str:
    """30.0 · 30은 같은 수 — 읽히지 않는 덩이("1.2.3")는 적힌 그대로."""
    try:
        value = float(token)
    except ValueError:
        return token
    return str(int(value)) if value.is_integer() else repr(value)


def _order_units(units: Counter[str]) -> list[str]:
    return sorted(units.elements(), key=_UNIT_ORDER.__getitem__)


def format_unit_values(values: Sequence[str]) -> str:
    """문구에 낼 꼴 — 다섯까지, 넘으면 …"""
    shown = list(values[:MAX_SHOWN_UNITS])
    if len(values) > MAX_SHOWN_UNITS:
        shown.append("…")
    return ", ".join(shown) or EMPTY_VALUE
