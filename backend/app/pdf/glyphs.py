"""글꼴 덮음 검사(D7) — PDF 글꼴이 찍지 못하는 글자를 원문 줄과 함께 알린다. Typst는 fallback: false라 그런 글자를 경고 없이 빈 네모로 찍는다."""

import json
import unicodedata
from functools import lru_cache

from app.dialect import DocTree, Issue, iter_text_nodes
from app.pdf import FONT_COVERAGE_PATH

SKIPPED_CONTROLS = frozenset("\t\n\v\f\r\x85")  # Typst가 빈칸 · 줄바꿈으로 찍는 제어 글자(\x85 NEL은 줄바꿈) — 그 밖의 Cc(U+0001 · U+001F …)는 빈 네모로 찍혀 알린다(2026-12-21 측정)
SKIPPED_CATEGORIES = frozenset({"Zs", "Zl", "Zp", "Cf"})  # 빈칸 · 줄 · 문단 구분과 서식 글자(ZWSP · ZWJ · BOM …) — 찍는 모양이 아니다


@lru_cache(maxsize=1)
def load_font_coverage() -> frozenset[int]:
    ranges = json.loads(FONT_COVERAGE_PATH.read_text(encoding="utf-8"))
    return frozenset(code for start, end in ranges for code in range(start, end + 1))


def check_glyphs(tree: DocTree) -> list[Issue]:
    """덮지 못하는 글자마다 이슈 하나 — 줄은 그 글자가 처음 나온 블록. 막음(얼리지 못한다)."""
    coverage = load_font_coverage()
    first: dict[str, int] = {}
    for text, line in iter_text_nodes(tree):
        missing = [char for char in set(text) if char not in first and ord(char) not in coverage and not _is_skipped(char)]
        for char in sorted(missing, key=text.index):
            first[char] = line
    return [Issue("glyph_missing", "block", line, {"char": char, "code": f"U+{ord(char):04X}"}) for char, line in first.items()]


def _is_skipped(char: str) -> bool:
    code = ord(char)
    # 이모지 뒤의 이체 선택자(U+FE0F 등)는 글꼴에 없어도 Typst가 아무것도 찍지 않는다(2026-12-21 측정)
    is_selector = 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF
    return char in SKIPPED_CONTROLS or is_selector or unicodedata.category(char) in SKIPPED_CATEGORIES
