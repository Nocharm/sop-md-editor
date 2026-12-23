"""두 흐름도 견주기 — 다른 언어의 모양에 맞추기(짝 고침)와 판 비교 표시."""

import pytest

from app.dialect.flowchart.change import FlowchartDiff, align_flowchart, diff_flowchart, get_written_text, index_arrows, list_arrow_keys, list_lost_texts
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


def test_an_id_shown_as_the_text_is_a_text_unless_it_is_a_placeholder() -> None:
    """상자 줄만 지우면 id가 글로 찍힌다("n4") — 그것은 빈 글이다. id를 그대로 글로 쓴 흐름도("Weigh --> Dry")의 글은 맞는 글이라 지우지 않는다."""
    written = {box.id: get_written_text(box) for box in read('flowchart TD\n n4 --> A["A"] --> b2 --> Weigh --> QA["QA"] --> n5["N5"] --> x["&nbsp;"] --> y[" "]').boxes}
    assert written == {"n4": "", "A": "", "b2": "", "Weigh": "Weigh", "QA": "QA", "n5": "N5", "x": "", "y": ""}

    mine, other = read("flowchart TD\n  Weigh --> Dry\n  Dry --> n3"), read('flowchart TD\n  Weigh["칭량"] --> Dry["건조"]\n  Dry --> n3["포장"]')
    assert [box.text for box in align_flowchart(mine, other).boxes] == ["Weigh", "Dry", "포장"]
    assert [part.text for part in list_lost_texts(mine, read('flowchart TD\n  Weigh["칭량"]'))] == ["Dry"]  # n3은 id뿐이라 지워질 글이 없다


@pytest.mark.parametrize(
    ("mine", "other", "texts", "lost"),
    [
        pytest.param('n0["Start"] --> n1["Mix"] --> n3["Sign"] --> n2["Date"]', 'n0["시작"] --> n1["혼합"] --> n2["서명"] --> n3["날짜"]', ["Start", "Mix", "서명", "날짜"], ["Sign", "Date"], id="added on both sides in another order"),
        pytest.param('a["A1"] --> b["Check"] --> c["C1"]', 'a["가"] --> b{"맞나?"} --> c["다"]', ["A1", "Check", "C1"], [], id="only the kind of one box changed"),
        pytest.param('a["A1"] --> n8["Sign"] --> n9{"Pass?"} --> c["C1"]', 'a["가"] --> n8{"적합?"} --> n9["서명"] --> c["다"]', ["A1", "적합?", "서명", "C1"], ["Sign", "Pass?"], id="two numbers crossed in one place"),
        # 자리가 다른 두 상자에 같은 번호 — 바로 곁의 b도 이웃이 모두 바뀌어 함께 묻는다(누가 옮겨 간 것인지는 규칙으로 못 가린다)
        pytest.param('s["S1"] --> a["A1"] --> n9["Label"] --> b["B1"] --> c["C1"] --> e["E1"]', 's["시"] --> a["가"] --> b["나"] --> n9["서명"] --> c["다"] --> e["마"]', ["S1", "A1", "나", "서명", "C1", "E1"], ["Label", "B1"], id="one number for two boxes"),
        pytest.param('a["A1"] --> b["B1"] --> c["C1"]', 'a["가"] --> x["새"] --> b["나"] --> y["새"] --> c["다"]', ["A1", "새", "B1", "새", "C1"], [], id="boxes put in on every side"),
        pytest.param('a["A1"]\n b["B1"] --> c["C1"]', 'a["가"] --> b["나"] --> c["다"]', ["A1", "B1", "C1"], [], id="nothing to compare for a box without arrows"),
    ],
)
def test_a_text_goes_only_to_a_box_that_can_be_the_same(mine: str, other: str, texts: list[str], lost: list[str]) -> None:
    """두 언어에서 상자를 따로 더하면 같은 번호가 다른 상자에 붙는다 — id만 믿고 물려주면 "Mix → Sign → Date"가 "Mix → Date → Sign"이 된다."""
    ours, theirs = read("flowchart TD\n  " + mine), read("flowchart TD\n  " + other)

    assert [box.text for box in align_flowchart(ours, theirs).boxes] == texts
    assert [part.text for part in list_lost_texts(ours, theirs)] == lost


def test_a_text_that_comes_back_from_the_other_side_is_not_lost() -> None:
    """번역하기 전의 사본 — 글이 같으니 지워지는 것이 없다. 묻지 않는다."""
    mine = read('flowchart TD\n  s{"적합?"} -->|"예"| q4["격리"]\n  s -->|"아니오"| u["끝"]')
    other = read('flowchart TD\n  s{"적합?"} -->|"예"| n4["격리"]\n  s -->|"아니오"| n4')
    assert [part.text for part in list_lost_texts(mine, other)] == ["끝"]


YES_NO = 's{"Pass?"} -->|"Yes"| t["End"]\n  s -->|"No"| u["Quarantine"] --> t'


