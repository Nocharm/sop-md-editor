"""표 — Word 표를 격자로 고르고(어긋난 세로줄 · 병합), 문서에서 하는 일로 갈래를 정한다(D56 · D57).

실사례의 표는 자료 표보다 글을 담는 틀이 많다 — 장 제목 띠, 칸 하나가 수백 자인 단계 표, 본문을 감싼 틀. 푸는 것은 꼴이 확실할 때만이고
애매하면 표 그대로 둔다(표로 둔 것이 틀려도 글은 남는다). 여기서는 판정만 하고, 표를 블록으로 펴는 일은 blocks.py가 한다.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property

from app.word.clauses import APPENDIX_RE, CHAPTER_RE, LINE_LETTER_RE, NumberMark, has_measure, is_sentence, is_unit, read_mark, read_parts
from app.word.text import ICON_MAX_EMU, detect_lang, read_node_text, read_number_label
from app.word.types import Break, DrawingRef, ImageRef, Node, Paragraph, Run, Table

SNAP_TWIPS = 113  # 약 2 mm — 이보다 좁은 격자 열은 세로줄이 어긋나 생긴 것으로 보고 옆 열에 붙인다(D57)
MAX_BAND_CHARS = 120  # 띠 표 제목 칸의 글자 수
MAX_PART_TITLE_CHARS = 60  # 한 칸짜리 표가 부분 제목("Process Flow")일 수 있는 글자 수 — 넘으면 알림 상자의 글이다
MAX_HEAD_CHARS = 30  # Word가 머리 행이라고 적은 칸이 열 이름일 수 있는 글자 수 — 이보다 길거나 숫자가 있으면 내용이라 버리지 않는다
MAX_HEAD_DEPTH = 3  # 여러 줄 머리를 한 줄로 접는 줄 수 — 이보다 깊게 이어진 병합은 머리가 아니라 자료다
MIN_PAIR_ROWS = 3  # 머리 글 없이 국문 | 영문 표로 보려면 두 칸에 다 글이 있는 행이 이만큼은 있어야 한다
PAIR_SHARE = 0.7  # 그 행 가운데 서로의 번역인 비율 — "국문 | 영문" 머리가 있으면 절반
MIN_PAIR_WORDS = 3  # 영문 칸에 있어야 하는 낱말 수(수 · 단위 빼고) — "온도 | 2 ~ 8 °C"를 번역으로 보지 않게

KO_HEADS = frozenset({"국문", "한글", "한국어", "korean", "kor", "ko"})
EN_HEADS = frozenset({"영문", "영어", "english", "eng", "en"})
TOC_TITLES = frozenset({"목차", "차례", "tableofcontents", "contents"})
LABEL_WORDS = frozenset({"keypoint", "keypoints", "핵심", "핵심사항", "주의", "주의사항"})  # 단계 표에서 행 전체를 쓰는 이름표
# 단계 표 · 항목 표의 머리 행 낱말 — 모든 칸이 이 낱말일 때만 머리 행으로 보고 버린다("준비물 | 장갑"을 머리로 버리면 글을 잃는다)
_HEAD_WORDS = frozenset({
    "단위업무", "단위작업", "세부업무", "세부업무내용", "세부내용", "업무내용", "작업내용", "내용", "구분", "분류", "항목", "요구사항", "단계", "순서", "절차", "작업",
    "번호", "기준", "비고", "설명", "activity", "activities", "description", "descriptions", "category", "requirement", "requirements", "step", "steps", "procedure",
    "process", "item", "items", "task", "tasks", "detail", "details", "no", "criteria", "remark", "remarks", "instruction", "instructions", "method", "methods",
    "action", "actions", "할일", "방법", "세부사항", "상세내용", "작업명", "작업순서", "점검항목", "점검내용", "확인사항", "작업단계", "작업방법", "작업절차", "업무", "업무단계", "업무절차",
    "세부작업", "세부절차", "수행내용", "수행방법", "조작", "조작방법", "점검방법", "시험방법", "공정", "공정단계", "상세", "상세설명", "operation", "operations", "work", "stage",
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
    def label(self) -> str:
        """글이 없는 칸의 자동 번호("No." 열) — 글이 있으면 번호는 그 글의 것이라 ""."""
        return "" if self.text else next((label for node in self.nodes if isinstance(node, Paragraph) and (label := read_number_label(node))), "")

    @property
    def shown(self) -> str:
        """사람이 보는 글 — 글이 없으면 자동 번호."""
        return self.text or self.label

    @cached_property
    def tables(self) -> list[Table]:
        return [node for node in self.nodes if isinstance(node, Table)]

    @cached_property
    def has_figure(self) -> bool:
        return any(has_figure(node) for node in self.nodes)

    @cached_property
    def has_object(self) -> bool:
        return any(has_object(node) for node in self.nodes)

    @cached_property
    def mark(self) -> NumberMark | None:
        """칸의 첫 글에서 읽은 번호."""
        first = next((node for node in self.nodes if isinstance(node, Paragraph) and (read_node_text(node) or node.number and node.number.label)), None)
        return read_mark(read_node_text(first), first.number, is_styled=False) if first is not None else None

    @property
    def is_filled(self) -> bool:
        return bool(self.shown) or self.has_object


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


def has_figure(node: Node) -> bool:
    if isinstance(node, Table):
        return any(has_figure(child) for row in node.rows for cell in row.cells for child in cell.nodes)
    return any(isinstance(run, DrawingRef) or (isinstance(run, ImageRef) and not is_icon(run)) for run in node.runs)


def has_object(node: Node) -> bool:
    """글 말고 놓인 것이 있나 — 그림 · 아이콘 · 각주 · 도형 · 글상자 · 수식 · 읽지 못한 그래픽. 글만 보고 버리거나 빈 칸으로 보면 함께 사라진다."""
    if isinstance(node, Table):
        return any(has_object(child) for row in node.rows for cell in row.cells for child in cell.nodes)
    return any(not isinstance(run, Run | Break) for run in node.runs)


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
    flagged = next((index for index, row in enumerate(table.rows) if not row.is_header), len(table.rows))
    grid.flagged_rows = flagged if flagged < len(table.rows) else 0  # 모든 행에 머리 표시를 건 표 — 접으면 행이 사라져 표시를 믿지 않는다
    grid.header_rows, grid.is_headerless = _find_header(grid)
    return grid


def _pick_visible(nodes: Sequence[Node]) -> list[Node]:
    return [node for node in nodes if read_node_text(node) or has_object(node) or isinstance(node, Paragraph) and read_number_label(node)]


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
    """(머리 행 수, 머리가 없나) — 파이프 표의 머리는 한 줄이고 몸 행과 합칠 수 없다(D2). 여러 줄은 병합으로 이어진 머리일 때만 접는다 — 병합 없이 표시만 걸린
    둘째 줄부터는 몸으로 두고, 병합이 자료까지 내려가면 머리가 없는 표로 둔다(행이 사라지지 않게)."""
    rows, count = grid.rows, len(grid.rows)
    if count < 2 or not any(cell.is_filled for cell in rows[0]):
        return 1, True
    depth = 1
    while depth < count and (reach := max(cell.row + cell.rowspan for row in rows[:depth] for cell in row)) > depth:
        depth = reach
    if depth > 1:
        return (depth, False) if depth < count and depth <= MAX_HEAD_DEPTH and _is_stacked(rows[:depth]) else (1, True)
    if any(cell.colspan > 1 for cell in rows[0]) and 1 < grid.flagged_rows <= MAX_HEAD_DEPTH and _is_stacked(rows[: grid.flagged_rows]):
        return grid.flagged_rows, False
    return 1, not grid.flagged_rows and _is_value_row(grid)


def _is_stacked(rows: Sequence[Sequence[Cell]]) -> bool:
    """여러 줄 머리의 꼴인가 — 묶음 이름("온도") 아래에 갈래 이름("하한 | 상한")이 있고, 나머지는 끝까지 내려온 칸이다. 접으면 묶음 이름은 열마다 되풀이되니 글뿐이어야 한다."""
    if any(cell.has_object for row in rows for cell in row):
        return False
    groups = {col for cell in rows[0] if cell.rowspan == 1 and cell.colspan > 1 for col in range(cell.col, cell.col + cell.colspan)}
    below = [cell for row in rows[1:] for cell in row]
    return bool(groups) and all(cell.col in groups and len(cell.text) <= MAX_PART_TITLE_CHARS and not cell.tables or not cell.is_filled for cell in below)


def _is_value_row(grid: Grid) -> bool:
    """첫 행이 값인가 — "범위 | 10 °C 이하"처럼 첫 행 값 칸과 그 아래 칸들이 단위 붙은 수이거나, 첫 칸이 1 · 2 · 3으로 세는 차례다."""
    if [row[0].shown.rstrip(".)") for row in grid.rows[:2] if row] == ["1", "2"]:
        return True
    for first in grid.rows[0]:
        below = [cell for row in grid.rows[1:] for cell in row if cell.col == first.col]
        if first.col and has_measure(first.text) and below and sum(has_measure(cell.text) for cell in below) * 2 >= len(below):
            return True
    return False


# --- 갈래 ---


def classify_table(grid: Grid, *, is_wi: bool, opens_columns: bool | None = None) -> str:
    """empty(빈 양식) · band(장 제목 띠) · toc(목차 표) · frame(틀 · 한 칸) · columns(국문 | 영문) · steps(단계 표) · category(칸 안에 표) · data.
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
    if grid.n_cols != 2 or any(cell.col and cell.rowspan > 1 for cell in grid.cells):
        return "data"  # 셋째 열이나 여러 행에 걸친 내용은 행 · 열로만 짝을 안다(D56은 두 열만 푼다)
    if _is_step_table(grid, is_wi=is_wi):
        return "steps"
    return "category" if any(cell.tables for cell in grid.cells) else "data"


