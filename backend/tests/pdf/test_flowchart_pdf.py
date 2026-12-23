"""Flowcharts in the PDF — the server's SVG is embedded as-is, scaled to the page by the same formula the print check uses, never leaving a blank page."""

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from app.checks.collect import collect_checks
from app.dialect import build_doc_tree, check_dialect, iter_text_nodes, parse_document, render_html
from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.svg import render_svg
from app.dialect.flowchart.text import FONT_SIZE
from app.dialect.flowchart.types import Arrow, Box, Flowchart
from app.pdf.build import build_pdf
from app.pdf.flowchart_print import BODY_HEIGHT_PT, BODY_WIDTH_PT, GAP_PT, MIN_PRINT_SIZE, ROOM_PT, calc_print_scale, check_flowchart_print
from app.templates.rules import parse_rules
from tests.pdf import FRONT, count_pages, read_pdf_pages, read_pdf_text, read_text_sizes, tree_of

SOP_RULES = parse_rules(json.loads((Path(__file__).resolve().parents[2] / "app" / "templates" / "defaults" / "sop.json").read_text(encoding="utf-8"))["rules"])
NS = "{http://www.w3.org/2000/svg}"
SMALL = '```mermaid\nflowchart TD\n    n1(["시작 글"])\n    n2{"판단 글?"}\n    n3["끝 글"]\n    n1 --> n2\n    n2 -->|"예 글"| n3\n```\n'


def chain(count: int, direction: str = "TD") -> str:
    boxes = "\n".join(f'    n{k}["단계 {k} 글이 조금 길어서 두 줄이 된다"]' for k in range(count))
    arrows = "\n".join(f"    n{k} --> n{k + 1}" for k in range(count - 1))
    return f"```mermaid\nflowchart {direction}\n{boxes}\n{arrows}\n```\n"


def indent(text: str, pad: str) -> str:
    return "".join(pad + line if line.strip() else line for line in text.splitlines(True))


def print_pdf(source: str) -> bytes:
    return build_pdf([tree_of(FRONT + source)], kind="SOP", draft=False, files={})


def parse_svg_texts(svg: str) -> list[str]:
    return ["".join(node.itertext()) for node in ET.fromstring(svg).iter(f"{NS}text")]


def test_drawn_flowchart_text_is_pdf_text_including_nested_ones() -> None:
    source = SMALL + "\n1. 단계\n\n" + indent(SMALL.replace("글", "목록글"), "   ") + "\n::: note\n상자 안\n\n" + SMALL.replace("글", "상자글") + ":::\n"

    text = read_pdf_text(print_pdf(source))

    for word in ("시작 글", "판단 글?", "끝 글", "예 글", "시작 목록글", "판단 목록글?", "예 목록글", "시작 상자글", "끝 상자글", "예 상자글"):
        assert word in text, word


def test_preview_and_pdf_draw_the_same_svg() -> None:
    tree = tree_of(FRONT + SMALL)
    node = tree["blocks"][0]

    html = render_html(tree, icons={})
    text = read_pdf_text(build_pdf([tree], kind="SOP", draft=False, files={}))

    assert node["t"] == "flowchart" and node["svg"] in html  # 미리보기는 나무의 svg 글 그대로
    assert [line for line in parse_svg_texts(node["svg"]) if line not in text] == []  # PDF는 같은 나무의 같은 svg 글을 끼웠다
    assert (node["w"], node["h"]) == tuple(float(v) for v in re.search(r'viewBox="0 0 (\S+) (\S+)"', node["svg"]).groups())


@pytest.mark.parametrize("source", [chain(25), chain(25, "LR"), SMALL], ids=["tall", "wide", "fits"])
def test_print_scale_formula_matches_what_typst_draws(source: str) -> None:
    node = tree_of(FRONT + source)["blocks"][0]
    marker = "시" if "시작 글" in source else "단"  # 글줄은 글자 하나씩 나온다 — 머리말에 없는 글자

    sizes = read_text_sizes(print_pdf(source), marker)

    expected = FONT_SIZE * calc_print_scale(node["w"], node["h"])
    assert sizes and all(abs(size - expected) < 0.05 for size in sizes), (sizes, expected)


def test_print_scale_never_enlarges_and_fits_a_fresh_page() -> None:
    assert calc_print_scale(100, 100) == 1
    assert calc_print_scale(BODY_WIDTH_PT * 2, 10) == pytest.approx(0.5)
    scale = calc_print_scale(50, BODY_HEIGHT_PT * 3)
    assert 3 * BODY_HEIGHT_PT * scale + 2 * GAP_PT + ROOM_PT == pytest.approx(BODY_HEIGHT_PT)


