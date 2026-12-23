"""Flowchart parse / draw / format API tests — nothing is saved, issue lines are relative to the markdown that was sent."""

import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.checks.flowcharts import (
    MAX_BLOCK_MARKDOWN_CHARS,
    FlowArrowModel,
    FlowBoxModel,
    FlowDrawingModel,
    FlowDrawnArrowModel,
    FlowDrawnBoxModel,
    FlowGraphModel,
    FlowLabelModel,
    FlowLineModel,
)
import app.dialect.flowchart.view as view_module
from app.dialect import parse_document
from app.checks.flowcharts import _build_draw_out, _build_format_out, _build_parse_out
from app.settings import settings
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_ID_CHARS, MAX_LABEL_CHARS
from tests.checks import post_json

ROOT = Path(__file__).resolve().parents[3]
BASE = "/api/dialect/flowcharts"
FENCE = "```mermaid\nflowchart TD\n" + "\n".join(
    [
        '    n1(["시작"])',
        '    n2["온도 25℃ 확인"]',
        '    n3{"기준에 적합한가?"}',
        '    n4["격리"]',
        "    n1 --> n2",
        "    n2 --> n3",
        '    n3 -->|"아니오"| n4',
    ]
) + "\n```"


def parse(client: TestClient, markdown: str) -> Any:  # noqa: ANN401
    return post_json(client, f"{BASE}/parse", {"markdown": markdown})


def draw(client: TestClient, graph: dict[str, Any]) -> Any:  # noqa: ANN401
    return post_json(client, f"{BASE}/draw", {"graph": graph})


def format_graph(client: TestClient, graph: dict[str, Any], markdown: str | None) -> Any:  # noqa: ANN401
    return post_json(client, f"{BASE}/format", {"graph": graph, "markdown": markdown})


def box(box_id: str, kind: str = "process", text: str = "글", row: int | None = None, col: int | None = None) -> dict[str, Any]:
    return {"id": box_id, "kind": kind, "text": text, "row": row, "col": col}


def graph_of(boxes: list[dict[str, Any]], arrows: list[dict[str, Any]] | None = None, comments: list[str] | None = None) -> dict[str, Any]:
    return {"direction": "TD", "boxes": boxes, "arrows": arrows or [], "comments": comments or []}


def arrow(source: str, target: str, text: str = "") -> dict[str, Any]:
    return {"source": source, "target": target, "text": text}


def read_graph(client: TestClient, markdown: str) -> dict[str, Any]:
    response = parse(client, markdown)
    assert response.status_code == 200, response.text
    return response.json()["graph"]


def reason_of(response: Any) -> str:  # noqa: ANN401
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "flowchart_invalid"
    return str(detail["reason"])


# --- parse ---


def test_parse_reads_graph_drawing_and_issues(client: TestClient) -> None:
    response = parse(client, FENCE)

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"graph", "drawing", "issues"}
    assert body["graph"]["direction"] == "TD"
    assert [(b["id"], b["kind"], b["text"], b["row"], b["col"]) for b in body["graph"]["boxes"]] == [
        ("n1", "terminal", "시작", None, None),
        ("n2", "process", "온도 25℃ 확인", None, None),
        ("n3", "decision", "기준에 적합한가?", None, None),
        ("n4", "process", "격리", None, None),
    ]
    assert [(a["source"], a["target"], a["text"]) for a in body["graph"]["arrows"]] == [("n1", "n2", ""), ("n2", "n3", ""), ("n3", "n4", "아니오")]
    drawing = body["drawing"]
    assert [b["id"] for b in drawing["boxes"]] == ["n1", "n2", "n3", "n4"] and len(drawing["arrows"]) == 3
    assert [(i["code"], i["severity"], i["line"]) for i in body["issues"]] == [("flowchart_branch", "warn", 4)]  # the decision has one exit; FENCE.split("\n")[4] is the n3 line


def test_parse_keeps_cells_and_comments(client: TestClient) -> None:
    source = '```mermaid\nflowchart LR\n    %% 메모\n    %% grid a:1,1 b:1,2\n    a["가"]\n    b["나"]\n    c["다"]\n    a --> b\n```'

    graph = read_graph(client, source)

    assert graph["direction"] == "LR" and graph["comments"] == ["%% 메모"]
    assert [(b["id"], b["row"], b["col"]) for b in graph["boxes"]] == [("a", 1, 1), ("b", 1, 2), ("c", None, None)]


