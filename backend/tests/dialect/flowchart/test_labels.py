"""그림에 쓰이는 글 — 차례가 SVG의 <g>와 같고, 이름은 글을 고쳐도 그대로이며, 글의 일부만 적어도 통째로 적은 것과 같다."""

import random
import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest

from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.labels import clean_label_part, list_labels, write_label_part
from app.dialect.flowchart.mermaid import escape_label, read_flowchart, unescape_label
from app.dialect.flowchart.svg import render_svg
from app.dialect.flowchart.types import Flowchart
from tests.dialect.flowchart.mermaid_samples import CASES, make_hard_text
from tests.dialect.flowchart.random_charts import make_random

HAND = 'graph TB\n  B{맞는가?} --> C\n  C & D -->|나눠 쓴 글| E[마지막]\n  A --> B\n  A --> B\n  A -- 다시 --> B\n  A["뒤에 적은 글"]\n  D[" "]'


def read(source: str) -> Flowchart:
    chart, _ = read_flowchart(source)
    assert chart is not None
    return chart


def list_drawn_texts(chart: Flowchart) -> list[str]:
    """SVG의 <g>마다 그 안의 글을 이은 것 — 화면이 모으는 글."""
    root = ET.fromstring(render_svg(draw_flowchart(chart)))
    return ["".join(group.itertext()) for group in root.iter("{http://www.w3.org/2000/svg}g")]


def test_labels_are_what_the_drawing_writes_in_that_order() -> None:
    rng = random.Random(2)
    charts = [*(read(source) for source in (*CASES.values(), HAND)), *(make_random(rng, rng.randint(1, 20)) for _ in range(40))]

    for chart in charts:
        assert [label.text for label in list_labels(chart)] == list_drawn_texts(chart)


def test_a_label_is_named_by_its_box_or_its_arrow() -> None:
    chart = read(HAND)
    labels = list_labels(chart)

    assert [(label.name, label.text) for label in labels if label.is_arrow] == [("C>E", "나눠 쓴 글"), ("D>E", "나눠 쓴 글"), ("A>B#3", "다시")]
    assert [(label.name, label.text, label.is_written) for label in labels if not label.is_arrow] == [
        ("B", "맞는가?", True), ("C", "C", False), ("D", "", True), ("E", "마지막", True), ("A", "뒤에 적은 글", True)
    ]
    assert len({label.name for label in labels}) == len(labels)
    renamed = replace(chart, boxes=tuple(replace(box, text="다른 글") for box in chart.boxes))
    assert [label.name for label in list_labels(renamed)] == [label.name for label in labels]


def test_a_label_points_at_its_text_or_at_the_id_that_stands_for_it() -> None:
    chart = read(HAND)

    for label in list_labels(chart):
        assert label.span is not None
        assert unescape_label(HAND[slice(*label.span)]) == label.text
    assert next(label.span for label in list_labels(chart) if label.name == "C") == (HAND.index("C"), HAND.index("C") + 1)


def test_parts_of_a_label_join_into_the_whole_label() -> None:
    rng = random.Random(3)
    for _ in range(3000):
        text = make_hard_text(rng)
        low, high = sorted(rng.choices(range(len(text) + 1), k=2))
        parts = [write_label_part(text, *part) for part in ((0, low), (low, high), (high, len(text)))]
        assert None not in parts and "".join(map(str, parts)) == escape_label(text), (text, low, high)


@pytest.mark.parametrize(
    ("text", "low", "high", "expected"),
    [
        pytest.param("a<b", 1, 2, "#lt;", id="a sign that would open a tag"),
        pytest.param("a<1", 1, 2, "<", id="the same sign before a number"),
        pytest.param("가\n나", 1, 2, "<br>", id="a line break"),
        pytest.param("", 0, 0, " ", id="an emptied box keeps a space"),
        pytest.param(" 가", 0, 2, None, id="a space at the edge would be lost"),
        pytest.param("가 \n나", 0, 1, None, id="and beside a line break"),
        pytest.param("가\t나", 0, 1, None, id="a tab would become a space"),
    ],
)
def test_how_a_part_is_written(text: str, low: int, high: int, expected: str | None) -> None:
    assert write_label_part(text, low, high) == expected


def test_a_cleaned_part_is_read_back_as_it_is() -> None:
    assert clean_label_part("가\t나" + chr(1) + " \n\n  다") == "가 나\n\n다"
    assert clean_label_part(" 앞뒤 빈칸 ") == " 앞뒤 빈칸 "  # 글 가운데에 들어갈 조각일 수 있다
    assert clean_label_part("비문자" + chr(0xFFFE)) == "비문자"  # 그림에서는 대체 글자가 되어 화면 글과 달라진다
