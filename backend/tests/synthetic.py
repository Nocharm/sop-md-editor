"""Synthetic SOP source — a long clean document for size and speed tests, random markup soup and random flowcharts for property tests."""

import random
import re

from app.dialect import apply_edits, ensure_block_ids, parse_document
from app.dialect.flowchart.fence import format_flowchart_block
from app.dialect.flowchart.types import Arrow, Box, Flowchart

CLAUSES_PER_CHAPTER = 6
MARKUP_PIECES = (
    "가나", "다", "a", "b c", "1", "2.", "3회", "±0.5%", " ", " ", " ", "  ", "\n", "\n", "  \n", "\\\n", "\n\n", "\n\n", "\t", "😀", "\N{IDEOGRAPHIC SPACE}", "\N{NO-BREAK SPACE}",
    "*", "**", "_", "__", "~~", "~", "`", "``", "[", "]", "(", ")", "!", "<", ">", "&", "\\", "|", "||", "^^", ":", "{#", "}", "\"", "#", "=",
    "**굵게**", "_a_", "`코드`", "[a](b)", "[a](b \"c\")", "[r]", "[r][r]", "[r][]", "![c](asset:a-abcd1234)", "<http://a.b/c>", "<a@b.co>", "http://x.y",
    "<br>", "<b>", "</b>", "&amp;", "&lt;", "&#10;", "&#x41;", "&nope;", "\\*", "\\|", "\\\\", "\\[", "\\]", "\\a", ":icon[goggles]", ":icon[", "\\:icon[x]", "{#b-aaaa}", "{#b-aaaa .ai-draft}", "{#b-bbbb .ai-draft}", "{#b-cccc .other}",
    "{#b-aaaa .no-number}", "{#b-dddd .no-number .ai-draft}", "{#b-dddd .ai-draft .no-number}",
    "\n- ", "\n1. ", "\n2) ", "\n> ", "\n>", "\n    ", "\n\t", "\n# ", "\n## ", " ##", "\n---\n", "\n===\n", "\n::: note\n", "\n:::\n", "\n```\n", "\n~~~\n",
    "\n| a | b |\n|---|---|\n| ", " | ", " |\n| ", " |\n", "\n[r]: /u 't'\n",
)  # 방언이 읽는 표시와 그것을 깨는 조각 — 이어 붙이면 겹치고 끊긴 마크다운이 나온다


def build_random_markup(rng: random.Random, *, pieces: int = 30) -> str:
    """Random markup as typed — unmarked, with stray and AI draft markers in it."""
    return "".join(rng.choice(MARKUP_PIECES) for _ in range(rng.randint(1, pieces)))


def build_random_source(rng: random.Random, *, pieces: int = 30) -> str | None:
    """Random markup as the save step would leave it, or None when marking it never settles."""
    source = build_random_markup(rng, pieces=pieces)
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


FLOW_TEXTS = ("확인", "확인", "기록", "승인", "예", "온도 25℃ (±2℃) 확인", "SOP-QA-001에 따라<br>세척", 'pH < 7 & "적합"', "#3; <b>", "😀 점검 👩‍🔬", "칭량실의 온도가 20~25℃이고 상대습도가 60% 이하인지 확인한다")
_ARROW_LINE_RE = re.compile(r"    (\w+)( -->(?:\|.*\|)? )(\w+)")
FLOW_WRAPS = (("", ""), ("1. 단계\n\n", "   "), ("", "> "), ("- 항목\n\n  > 인용\n  >\n", "  > "))  # (앞의 글, 줄 머리) — 울타리가 든 곳


def build_flowchart(rng: random.Random) -> Flowchart:
    """A small flowchart whose texts often repeat, with texts on some arrows and, now and then, places on the grid."""
    boxes = tuple(Box(f"n{number}", rng.choice(("process", "decision", "terminal")), rng.choice(FLOW_TEXTS).replace("<br>", "\n")) for number in range(1, rng.randint(2, 7)))
    ends = [(rng.choice(boxes).id, rng.choice(boxes).id) for _ in range(rng.randint(0, 8))]
    arrows = tuple(Arrow(source, target, rng.choice(("", "", "예", "아니오", "다시 <확인>"))) for source, target in ends)
    cells = {box.id: (row, 1) for row, box in enumerate(boxes, start=1)} if rng.random() < 0.3 else {}
    return Flowchart(rng.choice(("TD", "LR")), boxes, arrows, cells)


def build_flowchart_source(rng: random.Random, chart: Flowchart | None = None, *, shares_texts: bool = False) -> str:
    """One flowchart as the drawing dialog writes it — at the top level, in a list item, in a quote or in both — with a marker on every block. shares_texts adds what only a person
    types: a line where several arrows share one text."""
    lead, head = rng.choice(FLOW_WRAPS)
    lines = format_flowchart_block(chart if chart is not None else build_flowchart(rng)).split("\n")
    if shares_texts:
        lines = [_share_arrow_text(rng, line) if rng.random() < 0.5 else line for line in lines]
    return mark_blocks(lead + "\n".join(head + line for line in lines) + "\n")


def _share_arrow_text(rng: random.Random, line: str) -> str:
    """`n1 -->|"예"| n2` with one more box on one of its ends — two arrows, one text in the source."""
    found = _ARROW_LINE_RE.fullmatch(line)
    if found is None:
        return line
    start, arrow, end = found.groups()
    return f"    {start} & {end}{arrow}{end}" if rng.random() < 0.5 else f"    {start}{arrow}{end} & {start}"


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
    lines = [f"# 합성 장 {chapter}", ""]
    for clause in range(1, CLAUSES_PER_CHAPTER + 1):
        lines += [f"## 조항 {chapter}-{clause}", ""]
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
