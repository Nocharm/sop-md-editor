"""두 흐름도 견주기 — 다른 언어의 모양에 맞추기(짝 고침)와 판 비교 표시."""

from app.dialect.flowchart.change import FlowchartDiff, align_flowchart, diff_flowchart, list_arrow_keys
from app.dialect.flowchart.mermaid import format_flowchart, read_flowchart
from app.dialect.flowchart.types import Arrow, Box, Flowchart

KO = """flowchart TD
    %% 한국어 설명
    %% grid A:1,1 B:2,1 D:2,2 C:3,1
    A(["시작"])
    B{"적합?"}
    D["재혼합 (5분)"]
    C["배출"]
    A --> B
    B -->|"예"| C
    B -->|"아니오"| D
    D --> B
"""
EN = """flowchart TD
    A(["Start"])
    B{"Pass?"}
    C["Discharge"]
    A --> B
    B -->|"Yes"| C
"""


def read(source: str) -> Flowchart:
    chart, issues = read_flowchart(source)
    assert chart is not None and issues == []
    return chart


def test_align_takes_other_shape_and_keeps_my_text() -> None:
    aligned = align_flowchart(read(EN), read(KO))
    assert [(b.id, b.kind) for b in aligned.boxes] == [(b.id, b.kind) for b in read(KO).boxes]
    assert dict(aligned.cells) == {"A": (1, 1), "B": (2, 1), "D": (2, 2), "C": (3, 1)}  # 자리도 다른 쪽
    texts = {b.id: b.text for b in aligned.boxes}
    assert texts == {"A": "Start", "B": "Pass?", "D": "재혼합 (5분)", "C": "Discharge"}  # 이쪽에 없던 상자만 다른 쪽 글
    labels = {(a.source, a.target): a.text for a in aligned.arrows}
    assert labels[("B", "C")] == "Yes"
    assert labels[("B", "D")] == "아니오"  # 이쪽에 없던 화살표는 다른 쪽 글
    assert aligned.comments == read(EN).comments == ()  # %% 줄은 이쪽 것


def test_align_keeps_my_comments_and_is_idempotent() -> None:
    mine = read(KO.replace("한국어 설명", "내 주석"))
    other = read(EN)
    aligned = align_flowchart(mine, other)
    assert aligned.comments == ("%% 내 주석",)
    assert align_flowchart(aligned, other) == aligned
    assert format_flowchart(read(format_flowchart(aligned))) == format_flowchart(aligned)


def test_align_with_same_shape_changes_nothing() -> None:
    chart = read(KO)
    assert align_flowchart(chart, chart) == Flowchart(chart.direction, chart.boxes, chart.arrows, chart.cells, chart.comments)


def test_align_direction_and_kind_follow_other() -> None:
    mine = Flowchart("LR", (Box("a", "process", "가"), Box("b", "process", "나")), (Arrow("a", "b"),))
    other = Flowchart("TD", (Box("a", "decision", "x"), Box("b", "process", "y")), (Arrow("a", "b", "예"),))
    aligned = align_flowchart(mine, other)
    assert aligned.direction == "TD"
    assert [(b.kind, b.text) for b in aligned.boxes] == [("decision", "가"), ("process", "나")]
    assert aligned.arrows[0].text == "예"  # 이쪽에 글이 없으면 다른 쪽 글


def test_my_arrow_text_wins_over_other_text() -> None:
    mine = Flowchart("TD", (Box("a", "process", "가"), Box("b", "process", "나")), (Arrow("a", "b", "그렇다"),))
    other = Flowchart("TD", (Box("a", "process", "x"), Box("b", "process", "y")), (Arrow("a", "b", "Yes"),))
    assert align_flowchart(mine, other).arrows[0].text == "그렇다"


def test_arrow_keys_tell_apart_arrows_between_the_same_two() -> None:
    arrows = [Arrow("a", "b", "하나"), Arrow("a", "b", "둘"), Arrow("b", "a")]
    assert list_arrow_keys(arrows) == [("a", "b", 0), ("a", "b", 1), ("b", "a", 0)]
    mine = Flowchart("TD", (Box("a", "process", "가"), Box("b", "process", "나")), tuple(arrows))
    other = Flowchart("TD", (Box("a", "process", "A"), Box("b", "process", "B")), (Arrow("a", "b", "one"), Arrow("a", "b", "two"), Arrow("b", "a")))
    assert [a.text for a in align_flowchart(mine, other).arrows] == ["하나", "둘", ""]


# --- 판 비교 -----------------------------------------------------------------------------------


def test_diff_marks_added_removed_and_changed() -> None:
    old = read('flowchart TD\n  A["시작"] --> B["확인"]\n  B --> C["끝"]\n  B -->|"예"| C')
    new = read('flowchart TD\n  A["시작"] --> B["확인함"]\n  B --> D["새 상자"]\n  B -->|"맞음"| C["끝"]')
    on_new = diff_flowchart(new, old)
    assert on_new == FlowchartDiff(only=frozenset({"D"}), changed=frozenset({"B"}), only_arrows=frozenset({1}), changed_arrows=frozenset({2}))
    on_old = diff_flowchart(old, new)
    assert on_old.only == frozenset()  # 옛 그림에서 지운 상자는 없다
    assert on_old.changed == frozenset({"B"})
    # 같은 둘 사이 화살표는 차례로 짝지어 견준다 — 옛 B → C 첫째는 글이 바뀌었고 둘째는 새 그림에 없다
    assert on_old.only_arrows == frozenset({2})
    assert on_old.changed_arrows == frozenset({1})


def test_diff_kind_change_counts_as_changed() -> None:
    old = Flowchart("TD", (Box("a", "process", "가"),), ())
    new = Flowchart("TD", (Box("a", "decision", "가"),), ())
    assert diff_flowchart(new, old).changed == frozenset({"a"})


def test_layout_only_difference_marks_nothing() -> None:
    plain = read(EN)
    moved = Flowchart("LR", plain.boxes, plain.arrows, {"A": (1, 1), "B": (1, 2), "C": (1, 3)})
    empty = FlowchartDiff(frozenset(), frozenset(), frozenset(), frozenset())
    assert diff_flowchart(moved, plain) == empty
    assert diff_flowchart(plain, moved) == empty
    assert diff_flowchart(plain, plain) == empty
