"""칸 배치 — 여섯 장의 칸 골든, 자리 없는 상자 채우기(D45), 자동 배치(D46), 되돌아가는 화살표."""

from dataclasses import replace

from app.dialect.flowchart.cells import find_back_arrows, place_boxes
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.types import Arrow, Box, Flowchart
from tests.dialect.flowchart.mermaid_samples import CASES

# 알고리즘(D46)이 바뀌면 옛 초안의 그림이 달라진다 — 이 표를 고칠 때는 바뀐 그림을 눈으로 보고 까닭을 커밋에 적는다.
GOLDEN_CELLS = {
    "1-line6": {"A": (1, 1), "B": (2, 1), "C": (3, 1), "D": (4, 1), "E": (5, 1), "F": (6, 1)},
    "2-branch-merge": {"A": (1, 1), "B": (2, 1), "C": (3, 1), "D": (4, 1), "E": (3, 2), "F": (5, 1), "G": (6, 1)},
    "3-loop-back": {"A": (1, 1), "B": (2, 1), "C": (3, 1), "D": (4, 1), "E": (4, 2), "F": (5, 1), "G": (6, 1)},
    "4-three-decisions": {"A": (1, 1), "B": (2, 1), "C": (3, 1), "D": (4, 1), "E": (5, 1), "F": (3, 2), "G": (4, 2), "H": (6, 1), "I": (5, 2), "J": (7, 1)},
    "5-long-korean": {"A": (1, 1), "B": (2, 1), "C": (3, 1), "D": (4, 1), "E": (3, 2), "F": (5, 1)},
    "6-25-boxes": {
        "n1": (1, 1), "n2": (2, 1), "n3": (3, 1), "n4": (3, 2), "n5": (4, 1), "n6": (5, 1), "n7": (6, 1), "n8": (7, 1), "n9": (8, 1), "n10": (9, 1),
        "n11": (10, 1), "n12": (11, 1), "n13": (11, 2), "n14": (12, 2), "n15": (12, 1), "n16": (13, 1), "n17": (14, 1), "n18": (14, 2), "n19": (15, 1),
        "n20": (16, 1), "n21": (17, 1), "n22": (18, 1), "n23": (19, 1), "n24": (19, 2), "n25": (20, 1),
    },  # fmt: skip
    "7-LR": {"A": (1, 1), "B": (1, 2), "C": (1, 3), "D": (1, 4), "E": (1, 5), "F": (1, 6), "G": (2, 4)},
    "8-3way-source": {"A": (1, 2), "B": (2, 2), "C": (3, 2), "D": (2, 3), "E": (2, 1), "F": (4, 2), "G": (5, 2), "H": (6, 2), "R": (4, 3)},
    "9-manual": {"A": (1, 2), "B": (2, 2), "C": (3, 1), "D": (3, 3), "E": (4, 2), "F": (5, 2)},
}


def read(source: str) -> Flowchart:
    chart, issues = read_flowchart(source)
    assert chart is not None and issues == []
    return chart


def make_chart(direction: str, ids: str, links: list[tuple[str, str]], cells: dict[str, tuple[int, int]] | None = None) -> Flowchart:
    return Flowchart(direction, tuple(Box(i, "process", i) for i in ids), tuple(Arrow(a, b) for a, b in links), cells or {})  # type: ignore[arg-type]


def test_golden_cells() -> None:
    for name, cells in GOLDEN_CELLS.items():
        assert place_boxes(read(CASES[name])) == cells, name


def test_main_line_goes_down_and_branch_starts_beside_its_decision() -> None:
    cells = place_boxes(read(CASES["2-branch-merge"]))
    assert cells["C"][0] == cells["E"][0] and cells["E"][1] == 2  # 판단 C와 같은 행의 옆 열
    assert [cells[i][1] for i in "ABCDFG"] == [1] * 6  # 본줄은 첫 열


def test_lr_runs_along_the_row() -> None:
    chart = make_chart("LR", "ABC", [("A", "B"), ("B", "C")])
    assert place_boxes(chart) == {"A": (1, 1), "B": (1, 2), "C": (1, 3)}