def _is_step_table(grid: Grid, *, is_wi: bool) -> bool:
    """첫 칸이 조항 번호 · Chapter · WI 줄 글자인 두 열 표. 모르는 머리 행("절 번호 | 변경 내용")이 있거나 두 칸이 같은 번호로 시작하면(변경 전 | 변경 후) 아니다."""
    numbers = 0
    letters: list[Cell] = []  # 줄 글자 옆의 내용 칸
    for index, row in enumerate(grid.rows):
        first = row[0] if row else None
        if first is None or first.col:
            continue
        if is_step_cell(first) or _is_chapter(first):
            if len(row) == 2 and row[1].mark is not None and first.mark is not None and row[1].mark.parts == first.mark.parts:
                return False
            numbers += 1
        elif len(row) == 1:
            continue
        elif is_wi and is_line_letter(first):
            letters.append(row[1])
        elif not numbers and not letters and first.is_filled and not _is_named_row(grid, index) and fold_name(first.text) not in LABEL_WORDS:
            return False
    is_value = all(has_measure(cell.text) and not is_sentence(cell.text) for cell in letters)  # "A | 300 L"의 A는 탱크 이름이다
    return numbers > 0 or len(letters) > 1 and not is_value


def _is_chapter(cell: Cell) -> bool:
    return CHAPTER_RE.match(cell.text) is not None and not is_sentence(cell.text)


