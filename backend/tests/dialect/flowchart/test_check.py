"""그래프 쪽 검사 — 글 없는 상자 · 이어지지 않은 상자 · 판단 갈래 · 한도."""

from app.dialect.flowchart.check import check_flowchart, name_box
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_FLOWCHART_CHARS, Arrow, Box, Flowchart
from tests.dialect.flowchart.mermaid_samples import CASES


def read(source: str) -> Flowchart:
    chart, issues = read_flowchart(source)
    assert chart is not None and issues == []
    return chart


def by_code(issues):
    result: dict[str, list] = {}
    for issue in issues:
        result.setdefault(issue.code, []).append(issue)
    return result


def test_clean_flowcharts_have_no_issues() -> None:
    for name in ("1-line6", "2-branch-merge", "3-loop-back", "4-three-decisions", "5-long-korean", "6-25-boxes", "9-manual"):
        assert check_flowchart(read(CASES[name])) == [], name


def test_empty_boxes_are_counted_once() -> None:
    chart = read('flowchart TD\n    A["시작"] --> B[" "]\n    B --> C[" "]\n    C --> D["끝"]')
    issues = by_code(check_flowchart(chart))
    assert list(issues) == ["flowchart_box_empty"]
    [issue] = issues["flowchart_box_empty"]
    assert (issue.severity, issue.args, issue.line) == ("warn", {"count": 2, "id": "B"}, 1)


def test_unlinked_boxes() -> None:
    chart = read('flowchart TD\n    A["시작"] --> B["끝"]\n    C["외톨이 상자"]\n    D')
    issues = by_code(check_flowchart(chart))["flowchart_unlinked"]
    assert [(i.severity, i.args["box"], i.args["id"], i.line) for i in issues] == [("warn", "외톨이 상자", "C", 2), ("warn", "D", "D", 3)]


def test_one_box_alone_is_not_unlinked() -> None:
    assert check_flowchart(read('flowchart TD\n    A["혼자"]')) == []


def test_self_arrow_does_not_link() -> None:
    chart = read('flowchart TD\n    A["가"] --> B["나"]\n    C["다"] --> C')
    assert [i.args["box"] for i in check_flowchart(chart)] == ["다"]


def test_decision_branches() -> None:
    chart = read(
        'flowchart TD\n    A{"하나뿐"}\n    B{"글 없는 갈래"}\n    C{"제대로"}\n    X["x"]\n'
        '    A --> X\n    B --> X\n    B --> A\n    C -->|"예"| X\n    C -->|"아니오"| A'
    )
    issues = by_code(check_flowchart(chart))["flowchart_branch"]
    assert [(i.severity, i.args["box"]) for i in issues] == [("warn", "하나뿐"), ("warn", "글 없는 갈래")]


def test_decision_without_any_arrow_out() -> None:
    chart = read('flowchart TD\n    A["가"] --> B{"끝에 선 판단"}')
    assert [i.code for i in check_flowchart(chart)] == ["flowchart_branch"]


def test_too_big_by_boxes_arrows_and_chars() -> None:
    boxes = tuple(Box(f"n{k}", "process", "x") for k in range(MAX_BOXES + 1))
    ring = tuple(Arrow(f"n{k}", f"n{(k + 1) % len(boxes)}") for k in range(len(boxes)))
    [big] = by_code(check_flowchart(Flowchart("TD", boxes, ring)))["flowchart_too_big"]
    assert (big.severity, big.args) == ("block", {"boxes": MAX_BOXES + 1, "arrows": MAX_BOXES + 1})

    two = (Box("a", "process", "가"), Box("b", "process", "나"))
    many = tuple(Arrow("a", "b") for _ in range(MAX_ARROWS + 1))
    assert by_code(check_flowchart(Flowchart("TD", two, many)))["flowchart_too_big"][0].args == {"boxes": 2, "arrows": MAX_ARROWS + 1}

    small = Flowchart("TD", two, (Arrow("a", "b"),))
    assert check_flowchart(small, MAX_FLOWCHART_CHARS) == []
    assert [i.code for i in check_flowchart(small, MAX_FLOWCHART_CHARS + 1)] == ["flowchart_too_big"]
    at_limit = Flowchart("TD", tuple(Box(f"n{k}", "process", "x") for k in range(MAX_BOXES)), tuple(Arrow(f"n{k}", f"n{k + 1}") for k in range(MAX_BOXES - 1)))
    assert check_flowchart(at_limit) == []  # 한도 그대로는 된다


def test_box_names_are_short() -> None:
    assert name_box(Box("n1", "process", "")) == "n1"
    assert name_box(Box("n1", "process", "첫 줄\n둘째 줄")) == "첫 줄 둘째 줄"  # 첫 줄만 보이면 뺀 것이 있는지 모른다 — 고침이 지울 글도 이 이름으로 보인다
    long = name_box(Box("n1", "process", "가" * 100))
    assert len(long) <= 30
    assert long.endswith("…")