@pytest.mark.parametrize(
    ("mine", "other", "labels", "lost"),
    [
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| x["서명"] --> t["끝"]\n  s -->|"아니오"| u["격리"] --> t', {"s>x": "Yes", "s>u": "No"}, [], id="a box put on the arrow"),
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| x["서명"] --> y["날짜"] --> t["끝"]\n  s -->|"아니오"| u["격리"] --> t', {"s>x": "Yes", "s>u": "No"}, [], id="two boxes put on it"),
        pytest.param('s{"Pass?"} -->|"Yes"| x["Sign"] --> t["End"]\n  s -->|"No"| u["Quarantine"]', 's{"적합?"} -->|"예"| t["끝"]\n  s -->|"아니오"| u["격리"]', {"s>t": "Yes", "s>u": "No"}, ["Sign"], id="a box taken out"),
        # 아래는 이쪽 답 하나가 갈 곳을 잃은 것 — 양 끝이 그대로인 답("Yes → 끝")까지 모두 다른 쪽 글로 둔다. 처음에는 그 답을 남겼는데, 갈래가 다시 짜이면 양 끝이 같아도
        # 같은 답이 아니다(맨 아래 것은 "Yes"가 "아니오"의 자리에 붙었다). 다시 번역할 답이 느는 것보다 예 · 아니오가 뒤바뀌는 것이 위험하다.
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| t["끝"]\n  s -->|"보류"| v["보류함"] --> t', {"s>t": "예", "s>v": "보류"}, ["Quarantine", "Yes", "No"], id="another branch instead"),
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| t["끝"]\n  u["격리"] --> t\n  s -->|"아니오"| s', {"s>t": "예", "s>s": "아니오"}, ["Yes", "No"], id="the arrow goes to another box"),
        pytest.param(YES_NO, 's{"적합?"} -->|"검토"| x{"다시?"} --> t["끝"]\n  x --> u["격리"] --> t', {"s>x": "검토"}, ["Yes", "No"], id="two answers for one arrow"),
        pytest.param(YES_NO, 's{"적합?"} --> x["서명"] -->|"예"| t["끝"]\n  s -->|"아니오"| u["격리"] --> t', {"s>x": "", "x>t": "예", "s>u": "아니오"}, ["Yes", "No"], id="the answer moved to the second half"),
        pytest.param(YES_NO, 's{"적합?"} -->|"보류"| t["끝"]\n  s -->|"예"| t\n  s -->|"아니오"| u["격리"] --> t', {"s>t": "보류", "s>t#2": "예", "s>u": "아니오"}, ["Yes", "No"], id="a second arrow between the same two"),
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| x["서명"] --> t["끝"]\n  s -->|"아니오"| t', {"s>x": "예", "s>t": "아니오"}, ["Quarantine", "Yes", "No"], id="the other answer now ends where yes did"),
        # 이쪽 답은 모두 갈 곳이 있지만 "Yes"의 갈 곳이 둘이다 — 양 끝만 보면 새 답 "보류"에 붙는다. 새 갈래가 끝으로 다시 모인 것(보류 → 보류함 → 끝)과 모양이 같아 그때도 묻는다
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| x["서명"] --> t["끝"]\n  s -->|"보류"| t\n  s -->|"아니오"| u["격리"] --> t', {"s>x": "예", "s>t": "보류", "s>u": "아니오"}, ["Yes", "No"], id="a new answer goes where yes did"),
        pytest.param(YES_NO, 's{"적합?"} -->|"예"| t["끝"]\n  s -->|"보류"| v["보류함"]\n  s -->|"아니오"| u["격리"] --> t', {"s>t": "Yes", "s>v": "보류", "s>u": "No"}, [], id="a new answer to a place of its own"),
    ],
)
def test_an_answer_follows_its_arrow_over_a_box_put_in_or_taken_out(mine: str, other: str, labels: dict[str, str], lost: list[str]) -> None:
    """상자를 끼우거나 빼면 화살표의 끝만 바뀐다 — 판단의 답은 따라간다. 한 판단의 답이 모두 갈 곳을 찾을 때만이고, 아니면 다른 쪽 글을 두고 사라진 글로 알린다 —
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


LINKED = '    click A href "#b-aaa1"\n    click C href "#b-ccc1"\n'


def test_align_takes_the_other_links_and_keeps_mine_where_the_other_has_none() -> None:
    mine = read(EN + '    click B href "#b-bbb1"\n    click C href "#b-old1"\n')
    aligned = align_flowchart(mine, read(KO + LINKED))

    assert {box.id: box.link for box in aligned.boxes} == {"A": "b-aaa1", "B": "b-bbb1", "D": None, "C": "b-ccc1"}
    assert {box.id: box.text for box in aligned.boxes}["C"] == "Discharge"


def test_a_link_goes_only_to_a_box_that_can_be_the_same() -> None:
    """같은 번호를 다른 상자에 붙인 두 언어 — 글처럼 링크도 물려주지 않는다."""
    mine = read('flowchart TD\n    A["Weigh"]\n    B["Sign"]\n    C["Date"]\n    A --> B\n    B --> C\n    click C href "#b-ccc1"\n')
    other = read('flowchart TD\n    A["칭량"]\n    B["서명"]\n    C["격리"]\n    A --> B\n    A --> C\n')

    assert [box.link for box in align_flowchart(mine, other).boxes] == [None, None, None]


def test_diff_marks_a_box_whose_link_changed() -> None:
    old, new = read(KO), read(KO + LINKED)
    moved = read(KO + LINKED.replace("aaa1", "aaa2"))

    assert diff_flowchart(new, old) == diff_flowchart(old, new) == FlowchartDiff(frozenset(), frozenset({"A", "C"}), frozenset(), frozenset())
    assert diff_flowchart(moved, new).changed == {"A"}