def is_step_cell(cell: Cell) -> bool:
    """단계 표의 첫 칸 — 두 마디 이상 조항 번호이거나, 그런 띠 표를 품었다."""
    if any((band := read_band(build_grid(table))) is not None and band[0].kind == "clause" for table in cell.tables):
        return True
    return cell.mark is not None and cell.mark.kind == "clause" and len(cell.mark.parts) > 1


def is_line_letter(cell: Cell) -> bool:
    return LINE_LETTER_RE.fullmatch(cell.shown) is not None and not cell.tables


def read_band(grid: Grid) -> tuple[NumberMark, Cell] | None:
    """띠 표 — 한 행, 첫 칸이 번호뿐이고 마지막 칸이 제목이며 셋이면 가운데는 글이 없다. (번호, 제목 칸)을 돌려준다. 두 칸에 한 마디("12 | 합계")는 값 표다."""
    if len(grid.rows) != 1 or not 2 <= len(grid.rows[0]) <= 3:
        return None
    first, *middle, title = grid.rows[0]
    if any(cell.shown for cell in middle) or not _is_band_title(title) or any(cell.tables or cell.has_figure for cell in grid.rows[0]):
        return None
    label = first.shown
    parts = read_parts(label)
    is_outline = first.mark is not None and first.mark.kind == "clause" and first.mark.source == "auto"  # 여러 단 자동 번호는 한 마디여도 장 번호다
    if parts and parts[0] and (middle or len(parts) > 1 or is_outline) and not is_unit(title.text):
        is_decimal = len(parts) == 2 and parts[1] == 0  # "2.0 | | 적용 범위" — 장마다 .0을 붙이는 문서에서만 장이다
        if parts[-1] != 0 or is_decimal:
            return NumberMark("clause", parts[:1] if is_decimal else parts, label, source="band", is_decimal=is_decimal), title
    if middle and APPENDIX_RE.fullmatch(label + " "):
        return NumberMark("appendix", label=label, source="band"), title
    return None


