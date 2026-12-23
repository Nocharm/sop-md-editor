"""Column width tests (S28) — the dashes of the delimiter row say the widths, three dashes everywhere leave them to the content, and the tree, the preview and the
editor's label all carry the same whole percents."""

import random
from typing import Any

import pytest

from app.dialect import build_doc_tree, format_table, iter_nodes, measure_table, parse_document, pick_weights, read_table_grid, render_html, rewrite_delimiter
from app.dialect.tables import AUTO_DASHES, MIN_SHARE, calc_shares
from tests.synthetic import build_random_source


def read_shares(source: str) -> list[int]:
    [table] = iter_nodes(build_doc_tree(parse_document(source), steps="clause"), "table")
    return table["shares"]


def fit(*rows: list[str]) -> list[int]:
    """내용에 맞춘 폭 — 첫 줄이 머리."""
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    return read_shares("\n".join([lines[0], "|" + " --- |" * len(rows[0]), *lines[1:]]) + "\n")


def draw_shares(rng: random.Random) -> tuple[int, ...]:
    """열마다 가장 좁은 폭 이상이고 합이 100인 폭 — 화면에서 끌어 만들 수 있는 것."""
    shares = [MIN_SHARE] * rng.randint(1, 100 // MIN_SHARE)
    for _ in range(100 - sum(shares)):
        shares[rng.randrange(len(shares))] += 1
    return tuple(shares)


# ── 사람이 적은 폭


def test_the_dashes_are_the_widths() -> None:
    assert read_shares("| 항목 | 기준 | 기록 |\n| ---- | --------- | ------- |\n| 전도도 | 1.3 | FRM |\n") == [20, 45, 35]
    assert read_shares("| a | b | c |\n|--|------|--|\n| 1 | 2 | 3 |\n") == [20, 60, 20]


def test_three_dashes_everywhere_or_nowhere() -> None:
    weights = {
        marks: read_table_grid(["| a | b | c |", marks], 0, [])[0].weights
        for marks in ("|---|---|---|", "| :---: | ---: | :--- |", "|---|---|----|", "|:--:|:--:|:--:|", "|-|-|-|")
    }

    assert weights == {  # the colons are the alignment, not a width
        "|---|---|---|": None, "| :---: | ---: | :--- |": None, "|---|---|----|": (3, 3, 4), "|:--:|:--:|:--:|": (2, 2, 2), "|-|-|-|": (1, 1, 1),
    }  # fmt: skip


def test_no_column_gets_narrower_than_the_minimum() -> None:
    assert calc_shares((1, 50), 2, ()) == (MIN_SHARE, 100 - MIN_SHARE)
    assert calc_shares((1, 1, 30, 10), 4, ()) == (6, 6, 66, 22)  # what is left is shared by the others in their own proportion
    assert calc_shares((1,) * 15 + (90,), 16, ()) == (6,) * 15 + (10,)


def test_with_too_many_columns_for_the_minimum_all_are_equal() -> None:
    typed = calc_shares((90,) + (1,) * 16, 17, ())
    fitted = calc_shares(None, 17, [(0, 1, "긴 글이 든 칸 " * 20)])

    assert typed == fitted and sum(typed) == 100 and {*typed} == {5, 6}
    assert calc_shares(None, 101, ()) == (1,) * 101  # whole percents cannot tell so many apart: every column the same, and none of them zero


@pytest.mark.parametrize("seed", range(3))
def test_shares_are_whole_and_fill_the_table(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(300):
        columns = rng.randint(1, 40)
        cells = [(rng.randrange(columns), rng.randint(1, 3), rng.choice(["", "가나 다", "120-PV-0001 ", "Synthetic tank "]) * rng.randint(0, 20)) for _ in range(rng.randint(0, 60))]
        for weights in (None, [rng.choice([1, 2, 3, 4, 7, 40, 1000]) for _ in range(columns)]):
            shares = calc_shares(weights, columns, cells)
            assert len(shares) == columns and sum(shares) == 100 and min(shares) >= min(MIN_SHARE, 100 // columns), (weights, cells)


# ── 내용에 맞춘 폭


def test_the_shares_of_a_table_that_says_nothing_come_from_its_content() -> None:
    assert fit(["구분", "적용 범위", "구역", "제품"], ["내용", "합성 조제 탱크", "USP2", "공통"]) == [19, 43, 19, 19]
    assert fit(["항목", "값"], ["압력", "0.5 bar"], ["시간", "30 min"]) == [39, 61]  # two short columns are not halves when one side is longer
    assert fit(["가", "나"], ["1", "2"]) == [50, 50]


def test_one_long_cell_does_not_starve_the_others() -> None:
    rows = (["단계", "할 일", "확인"], ["1", "세척액을 데운 뒤 펌프를 켜고 압력을 기록한다. " * 30, "서명"])

    assert fit(*rows) == fit(rows[0], ["1", rows[1][1][:60], "서명"]) == [13, 74, 13]


def test_every_column_has_room_for_its_longest_word() -> None:
    [number, name, note] = fit(["No.", "Equipment", "Remarks"], ["120-PV-0001", "Tank", "The tank is cleaned with purified water after every batch and dried."])

    assert number * 84 / 100 >= len("120-PV-0001") + 1.8 and name * 84 / 100 >= len("Equipment") + 1.8 and note > number  # 84 letters fill a line of A4, the two insets take 1.8


def test_a_word_that_would_take_half_the_table_is_broken_instead() -> None:
    address = "https://example.com/" + "a" * 80

    assert fit(["항목", "주소", "비고"], [address, address, "없음"]) == [45, 45, 10]


def test_a_cell_over_several_columns_asks_only_for_what_they_lack() -> None:
    plain = [["Document No.", "Ver.", "Title"], ["SOP-QA-7001", "31.0", "Operation of Synthetic Tank"]]
    lines = ["| " + " | ".join(row) + " |" for row in plain]
    spanned = "\n".join([lines[0], "|---|---|---|", "| Summary of the changes in this version |||", lines[1]]) + "\n"

    assert read_shares(spanned) == fit(*plain)  # the three columns already hold it
    assert read_shares("| 가 | 나 | 다 |\n|---|---|---|\n| 1 | 2 | 3 |\n| 두 열에 걸친 조금 긴 글 하나 || 4 |\n") == [44, 44, 12]


def test_what_is_drawn_counts_not_what_is_typed() -> None:
    plain = fit(["항목", "기준"], ["온도", "5.3.2 참조"])

    assert fit(["항목", "기준"], ["**온도**", "[5.3.2](#b-abcdefghijkl) 참조"]) == plain
    assert fit(["그림", "뜻"], ["![](asset:a-abcd1234)", "주의"])[0] > 40  # a picture alone in its column is not the narrowest column
    assert read_shares("|  |  |\n|---|---|\n| 온도 | 25 ℃ |\n") == fit(["온도", "25 ℃"], ["", ""])  # the empty head of a table without one


# ── 나무 · 미리보기 · 쓰기


def test_the_preview_writes_the_widths_of_the_tree() -> None:
    tree = build_doc_tree(parse_document("| 항목 | 기준 |\n|--|--------|\n| 가 | 나 |\n"), steps="clause")

    assert tree["blocks"][0]["shares"] == [20, 80] and tree["blocks"][0]["is_auto"] is False
    assert '<table class="md-table" data-depth="0" data-line="0"><colgroup><col style="width:20%"><col style="width:80%"></colgroup><thead>' in render_html(tree, icons={})
    many = "|" + " a |" * 101 + "\n|" + "---|" * 101 + "\n"
    assert "<colgroup>" not in render_html(build_doc_tree(parse_document(many), steps="clause"), icons={})  # the fixed layout makes them equal by itself


@pytest.mark.parametrize("seed", range(3))
def test_written_dashes_read_back_as_the_same_widths(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(300):
        shares = draw_shares(rng)
        weights = pick_weights(shares)
        assert calc_shares(weights, len(shares), ()) == shares and {*weights} != {AUTO_DASHES} and min(weights) >= AUTO_DASHES and sum(weights) <= 100, shares


def test_the_dashes_are_as_few_as_the_widths_allow() -> None:
    assert pick_weights((20, 45, 35)) == pick_weights((2_000, 4_500, 3_500)) == (4, 9, 7) and pick_weights((50, 50)) == (4, 4)  # three and three would be automatic


@pytest.mark.parametrize(
    ("line", "shares", "expected"),
    [
        ("| --- | --- | --- |", (20, 45, 35), "| ---- | --------- | ------- |"),
        ("| ---       | ---              | ---       |", (20, 45, 35), "| ----      | ---------        | -------   |"),  # 칸의 폭을 지켜 위아래 줄과 맞는다
        ("|:---|:---:|---:|", (20, 45, 35), "|:----|:---------:|-------:|"),
        ("   | ---- | --------- | ------- |", None, "   | ---  | ---       | ---     |"),
        ("> > |--|------|", (50, 50), "> > |----|----|"),
        ("--- | ---", (20, 80), "--- | ------------"),
        ("| --- |  ", (100,), "| ---- |  "),
    ],
)
def test_only_the_dashes_of_the_one_line_change(line: str, shares: tuple[int, ...] | None, expected: str) -> None:
    assert rewrite_delimiter(line, shares) == expected


@pytest.mark.parametrize("line", ["| 항목 | 기준 |", "| --- | 기준 |", "| --- || --- |", "---", "", "| -:- | --- |", "|---|---|\n|---|---|"])
def test_a_line_that_is_no_delimiter_row_is_left_alone(line: str) -> None:
    assert rewrite_delimiter(line, None) is None


def test_the_widths_must_be_as_many_as_the_columns() -> None:
    assert rewrite_delimiter("| --- | --- |", (30, 30, 40)) is None


@pytest.mark.parametrize("wrap", ["- 글\n\n  {}", "1. 글\n\n   {}", "> {}", "> - 글\n>\n>   {}", "::: note\n{}\n:::", "- {}"])
def test_a_table_anywhere_takes_a_new_line_and_nothing_else_moves(wrap: str) -> None:
    head = wrap.split("\n")[-1 if "{}" in wrap.split("\n")[-1] else 1].split("{}")[0]
    source = wrap.format(f"\n{head.replace('-', ' ') if wrap == '- {}' else head}".join(["| 가 | 나 |", "|---|---|", "| 1 | 2 |"])) + "\n"
    parsed = parse_document(source)
    [table] = iter_nodes(build_doc_tree(parsed, steps="clause"), "table")
    lines = list(parsed.lines)

    lines[table["line"] + 1] = str(rewrite_delimiter(lines[table["line"] + 1], (30, 70)))

    after = build_doc_tree(parse_document("\n".join(lines)), steps="clause")
    assert table["shares"] == [50, 50] and read_shares("\n".join(lines)) == [30, 70]
    assert drop_widths(after) == drop_widths(build_doc_tree(parsed, steps="clause"))


def drop_widths(node: Any) -> Any:  # noqa: ANN401
    if isinstance(node, dict):
        return {key: drop_widths(value) for key, value in node.items() if key not in ("shares", "is_auto")}
    return [drop_widths(value) for value in node] if isinstance(node, list) else node


def test_the_grid_keeps_the_widths_when_it_is_written_again() -> None:
    lines = ["| 항목 | 기준 | 기록 |", "| ---- | ---------: | ------- |", "| 전도도 | 1.3 µS/cm 이하 | FRM-00075 |"]

    grid, _ = read_table_grid(lines, 0, [2])

    assert grid.weights == (4, 9, 7) and format_table(grid).splitlines() == [
        "| 항목   | 기준           | 기록      |",
        "| ----   | ---------:     | -------   |",
        "| 전도도 | 1.3 µS/cm 이하 | FRM-00075 |",
    ]
    assert read_table_grid(format_table(grid).splitlines(), 0, [2])[0] == grid


def test_a_long_run_of_dashes_is_not_carried_into_every_row() -> None:
    lines = ["| 가 | 나 |", "|" + "-" * 50_000 + "|---|", *["| 1 | 2 |"] * 1_000]

    grid, _ = read_table_grid(lines, 0, range(2, len(lines)))
    written = format_table(grid).splitlines()

    assert written[1] == "| " + "-" * 44 + " | --- |" and {len(line) for line in written[2:]} == {13}  # the widths it says are kept, its length is not
    assert calc_shares(read_table_grid(written, 0, [])[0].weights, 2, ()) == calc_shares(grid.weights, 2, ()) == (94, 6)


def test_the_size_of_a_written_table_is_known_before_it_is_written() -> None:
    rng = random.Random(11)
    grids = [token.meta["grid"] for _ in range(600) if (source := build_random_source(rng)) for token in parse_document(source).tokens if token.type == "table_open"]
    grids += [read_table_grid(["| 구분 | 값 || 비고 |", "| ---- | :---: | -------------- | ---: |", "| a \\| b | x<br>y || c |", "| ^^ | 한글 | z | d |"], 0, [2, 3])[0]]

    assert len(grids) > 20 and [measure_table(grid) for grid in grids] == [len(format_table(grid)) for grid in grids]
