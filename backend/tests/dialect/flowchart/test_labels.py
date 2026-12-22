"""그림에 쓰이는 글 — 차례가 SVG의 <g>와 같고, 이름은 글을 고쳐도 그대로이며, 글의 일부만 적어도 통째로 적은 것과 같다."""

import random
import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest

from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.labels import LabelChange, clean_label_part, list_labels, spell_label, write_label_changes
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

    assert [(label.name, label.source, label.text) for label in labels if label.is_arrow] == [
        ("C>E", "C", "나눠 쓴 글"), ("D>E", "D", "나눠 쓴 글"), ("A>B#3", "A", "다시")
    ]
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


def test_a_text_is_spelled_letter_by_letter() -> None:
    rng = random.Random(3)
    for _ in range(3000):
        text = make_hard_text(rng)
        spelled = spell_label(text)
        assert spelled is not None and len(spelled) == len(text) and "".join(spelled) == escape_label(text), text
    assert spell_label('a<b "1<2"\n#3;') == ["a", "#lt;", "b", " ", "#quot;", "1", "<", "2", "#quot;", "<br>", "#35;", "3", ";"]
    assert [spell_label(text) for text in (" 가", "가 \n나", "가\t나")] == [None] * 3  # 줄 끝의 빈칸은 읽을 때 사라지고 탭은 빈칸이 된다


@pytest.mark.parametrize(
    ("text", "changes", "expected"),
    [
        pytest.param("온도 25", [(3, 5, "30")], ["30"], id="plain text goes in as it is"),
        pytest.param("a 1", [(1, 2, "<")], ["<"], id="a sign before a number"),
        pytest.param("a b", [(1, 2, "<")], ["#lt;"], id="the same sign before a letter would open a tag"),
        pytest.param("a<1", [(2, 3, "b")], None, id="and one that was left would open it now"),
        pytest.param("a<1", [(1, 3, "<b")], ["#lt;b"], id="unless it is changed with the letter"),
        pytest.param("&#", [(1, 1, "`"), (2, 2, "3;")], None, id="a hash that was left would start a code"),
        pytest.param("a&b", [(3, 3, " &lt;")], [" #amp;lt;"], id="another ampersand was left as it was"),
        pytest.param("direction", [(9, 9, " TBD")], None, id="words Mermaid takes for a direction"),
        pytest.param("가나", [(1, 1, "\n"), (2, 2, '"')], ["<br>", "#quot;"], id="a line break and a quote"),
        pytest.param("가나", [(0, 2, "")], [" "], id="an emptied box keeps a space"),
        pytest.param("가 나", [(2, 3, "")], None, id="a space left at the edge would be lost"),
        pytest.param("가나", [], [], id="nothing to change"),
    ],
)
def test_how_changes_are_written(text: str, changes: list[LabelChange], expected: list[str] | None) -> None:
    assert write_label_changes(text, changes) == expected


def test_a_cleaned_part_is_read_back_as_it_is() -> None:
    assert clean_label_part("가\t나" + chr(1) + " \n\n  다") == "가 나\n\n다"
    assert clean_label_part(" 앞뒤 빈칸 ") == " 앞뒤 빈칸 "  # 글 가운데에 들어갈 조각일 수 있다
    assert clean_label_part("비문자" + chr(0xFFFE)) == "비문자"  # 그림에서는 대체 글자가 되어 화면 글과 달라진다
