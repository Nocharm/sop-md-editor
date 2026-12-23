"""병합 표(MultiMarkdown 꼴 — 길이 0 조각은 왼쪽 칸과, ^^는 위 칸과) — 날 줄 가르기 · 격자 읽기 · 다시 쓰기 · 격자 꼴 검사, 그리고 열의 폭(설계 S28).

폭의 규칙은 여기 한 곳이다. 표는 늘 놓인 자리의 폭을 다 쓰고, 열마다의 몫은 구분 줄의 줄표 수가 정한다: 칸이 모두 셋(---)이면 내용에 맞춰 나누고(calc_shares), 아니면 줄표 수의
비율이 곧 폭의 비율이다. 미리보기(html.py) · PDF(lib.typ) · 편집기의 꼬리표가 모두 여기서 낸 몫을 그린다."""

import re
import unicodedata
from collections.abc import Iterable, Sequence

from markdown_it.common.utils import mdTrim
from markdown_it.rules_block import StateBlock, table

from app.dialect.types import Align, GridCell, Issue, TableGrid

MERGE_UP = "^^"
BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)  # 표 칸 안 줄바꿈(D2) — 원시 HTML 가운데 이것만
PIPE_RE = re.compile(r"(?<!\\)\|")  # markdown-it escapedSplit과 같다 — 바로 앞이 "\"인 "|"만 글
WIDE = ("W", "F")  # 표시 너비 2인 east_asian_width — 한글 · 전각

AUTO_DASHES = 3  # 칸이 모두 이만큼이면 폭을 적지 않은 표다 — 어느 편집기나 쓰는 꼴이라, 따로 적지 않은 표는 모두 자동이 된다
MIN_SHARE = 6  # 열 하나의 가장 좁은 폭(%) — A4에서 여백을 뺀 한글 두 글자. 올리면 고르게만 나누는 표(이 폭이 다 안 들어가는 표)가 늘고, 내리면 글이 한 글자씩 세로로 선다
MAX_SHARED_COLUMNS = 100  # 정수 %로 나눌 수 있는 열 수 — 넘으면 몫이 0인 열이 생긴다

# 자동 폭 — 길이의 단위는 표시 너비(로마자 1 · 한글 2)다. 합성 SOP의 표들을 PDF로 찍어 낱말이 끊기지 않는지 보고 정했다(2026-12-24)
LINE_UNITS = 84  # A4 본문 한 줄(10pt)에 드는 로마자 — 칸에 드는 글의 길이를 %로 바꿀 때
CELL_UNITS = 3  # 칸 양쪽 여백의 몫. 미리보기 칸은 A4보다 좁아 조금 넉넉하다
LONGEST_LINE = 48  # 남은 폭을 나눌 때 보는 줄의 길이 — 긴 칸 하나가 나머지 열을 눌러 두지 않게 여기서 자른다
LONGEST_WORD = 24  # 끊지 않고 지킬 낱말 — 더 긴 것(주소 · 붙여 쓴 코드)은 칸 안에서 끊는다
LONGEST_HANGUL_WORD = 12  # 한글은 글자마다 줄을 바꿀 수 있어 여섯 글자까지만 지킨다

_HANGUL_RUN_RE = re.compile(r"[가-힣ㄱ-ㆎ一-鿿ぁ-ヿ]+")  # 글자 사이에서 줄이 바뀌는 글자들 — 이것을 뺀 덩이가 끊기지 않는 덩이다
_MARK_RE = re.compile(r":?-+:?")  # 구분 줄의 칸 하나 — markdown-it의 표 규칙과 같다

Owners = dict[tuple[int, int], tuple[int, int]]  # 덮인 칸 → 덮은 칸(owner)
CellText = tuple[int, int, str]  # 보이는 칸 하나 — (열, colspan, 보이는 글)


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


