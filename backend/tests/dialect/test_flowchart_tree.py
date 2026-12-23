"""Flowcharts in the document tree and preview — the parsed drawing on the node, issue lines in source lines (also inside lists, quotes and boxes), the figure in HTML,
and the places that read the tree (pairs, compare)."""

from app.dialect import build_doc_tree, check_dialect, parse_document, render_html
from app.documents.compare import compare_documents, render_blocks_html
from tests.pairs import check_bodies

CHART = '```mermaid\nflowchart TD\n    n1(["시작"])\n    n2["온도 25℃ 확인"]\n    n1 -->|"예"| n2\n```\n'
BAD = '```mermaid\nflowchart TD\n    n1["가"]\n    subgraph s\n    end\n```\n'  # 안쪽 셋째 줄이 읽지 못하는 줄


def make_tree(source: str) -> dict:
    return build_doc_tree(parse_document(source), steps="clause")


def test_node_carries_the_drawing_the_boxes_and_the_arrows_with_source_lines() -> None:
    source = "# 제목 {#b-h001}\n\n{#b-fc01}\n" + CHART
    node = make_tree(source)["blocks"][1]

    assert node["t"] == "flowchart" and node["id"] == "b-fc01" and node["line"] == 3
    assert node["v"] == CHART.split("\n", 1)[1].rsplit("\n```\n", 1)[0]  # 원문 글 그대로 — 그릴 수 없을 때 보이는 글
    assert node["svg"].startswith("<svg") and node["w"] > 0 and node["h"] > 0
    assert [(b["id"], b["kind"], b["text"], b["line"]) for b in node["boxes"]] == [("n1", "terminal", "시작", 5), ("n2", "process", "온도 25℃ 확인", 6)]
    assert [(a["source"], a["target"], a["text"], a["line"]) for a in node["arrows"]] == [("n1", "n2", "예", 7)]


def test_unreadable_flowchart_has_no_drawing_but_keeps_its_text() -> None:
    node = make_tree("```mermaid\n그냥 글\n```\n")["blocks"][0]

    assert (node["svg"], node["w"], node["h"], node["boxes"], node["arrows"]) == (None, None, None, [], [])
    assert node["v"] == "그냥 글"


def test_issue_lines_are_source_lines_in_every_kind_of_container() -> None:
    plain = "\n" + BAD  # 울타리가 1줄
    in_list = "1. 단계\n\n" + "".join("   " + line + "\n" if line else "\n" for line in BAD.splitlines())  # 울타리가 2줄
    in_quote = "".join("> " + line + "\n" for line in BAD.splitlines())  # 울타리가 0줄
    in_box = "::: note\n" + BAD + ":::\n"  # 울타리가 1줄
    for source, fence_line in ((plain, 1), (in_list, 2), (in_quote, 0), (in_box, 1)):
        issues = [(i.code, i.line) for i in check_dialect(parse_document(source)) if i.code.startswith("flowchart")]

        assert ("flowchart_syntax", fence_line + 3) in issues, (source, issues)  # 안쪽 셋째 줄(subgraph) — 머리를 뗀 글의 줄 번호만 맞춘다


def test_whole_block_issues_point_at_the_fence_line() -> None:
    issues = [(i.code, i.line) for i in check_dialect(parse_document("앞 글\n\n```mermaid\nflowchart TD\n```\n"))]

    assert issues == [("flowchart_empty", 2)]


def test_drawn_flowchart_is_a_figure_in_the_preview_and_an_unreadable_one_stays_a_pre() -> None:
    tree = make_tree("{#b-fc01}\n" + CHART + "\n" + BAD.replace("subgraph s\n    end\n", "").replace("n1[\"가\"]", "그림 아님"))

    html = render_html(tree, icons={})

    assert html.count('<figure class="md-flow-figure" data-depth="0" data-line="1" data-block-id="b-fc01"><svg class="md-flow"') == 1
    assert tree["blocks"][0]["svg"] in html and "</svg></figure>" in html
    assert '<pre class="md-flowchart" data-depth="0" data-line="8">' in html  # 못 읽은 것은 원문 글 그대로


def test_pair_check_reads_the_flowchart_of_the_node() -> None:
    """F3까지는 짝 검사가 흐름도를 건너뛰었다 — F6(D49)부터 모양과 글을 견준다. 규칙은 tests/pairs/test_flowchart_pairs.py."""
    ko = '{#b-fc01}\n```mermaid\nflowchart TD\n    n1["30분 대기"]\n```\n'
    en = '{#b-fc01}\n```mermaid\nflowchart TD\n    n1["30분 대기"]\n    n2["45"]\n```\n'

    assert check_bodies(ko, en) == [
        ("pair_flowchart_boxes", "block", {"mine": "—", "other": "[45]", "lost": ""}),
        ("pair_flowchart_text", "warn", {"boxes": "[30분 대기]"}),
    ]


def test_compare_shows_the_drawn_figure_and_words_of_the_source() -> None:
    old = parse_document("{#b-fc01}\n" + CHART)
    new = parse_document("{#b-fc01}\n" + CHART.replace("확인", "점검"))

    diff = next(d for d in compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause") if d.block_id == "b-fc01")

    assert diff.status == "changed" and any(kind == "add" and "점검" in text for kind, text in diff.words or [])
    assert diff.new_html.startswith('<figure class="md-flow-figure"') and "점검" in diff.new_html
    assert 'md-flow-box md-flow-changed" data-box-id="n2"' in diff.new_html  # 바뀐 상자는 판 비교가 표시한다(F7)
    drawn = render_blocks_html(new, build_doc_tree(new, steps="clause"), icons={})["b-fc01"]
    assert drawn == diff.new_html.replace(" md-flow-changed", "")  # 표시를 빼면 미리보기와 같은 그림


def test_flowchart_inside_a_list_item_is_drawn_from_the_stripped_text() -> None:
    source = "1. 단계\n\n   {#b-fc01}\n" + "".join("   " + line + "\n" for line in CHART.splitlines())
    node = make_tree(source)["blocks"][0]["items"][0]["blocks"][1]

    assert node["svg"] is not None and [b["id"] for b in node["boxes"]] == ["n1", "n2"] and node["boxes"][0]["line"] == 5
