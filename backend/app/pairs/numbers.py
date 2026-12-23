"""수 읽기 — 블록 글의 수를 뽑아 두 언어 사이에서 ±0.5%로 짝짓는다(설계 §6.4, D24 pair_numbers). 순수 — stdlib만."""

import math
import re
from collections.abc import Sequence
from typing import NamedTuple

NUMBER_TOLERANCE = 0.005  # ±0.5%(설계 §6.4) — 올리면 30 ↔ 30.2 같은 오타를 놓치고, 내리면 반올림한 번역(33.3 ↔ 33.33)이 걸린다
_NUMBER_RE = re.compile(
    r"(?P<sign>(?<![^\W_])[-−])?"  # 글자 · 숫자에 붙지 않은 "-" · "−"(U+2212)만 부호 — 2-8 · 2026-12-22 · SOP-QA-001 · Step-2의 "-"는 가르거나 잇는 표
    r"(?P<body>\d+(?:,\d{3}(?!\d))*(?:\.\d+)*)"  # 쉼표 뒤 숫자 셋은 천 단위, 점 하나는 소수점, 점이 둘 이상이면 마디(1.2.3)
)


class NumberSpan(NamedTuple):
    """글에 나온 수 하나와 그 자리."""

    value: float
    start: int  # 부호가 있으면 부호부터
    end: int


class NumberMatch(NamedTuple):
    """두 쪽의 수를 짝지은 것 — 값이 아니라 준 차례의 번호다(어긋난 수가 글의 어디인지 물을 수 있게)."""

    pairs: list[tuple[int, int]]
    left: list[int]  # 이쪽에 남은 것, 원래 차례
    right: list[int]


def read_numbers(text: str) -> list[NumberSpan]:
    """글에 나온 차례대로. 숫자 사이의 "-" · "–"(범위 · 날짜)는 가름표라 2–8은 2와 8, 1.2.3은 1 · 2 · 3, 문장 끝 점은 수가 아니다."""
    numbers: list[NumberSpan] = []
    for found in _NUMBER_RE.finditer(text):
        body, at = found.group("body"), found.start("body")
        is_negative = found.group("sign") is not None
        for part in body.split(".") if body.count(".") > 1 else (body,):
            value = float(part.replace(",", ""))
            if not math.isinf(value):  # float를 넘는 숫자 덩이(308자리 넘는 일련번호)는 짝지을 수 없다
                numbers.append(NumberSpan(-value if is_negative else value, found.start() if is_negative else at, at + len(part)))
            is_negative = False  # 부호는 첫 마디의 것
            at += len(part) + 1
    return numbers


def extract_numbers(text: str) -> list[float]:
    """read_numbers의 값만."""
    return [number.value for number in read_numbers(text)]


def match_numbers(mine: Sequence[float], other: Sequence[float], *, tolerance: float = NUMBER_TOLERANCE) -> NumberMatch:
    """두 쪽의 수를 짝짓는다. 같은 수가 여럿이면 그 수만큼 짝이 있어야 하고, 0은 0과만 맞는다.

    두 쪽을 값 차례로 맞대어 가장 작은 둘부터 짝짓는다 — 한 수와 맞는 값의 범위(|a−b| ≤ tolerance·max(|a|, |b|))는
    양 끝이 수와 함께 커지므로, 이렇게 짝지어도 짝의 수가 가장 많다."""
    mine_order = sorted(range(len(mine)), key=mine.__getitem__)
    other_order = sorted(range(len(other)), key=other.__getitem__)
    pairs: list[tuple[int, int]] = []
    left: list[int] = []
    right: list[int] = []
    i = j = 0
    while i < len(mine_order) and j < len(other_order):
        a, b = mine[mine_order[i]], other[other_order[j]]
        if abs(a - b) <= tolerance * max(abs(a), abs(b)):
            pairs.append((mine_order[i], other_order[j]))
            i += 1
            j += 1
        elif a < b:
            left.append(mine_order[i])
            i += 1
        else:
            right.append(other_order[j])
            j += 1
    left.extend(mine_order[i:])
    right.extend(other_order[j:])
    return NumberMatch(sorted(pairs), sorted(left), sorted(right))


def find_unmatched_numbers(
    mine: Sequence[float], other: Sequence[float], *, tolerance: float = NUMBER_TOLERANCE
) -> tuple[list[float], list[float]]:
    """짝을 못 찾은 수를 두 쪽 모두 원래 차례로."""
    found = match_numbers(mine, other, tolerance=tolerance)
    return [mine[k] for k in found.left], [other[k] for k in found.right]