def drop_delimiter(lines: Sequence[str]) -> list[str]:
    """표 블록의 줄에서 구분 줄을 뺀 것 — 맞춤과 폭만 든 모양이지 글이 아니다. 두 글이 같은지 보는 곳(판 비교 · 들여온 초안의 확인 목록)은 이것으로 견준다: 폭을 끌었다고 표가 바뀐 것이 되지 않게."""
    return [*lines[:1], *lines[2:]]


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
    marks = split_table_row(lines[header_line + 1])
    aligns = tuple(_read_align(piece) for piece in marks)
    weights = fold_weights([piece.count("-") for piece in marks])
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
        return TableGrid(aligns, plain, header_rows, weights), sorted(issues, key=lambda issue: issue.line)
    cells = tuple(
        tuple(
            GridCell("", covered=True)
            if (r, c) in owners
            else GridCell(_read_cell_text(piece), *spans.get((r, c), (1, 1)))
            for c, piece in enumerate(row)
        )
        for r, row in enumerate(rows)
    )
    return TableGrid(aligns, cells, header_rows, weights), []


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


def fold_weights(counts: Sequence[int]) -> tuple[int, ...] | None:
    """칸마다의 줄표 수 → 격자의 폭(TableGrid.weights) — 모두 AUTO_DASHES면 폭을 적지 않은 것이라 None."""
    return None if {*counts} == {AUTO_DASHES} else tuple(counts)


def get_min_share(columns: int) -> int | None:
    """열 하나를 좁힐 수 있는 끝(%). 그 폭이 다 들어가지 않을 만큼 열이 많으면 None — 폭을 적어도 고르게 나눈다."""
    return MIN_SHARE if columns * MIN_SHARE <= 100 else None


def calc_shares(weights: Sequence[int] | None, columns: int, cells: Iterable[CellText]) -> tuple[int, ...]:
    """열마다의 폭(%) — 정수이고 합은 100이다(열이 MAX_SHARED_COLUMNS보다 많으면 모두 1). cells는 폭을 적지 않은 표(weights가 None)만 본다. 가장 좁은 폭은 사람이 적은 표에도 지킨다."""
    if columns > MAX_SHARED_COLUMNS:
        return (1,) * columns
    if get_min_share(columns) is None:
        return _round_shares([100 / columns] * columns)
    return _round_shares(_fit_content(columns, cells) if weights is None else _fit_weights(weights))


def _fit_weights(weights: Sequence[int]) -> list[float]:
    """줄표 수의 비율대로 — 가장 좁은 폭에 못 미치는 열을 그만큼 올리면 나머지가 줄어드니, 못 미치는 열이 없을 때까지 다시 나눈다."""
    raised: set[int] = set()
    while True:
        total = sum(weight for column, weight in enumerate(weights) if column not in raised)
        rest = 100 - MIN_SHARE * len(raised)
        shares = [MIN_SHARE if column in raised else rest * weight / total for column, weight in enumerate(weights)]
        narrow = {column for column, share in enumerate(shares) if share < MIN_SHARE}
        if not narrow:
            return shares
        raised |= narrow


def _fit_content(columns: int, cells: Iterable[CellText]) -> list[float]:
    """내용에 맞춰 — 열마다 가장 긴 낱말이 끊기지 않을 폭을 먼저 주고, 남은 폭을 가장 긴 줄의 길이대로 나눈다. 낱말만으로 넘치면 가장 좁은 폭을 지킨 채 모자란 만큼씩 나눈다."""
    words, lines = [0.0] * columns, [0.0] * columns
    for column, span, text in sorted(cells, key=lambda cell: cell[1]):  # 한 열짜리부터 — 걸친 칸은 그 열들이 이미 가진 것에서 모자란 만큼만 더한다
        spot = range(column, min(column + span, columns))
        _raise_needs(words, spot, max(map(_measure_word, text.split()), default=0))
        _raise_needs(lines, spot, min(max(_measure(line.strip()) for line in text.split("\n")), LONGEST_LINE))
    floors = [max(MIN_SHARE, (word + CELL_UNITS) * 100 / LINE_UNITS) for word in words]
    left = 100 - sum(floors)
    if left < 0:
        room, over = 100 - MIN_SHARE * columns, sum(floors) - MIN_SHARE * columns
        return [MIN_SHARE + room * (floor - MIN_SHARE) / over for floor in floors]
    total = sum(lines)
    return [floor + left * (line / total if total else 1 / columns) for floor, line in zip(floors, lines, strict=True)]


def _raise_needs(needs: list[float], spot: range, need: float) -> None:
    lacking = need - sum(needs[column] for column in spot)
    if lacking > 0:
        for column in spot:
            needs[column] += lacking / len(spot)