def test_small_print_warns_below_seven_points() -> None:
    tall = tree_of(FRONT + chain(25))
    fits = tree_of(FRONT + SMALL)

    issues = check_flowchart_print(tall)

    assert [(i.code, i.severity, i.line) for i in issues] == [("flowchart_small", "warn", 8)]
    assert float(issues[0].args["size"]) < MIN_PRINT_SIZE and issues[0].block_id == tall["blocks"][0]["id"]
    assert check_flowchart_print(fits) == []


def test_collect_checks_lists_flowchart_issues_with_the_rest() -> None:
    parsed = parse_document(FRONT + chain(25) + "\n```mermaid\nflowchart TD\n    a[x]\n    subgraph s\n    end\n```\n")
    tree = build_doc_tree(parsed, steps="clause")

    issues = collect_checks(parsed, tree, lang="ko", kind="SOP", rules=SOP_RULES, icons={}, asset_ids=set())

    found = {(i.code, i.line) for i in issues if i.code.startswith("flowchart")}
    assert ("flowchart_small", 8) in found  # 그림 줄은 여는 울타리 줄
    assert any(code == "flowchart_syntax" and line > 8 for code, line in found)  # 읽지 못한 줄은 그 줄(원문 줄)


def test_flowchart_after_text_stays_on_that_page_when_it_fits() -> None:
    pages = read_pdf_pages(print_pdf("앞 글\n\n" + chain(25)))

    assert len(pages) == 1 and "앞 글" in pages[0] and "단계 3 " in pages[0]  # 한 쪽 높이에 맞춰 줄였으니 첫 쪽을 비우지 않는다


def test_flowchart_that_does_not_fit_moves_whole_to_the_next_page_without_a_blank_page() -> None:
    source = ("가나다 " * 60 + "\n\n") * 6 + chain(25)

    pages = read_pdf_pages(print_pdf(source))

    assert len(pages) == 2 and "가나다" in pages[0] and "단계 3 " not in pages[0] and "단계 3 " in pages[1]
    assert len(read_pdf_pages(print_pdf(chain(25) + "\n" + chain(25)))) == 2  # 쪽을 가득 채우는 그림 둘은 쪽 둘, 사이에 빈 쪽 없음


def test_flowchart_after_a_heading_never_leaves_a_blank_page() -> None:
    pages = read_pdf_pages(print_pdf("# 제목 글\n\n" + chain(25)))

    assert all("제목 글" in page or "단계 3 " in page for page in pages) and count_pages(print_pdf("# 제목 글\n\n" + chain(25))) <= 2


def test_control_characters_in_svg_do_not_break_the_pdf() -> None:
    chart = Flowchart("TD", (Box("a", "process", "앞" + chr(1) + chr(0x0B) + chr(0xFFFE) + "뒤"), Box("b", "process", "끝")), (Arrow("a", "b", "표지" + chr(2)),))
    tree = tree_of(FRONT + SMALL)
    tree["blocks"][0]["svg"] = render_svg(draw_flowchart(chart))  # 읽기는 제어 글자를 버리므로 그림 값에서 직접 — 쓰개의 마지막 방어선

    text = read_pdf_text(build_pdf([tree], kind="SOP", draft=False, files={}))

    assert "앞" in text and "뒤" in text and "끝" in text


def test_unreadable_flowchart_is_printed_as_text_and_blocks() -> None:
    source = FRONT + "```mermaid\nsequenceDiagram\n  A->>B: 안녕 글\n```\n"
    parsed = parse_document(source)
    tree = build_doc_tree(parsed, steps="clause")

    text = read_pdf_text(build_pdf([tree], kind="SOP", draft=False, files={}))
    html = render_html(tree, icons={})
    issues = check_dialect(parsed)

    assert tree["blocks"][0]["svg"] is None and '<pre class="md-flowchart"' in html
    assert "[flowchart]" in text and "A->>B: 안녕 글" in text
    assert {i.code for i in issues if i.severity == "block"} == {"flowchart_empty", "flowchart_syntax"}  # 그릴 수 없으니 얼림이 막힌다


