"""Synthetic SOP source — a long clean document for size and speed tests, and random markup soup for property tests."""

import random
import re

from app.dialect import apply_edits, ensure_block_ids, parse_document

CLAUSES_PER_CHAPTER = 6
MARKUP_PIECES = (
    "가나", "다", "a", "b c", "1", "2.", "3회", "±0.5%", " ", " ", " ", "  ", "\n", "\n", "  \n", "\\\n", "\n\n", "\n\n", "\t", "😀", "\N{IDEOGRAPHIC SPACE}", "\N{NO-BREAK SPACE}",
    "*", "**", "_", "__", "~~", "~", "`", "``", "[", "]", "(", ")", "!", "<", ">", "&", "\\", "|", "||", "^^", ":", "{#", "}", "\"", "#", "=",
    "**굵게**", "_a_", "`코드`", "[a](b)", "[a](b \"c\")", "[r]", "[r][r]", "[r][]", "![c](asset:a-abcd1234)", "<http://a.b/c>", "<a@b.co>", "http://x.y",
    "<br>", "<b>", "</b>", "&amp;", "&lt;", "&#10;", "&#x41;", "&nope;", "\\*", "\\|", "\\\\", "\\[", "\\]", "\\a", ":icon[goggles]", ":icon[", "\\:icon[x]", "{#b-aaaa}",
    "\n- ", "\n1. ", "\n2) ", "\n> ", "\n>", "\n    ", "\n\t", "\n# ", "\n## ", " ##", "\n---\n", "\n===\n", "\n::: note\n", "\n:::\n", "\n```\n", "\n~~~\n",
    "\n| a | b |\n|---|---|\n| ", " | ", " |\n| ", " |\n", "\n[r]: /u 't'\n",
)  # 방언이 읽는 표시와 그것을 깨는 조각 — 이어 붙이면 겹치고 끊긴 마크다운이 나온다


def build_random_source(rng: random.Random, *, pieces: int = 30) -> str | None:
    """Random markup as the save step would leave it, or None when marking it never settles."""
    source = "".join(rng.choice(MARKUP_PIECES) for _ in range(rng.randint(1, pieces)))
    for _ in range(4):
        try:
            marked = mark_blocks(source)
        except ValueError:  # 표지만 있는 ">" 줄이 앞 문단에 이어지면 표지 하나를 두 번 지우려 한다 — 저장도 못 하는 글이다
            return None
        if marked == source:
            return source
        source = marked
    return None


def mark_blocks(source: str) -> str:
    """The source with a marker on every block, as the save step writes it."""
    parsed = parse_document(source)
    taken = set(re.findall(r"b-\d{4}", source))
    numbers = (name for number in range(10_000) if (name := f"b-{number:04d}") not in taken)
    return apply_edits(parsed.source, ensure_block_ids(parsed, make_id=lambda: next(numbers)))


def build_long_source(chars: int = 200_000) -> str:
    """At least `chars` characters of clean dialect text; block markers are left to the save step."""
    parts = ['---\ndoc_no: "SYN-001"\ntitle: "합성 문서"\ntype: SOP\nlang: ko\nrev: "1"\n---\n']
    size = len(parts[0])
    chapter = 0
    while size < chars:
        chapter += 1
        chunk = _build_chapter(chapter)
        parts.append(chunk)
        size += len(chunk) + 1
    return "\n".join(parts)


def _build_chapter(chapter: int) -> str:
    lines = [f"# {chapter} 합성 장 {chapter}", ""]
    for clause in range(1, CLAUSES_PER_CHAPTER + 1):
        lines += [f"## {chapter}.{clause} 조항 {chapter}-{clause}", ""]
        lines += [f"{chapter}.{clause} 에 관한 설명 문단이다. 칭량은 ±0.5% 이내로 하고 :icon[goggles] 보안경을 착용한다 ({line}).  " * 2 for line in range(3)]
        lines.append("")
    lines += [_build_table(chapter), ""]
    return "\n".join(lines)


def _build_table(chapter: int) -> str:
    """10 rows x 6 columns with a column merge in the header and a row merge in the body."""
    rows = ["| 구분 | 값 || 비고 | 단위 | 기준 |", "|:---|---|---|---:|---|---|"]
    for row in range(1, 10):
        first = "^^" if row == 2 else f"행 {chapter}-{row}"
        rows.append(f"| {first} | {row} | x | 비고 {row} | mg | ±0.5% |")
    return "\n".join(rows)