def _measure_word(word: str) -> int:
    """끊기지 않으려면 드는 폭 — 로마자 · 숫자 덩이는 통째로, 한글은 여섯 글자까지."""
    solid = max(map(_measure, _HANGUL_RUN_RE.split(word)))
    return min(max(solid, min(_measure(word), LONGEST_HANGUL_WORD)), LONGEST_WORD)


def _round_shares(shares: Sequence[float]) -> tuple[int, ...]:
    """정수로 — 합이 늘 100이라 표의 오른쪽 끝이 모자라거나 넘치지 않는다. 반올림해 하나쯤 남거나 모자라면 가장 넓은 열이 받는다: 같은 폭이던 열이 19 · 18로 갈리지 않게.
    그런 열이 없으면(모두 같은 폭) 버린 뒤 소수가 큰 열부터 하나씩 더한다."""
    nearest = [int(share + 0.5) for share in shares]
    widest = max(shares)
    if abs(100 - sum(nearest)) <= 1 and sum(share > widest - 1 for share in shares) == 1:
        nearest[shares.index(widest)] += 100 - sum(nearest)
        return tuple(nearest)
    rounded = [int(share + 1e-9) for share in shares]  # 45가 44.999…로 셈해져 44가 되지 않게
    for column in sorted(range(len(shares)), key=lambda column: rounded[column] - shares[column])[: 100 - sum(rounded)]:
        rounded[column] += 1
    return tuple(rounded)


def pick_weights(weights: Sequence[int]) -> tuple[int, ...]:
    """다시 읽으면 같은 폭(%)이 되는 가장 짧은 줄표 수 — 20 · 45 · 35든 2,000 · 4,500 · 3,500이든 4 · 9 · 7. **앱이 쓰는 줄표는 모두 이것이다**: 사람이 적은 줄표가 아무리 길어도 다시 쓴 표는
    백 글자쯤에서 멈춘다. 칸마다 적어도 셋이고(줄표 하나짜리를 표로 읽지 않는 마크다운 도구가 있다) 모두 셋은 자동이라 쓰지 않는다."""
    columns = len(weights)
    shares = calc_shares(weights, columns, ())
    for total in range(AUTO_DASHES * columns, 100):
        counts = tuple(max(AUTO_DASHES, round(share * total / 100)) for share in shares)
        if fold_weights(counts) is not None and calc_shares(counts, columns, ()) == shares:
            return counts
    return shares


def rewrite_delimiter(line: str, shares: Sequence[int] | None) -> str | None:
    """구분 줄 하나의 줄표만 바꾼다 — shares가 None이면 자동. 줄 머리(들여쓰기 · ">")와 맞춤의 콜론은 그대로고, 빈칸으로 채운 칸은 그 폭을 지켜 위아래 줄과 세로줄이 맞은 채다.
    구분 줄이 아니거나 열 수가 shares와 다르면 None."""
    body = line.lstrip(" \t>")
    pieces = body.split("|")
    marked = [at for at, piece in enumerate(pieces) if piece.strip() or 0 < at < len(pieces) - 1]  # 바깥 "|"의 앞뒤는 칸이 아니다
    if len(pieces) == 1 or not all(_MARK_RE.fullmatch(pieces[at].strip()) for at in marked) or (shares is not None and len(shares) != len(marked)):
        return None
    counts = (AUTO_DASHES,) * len(marked) if shares is None else pick_weights(shares)
    for at, count in zip(marked, counts, strict=True):
        pieces[at] = _rewrite_mark(pieces[at], count)
    return line[: len(line) - len(body)] + "|".join(pieces)


def _rewrite_mark(piece: str, count: int) -> str:
    lead = piece[: len(piece) - len(piece.lstrip())]
    mark = lead + _format_mark(_read_align(piece), count)
    return f"{mark} ".ljust(len(piece)) if piece[-1:].isspace() else mark


