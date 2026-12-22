"""병합 표(MultiMarkdown 꼴 — 길이 0 조각은 왼쪽 칸과, ^^는 위 칸과) — 날 줄 가르기 · 격자 읽기 · 다시 쓰기 · 격자 꼴 검사."""

import re
import unicodedata
from collections.abc import Sequence

from markdown_it.common.utils import mdTrim
from markdown_it.rules_block import StateBlock, table

from app.dialect.types import Align, GridCell, Issue, TableGrid

MERGE_UP = "^^"
BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)  # 표 칸 안 줄바꿈(D2) — 원시 HTML 가운데 이것만
PIPE_RE = re.compile(r"(?<!\\)\|")  # markdown-it escapedSplit과 같다 — 바로 앞이 "\"인 "|"만 글
MIN_COLUMN_WIDTH = 3  # 구분 줄 "---"의 최소 길이
WIDE = ("W", "F")  # 표시 너비 2인 east_asian_width — 한글 · 전각

Owners = dict[tuple[int, int], tuple[int, int]]  # 덮인 칸 → 덮은 칸(owner)


def parse_table_block(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it 표 규칙 + 줄마다 컨테이너 머리를 뗀 날 줄 글을 table_open.meta["rows"]에.

    "||"와 "| |"가 같은 빈 칸 토큰이 되어 병합 표시는 날 줄에서 읽어야 한다. 목록 표시 줄에서 시작하는 표("- | a |")나
    인용 안 표는 원문 줄을 그대로 가르면 머리가 칸이 되므로 markdown-it이 읽은 자리(bMarks + tShift)를 그대로 쓴다.
    """
    first = len(state.tokens)
    if not table(state, start_line, end_line, silent):
        return False
    if not silent:
        opened = state.tokens[first]
        begin, end = opened.map or (start_line, start_line)
        opened.meta["rows"] = [state.src[state.bMarks[n] + state.tShift[n] : state.eMarks[n]] for n in range(begin, end)]
    return True


def is_headless(grid: TableGrid) -> bool:
    """머리 줄이 모두 빈 칸이고 몸이 있는 표 — 파이프 표는 머리 줄이 꼭 있어야 해 원문에는 빈 머리 줄이 남고, 그리는 쪽(미리보기 · PDF · 나무)은 그 줄을 그리지 않는다(D57)."""
    return grid.header_rows == 1 and len(grid.rows) > 1 and all(cell.text == "" for cell in grid.rows[0])


def split_table_row(line: str) -> list[str]:
    """바깥 "|"를 떼고 이스케이프 안 된 "|"로 가른 날 조각 — 길이 0 조각 = 병합 표시, 공백 조각 = 빈 칸."""
    pieces = PIPE_RE.split(mdTrim(line))
    if pieces and pieces[0] == "":
        pieces.pop(0)
    if pieces and pieces[-1] == "":
        pieces.pop()
    return pieces


def read_table_grid(lines: Sequence[str], header_line: int, body_lines: Sequence[int]) -> tuple[TableGrid, list[Issue]]:
    """구분 줄은 header_line 바로 다음 줄. 병합 표시가 하나라도 틀리면 그 표는 병합 없이(조각 그대로) 읽는다."""
    aligns = tuple(_read_align(piece) for piece in split_table_row(lines[header_line + 1]))
    row_lines = [header_line, *body_lines]
    rows = [_fit_row(split_table_row(lines[n]), len(aligns)) for n in row_lines]
    header_rows = 1
    owners: Owners = {}
    issues: list[Issue] = []
    for r, row in enumerate(rows):
        for c, piece in enumerate(row):
            if piece == "":
                if c == 0:
                    issues.append(Issue("table_merge_no_left", "block", row_lines[r]))
                else:
                    owners[(r, c)] = owners.get((r, c - 1), (r, c - 1))
            elif piece.strip() == MERGE_UP:
                if r <= header_rows:  # 머리 줄이거나 몸 첫 줄 — 머리와 몸은 합치지 않는다
                    issues.append(Issue("table_merge_no_above", "block", row_lines[r]))
                else:
                    owners[(r, c)] = owners.get((r - 1, c), (r - 1, c))
    spans, shape_issues = _measure_spans(owners, row_lines)
    issues.extend(shape_issues)
    if issues:
        plain = tuple(tuple(GridCell(_read_cell_text(piece)) for piece in row) for row in rows)
        return TableGrid(aligns, plain, header_rows), sorted(issues, key=lambda issue: issue.line)
    cells = tuple(
        tuple(
            GridCell("", covered=True)
            if (r, c) in owners
            else GridCell(_read_cell_text(piece), *spans.get((r, c), (1, 1)))
            for c, piece in enumerate(row)
        )
        for r, row in enumerate(rows)
    )
    return TableGrid(aligns, cells, header_rows), []


def _measure_spans(owners: Owners, row_lines: Sequence[int]) -> tuple[dict[tuple[int, int], tuple[int, int]], list[Issue]]:
    """owner마다 (덮인 칸 ∪ 자기 자리)가 owner를 왼쪽 위로 하는 직사각형을 꽉 채워야 한다 → (colspan, rowspan)."""
    groups: dict[tuple[int, int], set[tuple[int, int]]] = {}
    for cell, owner in owners.items():
        groups.setdefault(owner, {owner}).add(cell)
    spans: dict[tuple[int, int], tuple[int, int]] = {}
    issues: list[Issue] = []
    for (top, left), cells in groups.items():
        bottom = max(r for r, _ in cells)
        right = max(c for _, c in cells)
        missing = [(r, c) for r in range(top, bottom + 1) for c in range(left, right + 1) if (r, c) not in cells]
        if missing:
            issues.append(Issue("table_merge_not_rectangle", "block", row_lines[missing[0][0]]))
        else:
            spans[(top, left)] = (right - left + 1, bottom - top + 1)
    return spans, issues


def _fit_row(pieces: list[str], width: int) -> list[str]:
    """열 수에 맞춰 자르거나 빈 칸(" ")으로 채운다 — GFM과 같다. 채운 칸은 병합 표시가 아니다."""
    return pieces[:width] + [" "] * (width - len(pieces))


def _read_align(piece: str) -> Align:
    text = piece.strip()
    if text.endswith(":"):
        return "center" if text.startswith(":") else "right"
    return "left" if text.startswith(":") else ""


def _read_cell_text(piece: str) -> str:
    return BR_RE.sub("\n", piece.strip().replace("\\|", "|"))


def format_table(grid: TableGrid, *, indent: str = "", max_pad: int | None = None) -> str:
    """격자를 파이프 표로 — 덮인 칸은 owner와 같은 열이면 "^^", 아니면 길이 0 조각. 열 너비는 표시 너비로 맞춘다.
    max_pad면 열 너비를 그 칸까지만 맞춘다 — 긴 칸 하나 때문에 나머지 줄이 공백으로 부풀지 않게(Word에서 들여온 표)."""
    owners = _find_owners(grid)
    texts = [
        [
            (MERGE_UP if owners.get((r, c), (r, c))[1] == c else None) if cell.covered else _escape_cell(cell.text)
            for c, cell in enumerate(row)
        ]
        for r, row in enumerate(grid.rows)
    ]
    widths = [MIN_COLUMN_WIDTH] * len(grid.aligns)
    for row_texts in texts:
        for c, text in enumerate(row_texts):
            if text is not None and c < len(widths):
                width = _measure(text)
                widths[c] = max(widths[c], width if max_pad is None else min(width, max_pad))
    lines = [_format_row(row_texts, widths, indent) for row_texts in texts]
    delimiter = indent + "|" + "|".join(" " + _format_align(a, w) + " " for a, w in zip(grid.aligns, widths, strict=True)) + "|"
    lines.insert(grid.header_rows, delimiter)
    return "\n".join(lines)


def _format_row(texts: Sequence[str | None], widths: Sequence[int], indent: str) -> str:
    pieces = ["" if text is None else " " + text + " " * (widths[c] - _measure(text)) + " " for c, text in enumerate(texts)]
    return indent + "|" + "|".join(pieces) + "|"


def _format_align(align: Align, width: int) -> str:
    if align == "left":
        return ":" + "-" * (width - 1)
    if align == "center":
        return ":" + "-" * (width - 2) + ":"
    if align == "right":
        return "-" * (width - 1) + ":"
    return "-" * width


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", "<br>")


def _measure(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in WIDE else 1 for ch in text)


def _find_owners(grid: TableGrid) -> Owners:
    owners: Owners = {}
    for r, row in enumerate(grid.rows):
        for c, cell in enumerate(row):
            if cell.covered:
                continue
            for dr in range(cell.rowspan):
                for dc in range(cell.colspan):
                    if dr or dc:
                        owners.setdefault((r + dr, c + dc), (r, c))
    return owners


def validate_grid(grid: TableGrid) -> list[str]:
    """격자 꼴 오류 설명(빈 목록 = 파이프 표로 쓰고 다시 읽으면 같은 격자) — API 경계가 쓴다. 칸 위치는 0부터."""
    width = len(grid.aligns)
    problems: list[str] = []
    if width == 0:
        problems.append("the table has no columns")
    if not grid.rows:
        problems.append("the table has no rows")
    if grid.header_rows != 1:
        problems.append("a pipe table has exactly one header row")
    problems.extend(f"row {r} has {len(row)} cells, expected {width}" for r, row in enumerate(grid.rows) if len(row) != width)
    if problems:
        return problems
    covered_by: Owners = {}
    for r, row in enumerate(grid.rows):
        for c, cell in enumerate(row):
            if cell.covered:
                continue
            problems.extend(_check_owner(grid, r, c, cell, covered_by))
    problems.extend(
        f"row {r}, column {c} is covered but no cell spans it"
        for r, row in enumerate(grid.rows)
        for c, cell in enumerate(row)
        if cell.covered and (r, c) not in covered_by
    )
    return problems


def _check_owner(grid: TableGrid, r: int, c: int, cell: GridCell, covered_by: Owners) -> list[str]:
    where = f"row {r}, column {c}"
    problems = [f'{where}: the text "{MERGE_UP}" would read as a merge'] if cell.text.strip() == MERGE_UP else []
    if cell.colspan < 1 or cell.rowspan < 1:
        return [*problems, f"{where}: spans must be at least 1"]
    if c + cell.colspan > len(grid.aligns) or r + cell.rowspan > len(grid.rows):
        return [*problems, f"{where}: the span reaches past the table"]
    if r < grid.header_rows < r + cell.rowspan:
        return [*problems, f"{where}: a header cell cannot span into the body"]
    for dr in range(cell.rowspan):
        for dc in range(cell.colspan):
            spot = (r + dr, c + dc)
            if not (dr or dc):
                continue
            if not grid.rows[spot[0]][spot[1]].covered or spot in covered_by:
                problems.append(f"{where}: the span overlaps row {spot[0]}, column {spot[1]}")
            covered_by.setdefault(spot, (r, c))
    return problems
