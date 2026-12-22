"""표 — 격자 고르기(어긋난 세로줄 · 병합 · 머리 행)와 갈래(D56 · D57)."""

import pytest

from app.word.tables import Grid, build_grid, classify_table, find_lang_columns, is_head_row, read_band
from tests.word import docx_factory as f
from tests.word.helpers import iter_tables, read_body
from tests.word.shapes import cell, lists, order_nums, row, table


def read_grid(xml: str) -> Grid:
    return build_grid(next(iter_tables(read_body(xml, numbering=order_nums(lists())).body)))


def show(grid: Grid) -> list[list[tuple[int, int, int, str]]]:
    """행마다 (열, 가로, 세로, 글)."""
    return [[(item.col, item.colspan, item.rowspan, item.text) for item in line] for line in grid.rows]


# --- 격자 ---


def test_lines_less_than_two_millimetres_apart_are_one_column() -> None:
    grid = read_grid(table(5, row(cell("가", span=2), cell("나", span=3)), row("1", cell("2", span=3), "3"), row(cell("전체", span=5)), widths=[1500, 60, 1500, 60, 1500]))

    assert show(grid) == [[(0, 1, 1, "가"), (1, 2, 1, "나")], [(0, 1, 1, "1"), (1, 1, 1, "2"), (2, 1, 1, "3")], [(0, 3, 1, "전체")]]


def test_text_in_a_sliver_cell_moves_next_door_and_is_reported() -> None:
    grid = read_grid(table(3, row("가", "끼인 글", "나"), row(cell("다", span=2), "라"), widths=[1500, 60, 1500]))

    assert show(grid) == [[(0, 1, 1, "가"), (1, 1, 1, "끼인 글 나")], [(0, 1, 1, "다"), (1, 1, 1, "라")]]
    assert grid.is_reshaped is True


def test_text_hidden_under_a_vertical_merge_joins_the_merged_cell() -> None:
    grid = read_grid(table(2, row(cell("압력", vm="r"), "하한"), row(cell("숨은 글", vm="c"), "상한")))

    assert show(grid) == [[(0, 1, 2, "압력 숨은 글"), (1, 1, 1, "하한")], [(1, 1, 1, "상한")]]
    assert grid.is_reshaped is True


def test_a_merge_of_a_different_width_starts_its_own_cell() -> None:
    grid = read_grid(table(3, row(cell("가", vm="r"), "나", "다"), row(cell("라", span=2, vm="c"), "마")))

    assert show(grid) == [[(0, 1, 1, "가"), (1, 1, 1, "나"), (2, 1, 1, "다")], [(0, 2, 1, "라"), (2, 1, 1, "마")]]


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((row("항목", "값"), row("무게", "7.2 kg")), (1, False)),
        ((row(cell("항목", vm="r"), cell("온도", span=2), header=True), row(cell("", vm="c"), "하한", "상한", header=True), row("냉장", "2", "8")), (2, False)),
        ((row(cell("항목", vm="r"), cell("온도", span=2)), row(cell("", vm="c"), "하한", "상한"), row("냉장", "2", "8")), (2, False)),  # 머리 표시가 없어도
        ((row(cell("DS-0001", vm="r"), "V-1", "300 L"), row(cell("", vm="c"), "V-2", "150 L")), (1, True)),  # 첫 행이 아래와 합쳐진 자료 표
        ((row("범위", "10 °C 이하"), row("증가량", "0.1 °C")), (1, True)),
        ((row("1", "전원을 켠다."), row("2", "밸브를 연다.")), (1, True)),
        ((row("한 행뿐인 표", "값"),), (1, True)),
    ],
)
def test_header_rows(rows: tuple[str, ...], expected: tuple[int, bool]) -> None:
    grid = read_grid(table(3, *rows))

    assert (grid.header_rows, grid.is_headerless) == expected


# --- 갈래 ---


STEP_ROWS = (row("단위 업무", "세부 업무 내용"), row("7.1.1 준비", "필터를 준비한다."), row("7.1.2 설치", "필터를 끼운다."))


@pytest.mark.parametrize(
    ("rows", "kind"),
    [
        ((row("", ""), row("", "")), "empty"),
        ((row("5.1", "", "준비"),), "band"),
        ((row("Appendix 1.", "", "장비 사양"),), "band"),
        ((row("7.2", "", "kg"),), "data"),  # 번호가 아니라 값과 단위
        ((row("Language", "Chapter", "Description"), row("국문", "1", "준비")), "toc"),
        ((row(cell(f.p("1. 목적") + f.p("이 절차는 …")), ),), "frame"),
        ((row("국문", "English"), row("준비한다.", "Prepare.")), "columns"),
        ((row("시료를 올린다.", "Place the sample on it."), row("값을 적는다.", "Write the value down."), row("문을 닫는다.", "Close the front door.")), "columns"),
        ((row("제조사", "Maker X"), row("모델", "Model Y"), row("위치", "Room Z")), "data"),
        (STEP_ROWS, "steps"),
        ((row("작업", cell(f.p("아래 탱크만") + table(2, row("탱크", "용량"), row("A", "300 L")))), row("안전", "둘이 한다.")), "category"),
        ((row("항목", "값"), row("무게", "7.2 kg")), "data"),
    ],
)
def test_kind_of_a_table(rows: tuple[str, ...], kind: str) -> None:
    assert classify_table(read_grid(table(3, *rows)), is_wi=False) == kind


def test_letters_are_steps_only_in_a_work_instruction_without_a_header() -> None:
    steps = read_grid(table(2, row("A", "수평을 맞춘다."), row("A-1", "관리자에게 알린다."), row("B", "문을 닫는다.")))
    values = read_grid(table(2, row("탱크", "용량"), row("A", "300 L"), row("B", "150 L")))

    assert [classify_table(steps, is_wi=is_wi) for is_wi in (True, False)] == ["steps", "data"]
    assert classify_table(values, is_wi=True) == "data"  # 값이 A · B인 표를 풀면 표 머리가 글이 된다


def test_band_number_may_come_from_a_word_list() -> None:
    band = read_band(read_grid(table(2, row(cell(f.numbered("", 2)), "준비"))))

    assert band is not None
    assert (band[0].parts, band[1].text) == ((1,), "준비")


def test_language_columns_can_be_swapped() -> None:
    assert find_lang_columns(read_grid(table(2, row("English", "국문"), row("Prepare.", "준비한다.")))) == (1, 0)


@pytest.mark.parametrize(
    ("first", "is_head"),
    [
        (row("단위 업무", "세부 업무 내용"), True), (row("단계 / Step", "내용 (Description)"), True), (row("단계 Step", "내용 Description"), True),
        (row("준비물", "장갑"), False), (row("작업", "필터를 준비한다."), False),
        (row("담당", "확인란", header=True), True),  # 낱말은 몰라도 Word가 머리라고 적었다
        (row("담당", "2026년 12월까지 확인한 사람의 이름을 여기에 적는다", header=True), False), (row("담당", "3회", header=True), False),
    ],
)
def test_a_head_row_is_dropped_only_when_every_cell_is_a_name(first: str, is_head: bool) -> None:
    assert is_head_row(read_grid(table(2, first, *STEP_ROWS[1:])), 0) is is_head