def test_parse_unreadable_lines_give_issues_on_the_sent_lines(client: TestClient) -> None:
    source = '표지\n\n```mermaid\nflowchart TD\n    a["가"]\n    subgraph x\n    a --> a\n```'

    body = parse(client, source).json()

    syntax = [issue for issue in body["issues"] if issue["code"] == "flowchart_syntax"]
    assert [issue["line"] for issue in syntax] == [5]  # source.split("\n")[5] is the subgraph line
    assert set(syntax[0]) == {"code", "severity", "line", "args", "block_id", "fix"} and syntax[0]["severity"] == "block"
    assert [b["id"] for b in body["graph"]["boxes"]] == ["a"]


def test_parse_nothing_readable_gives_an_empty_graph_without_drawing(client: TestClient) -> None:
    body = parse(client, "```mermaid\nhello world\n```").json()

    assert body["graph"] == {"direction": "TD", "boxes": [], "arrows": [], "comments": []}
    assert body["drawing"] is None
    empty = [issue for issue in body["issues"] if issue["code"] == "flowchart_empty"]
    assert len(empty) == 1 and empty[0]["line"] == 0


def test_parse_over_the_limit_gives_no_drawing(client: TestClient) -> None:
    boxes = "\n".join(f'    n{k}["가"]' for k in range(MAX_BOXES + 1))

    body = parse(client, f"```mermaid\nflowchart TD\n{boxes}\n```").json()

    assert body["drawing"] is None
    assert "flowchart_too_big" in [issue["code"] for issue in body["issues"]]


def test_parse_takes_a_marker_line_and_a_list_or_quote_head(client: TestClient) -> None:
    inner = FENCE.split("\n")
    in_list = "- 순서\n\n" + "\n".join("  " + row for row in inner)
    in_quote = "\n".join("> " + row for row in inner)
    marked = "{#b-aaaa}\n" + FENCE
    expected = read_graph(client, FENCE)

    for markdown in (marked, in_list, in_quote):
        assert read_graph(client, markdown) == expected, markdown


def test_parse_issue_lines_are_inside_a_list_item_block(client: TestClient) -> None:
    source = '- 순서\n\n  ```mermaid\n  flowchart TD\n  a["가"]\n  subgraph x\n  ```'

    syntax = [i for i in parse(client, source).json()["issues"] if i["code"] == "flowchart_syntax"]

    assert [i["line"] for i in syntax] == [5]


def test_parse_reads_crlf_like_lf(client: TestClient) -> None:
    lf = parse(client, FENCE).json()
    crlf = parse(client, FENCE.replace("\n", "\r\n")).json()

    assert crlf == lf


@pytest.mark.parametrize(
    "markdown",
    [
        "",
        "그냥 글",
        "```python\nprint(1)\n```",
        "```\nflowchart TD\n```",
        FENCE + "\n\n" + FENCE,
        FENCE + "\n\n```python\nx\n```",
        "---\ntitle: a\n---\n" + FENCE,
        "| a | b |\n|---|---|\n| 1 | 2 |",
    ],
)
def test_parse_rejects_what_is_not_one_flowchart_fence(client: TestClient, markdown: str) -> None:
    response = parse(client, markdown)

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "not_a_flowchart"


def test_parse_rejects_text_over_the_limit_and_unstorable_characters(client: TestClient) -> None:
    assert parse(client, "가" * (MAX_BLOCK_MARKDOWN_CHARS + 1)).status_code == 422
    assert parse(client, FENCE + "\x00").status_code == 422


# --- draw ---


def test_draw_gives_the_drawing_and_graph_issues(client: TestClient) -> None:
    graph = graph_of([box("a", "terminal", "시작"), box("b", "decision", "맞나?"), box("c", text="")], [arrow("a", "b"), arrow("b", "c", "예")])

    response = draw(client, graph)

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"drawing", "issues"}
    assert [(b["id"], b["row"], b["col"]) for b in body["drawing"]["boxes"]] == [("a", 1, 1), ("b", 2, 1), ("c", 3, 1)]
    assert {issue["code"] for issue in body["issues"]} == {"flowchart_box_empty", "flowchart_branch"}
    assert all(issue["line"] == 0 for issue in body["issues"])


