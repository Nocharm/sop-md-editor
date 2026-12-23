"""그림 값 — 기하 검사(상자를 지나는 선 · 글 넘침 · 겹침), 두 언어 같은 칸 · 길, 자동 = 자리 줄로 적은 것, 크기 · 시간, API 계약의 칸 이름."""

import heapq
import random
import re
from dataclasses import FrozenInstanceError, fields, replace
from pathlib import Path

import pytest

import app.dialect.flowchart.text as text_module
from app.dialect.flowchart.cells import place_boxes
from app.dialect.flowchart.draw import DrawnArrow, DrawnBox, DrawnLabel, FlowDrawing, FlowLine, draw_flowchart, is_drawable
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.routes import ROUTE_POP_BUDGET, find_routes
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_ID_CHARS, MAX_LABEL_CHARS, Arrow, Box, BoxKind, Flowchart
from tests.dialect.flowchart import count_calls
from tests.dialect.flowchart.geometry import SHAPE_FAULTS, check_drawing, list_faults
from tests.dialect.flowchart.mermaid_samples import CASES
from tests.dialect.flowchart.random_charts import fix_cells, make_random, make_structured, make_text, scatter_cells

ROOT = Path(__file__).resolve().parents[4]
EN_TEXTS = {
    "A": "Before starting, the operator checks gowning and personal protective equipment",
    "B": "Check that the weighing room is at 20-25°C and at most 60% relative humidity, and record the readings and the time in the log",
    "C": "Are temperature and humidity both within limits and has the daily balance check been completed?",
    "D": "Tare the container on the balance, then add material slowly until the weight is within ±0.5% of the target",
    "E": "Stop work, inform the facility engineer and wait until the HVAC system is back to normal",
    "F": "Sign the weighing record and hand it to the checker",
}
EN_LABELS = {"모두 기준 이내": "All within limits", "하나라도 벗어남": "Any out of limits"}


def read(source: str) -> Flowchart:
    chart, issues = read_flowchart(source)
    assert chart is not None and issues == []
    return chart


def shape_of(chart: Flowchart) -> tuple:
    """칸과 길 — 글 크기가 들어가지 않은 짜임."""
    cells = place_boxes(chart)
    return cells, find_routes(cells, chart.arrows, chart.direction).paths


def test_every_sample_has_no_geometry_faults() -> None:
    for name, source in CASES.items():
        chart = read(source)
        assert list_faults(check_drawing(draw_flowchart(chart), chart.arrows)) == {}, name


def test_structured_flowcharts_have_no_faults() -> None:
    """짜임 있는 60개(본줄 · 갈래 · 합류 · 되돌아감 · 답 셋~다섯) — 선이 상자를 지나거나 다른 선과 겹치거나 글이 어느 선의 것인지 헷갈리는 것은 0.
    글이 제 선에 살짝 닿는 것(label on own line)만 답이 많은 갈림에서 가끔 남는다 — 60개 가운데 6개까지."""
    rng = random.Random(1)
    touching = 0
    for k in range(60):
        chart = make_structured(rng, rng.randint(3, 30))
        faults = list_faults(check_drawing(draw_flowchart(chart), chart.arrows))
        touching += faults.pop("label on own line", 0) > 0
        assert faults == {}, k
    assert touching <= 6


def test_forks_with_four_to_seven_answers_put_each_label_on_its_own_line() -> None:
    """판단의 답이 넷 이상이면 한 변을 둘이 나눠 쓴다 — 꺾이는 선의 글은 꺾이는 쪽, 곧은 선의 글은 반대쪽."""
    for answers in (3, 4, 5, 6, 7):
        names = "가나다라마바사"[:answers]
        boxes = (Box("A", "terminal", "시작"), Box("D", "decision", "분류 결과는?"), *(Box(f"B{k}", "process", f"{names[k]} 처리") for k in range(answers)), Box("J", "terminal", "종료"))
        arrows = (Arrow("A", "D"), *(Arrow("D", f"B{k}", f"{names[k]}형") for k in range(answers)), *(Arrow(f"B{k}", "J") for k in range(answers)))
        for direction in ("TD", "LR"):
            chart = Flowchart(direction, boxes, arrows)  # type: ignore[arg-type]
            faults = list_faults(check_drawing(draw_flowchart(chart), arrows))
            assert {k: v for k, v in faults.items() if k not in ("label on box", "label on own line")} == {}, (answers, direction)  # 일곱 답에서는 글이 상자 · 제 선에 살짝 닿을 수 있다


