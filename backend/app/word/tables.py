"""표 — Word 표를 격자로 고르고(어긋난 세로줄 · 병합), 문서에서 하는 일로 갈래를 정한다(D56 · D57).

실사례의 표는 자료 표보다 글을 담는 틀이 많다 — 장 제목 띠, 칸 하나가 수백 자인 단계 표, 본문을 감싼 틀. 푸는 것은 꼴이 확실할 때만이고
애매하면 표 그대로 둔다(표로 둔 것이 틀려도 글은 남는다). 여기서는 판정만 하고, 표를 블록으로 펴는 일은 blocks.py가 한다.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property

from app.word.clauses import APPENDIX_RE, CHAPTER_RE, LINE_LETTER_RE, NumberMark, has_measure, is_sentence, is_unit, read_mark, read_parts
from app.word.text import ICON_MAX_EMU, clean_text, detect_lang
from app.word.types import DrawingRef, ImageRef, Node, Paragraph, Run, Table, TextBox, get_shape_text

SNAP_TWIPS = 113  # 약 2 mm — 이보다 좁은 격자 열은 세로줄이 어긋나 생긴 것으로 보고 옆 열에 붙인다(D57)
MAX_BAND_CHARS = 120  # 띠 표 제목 칸의 글자 수
MAX_PART_TITLE_CHARS = 60  # 한 칸짜리 표가 부분 제목("Process Flow")일 수 있는 글자 수 — 넘으면 알림 상자의 글이다
MAX_HEAD_CHARS = 30  # Word가 머리 행이라고 적은 칸이 열 이름일 수 있는 글자 수 — 이보다 길거나 숫자가 있으면 내용이라 버리지 않는다
MIN_PAIR_ROWS = 3  # 머리 글 없이 국문 | 영문 표로 보려면 두 칸에 다 글이 있는 행이 이만큼은 있어야 한다
PAIR_SHARE = 0.7  # 그 행 가운데 국문 | 영문인 비율
MIN_PAIR_WORDS = 3  # 영문 칸 낱말 수의 가운데 값 — "제조사 | Maker X" 같은 항목 표를 집지 않게

KO_HEADS = frozenset({"국문", "한글", "한국어", "korean", "kor", "ko"})
EN_HEADS = frozenset({"영문", "영어", "english", "eng", "en"})
TOC_TITLES = frozenset({"목차", "차례", "tableofcontents", "contents"})
# 단계 표 · 항목 표의 머리 행 낱말 — 모든 칸이 이 낱말일 때만 머리 행으로 보고 버린다("준비물 | 장갑"을 머리로 버리면 글을 잃는다)
_HEAD_WORDS = frozenset({
    "단위업무", "단위작업", "세부업무", "세부업무내용", "세부내용", "업무내용", "작업내용", "내용", "구분", "분류", "항목", "요구사항", "단계", "순서", "절차", "작업",
    "번호", "기준", "비고", "설명", "activity", "activities", "description", "descriptions", "category", "requirement", "requirements", "step", "steps", "procedure",
    "process", "item", "items", "task", "tasks", "detail", "details", "no", "criteria", "remark", "remarks", "instruction", "instructions", "method", "methods",
    "action", "actions", "할일", "방법", "세부사항", "상세내용", "작업명", "작업순서", "점검항목", "점검내용", "확인사항",
})


@dataclass
class Cell:
    """격자 칸 하나 — nodes는 병합에 덮인 칸의 글까지 이어 붙인 것."""

    row: int
    col: int
    colspan: int
    rowspan: int
    nodes: list[Node]

    @cached_property
    def text(self) -> str:
        return " ".join(text for node in self.nodes if (text := read_node_text(node)))

    @cached_property
    def tables(self) -> list[Table]:
        return [node for node in self.nodes if isinstance(node, Table)]

    @cached_property
    def has_figure(self) -> bool:
        return any(has_figure(node) for node in self.nodes)

    @cached_property
    def mark(self) -> NumberMark | None:
        """칸의 첫 글에서 읽은 번호."""
        first = next((node for node in self.nodes if isinstance(node, Paragraph) and (read_node_text(node) or node.number and node.number.label)), None)
        return read_mark(read_node_text(first), first.number, is_styled=False) if first is not None else None

    @property
    def is_filled(self) -> bool:
        return bool(self.text) or self.has_figure


@dataclass
class Grid:
    n_cols: int
    rows: list[list[Cell]]  # 행마다 그 행에서 시작하는 칸 — 위에서 내려온 병합에 덮인 자리는 없다
    header_rows: int = 1
    is_headerless: bool = False  # 첫 행이 머리가 아니다 — 파이프 표에는 빈 머리 행을 둔다
    is_reshaped: bool = False  # 어긋난 칸의 글을 옆 칸으로 옮겼다
    flagged_rows: int = field(default=0)  # Word가 머리 행이라고 적은 앞 행 수

    @property
    def cells(self) -> list[Cell]:
        return [cell for row in self.rows for cell in row]


def read_node_text(node: Node) -> str:
    """노드 안의 모든 글(숨긴 글 빼고) — 판정용 줄글."""
    if isinstance(node, Table):
        return " ".join(text for row in node.rows for cell in row.cells for child in cell.nodes if (text := read_node_text(child)))
    out: list[str] = []
    for run in node.runs:
        if isinstance(run, Run):
            out.append("" if run.hidden else run.text)
        elif isinstance(run, TextBox):
            out.extend(f" {read_node_text(child)} " for child in run.nodes)
        elif isinstance(run, DrawingRef):
            out.extend(f" {get_shape_text(shape)} " for shape in run.drawing.shapes)
        else:
            out.append(" ")
    return clean_text("".join(out)).strip()


def has_figure(node: Node) -> bool:
    if isinstance(node, Table):
        return any(has_figure(child) for row in node.rows for cell in row.cells for child in cell.nodes)
    return any(isinstance(run, DrawingRef) or (isinstance(run, ImageRef) and not is_icon(run)) for run in node.runs)


def is_icon(ref: ImageRef) -> bool:
    return ref.cx is not None and ref.cy is not None and ref.cx < ICON_MAX_EMU and ref.cy < ICON_MAX_EMU


# --- 격자 ---


def build_grid(table: Table) -> Grid:
    columns = _snap_columns(table)
    grid = Grid(max(columns.values(), default=0) or 1, [])
    open_cells: dict[int, Cell] = {}  # 아래로 이어지는 병합 — 시작 열 → 칸
    for row_index, row in enumerate(table.rows):
        line: list[Cell] = []
        still_open: dict[int, Cell] = {}
        stray: list[Node] = []  # 붙인 열에 끼어 폭이 없어진 칸의 글 — 다음 칸 앞에, 없으면 앞 칸 뒤에 둔다
        for raw in row.cells:
            col, end = columns[raw.col], columns[raw.col + raw.span]
            above = open_cells.get(col)
            if end == col:
                stray.extend(_pick_visible(raw.nodes))
            elif raw.v_merge == "continue" and above is not None and above.colspan == end - col:
                above.rowspan += 1
                still_open[col] = above
                hidden = [*stray, *_pick_visible(raw.nodes)]  # Word는 병합에 덮인 칸의 글을 감춘다 — 버리지 않고 합친 칸에 잇는다
                above.nodes.extend(hidden)
                grid.is_reshaped = grid.is_reshaped or bool(hidden)
                stray = []
            else:
                cell = Cell(row_index, col, end - col, 1, [*stray, *raw.nodes])
                grid.is_reshaped = grid.is_reshaped or bool(stray)
                stray = []
                line.append(cell)
                if raw.v_merge == "restart":
                    still_open[col] = cell
        if stray:
            grid.is_reshaped = True
            if line:
                line[-1].nodes.extend(stray)
            else:
                line.append(Cell(row_index, 0, grid.n_cols, 1, stray))
        grid.rows.append(line)
        open_cells = still_open
    grid.flagged_rows = next((index for index, row in enumerate(table.rows) if not row.is_header), len(table.rows))
    grid.header_rows, grid.is_headerless = _find_header(grid)
    return grid


def _pick_visible(nodes: Sequence[Node]) -> list[Node]:
    return [node for node in nodes if read_node_text(node) or has_figure(node)]


def _snap_columns(table: Table) -> dict[int, int]:
    """격자선 → 새 열 자리 — 2 mm 안 되게 붙은 세로줄은 하나로."""
    edges = sorted({edge for row in table.rows for cell in row.cells for edge in (cell.col, cell.col + cell.span)} | {0})
    has_widths = bool(table.widths) and min(table.widths) > 0 and edges[-1] <= len(table.widths)
    spots: dict[int, int] = {}
    count = 0
    last = 0
    for edge in edges:
        at = sum(table.widths[:edge]) if has_widths else edge * SNAP_TWIPS
        if not spots or at - last >= SNAP_TWIPS:
            spots[edge], last = count, at
            count += 1
        else:
            spots[edge] = count - 1
    return spots


def _find_header(grid: Grid) -> tuple[int, bool]:
    """(머리 행 수, 머리가 없나) — 머리 행은 몸 행과 합칠 수 없어(D2) 첫 행이 아래로 병합됐으면 여러 줄 머리이거나 머리가 없는 표다."""
    rows, count = grid.rows, len(grid.rows)
    if count < 2 or not rows[0]:
        return 1, True
    if grid.flagged_rows:
        wanted = min(grid.flagged_rows, count - 1)
        depth = max((cell.row + cell.rowspan for row in rows[:wanted] for cell in row), default=wanted)
        return (max(depth, wanted), False) if depth < count else (1, True)
    depth = max(cell.rowspan for cell in rows[0])
    if depth > 1:
        groups = {col for cell in rows[0] if cell.rowspan == 1 and cell.colspan > 1 for col in range(cell.col, cell.col + cell.colspan)}
        is_stacked = depth < count and bool(groups) and all(cell.rowspan == depth or cell.col in groups for cell in rows[0])
        below = [cell for row in rows[1:depth] for cell in row]
        return (depth, False) if is_stacked and all(cell.col in groups and len(cell.text) <= MAX_PART_TITLE_CHARS for cell in below) else (1, True)
    return 1, _is_value_row(grid)


def _is_value_row(grid: Grid) -> bool:
    """첫 행이 값인가 — "범위 | 10 °C 이하"처럼 첫 행 값 칸과 그 아래 칸들이 단위 붙은 수이거나, 첫 칸이 1 · 2 · 3으로 세는 차례다."""
    if [row[0].text for row in grid.rows[:2] if row] == ["1", "2"]:
        return True
    for first in grid.rows[0]:
        below = [cell for row in grid.rows[1:] for cell in row if cell.col == first.col]
        if first.col and has_measure(first.text) and below and sum(has_measure(cell.text) for cell in below) * 2 >= len(below):
            return True
    return False


# --- 갈래 ---


def classify_table(grid: Grid, *, is_wi: bool, opens_columns: bool | None = None) -> str:
    """empty · band(장 제목 띠) · toc(목차 표) · frame(틀 · 한 칸) · columns(국문 | 영문) · steps(단계 표) · category(칸 안에 표) · data.
    opens_columns는 두 열 표를 columns로 볼지 이미 정했을 때 — False면 보지 않고, True면 행이 적거나 글이 짧아도 본다."""
    if not any(cell.is_filled for cell in grid.cells):
        return "empty"
    if read_band(grid) is not None:
        return "band"
    if {"language", "chapter"} <= {fold_name(cell.text) for cell in grid.rows[0]}:
        return "toc"
    if all(len(row) <= 1 and all(cell.colspan == grid.n_cols for cell in row) for row in grid.rows):
        return "frame"
    if opens_columns is not False and find_lang_columns(grid, is_known=bool(opens_columns)) is not None:
        return "columns"
    is_two_sided = all(len(row) <= 2 for row in grid.rows)
    has_nested = any(cell.tables for cell in grid.cells)
    firsts = [row[0] for row in grid.rows if row and row[0].col == 0]
    if any(CHAPTER_RE.match(cell.text) and not is_sentence(cell.text) for cell in firsts if is_two_sided or len(grid.rows[cell.row]) == 1):
        return "steps"
    if any(is_step_cell(cell) for cell in firsts) and (is_two_sided or has_nested or any(cell.has_figure for cell in grid.cells)):
        return "steps"
    letters = sum(is_line_letter(cell) for cell in firsts)
    if is_wi and is_two_sided and letters >= 2 and (len(grid.rows[0]) == 1 or is_line_letter(grid.rows[0][0])):  # "탱크 | 용량" 아래의 A · B는 값이다
        return "steps"
    return "category" if has_nested and is_two_sided else "data"


def is_step_cell(cell: Cell) -> bool:
    """단계 표의 첫 칸 — 두 마디 이상 조항 번호이거나, 그런 띠 표를 품었다."""
    if any((band := read_band(build_grid(table))) is not None and band[0].kind == "clause" for table in cell.tables):
        return True
    return cell.mark is not None and cell.mark.kind == "clause" and len(cell.mark.parts) > 1


def is_line_letter(cell: Cell) -> bool:
    return LINE_LETTER_RE.fullmatch(cell.text) is not None and not cell.tables


def read_band(grid: Grid) -> tuple[NumberMark, Cell] | None:
    """띠 표 — 한 행, 첫 칸이 번호뿐이고 마지막 칸이 제목(셋이면 가운데는 빈 칸). (번호, 제목 칸)을 돌려준다."""
    if len(grid.rows) != 1 or not 2 <= len(grid.rows[0]) <= 3:
        return None
    first, *middle, title = grid.rows[0]
    if any(cell.text for cell in middle) or not 0 < len(title.text) <= MAX_BAND_CHARS or any(cell.tables or cell.has_figure for cell in grid.rows[0]):
        return None
    label = first.text or next((node.number.label for node in first.nodes if isinstance(node, Paragraph) and node.number), "")
    parts = read_parts(label)
    if parts and parts[0] and not is_unit(title.text):
        while len(parts) > 1 and parts[-1] == 0:
            parts = parts[:-1]
        return NumberMark("clause", parts, label, source="band"), title
    if len(grid.rows[0]) == 3 and APPENDIX_RE.fullmatch(label + " "):
        return NumberMark("appendix", label=label, source="band"), title
    return None


def find_lang_columns(grid: Grid, *, is_known: bool = False) -> tuple[int, int] | None:
    """국문 | 영문 두 열 표의 (국문 열, 영문 열) — 머리 글이 그렇거나, 두 칸이 다 찬 행의 대부분이 한 언어씩일 때(is_known이면 행 수 · 낱말 수를 묻지 않는다)."""
    if grid.n_cols != 2:
        return None
    heads = [fold_name(cell.text) for cell in grid.rows[0]]
    if len(heads) == 2:
        if heads[0] in KO_HEADS and heads[1] in EN_HEADS:
            return 0, 1
        if heads[0] in EN_HEADS and heads[1] in KO_HEADS:
            return 1, 0
    pairs = [(row[0].text, row[1].text) for row in grid.rows if len(row) == 2 and row[0].text and row[1].text]
    for ko, en in ((0, 1), (1, 0)):
        hits = sum(detect_lang(pair[ko]) == "ko" and detect_lang(pair[en]) == "en" for pair in pairs)
        words = sorted(len(pair[en].split()) for pair in pairs)
        is_long = is_known and bool(pairs) or len(pairs) >= MIN_PAIR_ROWS and words[len(words) // 2] >= MIN_PAIR_WORDS
        if is_long and hits >= PAIR_SHARE * len(pairs):
            return ko, en
    return None


def is_head_row(grid: Grid, index: int) -> bool:
    """단계 표 · 항목 표의 머리 행("단위 업무 | 세부 업무 내용") — 칸이 모두 머리 낱말이거나, Word가 머리라고 적은 짧은 이름들."""
    row = grid.rows[index]
    if len(row) < 2 or any(cell.tables or cell.has_figure or not cell.text for cell in row):
        return False
    if index < grid.flagged_rows < len(grid.rows) and all(len(cell.text) <= MAX_HEAD_CHARS and not re.search(r"\d", cell.text) for cell in row):
        return True
    return all(any(fold_name(part) in _HEAD_WORDS for part in _split_names(cell.text)) for cell in row)


def _split_names(text: str) -> list[str]:
    """머리 글의 이름들 — "세부 내용 (Description)" · "단계 Step"처럼 두 언어로 적은 것은 언어마다."""
    return [part for part in (text, *re.split(r"[()/|]", text), re.sub(r"[^가-힣\s]", "", text), re.sub(r"[^A-Za-z\s]", "", text)) if part.strip()]


def fold_name(text: str) -> str:
    return re.sub(r"[\s.:]+", "", text).casefold()