def test_empty_rows_and_columns_are_folded() -> None:
    chart = make_chart("TD", "AB", [("A", "B")], {"A": (2, 3), "B": (9, 7)})
    assert place_boxes(chart) == {"A": (1, 1), "B": (2, 2)}


def test_unplaced_box_goes_below_its_incoming_arrow_box() -> None:
    chart = make_chart("TD", "ABC", [("A", "B"), ("B", "C")], {"A": (1, 1)})
    assert place_boxes(chart) == {"A": (1, 1), "B": (2, 1), "C": (3, 1)}


def test_unplaced_box_without_incoming_goes_above_its_outgoing_arrow_box() -> None:
    chart = make_chart("TD", "AB", [("B", "A")], {"A": (3, 1)})
    assert place_boxes(chart) == {"B": (1, 1), "A": (2, 1)}


def test_unplaced_box_without_arrows_goes_to_a_new_bottom_row() -> None:
    chart = make_chart("TD", "AB", [], {"A": (1, 1)})
    assert place_boxes(chart) == {"A": (1, 1), "B": (2, 1)}


def test_taken_cell_moves_to_the_nearest_free_cell_on_the_same_row_right_first() -> None:
    chart = make_chart("TD", "ABCD", [("A", "C"), ("A", "D"), ("A", "B")], {"A": (1, 2), "B": (2, 2)})
    cells = place_boxes(chart)
    assert cells["B"] == (2, 2) and len(set(cells.values())) == 4  # 정한 칸은 그대로, 한 칸에 둘이 앉지 않는다
    assert cells["C"][0] == cells["D"][0] == cells["B"][0]  # 같은 행에서 옆으로 비킨다
    assert cells["C"][1] > cells["B"][1] > cells["D"][1]  # 오른쪽 먼저, 다음은 왼쪽


def test_fixed_boxes_never_move_and_new_boxes_do_not_reorder_the_old() -> None:
    base = make_chart("TD", "ABC", [("A", "B"), ("B", "C")], {"A": (1, 2), "B": (2, 1), "C": (3, 2)})
    more = replace(base, boxes=(*base.boxes, Box("D", "process", "D")), arrows=(*base.arrows, Arrow("C", "D")))
    assert {i: cell for i, cell in place_boxes(more).items() if i != "D"} == place_boxes(base)


def test_adding_unplaced_boxes_keeps_automatic_cells_of_the_old_ones_when_fixed() -> None:
    chart = read(CASES["4-three-decisions"])
    fixed = replace(chart, cells=place_boxes(chart))
    more = replace(fixed, boxes=(*fixed.boxes, Box("Z", "process", "새 상자")), arrows=(*fixed.arrows, Arrow("J", "Z")))
    cells = place_boxes(more)
    assert {i: cells[i] for i in fixed.cells} == fixed.cells


def test_disconnected_pieces_stack_below_the_first_chain() -> None:
    chart = make_chart("TD", "ABCD", [("A", "B"), ("C", "D")])
    cells = place_boxes(chart)
    assert cells["C"][0] > cells["B"][0] and cells["D"][0] == cells["C"][0] + 1


def test_cycle_and_self_arrow_still_place_every_box_once() -> None:
    chart = make_chart("TD", "ABC", [("A", "B"), ("B", "C"), ("C", "A"), ("B", "B")])
    cells = place_boxes(chart)
    assert set(cells) == {"A", "B", "C"} and len(set(cells.values())) == 3


def test_two_arrows_between_the_same_boxes_do_not_double_the_boxes() -> None:
    chart = make_chart("TD", "AB", [("A", "B"), ("A", "B")])
    assert place_boxes(chart) == {"A": (1, 1), "B": (2, 1)}


def test_find_back_arrows() -> None:
    chart = read(CASES["3-loop-back"])
    # E → C가 되돌아가는 화살표(적힌 차례 5번째)
    assert find_back_arrows([b.id for b in chart.boxes], chart.arrows) == {5}
    assert find_back_arrows(["A"], [Arrow("A", "A")]) == {0}
    assert find_back_arrows(["A", "B"], [Arrow("A", "B"), Arrow("A", "B")]) == set()