def test_hand_placed_flowcharts_never_cross_boxes_or_overflow_text() -> None:
    rng = random.Random(3)
    for k in range(20):
        chart = scatter_cells(rng, make_structured(rng, rng.randint(3, 30)))
        faults = list_faults(check_drawing(draw_flowchart(chart), chart.arrows))
        assert {kind: n for kind, n in faults.items() if kind in SHAPE_FAULTS} == {}, k


def test_arbitrary_wiring_never_crosses_boxes_or_overflows_text() -> None:
    """아무렇게나 이은 것(되돌아가기 · 자기 자신 · 같은 둘 사이 둘)도 상자를 가로지르거나 글이 넘치지 않는다."""
    rng = random.Random(4)
    for k in range(30):
        chart = make_random(rng, rng.randint(3, 30))
        faults = list_faults(check_drawing(draw_flowchart(chart), chart.arrows))
        assert {kind: n for kind, n in faults.items() if kind in SHAPE_FAULTS} == {}, k


def test_sixty_boxes_and_one_hundred_twenty_arrows_draw_well_inside_the_route_budget() -> None:
    rng = random.Random(11)
    boxes = tuple(Box(f"n{k}", rng.choice(("process", "decision", "terminal")), make_text(rng, 1, 6)) for k in range(60))
    arrows = tuple(Arrow(f"n{rng.randrange(60)}", f"n{rng.randrange(60)}") for _ in range(120))
    chart = Flowchart("TD", boxes, arrows)
    with count_calls(heapq, "heappop") as read_pops:
        drawing = draw_flowchart(chart)
    assert 0 < read_pops() < ROUTE_POP_BUDGET / 4  # 지금 8만 — 화살표가 MANY_ARROWS를 넘으면 한 번만 찾는다
    assert {kind: n for kind, n in list_faults(check_drawing(drawing, arrows)).items() if kind in SHAPE_FAULTS} == {}


def test_same_shape_with_other_texts_gives_the_same_cells_and_routes() -> None:
    """두 언어 — 글만 다른 쌍은 칸 · 길이 같다."""
    korean = read(CASES["5-long-korean"])
    english = replace(
        korean,
        boxes=tuple(replace(box, text=EN_TEXTS[box.id]) for box in korean.boxes),
        arrows=tuple(replace(arrow, text=EN_LABELS.get(arrow.text, arrow.text)) for arrow in korean.arrows),
    )
    assert shape_of(korean) == shape_of(english)
    assert list_faults(check_drawing(draw_flowchart(english), english.arrows)) == {}
    rng = random.Random(9)
    for _ in range(60):
        one = make_structured(rng, rng.randint(4, 30))
        other = replace(
            one,
            boxes=tuple(replace(box, text=make_text(rng, 1, 12)) for box in one.boxes),
            arrows=tuple(replace(arrow, text=make_text(rng, 1, 3) if arrow.text else "") for arrow in one.arrows),
        )
        assert shape_of(one) == shape_of(other)


def test_automatic_cells_written_out_draw_the_same_picture() -> None:
    """다시 열기 — 자동 배치가 정한 칸을 `%% grid` 줄로 적어 읽어도 그림이 그대로다."""
    rng = random.Random(12)
    for _ in range(30):
        chart = make_structured(rng, rng.randint(4, 30))
        assert draw_flowchart(chart) == draw_flowchart(fix_cells(chart))
    chart = read(CASES["4-three-decisions"])
    assert draw_flowchart(chart) == draw_flowchart(fix_cells(chart))


def test_a_new_unplaced_box_leaves_the_old_boxes_in_their_cells() -> None:
    chart = fix_cells(read(CASES["6-25-boxes"]))
    more = replace(chart, boxes=(*chart.boxes, Box("n26", "process", "새 상자")), arrows=(*chart.arrows, Arrow("n25", "n26")))
    old = {box.id: (box.row, box.col) for box in draw_flowchart(chart).boxes}
    new = {box.id: (box.row, box.col) for box in draw_flowchart(more).boxes}
    assert {i: new[i] for i in old} == old and new["n26"] not in old.values()