def test_draw_uses_given_cells_and_the_first_written_keeps_a_shared_cell(client: TestClient) -> None:
    graph = graph_of([box("a", row=2, col=1), box("b", row=2, col=1), box("c", row=1, col=2)], [arrow("a", "c")])

    drawing = draw(client, graph).json()["drawing"]

    cells = {b["id"]: (b["row"], b["col"]) for b in drawing["boxes"]}
    assert len(set(cells.values())) == 3  # b lost the shared cell, so it moved to a free one
    assert cells["c"][1] > cells["a"][1]  # c stays to the right of the column a keeps


def test_draw_without_boxes_gives_null_and_an_issue(client: TestClient) -> None:
    body = draw(client, graph_of([])).json()

    assert body["drawing"] is None
    assert [issue["code"] for issue in body["issues"]] == ["flowchart_empty"]


def test_draw_accepts_the_limits_exactly(client: TestClient) -> None:
    boxes = [box(f"n{k}", text="가" * MAX_LABEL_CHARS) for k in range(MAX_BOXES)]
    arrows = [arrow(f"n{k % MAX_BOXES}", f"n{(k + 1) % MAX_BOXES}", "나" * MAX_LABEL_CHARS) for k in range(MAX_ARROWS)]

    response = draw(client, graph_of(boxes, arrows))

    assert response.status_code == 200, response.text
    assert len(response.json()["drawing"]["boxes"]) == MAX_BOXES


@pytest.mark.parametrize("bad_id", ["", "a b", "a.b", "-a", "a-", "한글", "end", "end-1", "style", "a" * (MAX_ID_CHARS + 1), "a\nb", "a;b"])
def test_draw_rejects_a_bad_id(client: TestClient, bad_id: str) -> None:
    assert reason_of(draw(client, graph_of([box(bad_id)]))) == "bad_id"


@pytest.mark.parametrize("good_id", ["n1", "A", "a_b", "a-b", "end_1", "end1", "a" * MAX_ID_CHARS, "1"])
def test_draw_accepts_a_plain_id(client: TestClient, good_id: str) -> None:
    assert draw(client, graph_of([box(good_id)])).status_code == 200


def test_draw_rejects_a_duplicate_id(client: TestClient) -> None:
    assert reason_of(draw(client, graph_of([box("a"), box("a")]))) == "duplicate_id"


def test_draw_rejects_an_arrow_to_a_missing_box(client: TestClient) -> None:
    assert reason_of(draw(client, graph_of([box("a")], [arrow("a", "zz")]))) == "unknown_box"
    assert reason_of(draw(client, graph_of([box("a")], [arrow("zz", "a")]))) == "unknown_box"


@pytest.mark.parametrize("cell", [(0, 1), (1, 0), (100, 1), (1, 100), (-1, 1), (1, None), (None, 1)])
def test_draw_rejects_a_bad_cell(client: TestClient, cell: tuple[int | None, int | None]) -> None:
    assert reason_of(draw(client, graph_of([box("a", row=cell[0], col=cell[1])]))) == "bad_cell"


def test_draw_accepts_the_edge_cells(client: TestClient) -> None:
    assert draw(client, graph_of([box("a", row=1, col=1), box("b", row=99, col=99)])).status_code == 200


def test_draw_rejects_what_is_over_the_limits(client: TestClient) -> None:
    ok = [box("a"), box("b")]
    over = {
        "boxes": graph_of([box(f"n{k}") for k in range(MAX_BOXES + 1)]),
        "arrows": graph_of(ok, [arrow("a", "b")] * (MAX_ARROWS + 1)),
        "box text": graph_of([box("a", text="가" * (MAX_LABEL_CHARS + 1))]),
        "arrow text": graph_of(ok, [arrow("a", "b", "가" * (MAX_LABEL_CHARS + 1))]),
        "comment": graph_of(ok, comments=["%% " + "가" * MAX_LABEL_CHARS]),
        "comments": graph_of(ok, comments=["%% 가"] * 51),
    }
    for name, graph in over.items():
        assert reason_of(draw(client, graph)) == "too_big", name


@pytest.mark.parametrize(
    "comment",
    ["본문", "%%{init: {}}", "%% a\nb", "%% a\rb", "%%", "%% %% ", "%% grid a:1,1", "%%grid a:1,1"],
)
def test_draw_rejects_a_bad_comment(client: TestClient, comment: str) -> None:
    assert reason_of(draw(client, graph_of([box("a")], comments=[comment]))) == "bad_comment"


