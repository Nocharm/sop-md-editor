"""Table tests — raw row split, merged grid reading, fallback, formatting and grid validation."""

from app.dialect import (
    GridCell,
    TableGrid,
    build_doc_tree,
    format_table,
    parse_document,
    read_table_grid,
    split_table_row,
    validate_grid,
)

MERGED_LINES = [
    "| 구분 | 값 || 비고 |",
    "|:---|:---:|---|---:|",
    "| a \\| b | x<br>y || c |",
    "| ^^ | 한글 | z | d |",
]


def test_split_table_row_keeps_zero_length() -> None:
    assert split_table_row("| a || b | |") == [" a ", "", " b ", " "]
    assert split_table_row(r"| a \| b | c |") == [r" a \| b ", " c "]
    assert split_table_row("a | b") == ["a ", " b"]
    assert split_table_row("  | a ||  ") == [" a ", ""]


def test_grid_colspan_and_rowspan() -> None:
    lines = ["| 구분 | 값 || 비고 |", "|---|---|---|---|", "| a | x || c |", "| ^^ | y | z | d |"]

    grid, issues = read_table_grid(lines, 0, [2, 3])

    assert issues == [] and grid.rows[0][1].colspan == 2 and grid.rows[0][2].covered
    assert grid.rows[1][0].rowspan == 2 and grid.rows[2][0].covered and grid.rows[1][1].colspan == 2
    assert grid.rows[2][1] == GridCell("y") and grid.rows[2][0] == GridCell("", covered=True)


def test_grid_reads_aligns_and_cell_text() -> None:
    grid, _ = read_table_grid(MERGED_LINES, 0, [2, 3])

    assert grid.aligns == ("left", "center", "", "right") and grid.header_rows == 1
    assert grid.rows[1][0].text == "a | b" and grid.rows[1][1].text == "x\ny"


def test_grid_fits_rows_to_the_delimiter() -> None:
    grid, issues = read_table_grid(["| a | b |", "|---|---|", "| 1 |", "| 1 | 2 | 3 |"], 0, [2, 3])

    assert issues == [] and [[c.text for c in row] for row in grid.rows] == [["a", "b"], ["1", ""], ["1", "2"]]


def test_grid_invalid_merges_fall_back_unmerged() -> None:
    for lines, code in [(["|| a |", "|---|---|"], "table_merge_no_left"),
                        (["| ^^ | a |", "|---|---|"], "table_merge_no_above"),
                        (["| a | b |", "|---|---|", "| ^^ | c |"], "table_merge_no_above"),
                        (["| a | b | c |", "|---|---|---|", "| x || y |", "| ^^ | z | w |"], "table_merge_not_rectangle")]:
        grid, issues = read_table_grid(lines, 0, list(range(2, len(lines))))

        assert issues[0].code == code and issues[0].severity == "block"
        assert all(c.colspan == c.rowspan == 1 and not c.covered for row in grid.rows for c in row)


def test_not_rectangle_points_at_the_row() -> None:
    lines = ["| a | b | c |", "|---|---|---|", "| x || y |", "| ^^ | z | w |"]

    _, issues = read_table_grid(lines, 0, [2, 3])

    assert [(i.code, i.line) for i in issues] == [("table_merge_not_rectangle", 3)]


def test_format_table_round_trips() -> None:
    grid, _ = read_table_grid(MERGED_LINES, 0, [2, 3])

    assert read_table_grid(format_table(grid).splitlines(), 0, [2, 3])[0] == grid


def test_format_table_aligns_columns_by_display_width() -> None:
    grid, _ = read_table_grid(MERGED_LINES, 0, [2, 3])

    assert format_table(grid, indent="> ").splitlines() == [
        "> | 구분   | 값     || 비고 |",
        "> | :---   | :---:  | --- | ---: |",
        "> | a \\| b | x<br>y || c    |",
        "> | ^^     | 한글   | z   | d    |",
    ]