def test_glyph_check_sees_drawn_box_and_label_text_only() -> None:
    tree = tree_of(FRONT + '```mermaid\nflowchart TD\n    n1["보이는 글"] -->|"라벨"| n2["둘째"]\n    %% 주석 글\n```\n')

    assert [text for text, _ in iter_text_nodes(tree)][-3:] == ["보이는 글", "둘째", "라벨"]


HEADINGS = {
    "one": "# 절차\n\n",
    "two": "# 절차\n\n## 업무 흐름\n\n",
    "three": "# 절차\n\n## 업무\n\n### 흐름\n\n",
    "long": "# 원료 입고부터 칭량 · 혼합 · 타정 · 포장까지 이어지는 전체 업무 흐름과 단계마다 확인할 사항을 한눈에 보이는 흐름도\n\n## 업무 흐름\n\n",
}


@pytest.mark.parametrize("figure", [chain(17), chain(25)], ids=["17-boxes", "25-boxes"])
@pytest.mark.parametrize("name", list(HEADINGS))
@pytest.mark.parametrize("fillers", [1, 6, 9])
def test_headings_above_a_page_sized_figure_never_leave_a_page_with_only_headings(name: str, figure: str, fillers: int) -> None:
    source = ("가나다 " * 60 + "\n\n") * fillers + HEADINGS[name] + figure

    pages = read_pdf_pages(print_pdf(source))

    assert all("가나다" in page or "단계 " in page for page in pages), [" ".join(page.split())[:60] for page in pages]


DEEP = "# 가\n\n## 나\n\n### 다\n\n#### 라\n\n##### 마\n\n###### 바\n\n"
NESTED = {
    "bullet": ("- 항목\n\n" + "{c}", "  "),
    "bullet-2": ("- 항목\n\n  - 안\n\n" + "{c}", "    "),
    "step": ("1. 항목\n\n" + "{c}", "   "),
    "step-deep": (DEEP + "1. 항목\n\n" + "{c}", "   "),
    "step-in-step": (DEEP[: DEEP.index("####")] + "1. 항목\n\n   1. 안\n\n" + "{c}", "      "),
    "step-in-step-deep": (DEEP + "1. 항목\n\n   1. 안\n\n" + "{c}", "      "),
    "plain-ordered": ("- 항목\n\n  1. 안\n\n" + "{c}", "     "),
    "plain-ordered-10": ("- 항목\n\n  10. 안\n\n" + "{c}", "      "),
    "deep": (DEEP + "{c}", ""),  # as wide as the page — a figure that does not fit where its section starts goes back to the left edge
    "bullet-deep": (DEEP + "- 항목\n\n" + "{c}", "  "),
    "box": ("::: note\n{c}:::\n", ""),
    "quote": ("{c}", "> "),
    "quote-2": ("{c}", "> > "),
    "box-in-list": ("- 항목\n\n" + "{c}", "  "),
}


@pytest.mark.parametrize("name", list(NESTED))
def test_print_size_check_counts_the_narrower_column_inside_lists_boxes_and_quotes(name: str) -> None:
    from app.dialect.tree import iter_flowchart_nodes

    wide = chain(12, "LR")  # wider than the column, so the column width decides the size
    head, pad = NESTED[name]
    body = indent("::: note\n" + wide + ":::\n", pad) if name == "box-in-list" else indent(wide, pad)
    source = head.replace("{c}", body)
    tree = tree_of(FRONT + source)
    sizes = read_text_sizes(print_pdf(source), "단")

    (node,) = list(iter_flowchart_nodes(tree))
    issue_size = float(check_flowchart_print(tree)[0].args["size"])

    assert sizes and issue_size <= min(sizes) + 0.05 and issue_size > min(sizes) - 0.15, (name, issue_size, sizes[:3], node["w"])


def test_a_size_just_below_the_limit_is_not_shown_as_the_limit() -> None:
    tree = tree_of(FRONT + chain(12, "LR"))
    node = tree["blocks"][0]
    width = node["w"] * (MIN_PRINT_SIZE - 0.01) / FONT_SIZE  # exactly 6.99pt once printed
    tree["blocks"] = [{"t": "quote", "line": 0, "blocks": [node]}]
    import app.pdf.flowchart_print as printing

    original = printing.BODY_WIDTH_PT
    printing.BODY_WIDTH_PT = width + printing.QUOTE_INDENT_PT
    try:
        issues = check_flowchart_print(tree)
    finally:
        printing.BODY_WIDTH_PT = original

    assert [i.code for i in issues] == ["flowchart_small"] and issues[0].args["size"] == "6.9"