def test_draw_rejects_broken_shapes_with_a_plain_422(client: TestClient) -> None:
    for graph in (
        {"direction": "RL", "boxes": [], "arrows": []},
        {"direction": "TD", "boxes": [{"id": "a", "kind": "oval", "text": "x"}], "arrows": []},
        {"direction": "TD", "boxes": [{"id": "a", "kind": "process", "text": "x\x00"}], "arrows": []},
        {"direction": "TD", "boxes": [], "arrows": [{"source": "a"}]},
        {"direction": "TD"},
    ):
        assert draw(client, graph).status_code == 422


# --- format ---


def test_format_without_markdown_gives_a_new_fence(client: TestClient) -> None:
    graph = graph_of([box("n1", "terminal", "시작", 1, 1), box("n2", text="한 줄\n두 줄", row=2, col=1)], [arrow("n1", "n2", "예")], ["%% 메모"])

    markdown = format_graph(client, graph, None).json()["markdown"]

    assert markdown == "\n".join(
        [
            "```mermaid",
            "flowchart TD",
            "    %% 메모",
            "    %% grid n1:1,1 n2:2,1",
            '    n1(["시작"])',
            '    n2["한 줄<br>두 줄"]',
            '    n1 -->|"예"| n2',
            "```",
        ]
    )


def test_format_replaces_only_the_inside_of_the_given_block(client: TestClient) -> None:
    block = '{#b-aaaa}\n```mermaid\nflowchart TD\n    a["가"]\n```'

    markdown = format_graph(client, graph_of([box("a", text="나"), box("b", text="다")], [arrow("a", "b")]), block).json()["markdown"]

    assert markdown == '{#b-aaaa}\n```mermaid\nflowchart TD\n    a["나"]\n    b["다"]\n    a --> b\n```'


def test_format_keeps_the_head_of_a_list_item_and_a_quote(client: TestClient) -> None:
    graph = graph_of([box("a", text="나"), box("b", text="다")], [arrow("a", "b")])
    in_list = '- 순서\n\n  ```mermaid\n  flowchart TD\n  a["가"]\n  ```'
    in_quote = '> ```mermaid\n> flowchart TD\n> a["가"]\n> ```'

    listed = format_graph(client, graph, in_list).json()["markdown"]
    quoted = format_graph(client, graph, in_quote).json()["markdown"]

    assert listed == '- 순서\n\n  ```mermaid\n  flowchart TD\n      a["나"]\n      b["다"]\n      a --> b\n  ```'
    assert quoted == '> ```mermaid\n> flowchart TD\n>     a["나"]\n>     b["다"]\n>     a --> b\n> ```'
    assert read_graph(client, listed)["boxes"][1]["text"] == "다" and read_graph(client, quoted)["boxes"][1]["text"] == "다"


@pytest.mark.parametrize(
    ("before", "block", "after"),
    [
        ("", ">- ```mermaid\n>   flowchart TD\n>   a --> b\n>   ```", "\n> 뒤\n"),
        ("- 항목\n\n", "   ```mermaid\n   flowchart TD\n   a --> b\n     ```", "\n  뒤\n"),
        ("1. 항목\n\n", "\t```mermaid\n    flowchart TD\n    a --> b\n     ```", "\n   뒤\n"),
        ("- 항목\n\n", "  ```mermaid\n  flowchart TD\n\ta --> b", "\n- 다음\n"),
    ],
    ids=["marker glued to a quote", "closing line deeper than the opening", "tab and spaces", "never closed, tab inside"],
)
def test_a_formatted_block_put_back_keeps_the_document_around_it(client: TestClient, before: str, block: str, after: str) -> None:
    """그리기 창은 품은 목록 없이 블록 줄만 보낸다 — 닫는 줄을 안쪽 글로 읽거나 안쪽 줄이 목록 밖으로 나가면 그 뒤의 글이 모두 코드가 된다."""
    graph = read_graph(client, block)
    graph["boxes"].append(box("c", text="새"))

    written = format_graph(client, graph, block).json()["markdown"]

    old, new = parse_document(before + block + after), parse_document(before + written + after)
    assert [(token.type, token.content) for token in new.tokens if token.type != "fence"] == [(token.type, token.content) for token in old.tokens if token.type != "fence"]
    [fence] = [token for token in new.tokens if token.type == "fence"]
    assert [found.text for found in fence.meta["flowchart"].chart.boxes] == ["a", "b", "새"]
    assert not [issue for issue in new.issues if issue.code == "flowchart_syntax"]


