"""SVG 글 — XML로 읽히고 제어 글자가 없고, 글은 이스케이프되며, 비교 표시는 정한 낱말만 클래스로 들어간다."""

import re
import xml.etree.ElementTree as ET

import pytest

from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.svg import FlowMarks, render_svg
from app.dialect.flowchart.types import Arrow, Box, Flowchart
from tests.dialect.flowchart.mermaid_samples import CASES

NS = "{http://www.w3.org/2000/svg}"
CONTROL_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f" + chr(0xFFFE) + chr(0xFFFF) + "]")


def read(source: str) -> Flowchart:
    chart, issues = read_flowchart(source)
    assert chart is not None and issues == []
    return chart


def parse_texts(svg: str) -> list[str]:
    return ["".join(node.itertext()) for node in ET.fromstring(svg).iter(f"{NS}text")]


def test_every_sample_is_xml_with_one_group_per_box() -> None:
    for name, source in CASES.items():
        chart = read(source)
        drawing = draw_flowchart(chart)
        svg = render_svg(drawing)
        root = ET.fromstring(svg)
        assert root.tag == f"{NS}svg" and root.get("class") == "md-flow", name
        assert [g.get("data-box-id") for g in root.iter(f"{NS}g") if g.get("data-box-id")] == [box.id for box in chart.boxes], name
        assert root.get("viewBox") == f"0 0 {drawing.w:g} {drawing.h:g}", name
        assert not CONTROL_RE.search(svg), name


def test_text_is_every_box_and_label_line() -> None:
    drawing = draw_flowchart(read(CASES["2-branch-merge"]))
    expected = [line.v for box in drawing.boxes for line in box.lines] + [line.v for a in drawing.arrows if a.label for line in a.label.lines]
    assert parse_texts(render_svg(drawing)) == expected


def test_markup_characters_in_text_are_escaped() -> None:
    text = 'pH < 7 & "a" > <script>x</script>'
    chart = Flowchart("TD", (Box("A", "process", text), Box("B", "process", "끝")), (Arrow("A", "B", "<b>&amp;"),))
    svg = render_svg(draw_flowchart(chart))
    root = ET.fromstring(svg)  # 깨지면 여기서 오류
    assert not list(root.iter(f"{NS}script")) and "<script" not in svg
    joined = "".join(parse_texts(svg))
    assert "<script>x</script>" in joined and "<b>&amp;" in joined


def test_control_characters_become_replacement_characters_and_svg_stays_xml() -> None:
    chart = Flowchart("TD", (Box("A", "process", "앞" + chr(1) + chr(0x0B) + chr(0x1F) + chr(0xFFFE) + "뒤"), Box("B", "process", "끝")), (Arrow("A", "B", "라벨" + chr(2)),))
    svg = render_svg(draw_flowchart(chart))
    assert not CONTROL_RE.search(svg)
    texts = parse_texts(svg)
    assert any(chr(0xFFFD) in text for text in texts)
    assert any("앞" in text for text in texts) and any("라벨" in text for text in texts)
    assert chr(9) in render_svg(draw_flowchart(Flowchart("TD", (Box("A", "process", "탭" + chr(9) + "뒤"),), ())))  # 탭은 XML에 담긴다


def test_svg_is_deterministic_and_has_no_active_content() -> None:
    drawing = draw_flowchart(read(CASES["6-25-boxes"]))
    svg = render_svg(drawing)
    assert svg == render_svg(drawing)
    assert not re.search(r"<(script|foreignObject|image|use)|on\w+=|javascript:", svg)
    assert 'fill="url' not in svg


def test_a_linked_box_names_its_target_and_has_a_mark_of_straight_lines() -> None:
    chart = Flowchart("TD", (Box("A", "process", "세척", link="b-a1b2"), Box("B", "decision", "끝?")), (Arrow("A", "B"),))
    svg = render_svg(draw_flowchart(chart))

    linked, plain = [group for group in ET.fromstring(svg).iter(f"{NS}g") if group.get("data-box-id")]
    marks = [path.get("d") or "" for path in linked.iter(f"{NS}path") if path.get("class") == "md-flow-link"]
    assert linked.get("data-ref") == "b-a1b2" and plain.get("data-ref") is None
    assert len(marks) == 1 and re.fullmatch(r"[ML\d. ]+", marks[0]) and marks[0].count("M") == 2
    assert parse_texts(svg) == ["세척", "끝?"] and not list(plain.iter(f"{NS}rect")) and "md-flow-link" not in ET.tostring(plain, encoding="unicode")


def test_without_marks_nothing_is_marked() -> None:
    drawing = draw_flowchart(read(CASES["3-loop-back"]))
    svg = render_svg(drawing)
    assert "md-flow-added" not in svg and "md-flow-removed" not in svg and "md-flow-changed" not in svg
    assert render_svg(drawing, FlowMarks()) == svg


def test_marks_add_classes_to_boxes_arrows_heads_and_labels() -> None:
    drawing = draw_flowchart(read(CASES["3-loop-back"]))
    labeled = next(n for n, arrow in enumerate(drawing.arrows) if arrow.label)
    svg = render_svg(drawing, FlowMarks({"B": "added", "C": "changed"}, {0: "removed", labeled: "changed"}))
    root = ET.fromstring(svg)
    groups = {g.get("data-box-id"): g.get("class") for g in root.iter(f"{NS}g") if g.get("data-box-id")}
    assert groups["B"] == "md-flow-box md-flow-added" and groups["C"] == "md-flow-box md-flow-changed" and groups["A"] == "md-flow-box"
    paths = [p.get("class") for p in root.iter(f"{NS}path") if p.get("class")]
    assert "md-flow-line md-flow-removed" in paths and "md-flow-head md-flow-removed" in paths
    assert "md-flow-line md-flow-changed" in paths and "md-flow-head md-flow-changed" in paths
    assert 'class="md-flow-label md-flow-changed"' in svg


def test_unknown_mark_is_refused_so_the_class_name_stays_safe() -> None:
    drawing = draw_flowchart(read(CASES["1-line6"]))
    with pytest.raises(ValueError, match="unknown flowchart mark"):
        render_svg(drawing, FlowMarks({"A": 'x" onload="y'}))
    with pytest.raises(ValueError, match="unknown flowchart mark"):
        render_svg(drawing, FlowMarks(arrows={0: "bold"}))