def _is_band_title(cell: Cell) -> bool:
    """제목 한 줄인가 — 언어마다 한 줄씩은 되지만, 문단이 더 있거나 목록이면 단계의 내용이다(한 행짜리 단계 표)."""
    lines = [node for node in cell.nodes if isinstance(node, Paragraph) and (read_node_text(node) or node.number is not None)]
    langs = {detect_lang(read_node_text(node)) for node in lines}
    return 0 < len(cell.text) <= MAX_BAND_CHARS and len(lines) == len(langs) and all(node.number is None for node in lines)


def find_lang_columns(grid: Grid, *, is_known: bool = False) -> tuple[int, int] | None:
    """국문 | 영문 두 열이 본문인 표의 (국문 열, 영문 열) — 행마다 두 칸이 서로의 번역일 때. 머리 글이 "국문 | 영문"이어도 낱말뿐인 용어집은 표로 둔다.
    is_known이면(두 열 문서로 이미 정했다) 행 수 · 문장 꼴을 묻지 않고 칸의 언어만 본다."""
    if grid.n_cols != 2 or any(cell.rowspan > 1 for cell in grid.cells):
        return None
    heads = [fold_name(cell.text) for cell in grid.rows[0]]
    is_named = len(heads) == 2 and (heads[0] in KO_HEADS and heads[1] in EN_HEADS or heads[0] in EN_HEADS and heads[1] in KO_HEADS)
    pairs = [(row[0].text, row[1].text) for row in grid.rows[int(is_named) :] if len(row) == 2 and row[0].text and row[1].text]
    if not pairs or not (is_named or is_known) and len(pairs) < MIN_PAIR_ROWS:
        return None
    is_twin = _is_two_languages if is_known else _is_translated
    for ko, en in ((0, 1), (1, 0)):
        if sum(is_twin(pair[ko], pair[en]) for pair in pairs) >= (0.5 if is_named else PAIR_SHARE) * len(pairs):
            return ko, en
    return None


def _is_two_languages(ko: str, en: str) -> bool:
    return detect_lang(ko) == "ko" and detect_lang(en) == "en"


def _is_translated(ko: str, en: str) -> bool:
    """두 칸이 서로의 번역인 본문인가 — 같은 조항 번호로 시작하거나, 국문 문장과 영문 글이다."""
    if not _is_two_languages(ko, en):
        return False
    marks = [read_mark(text, None, is_styled=False) for text in (ko, en)]
    if all(mark is not None and mark.kind == "clause" for mark in marks) and marks[0].parts == marks[1].parts:  # type: ignore[union-attr]
        return True
    words = [word for word in re.findall(r"[A-Za-z]{2,}", en) if not is_unit(word)]
    return is_sentence(ko) and (is_sentence(en) or len(words) >= MIN_PAIR_WORDS)


def is_head_row(grid: Grid, index: int) -> bool:
    """단계 표를 풀며 버려도 되는 머리 행인가 — 이름뿐일 때만. 그림 · 각주나 수("내용 (0.5 bar 이하)")가 든 행은 버리면 그것까지 사라진다."""
    row = grid.rows[index]
    return _is_named_row(grid, index) and not any(cell.has_object or len(cell.text) > MAX_HEAD_CHARS or re.search(r"\d", cell.text) for cell in row)


def _is_named_row(grid: Grid, index: int) -> bool:
    """단계 표 · 항목 표의 머리 행("단위 업무 | 세부 업무 내용")인가 — 칸이 모두 머리 낱말이거나, Word가 머리라고 적은 짧은 이름들이다."""
    row = grid.rows[index]
    if len(row) < 2 or any(cell.tables or cell.label or not cell.text for cell in row):
        return False
    if index < grid.flagged_rows and all(len(cell.text) <= MAX_HEAD_CHARS and not re.search(r"\d", cell.text) for cell in row):
        return True
    return all(any(fold_name(part) in _HEAD_WORDS for part in _split_names(cell.text)) for cell in row)


def _split_names(text: str) -> list[str]:
    """머리 글의 이름들 — "세부 내용 (Description)" · "단계 Step"처럼 두 언어로 적은 것은 언어마다."""
    return [part for part in (text, *re.split(r"[()/|]", text), re.sub(r"[^가-힣\s]", "", text), re.sub(r"[^A-Za-z\s]", "", text)) if part.strip()]


def fold_name(text: str) -> str:
    return re.sub(r"[\s.:]+", "", text).casefold()