def test_format_reads_a_crlf_block_and_writes_lf(client: TestClient) -> None:
    block = FENCE.replace("\n", "\r\n")

    markdown = format_graph(client, read_graph(client, block), block).json()["markdown"]

    assert "\r" not in markdown and markdown == FENCE


@pytest.mark.parametrize("block", ["", "글", "```python\nx\n```", FENCE + "\n\n" + FENCE, "```python\nx\n```\n\n" + FENCE])
def test_format_rejects_a_block_that_is_not_one_flowchart_fence(client: TestClient, block: str) -> None:
    response = format_graph(client, graph_of([box("a")]), block)

    assert response.status_code == 422 and response.json()["detail"]["code"] == "not_a_flowchart"


def test_format_rejects_an_invalid_graph_before_looking_at_the_block(client: TestClient) -> None:
    assert reason_of(format_graph(client, graph_of([box("a"), box("a")]), None)) == "duplicate_id"
    assert reason_of(format_graph(client, graph_of([box("a"), box("a")]), FENCE)) == "duplicate_id"


def test_format_writes_a_shared_cell_only_for_the_first_box(client: TestClient) -> None:
    markdown = format_graph(client, graph_of([box("a", row=1, col=1), box("b", row=1, col=1), box("c", row=2, col=1)]), None).json()["markdown"]

    assert "%% grid a:1,1 c:2,1" in markdown
    graph = read_graph(client, markdown)
    assert [(b["id"], b["row"], b["col"]) for b in graph["boxes"]] == [("a", 1, 1), ("b", None, None), ("c", 2, 1)]


def test_format_with_no_cells_writes_no_grid_line(client: TestClient) -> None:
    assert "grid" not in format_graph(client, graph_of([box("a")]), None).json()["markdown"]


# --- round trip ---


TRICKY_TEXTS = [
    "pH < 7 (25℃) A|B",
    'say "hi" #3; &lt; &amp;copy',
    "줄\n바꿈\n셋",
    "\\n 글자 그대로 \\N",
    "`맨 앞 백틱",
    "end",
    " ",
    "<b>x</b> --> y %% z",
]


def test_round_trip_gives_the_same_graph(client: TestClient) -> None:
    graph = graph_of(
        [box(f"n{k}", ("terminal", "decision", "process")[k % 3], text, 1 + k, 1) for k, text in enumerate(TRICKY_TEXTS)],
        [arrow(f"n{k}", f"n{k + 1}", TRICKY_TEXTS[(k + 3) % len(TRICKY_TEXTS)] if k % 2 else "") for k in range(len(TRICKY_TEXTS) - 1)],
        ["%% 메모 하나", "%% 둘 <br>"],
    )
    graph["direction"] = "LR"

    markdown = format_graph(client, graph, None).json()["markdown"]
    first = read_graph(client, markdown)
    again = read_graph(client, format_graph(client, first, markdown).json()["markdown"])

    assert again == first
    assert [(b["id"], b["kind"], b["text"], b["row"], b["col"]) for b in first["boxes"]] == [
        (b["id"], b["kind"], b["text"].strip(), b["row"], b["col"]) for b in graph["boxes"]  # a blank-only text reads back empty
    ]
    assert first["arrows"] == [{**a, "text": a["text"].strip()} for a in graph["arrows"]] and first["comments"] == graph["comments"] and first["direction"] == "LR"


def test_round_trip_of_a_parsed_block_is_stable(client: TestClient) -> None:
    graph = read_graph(client, FENCE)

    markdown = format_graph(client, graph, FENCE).json()["markdown"]

    assert read_graph(client, markdown) == graph
    assert markdown == FENCE


def test_draw_after_parse_matches_the_parse_drawing(client: TestClient) -> None:
    parsed = parse(client, FENCE).json()

    drawn = draw(client, parsed["graph"]).json()

    assert drawn["drawing"] == parsed["drawing"]


# --- access and contract ---


