"""두 흐름도 견주기 — 다른 언어의 모양에 맞추기(짝 고침)와 판 비교 표시."""

import pytest

from app.dialect.flowchart.change import FlowchartDiff, align_flowchart, diff_flowchart, index_arrows, list_arrow_keys, list_lost_texts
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


def test_an_empty_box_here_takes_the_other_text() -> None:
    mine = Flowchart("TD", (Box("a", "process", ""), Box("b", "process", "나")), ())
    other = Flowchart("TD", (Box("a", "process", "x"), Box("b", "process", "")), ())
    assert [box.text for box in align_flowchart(mine, other).boxes] == ["x", "나"]  # 이쪽이 비었으면 다른 쪽 글, 다른 쪽이 비어도 이쪽 글


def test_a_box_that_only_shows_its_id_has_no_text_of_its_own() -> None:
    mine, other = read('flowchart TD\n  a --> b["나"]\n  a --> c'), read('flowchart TD\n  a["x"] --> b["y"]')
    assert [box.text for box in align_flowchart(mine, other).boxes] == ["x", "나"]
    assert list_lost_texts(mine, other) == []  # c는 id뿐이라 지워질 글이 없다


YES_NO = 's{"Pass?"} -->|"Yes"| t["End"]\n  s -->|"No"| u["Quarantine"] --> t'


@pytest.mark.parametrize(
    ("mine", "other", "labels", "lost"),
    [
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| x["서명"] --> t["끝"]\n  s -->|"아니오"| u["격리"] --> t', {"s>x": "Yes", "s>u": "No"}, [], id="a box put on the arrow"),
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| x["서명"] --> y["날짜"] --> t["끝"]\n  s -->|"아니오"| u["격리"] --> t', {"s>x": "Yes", "s>u": "No"}, [], id="two boxes put on it"),
        pytest.param('s{"Pass?"} -->|"Yes"| x["Sign"] --> t["End"]\n  s -->|"No"| u["Quarantine"]', 's{"적합?"} -->|"예"| t["끝"]\n  s -->|"아니오"| u["격리"]', {"s>t": "Yes", "s>u": "No"}, ["Sign"], id="a box taken out"),
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| t["끝"]\n  s -->|"보류"| v["보류함"] --> t', {"s>t": "Yes", "s>v": "보류"}, ["Quarantine", "No"], id="another branch instead"),
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| t["끝"] --> u["격리"]\n  s -->|"아니오"| s', {"s>t": "Yes", "s>s": "아니오"}, ["No"], id="the arrow goes to another box"),
        pytest.param(YES_NO, 's{"적합?"} -->|"검토"| x{"다시?"} --> t["끝"]\n  x --> u["격리"] --> t', {"s>x": "검토"}, ["Yes", "No"], id="two answers for one arrow"),
        pytest.param(YES_NO, 's{"적합?"} --> x["서명"] -->|"예"| t["끝"]\n  s -->|"아니오"| u["격리"] --> t', {"s>x": "", "x>t": "예", "s>u": "No"}, ["Yes"], id="the answer moved to the second half"),
        pytest.param(YES_NO, 's{"적합?"} -->|"보류"| t["끝"]\n  s -->|"예"| t\n  s -->|"아니오"| u["격리"] --> t', {"s>t": "보류", "s>t#2": "예", "s>u": "No"}, ["Yes"], id="a second arrow between the same two"),
    ],
)
def test_an_answer_follows_its_arrow_over_a_box_put_in_or_taken_out(mine: str, other: str, labels: dict[str, str], lost: list[str]) -> None:
    """상자를 끼우거나 빼면 화살표의 끝만 바뀐다 — 판단의 답은 따라간다. 하나로 정해지지 않거나 뜻이 바뀌었을 수 있으면 다른 쪽 글을 두고 사라진 글로 알린다 —
    잘못 이으면 "예"와 "아니오"가 소리 없이 뒤바뀐다."""
    ours, theirs = read("flowchart TD\n  " + mine), read("flowchart TD\n  " + other)

    aligned = align_flowchart(ours, theirs)

    found = {f"{source}>{target}" + (f"#{nth + 1}" if nth else ""): arrow.text for (source, target, nth), arrow in index_arrows(aligned).items()}
    assert labels.items() <= found.items()
    assert [part.text for part in list_lost_texts(ours, theirs)] == lost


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


def test_diff_pairs_parallel_arrows_by_equal_text_first() -> None:
    yes_no = read('flowchart TD\n  A --> B\n  A -->|"예"| B\n  A -->|"아니오"| B')
    no_yes = read('flowchart TD\n  A --> B\n  A -->|"아니오"| B\n  A -->|"예"| B')
    without_yes = read('flowchart TD\n  A --> B\n  A -->|"아니오"| B')
    empty = FlowchartDiff(frozenset(), frozenset(), frozenset(), frozenset())

    assert diff_flowchart(yes_no, no_yes) == empty
    assert diff_flowchart(yes_no, without_yes).only_arrows == frozenset({1})  # 차례로 짝지었다면 "예"가 바뀐 것으로 · "아니오"가 지워진 것으로 보인다
    assert diff_flowchart(yes_no, without_yes).changed_arrows == frozenset()