def format_table(grid: TableGrid, *, indent: str = "", max_pad: int | None = None) -> str:
    """격자를 파이프 표로 — 덮인 칸은 owner와 같은 열이면 "^^", 아니면 길이 0 조각. 열 너비는 표시 너비로 맞추되 빈칸으로만 채운다: 구분 줄의 줄표 수는 폭이라 글의 길이를 따라가지 않는다.
    max_pad면 열 너비를 그 칸까지만 맞춘다 — 긴 칸 하나 때문에 나머지 줄이 공백으로 부풀지 않게(Word에서 들여온 표). 격자를 바깥에서 받았으면 measure_table을 먼저 본다."""
    lines, widths = _lay_out(grid, max_pad)
    return "\n".join(_format_row(texts, widths, indent) for texts in lines)


def measure_table(grid: TableGrid) -> int:
    """format_table이 쓸 글자 수를 글을 짓기 전에 — 모든 줄을 가장 긴 칸에 맞춰 채우니, 긴 칸 하나와 많은 줄이면 받은 글의 몇백 배가 된다."""
    lines, widths = _lay_out(grid, None)
    pads = ((len(text) + 2 + max(0, widths[c] - _measure(text))) for texts in lines for c, text in enumerate(texts) if text is not None)
    return sum(pads) + sum(len(texts) + 1 for texts in lines) + len(lines) - 1  # 칸 + 세로줄 + 줄바꿈


def _lay_out(grid: TableGrid, max_pad: int | None) -> tuple[list[list[str | None]], list[int]]:
    """(쓸 줄마다의 칸 글 — 구분 줄까지, 열마다 채울 너비). 너비는 칸 글만 본다: 줄표 수까지 따라가면 긴 줄표 하나에 모든 줄이 그만큼 부푼다. 그래서 구분 줄은 다른 줄보다 길 수 있다."""
    owners = _find_owners(grid)
    lines: list[list[str | None]] = [
        [
            (MERGE_UP if owners.get((r, c), (r, c))[1] == c else None) if cell.covered else _escape_cell(cell.text)
            for c, cell in enumerate(row)
        ]
        for r, row in enumerate(grid.rows)
    ]
    widths = [len(_format_mark(align, AUTO_DASHES)) for align in grid.aligns]
    for texts in lines:
        for c, text in enumerate(texts):
            if text is not None and c < len(widths):
                width = _measure(text)
                widths[c] = max(widths[c], width if max_pad is None else min(width, max_pad))
    counts = (AUTO_DASHES,) * len(grid.aligns) if grid.weights is None else pick_weights(grid.weights)
    lines.insert(grid.header_rows, [_format_mark(align, count) for align, count in zip(grid.aligns, counts, strict=True)])
    return lines, widths


def _format_row(texts: Sequence[str | None], widths: Sequence[int], indent: str) -> str:
    pieces = ["" if text is None else " " + text + " " * (widths[c] - _measure(text)) + " " for c, text in enumerate(texts)]
    return indent + "|" + "|".join(pieces) + "|"


def _format_mark(align: Align, count: int) -> str:
    """구분 줄의 칸 하나 — 콜론은 맞춤이라 줄표 수에 들지 않는다."""
    return (":" if align in ("left", "center") else "") + "-" * count + (":" if align in ("right", "center") else "")


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", "<br>")


def _measure(text: str) -> int:
    return len(text) if text.isascii() else sum(2 if unicodedata.east_asian_width(ch) in WIDE else 1 for ch in text)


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
    """격자 꼴 오류 설명(빈 목록 = 파이프 표로 쓰고 다시 읽으면 같은 격자 — 폭은 같은 %) — API 경계가 쓴다. 칸 위치는 0부터."""
    width = len(grid.aligns)
    problems: list[str] = []
    if width == 0:
        problems.append("the table has no columns")
    if not grid.rows:
        problems.append("the table has no rows")
    if grid.header_rows != 1:
        problems.append("a pipe table has exactly one header row")
    if grid.weights is not None and len(grid.weights) != width:
        problems.append(f"the table has {len(grid.weights)} column widths, expected {width}")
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
            if not grid.rows[spot[0]][spot[1]].covered or spot in covered_by:  # 하나면 된다 — 끝까지 세면 겹친 큰 칸 여럿으로 몇십억 번을 돌게 할 수 있다
                return [*problems, f"{where}: the span overlaps row {spot[0]}, column {spot[1]}"]
            covered_by[spot] = (r, c)
    return problems