def test_format_table_can_stop_padding_at_a_width() -> None:
    grid = TableGrid(aligns=("", ""), rows=((GridCell("항목"), GridCell("값")), (GridCell("무게"), GridCell("아주 긴 설명이 든 칸"))))

    assert format_table(grid, max_pad=6).splitlines() == ["| 항목 | 값     |", "| ---  | ---    |", "| 무게 | 아주 긴 설명이 든 칸 |"]
    assert format_table(grid, max_pad=100) == format_table(grid)


def test_validate_grid() -> None:
    good, _ = read_table_grid(MERGED_LINES, 0, [2, 3])
    assert validate_grid(good) == []

    short = TableGrid(aligns=("", ""), rows=((GridCell("a"), GridCell("b")), (GridCell("c"),)))
    loose = TableGrid(aligns=("", ""), rows=((GridCell("a"), GridCell("b")), (GridCell("c"), GridCell("", covered=True))))
    over = TableGrid(aligns=("", ""), rows=((GridCell("a", colspan=3), GridCell("", covered=True)),))
    header_down = TableGrid(aligns=("",), rows=((GridCell("a", rowspan=2),), (GridCell("", covered=True),)))
    caret = TableGrid(aligns=("",), rows=((GridCell("a"),), (GridCell("b"),), (GridCell("^^"),)))
    widths = TableGrid(aligns=("", ""), rows=((GridCell("a"), GridCell("b")),), weights=(4, 9, 7))
    for grid in (short, loose, over, header_down, caret, widths):
        assert validate_grid(grid), grid


def test_parsed_table_issues_point_at_source_lines() -> None:
    p = parse_document("문단\n\n> | a | b |\n> |---|---|\n> | x || y |\n> | ^^ | z | w |\n")

    assert [(i.code, i.line) for i in p.issues] == [("table_merge_not_rectangle", 5)]


def test_tree_table_drops_covered_cells() -> None:
    src = "| 구분 | 값 || 비고 |\n|---|---|---|---|\n| a | x || c |\n| ^^ | y | z | d |\n"

    table = build_doc_tree(parse_document(src), steps="clause")["blocks"][0]

    assert [[(cell["c"], cell["cs"], cell["rs"]) for cell in row["cells"]] for row in table["rows"]] == [
        [([{"t": "text", "v": "구분"}], 1, 1), ([{"t": "text", "v": "값"}], 2, 1), ([{"t": "text", "v": "비고"}], 1, 1)],
        [([{"t": "text", "v": "a"}], 1, 2), ([{"t": "text", "v": "x"}], 2, 1), ([{"t": "text", "v": "c"}], 1, 1)],
        [([{"t": "text", "v": "y"}], 1, 1), ([{"t": "text", "v": "z"}], 1, 1), ([{"t": "text", "v": "d"}], 1, 1)],
    ]
    assert [row["line"] for row in table["rows"]] == [0, 2, 3] and table["aligns"] == ["", "", "", ""]


def test_tree_table_in_a_list_item_starting_on_the_marker_line() -> None:
    table = build_doc_tree(parse_document("- | a || b |\n  |---|---|---|\n  | 1 | 2 | 3 |\n"), steps="clause")["blocks"][0]["items"][0]["blocks"][0]

    assert [len(row["cells"]) for row in table["rows"]] == [2, 3] and table["rows"][0]["cells"][0]["cs"] == 2


def test_a_span_stops_at_its_first_overlap() -> None:
    # 칸마다 끝까지 뻗은 격자 — 겹친 칸을 끝까지 세면 몇억 번을 돈다(표 창의 API는 누구나 부를 수 있다)
    rows, columns = 300, 100
    grid = TableGrid(("",) * columns, tuple(tuple(GridCell("", colspan=columns - c, rowspan=1 if r == 0 else rows - r) for c in range(columns)) for r in range(rows)))

    assert len(validate_grid(grid)) == rows * columns - 2  # one each — only the last cell of the head row and of the table span nothing