def test_self_arrow_and_two_arrows_between_the_same_boxes() -> None:
    chart = Flowchart(
        "TD",
        (Box("A", "process", "처리"), Box("B", "decision", "판단"), Box("C", "terminal", "끝")),
        (Arrow("A", "B"), Arrow("B", "B", "다시"), Arrow("B", "A", "아니오"), Arrow("B", "A", "예"), Arrow("B", "C")),
    )
    drawing = draw_flowchart(chart)
    assert len(drawing.arrows) == 5 and len(drawing.arrows[1].points) >= 3  # 자기 자신으로 가는 선은 돌아온다
    assert {kind: n for kind, n in list_faults(check_drawing(drawing, chart.arrows)).items() if kind in SHAPE_FAULTS} == {}
    assert drawing.arrows[2].label is not None and drawing.arrows[3].label is not None
    assert drawing.arrows[2].label.lines != drawing.arrows[3].label.lines  # 같은 상자로 가는 선은 한 줄로 합류한다(D46) — 글은 따로 놓인다


def test_disconnected_pieces_and_isolated_boxes() -> None:
    chart = Flowchart(
        "TD",
        tuple(Box(i, "process", f"상자 {i}") for i in "ABCDE"),
        (Arrow("A", "B"), Arrow("C", "D")),
    )
    drawing = draw_flowchart(chart)
    assert {box.id for box in drawing.boxes} == set("ABCDE")
    assert list_faults(check_drawing(drawing, chart.arrows)) == {}


def test_a_linked_box_carries_a_mark_inside_its_shape_and_off_its_text() -> None:
    """그린 표시는 상자의 오른쪽 위, 글을 가리지 않는다 — 상자 종류와 글 길이를 가리지 않고(geometry._check_link_mark)."""
    rng = random.Random(14)
    for k in range(60):
        plain = make_structured(rng, rng.randint(3, 25))
        chart = replace(plain, boxes=tuple(replace(box, link="b-a1b2" if rng.random() < 0.7 else None) for box in plain.boxes))
        drawing = draw_flowchart(chart)
        assert list_faults(check_drawing(drawing, chart.arrows)) == {}, k
        for box in drawing.boxes:
            points = [point for line in box.mark for point in line]
            assert len(box.mark) == (2 if box.link else 0) and all(x > box.x + box.w / 2 and y < box.y + box.h / 2 for x, y in points), (k, box)
        assert [(box.row, box.col) for box in drawing.boxes] == [(box.row, box.col) for box in draw_flowchart(plain).boxes]  # 링크를 달아도 칸은 그대로


@pytest.mark.parametrize("kind", ["process", "decision", "terminal"])
@pytest.mark.parametrize("text", ["", "가", "가나다라마바사아자차카타파하" * 12, "Quarantine the material and call QA " * 9])
def test_the_mark_never_meets_the_text(kind: BoxKind, text: str) -> None:
    boxes = (Box("n1", kind, text, link="b-a1b2"), *(Box(f"n{k}", "process", "옆") for k in range(2, 7)))  # 여섯 갈래면 상자가 가장 좁다
    arrows = tuple(Arrow("n1", f"n{k}") for k in range(2, 7))

    for direction in ("TD", "LR"):
        drawing = draw_flowchart(Flowchart(direction, boxes, arrows))
        faults = list_faults(check_drawing(drawing, arrows))
        assert {kind: n for kind, n in faults.items() if kind in SHAPE_FAULTS} == {}


def test_empty_text_and_single_box() -> None:
    drawing = draw_flowchart(Flowchart("TD", (Box("A", "process", ""),), ()))
    assert len(drawing.boxes) == 1 and drawing.arrows == () and drawing.w > 0 and drawing.h > 0


def test_rows_and_cols_hold_the_boxes_of_their_cells() -> None:
    drawing = draw_flowchart(read(CASES["4-three-decisions"]))
    for box in drawing.boxes:
        low, high = drawing.rows[box.row - 1]
        assert low <= box.y + box.h / 2 <= high
        low, high = drawing.cols[box.col - 1]
        assert low <= box.x + box.w / 2 <= high