@pytest.mark.parametrize("path", ["parse", "draw", "format"])
def test_every_route_needs_a_login_in_keycloak_mode(client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    monkeypatch.setattr(settings, "auth_mode", "keycloak")

    response = client.post(f"{BASE}/{path}", json={"markdown": FENCE, "graph": graph_of([box("a")])})

    assert response.status_code == 401


def test_any_logged_in_user_can_call_the_routes(client: TestClient) -> None:
    response = client.post(f"{BASE}/draw", headers={"X-Dev-User": "someone.else"}, json={"graph": graph_of([box("a")])})

    assert response.status_code == 200


def read_contract_names(interface: str) -> set[str]:
    doc = (ROOT / "docs" / "architecture" / "flowchart-api.md").read_text(encoding="utf-8")
    start = doc.index(f"interface {interface} {{") + len(f"interface {interface} {{")
    depth, end = 1, start
    while depth:  # up to the matching closing brace
        depth += {"{": 1, "}": -1}.get(doc[end], 0)
        end += 1
    flat = re.sub(r"//.*", "", re.sub(r"\{[^{}]*\}", "", doc[start : end - 1]))  # comments and inline shapes (label is read separately)
    return set(re.findall(r"(\w+)\??:", flat))


def test_response_field_names_match_the_api_contract() -> None:
    """docs/architecture/flowchart-api.md의 꼴과 pydantic 모델의 칸 이름이 같다 — 한쪽만 고치면 깨진다."""
    pairs = [
        ("FlowBox", FlowBoxModel),
        ("FlowArrow", FlowArrowModel),
        ("FlowGraph", FlowGraphModel),
        ("FlowLine", FlowLineModel),
        ("FlowDrawnBox", FlowDrawnBoxModel),
        ("FlowDrawnArrow", FlowDrawnArrowModel),
        ("FlowDrawing", FlowDrawingModel),
    ]
    for interface, model in pairs:
        assert set(model.model_fields) == read_contract_names(interface), interface
    doc = (ROOT / "docs" / "architecture" / "flowchart-api.md").read_text(encoding="utf-8")
    label = re.search(r"label: \{ (.*?) \} \| null", doc)
    assert label is not None and set(FlowLabelModel.model_fields) == set(re.findall(r"(\w+):", label.group(1)))


def test_the_contract_lists_every_flowchart_invalid_reason() -> None:
    doc = (ROOT / "docs" / "architecture" / "flowchart-api.md").read_text(encoding="utf-8")
    for reason in ("bad_id", "duplicate_id", "unknown_box", "bad_cell", "bad_link", "too_big", "bad_comment"):
        assert f"`{reason}`" in doc


def test_a_link_of_a_box_goes_through_parse_draw_and_format(client: TestClient) -> None:
    linked = FENCE.replace("\n```", '\n    click n3 href "#b-a1b2"\n```')

    parsed = parse(client, linked).json()
    drawn = draw(client, parsed["graph"]).json()["drawing"]

    assert [b["link"] for b in parsed["graph"]["boxes"]] == [None, None, "b-a1b2", None]
    assert [(b["link"], len(b["mark"])) for b in drawn["boxes"]] == [(None, 0), (None, 0), ("b-a1b2", 2), (None, 0)] and drawn == parsed["drawing"]
    assert format_graph(client, parsed["graph"], linked).json()["markdown"] == linked
    parsed["graph"]["boxes"][2]["link"] = None
    assert format_graph(client, parsed["graph"], linked).json()["markdown"] == FENCE


def test_a_graph_without_links_from_an_older_screen_is_taken(client: TestClient) -> None:
    graph = read_graph(client, FENCE)
    for each in graph["boxes"]:
        del each["link"]

    assert format_graph(client, graph, None).json()["markdown"] == FENCE


@pytest.mark.parametrize("link", ["", "#b-a1b2", "b-1", "https://a.example", 'b-a1b2" _blank'])
def test_a_link_that_is_not_a_block_is_refused(client: TestClient, link: str) -> None:
    graph = graph_of([{**box("n1"), "link": link}])

    assert reason_of(draw(client, graph)) == reason_of(format_graph(client, graph, None)) == "bad_link"


# --- 들여쓴 울타리(네 칸 이상) --------------------------------------------------------------------

BODY = 'flowchart TD\n    a["가"]\n    subgraph x\n    b["나"]\n    a --> b'


@pytest.mark.parametrize(
    "pad",
    ["", "  ", "    ", "     ", " " * 9, "\t", "\t\t", "    > ", "> ", "      > > "],
    ids=["0", "2", "4", "5", "9", "tab", "two-tabs", "quote-in-4", "quote", "nested-quote"],
)
@pytest.mark.parametrize("lead_lines", [(), ("{#b-abcd}",), ("표지",)], ids=["bare", "marker", "text"])
def test_indented_fences_are_read_and_written_back_with_their_indent(client: TestClient, pad: str, lead_lines: tuple[str, ...]) -> None:
    rows = [*lead_lines, "```mermaid", *BODY.split("\n"), "```"]
    markdown = "\n".join(pad + row for row in rows)

    parsed = parse(client, markdown)

    assert parsed.status_code == 200, (pad, parsed.text)
    graph = parsed.json()["graph"]
    assert [b["id"] for b in graph["boxes"]] == ["a", "b"]
    syntax = [i["line"] for i in parsed.json()["issues"] if i["code"] == "flowchart_syntax"]
    assert syntax == [len(lead_lines) + 3]  # the subgraph line of the markdown that was sent
    graph["boxes"][1]["text"] = "다"
    written = format_graph(client, graph, markdown)
    assert written.status_code == 200, (pad, written.text)
    out_rows = written.json()["markdown"].split("\n")
    assert all(row.startswith(pad) for row in out_rows if row), (pad, out_rows)
    assert out_rows[: len(lead_lines)] == [pad + row for row in lead_lines]  # head lines are untouched
    assert out_rows[len(lead_lines)] == pad + "```mermaid" and out_rows[-1] == pad + "```"
    again = parse(client, written.json()["markdown"]).json()["graph"]
    assert [b["text"] for b in again["boxes"]] == ["가", "다"]


def test_an_indented_block_that_is_not_a_flowchart_is_still_refused(client: TestClient) -> None:
    for markdown in ("    plain indented code", "    ```python\n    x\n    ```", "    " + FENCE.replace("\n", "\n    ") + "\n\n" + FENCE):
        assert parse(client, markdown).json()["detail"]["code"] == "not_a_flowchart"


# --- parse가 돌려준 그래프는 늘 draw · format을 지난다 ------------------------------------------------


def _call(function: Any, *args: Any) -> Any:  # noqa: ANN401
    from fastapi import HTTPException

    try:
        return function(*args)
    except HTTPException as error:
        return error


WILD_LINES = [
    "%% grid a:1,1, b:2,1",
    "%% grid a:1,1 b: 2,1",
    "%% grid 배치는 나중에",
    "%% grid a:1000,1 b:2,1",
    "%% grid a:0,0 b:1,0",
    "%% grid a:1,1 b:100,1",
    "%% grid a:1,1 a:2,1",
    "%% grid a:1,1 b:1,1",
    "%%{init: {}}%%",
    "%%{ not closed",
    "%% " + "가" * 600,
    "%% 메모" + chr(0x2028) + "둘",
    "%% grid-x",
    "%%gridx",
    "%%",
    "   %% 들여쓴 메모",
    'a["가"]',
    'b{"나 #3; < <b>"}',
    'c(["다"])',
    "a --> b",
    'b -->|"예"| c',
    "b --> b",
    "c --> a --> b",
    "a & b --> c & d",
    "d -- 글 --> a",
    "x[[겹]] --> y",
    "subgraph s",
    "end",
    "end-1[x]",
    "a-->b-->c-->a",
    'a["' + "큰따옴표 " * 80 + '"]',
    'z["#quot;#quot;#quot;' + "#quot;" * 90 + '"]',
]


def test_whatever_parse_reads_goes_through_draw_and_format_and_back() -> None:
    import random

    rng = random.Random(7)
    checked = 0
    for round_number in range(250):
        lines = [rng.choice(["flowchart TD", "flowchart LR", "graph TB", "flowchart RL"])]
        lines += [rng.choice(WILD_LINES) for _ in range(rng.randint(1, 14))]
        if round_number % 25 == 0:  # comments over the count limit
            lines += [f"%% 메모 {k}" for k in range(rng.randint(45, 70))]
        markdown = "```mermaid\n" + "\n".join(lines) + "\n```"
        parsed = _call(_build_parse_out, markdown)
        assert not isinstance(parsed, Exception), (markdown, parsed)
        if any(issue.code == "flowchart_too_big" for issue in parsed.issues):
            continue  # the window must not apply this graph (contract) — nothing else is promised
        graph = parsed.graph.model_dump()
        checked += 1
        drawn = _call(_build_draw_out, FlowGraphModel.model_validate(graph))
        written = _call(_build_format_out, FlowGraphModel.model_validate(graph), markdown)
        assert not isinstance(drawn, Exception), (markdown, getattr(drawn, "detail", drawn))
        assert not isinstance(written, Exception), (markdown, getattr(written, "detail", written))
        again = _build_parse_out(written.markdown)
        assert again.graph == parsed.graph, markdown
    assert checked > 150


def test_a_text_that_would_be_written_over_the_limit_is_too_big_when_read() -> None:
    boxes = "\n".join(f'n{k}["' + "가" * 300 + '"]' for k in range(60))
    arrows = "\n".join(f"n{k}-->n{k + 1}" for k in range(59)) + "\n" + "\n".join("n0-->n1" for _ in range(60))
    source = f"flowchart TD\n{boxes}\n{arrows}"
    assert len(source) < 20_000  # readable as it stands

    out = _build_parse_out("```mermaid\n" + source + "\n```")

    assert "flowchart_too_big" in [issue.code for issue in out.issues] and out.graph.boxes == [] and out.drawing is None


def test_the_worst_escaped_label_is_written_and_read_back(client: TestClient) -> None:
    text = '"' * MAX_LABEL_CHARS
    graph = graph_of([box("a", text=text), box("b", text="<" * MAX_LABEL_CHARS), box("c", text="#amp;&" * 80)], [arrow("a", "b", '"' * MAX_LABEL_CHARS)])

    markdown = format_graph(client, graph, None).json()["markdown"]

    again = read_graph(client, markdown)
    assert [b["text"] for b in again["boxes"]] == [b["text"] for b in graph["boxes"]] and again["arrows"][0]["text"] == '"' * MAX_LABEL_CHARS


def test_format_refuses_a_graph_that_would_be_written_over_the_limit(client: TestClient) -> None:
    graph = graph_of([box(f"n{k}", text='"' * MAX_LABEL_CHARS) for k in range(MAX_BOXES)])  # every quote is written as six characters

    assert reason_of(format_graph(client, graph, None)) == "too_big"


def test_a_graph_over_the_comment_limits_is_dropped_with_an_issue_when_read() -> None:
    lines = [f"%% 메모 {k}" for k in range(501)]
    out = _build_parse_out("```mermaid\nflowchart TD\n" + "\n".join(lines) + '\na["가"]\n```')

    assert len(out.graph.comments) == 50
    assert [i.code for i in out.issues].count("flowchart_syntax") == 451


# --- 그리기를 미룬다 · 예산 --------------------------------------------------------------------------


def _forbid_drawing(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(chart: object) -> None:
        raise AssertionError("drawing must wait until the tree is built")

    monkeypatch.setattr(view_module, "draw_flowchart", refuse)
    view_module.clear_flowchart_caches()


def test_saving_does_not_wait_for_drawing(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.dialect import parse_document
    from app.documents.service import _mark_blocks

    _forbid_drawing(monkeypatch)
    source = "# 제목\n\n" + FENCE + "\n"

    parse_document(source)
    parsed, _, final = _mark_blocks(source)

    assert any(block.kind == "fence" for block in parsed.blocks) and "{#b-" in final


def test_parse_counts_fences_before_drawing(monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_drawing(monkeypatch)

    refused = _call(_build_parse_out, FENCE + "\n\n" + FENCE)

    assert getattr(refused, "detail", {}).get("code") == "not_a_flowchart"


def test_a_route_search_over_its_budget_is_a_422_and_an_issue(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    import app.dialect.flowchart.routes as routes

    monkeypatch.setattr(routes, "ROUTE_POP_BUDGET", 5)
    view_module.clear_flowchart_caches()
    graph = graph_of([box("a", row=1, col=1), box("b", row=5, col=5)], [arrow("a", "b")])

    assert reason_of(draw(client, graph)) == "too_big"
    body = parse(client, FENCE).json()
    assert body["drawing"] is None
    assert [(i["code"], i["severity"], i["line"]) for i in body["issues"] if i["code"] == "flowchart_too_big"] == [("flowchart_too_big", "block", 0)]
    view_module.clear_flowchart_caches()
