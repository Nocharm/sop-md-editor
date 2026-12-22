"""상자 글 크기 — 글꼴 폭을 재지 않고 글자마다 정해 둔 폭(em의 1/1000)으로 어림해 줄을 나눈다. 줄 나누기를 여기서 끝내므로 화면과 PDF의 줄이 같다.

ASCII · 한글은 본문 글꼴 Pretendard Regular의 실제 폭(저장소 글꼴에서 잰 값), 그 밖은 넉넉한 값 — 실제보다 좁게 어림하지 않는다.
"""

import re
import unicodedata

FONT_SIZE = 9.0  # pt — 본문 10pt보다 한 단계 작게. 바꾸면 모든 흐름도의 크기가 바뀐다
LINE_HEIGHT = 12.0
BASELINE_SHIFT = 0.35 * FONT_SIZE  # 줄 가운데에서 글자 밑줄까지 — Pretendard 대문자 높이 0.707em의 반
# U+0020–U+007E, Pretendard Regular 1.3.9(2048 upm)의 폭 / 1000em
ASCII_WIDTHS = (
    251, 257, 379, 600, 607, 862, 609, 201, 341, 341, 471, 627, 258, 433, 254, 334, 596, 439, 587, 617, 624, 597, 613, 552, 606, 613, 254, 254,
    627, 627, 627, 480, 880, 646, 619, 693, 686, 567, 557, 709, 706, 244, 516, 621, 533, 853, 718, 727, 605, 727, 608, 607, 611, 707, 646, 915,
    612, 634, 595, 341, 334, 341, 442, 425, 469, 535, 591, 529, 591, 553, 337, 579, 563, 218, 218, 517, 218, 834, 557, 567, 579, 579, 350, 496,
    340, 553, 529, 777, 513, 529, 513, 341, 306, 341, 627,
)
HANGUL_WIDTH = 865
UNIT_WIDTH = 2700  # ㎎ · ㎜ · ㎫ 같은 네모 단위 글자(U+3300~33FF) — 글꼴에서 가장 넓은 ㎯가 2.7 em
LETTERLIKE_WIDTH = 1400  # ℃ · Ⅷ · ㈜ 같은 글자꼴 기호 · 로마 숫자 · 둘러싼 글자(U+2100~218F, U+3200~32FF) — 가장 넓은 Ⅷ가 1.38 em
WIDE_WIDTH = 1000
OTHER_WIDTH = 1000  # 기호 · 로마자 확장 — 거의 모두 이보다 좁다
_TOKEN_RE = re.compile(r"\S+\s*|\s+")


def measure_text(text: str) -> float:
    """글 한 줄의 폭(pt)."""
    return sum(_find_width(char) for char in text) * FONT_SIZE / 1000


def _find_width(char: str) -> int:
    code = ord(char)
    if 0x20 <= code <= 0x7E:
        return ASCII_WIDTHS[code - 0x20]
    if 0xAC00 <= code <= 0xD7A3 or 0x3131 <= code <= 0x318E:
        return HANGUL_WIDTH
    if 0x3300 <= code <= 0x33FF:
        return UNIT_WIDTH
    if 0x2100 <= code <= 0x218F or 0x3200 <= code <= 0x32FF:
        return LETTERLIKE_WIDTH
    if unicodedata.category(char) in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return WIDE_WIDTH if unicodedata.east_asian_width(char) in ("W", "F") else OTHER_WIDTH


def wrap_text(text: str, width: float) -> list[str]:
    """낱말(띄어쓰기) 사이에서 나누고, 한 낱말이 폭보다 길 때만 글자 사이에서. 나눈 자리의 띄어쓰기 · 줄바꿈은 앞줄 끝에 남긴다 — 줄을 이으면
    원래 글 그대로라, 검토가 그림의 글을 이어 원문과 맞출 수 있다(그릴 때 줄 끝 빈칸은 보이지 않는다)."""
    lines: list[str] = []
    paragraphs = text.split("\n")
    for k, paragraph in enumerate(paragraphs):
        wrapped = _wrap_balanced(paragraph, width)
        if k < len(paragraphs) - 1:
            wrapped[-1] += "\n"
        lines.extend(wrapped)
    return lines


def _wrap_balanced(text: str, width: float) -> list[str]:
    """줄 수를 늘리지 않는 가장 좁은 폭으로 — 마지막 줄에 한 글자만 남는 꼴을 없앤다."""
    lines = _wrap(text, width)
    if len(lines) == 1:
        return lines
    low, high = width / 2, width
    for _ in range(6):
        middle = (low + high) / 2
        tried = _wrap(text, middle)
        if len(tried) == len(lines) and count_broken_words(tried) <= count_broken_words(lines):
            high, lines = middle, tried
        else:
            low = middle
    return lines


def count_broken_words(lines: list[str]) -> int:
    """글자 사이에서 끊긴 줄 수 — 줄 끝에 띄어쓰기 · 줄바꿈이 남지 않은 줄."""
    return sum(1 for line in lines[:-1] if not line[-1:].isspace())


def _wrap(text: str, width: float) -> list[str]:
    """글자 수에 비례하는 시간 — 줄의 폭을 이어 세고(줄 끝 빈칸을 뗀 폭은 따로) 줄 전체를 다시 재지 않는다."""
    lines = [""]
    full = trimmed = 0.0  # 지금 줄의 폭 · 줄 끝 빈칸을 뗀 폭
    for token in _TOKEN_RE.findall(text):
        token_full, token_trimmed = measure_text(token), measure_text(token.rstrip())
        if (full + token_trimmed if token_trimmed else trimmed) <= width:
            lines[-1] += token
            trimmed = full + token_trimmed if token_trimmed else trimmed
            full += token_full
            continue
        if lines[-1]:
            lines.append("")
            full = trimmed = 0.0
        for char in token:
            char_width = measure_text(char)
            if lines[-1] and (full + char_width if not char.isspace() else trimmed) > width:
                lines.append("")
                full = trimmed = 0.0
            lines[-1] += char
            if not char.isspace():
                trimmed = full + char_width
            full += char_width
    return lines