def test_decision_text_fits_inside_the_diamond_and_lines_rejoin_the_text() -> None:
    chart = read(CASES["5-long-korean"])
    drawing = draw_flowchart(chart)
    for box, drawn in zip(chart.boxes, drawing.boxes, strict=True):
        assert "".join(line.v for line in drawn.lines) == box.text  # 줄을 이으면 원래 글 — 검토가 그림의 글을 원문과 맞춘다


def test_drawing_is_frozen_and_deterministic() -> None:
    chart = read(CASES["3-loop-back"])
    first, second = draw_flowchart(chart), draw_flowchart(chart)
    assert first == second
    with pytest.raises(FrozenInstanceError):
        first.w = 1.0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        first.boxes[0].x = 1.0  # type: ignore[misc]
    assert isinstance(first.boxes, tuple) and isinstance(first.arrows[0].points, tuple)


def test_field_names_match_the_api_contract() -> None:
    """docs/architecture/flowchart-api.md의 FlowDrawing 칸 이름과 같다 — F4가 그대로 옮기는 값."""
    doc = (ROOT / "docs" / "architecture" / "flowchart-api.md").read_text(encoding="utf-8")

    def read_names(interface: str) -> set[str]:
        start = doc.index(f"interface {interface} {{") + len(f"interface {interface} {{")
        depth, end = 1, start
        while depth:  # 짝이 맞는 닫는 괄호까지
            depth += {"{": 1, "}": -1}.get(doc[end], 0)
            end += 1
        flat = re.sub(r"//.*", "", re.sub(r"\{[^{}]*\}", "", doc[start : end - 1]))  # 주석과 안쪽 꼴(label의 인라인 형은 따로 본다)
        return set(re.findall(r"(\w+)\??:", flat))

    def names(cls: type) -> set[str]:
        return {field.name for field in fields(cls)}

    assert names(FlowDrawing) == read_names("FlowDrawing")
    assert names(DrawnBox) == read_names("FlowDrawnBox")
    assert names(DrawnArrow) == read_names("FlowDrawnArrow")
    assert names(FlowLine) == read_names("FlowLine")
    label = re.search(r"label: \{ (.*?) \} \| null", doc)
    assert label is not None and names(DrawnLabel) == set(re.findall(r"(\w+):", label.group(1)))


def test_sixty_boxes_of_the_longest_text_draw_in_time_that_follows_the_letters() -> None:
    rng = random.Random(13)
    boxes = tuple(Box(f"n{k}", rng.choice(("process", "decision", "terminal")), ("긴 글 " * 200)[:MAX_LABEL_CHARS]) for k in range(MAX_BOXES))
    arrows = tuple(Arrow(f"n{k}", f"n{k + 1}", "가" * MAX_LABEL_CHARS) for k in range(MAX_BOXES - 1))
    with count_calls(text_module, "_find_width") as read_measured:
        drawing = draw_flowchart(Flowchart("TD", boxes, arrows))
    assert 0 < read_measured() < 40 * MAX_LABEL_CHARS * (len(boxes) + len(arrows))  # 지금 글자마다 31번 — 상자 폭을 고르느라 여러 폭으로 나눠 본다
    assert len(drawing.boxes) == MAX_BOXES


def test_drawing_refuses_a_graph_over_the_limits() -> None:
    ok = Box("A", "process", "가")
    assert is_drawable(Flowchart("TD", (ok,), ()))
    for chart in (
        Flowchart("TD", (), ()),
        Flowchart("TD", (Box("A" * (MAX_ID_CHARS + 1), "process", "가"),), ()),
        Flowchart("TD", (Box("A", "process", "가" * (MAX_LABEL_CHARS + 1)),), ()),
        Flowchart("TD", (ok, Box("B", "process", "나")), (Arrow("A", "B", "가" * (MAX_LABEL_CHARS + 1)),)),
        Flowchart("TD", tuple(Box(f"n{k}", "process", "가") for k in range(MAX_BOXES + 1)), ()),
        Flowchart("TD", (ok, Box("B", "process", "나")), tuple(Arrow("A", "B") for _ in range(MAX_ARROWS + 1))),
    ):
        assert not is_drawable(chart)
        with pytest.raises(ValueError, match="over the drawing limits"):
            draw_flowchart(chart)
