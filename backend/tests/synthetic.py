"""Synthetic SOP source for size and speed tests — chapters, clauses, paragraphs, a merged 10x6 table and icons."""

CLAUSES_PER_CHAPTER = 6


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
