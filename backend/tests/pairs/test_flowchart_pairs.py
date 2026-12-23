"""Flowchart pair tests (D49) — the shape by box id and arrow, one fix that takes the other shape and keeps the text here, what the fix would delete, and
the text checks box by box (numbers, units, same text, wrong language)."""

import random
from collections import Counter
from dataclasses import replace
from typing import Any

import pytest

from app.dialect import apply_edits, build_doc_tree, parse_document, to_utf16_edits
from app.dialect.flowchart import view as view_module
from app.dialect.flowchart.fence import format_flowchart_block
from app.dialect.flowchart.types import MAX_LABEL_CHARS, Arrow, Box, Flowchart
from app.dialect.flowchart.view import read_flowchart_text
from app.pairs import PairSide, build_pair_side, check_pairs
from tests.dialect.flowchart import count_calls
from tests.dialect.flowchart.random_charts import make_random, make_structured, scatter_cells
from tests.documents import apply_utf16_edits
from tests.pairs import FRONT_EN, list_found, make_side
from tests.synthetic import build_flowchart

FENCE_LINE = 10  # 머리(0~8) 다음의 표지 줄(9) 아래 — 흐름도의 여는 줄
SHAPE_CODES = {"pair_flowchart_boxes", "pair_flowchart_arrows", "pair_flowchart_links", "pair_flowchart_layout"}
KO = """flowchart TD
    n1(["시작"])
    n2["원료를 30분 섞는다"]
    n3{"적합한가?"}
    n4["격리"]
    n5(["끝"])
    n1 --> n2
    n2 --> n3
    n3 -->|"예"| n5
    n3 -->|"아니오"| n4"""
EN = """flowchart TD
    n1(["Start"])
    n2["Mix the material for 30 min"]
    n3{"Pass?"}
    n4["Quarantine"]
    n5(["End"])
    n1 --> n2
    n2 --> n3
    n3 -->|"Yes"| n5
    n3 -->|"No"| n4"""


def wrap(content: str, block_id: str = "b-flow") -> str:
    return f"{{#{block_id}}}\n```mermaid\n{content}\n```\n"


def make_sides(ko: str, en: str) -> tuple[PairSide, PairSide]:
    """울타리 안 글 둘 → (한국어 쪽, 영어 쪽)."""
    return make_side("ko", wrap(ko)), make_side("en", wrap(en))


def check_both(ko: str, en: str) -> tuple[list[tuple[str, str, dict[str, Any]]], list[tuple[str, str, dict[str, Any]]]]:
    """(한국어 쪽에서 본 것, 영어 쪽에서 본 것) — 코드 · 무게 · 값."""
    ours, theirs = make_sides(ko, en)
    return list_found(check_pairs(ours, theirs)), list_found(check_pairs(theirs, ours))


def list_codes(ko: str, en: str) -> tuple[list[str], list[str]]:
    from_ko, from_en = check_both(ko, en)
    return [code for code, _, _ in from_ko], [code for code, _, _ in from_en]


def fix_shape(side: PairSide, other: PairSide) -> PairSide:
    """모양 이슈 하나의 고침을 얹고 다시 해석한 쪽."""
    [issue] = [issue for issue in check_pairs(side, other) if issue.code in SHAPE_CODES]
    assert len(issue.fix) == 1
    return build_pair_side(side.lang, apply_edits(side.parsed.source, issue.fix), steps="clause")


def read_chart(side: PairSide) -> Flowchart:
    [node] = [node for node in _iter_nodes(side.tree["blocks"]) if node["t"] == "flowchart"]
    chart = read_flowchart_text(node["v"]).chart
    assert chart is not None
    return chart


def _iter_nodes(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in blocks:
        found.append(node)
        for inner in (node.get("blocks", []), *(item["blocks"] for item in node.get("items", []))):
            found.extend(_iter_nodes(inner))
    return found


def test_a_faithful_translation_is_quiet() -> None:
    assert check_both(KO, EN) == ([], [])
    assert check_both(KO.replace("예", "네"), EN) == ([], [])  # 화살표 글만 다르다 — 글은 언어마다 다르니 모양이 아니다


def test_an_untouched_copy_says_so_once() -> None:
    """사본 직후(D23) — 상자마다 늘어놓지 않고 문단처럼 "글이 같음" 하나."""
    assert check_both(KO, KO) == ([("pair_same_text", "warn", {})], [("pair_same_text", "warn", {})])


# --- 모양 -------------------------------------------------------------------------------------------------


def test_a_box_more_blocks_on_both_sides() -> None:
    ko = KO.replace('    n5(["끝"])', '    n5(["끝"])\n    n6["재시험"]') + "\n    n4 --> n6"

    from_ko, from_en = check_both(ko, EN)

    assert from_en == [("pair_flowchart_boxes", "block", {"mine": "—", "other": "[재시험]", "lost": ""})]
    assert from_ko == [("pair_flowchart_boxes", "block", {"mine": "[재시험]", "other": "—", "lost": "[재시험]"})]  # 이쪽 고침은 방금 그린 상자를 지운다 — 묻게 한다


def test_the_kind_of_a_box_is_part_of_the_shape() -> None:
    """종류만 바꾼 상자는 이웃이 그대로라 같은 상자다 — 글을 지키고 묻지 않는다."""
    from_ko, from_en = check_both(KO, EN.replace('["Quarantine"]', '(["Quarantine"])'))

    assert from_en == [("pair_flowchart_boxes", "block", {"mine": "([Quarantine])", "other": "[격리]", "lost": ""})]
    assert from_ko == [("pair_flowchart_boxes", "block", {"mine": "[격리]", "other": "([Quarantine])", "lost": ""})]


def test_steps_added_on_both_sides_in_another_order_are_asked_about() -> None:
    """저마다 두 상자를 더해 번호가 엇갈렸다 — id로만 맞추면 "Mix → Sign → Date"가 "Mix → Date → Sign"이 되고 아무 검사도 모른다."""
    ko = 'flowchart TD\n    n1(["시작"]) --> n2["혼합"] --> n3["서명"] --> n4["날짜"]'
    en = 'flowchart TD\n    n1(["Start"]) --> n2["Mix"] --> n4["Sign"] --> n3["Date"]'
    ours, theirs = make_sides(ko, en)

    [issue] = check_pairs(theirs, ours)
    fixed = fix_shape(theirs, ours)

    assert (issue.code, issue.args["lost"]) == ("pair_flowchart_arrows", "[Sign], [Date]")
    assert [box.text for box in read_chart(fixed).boxes] == ["Start", "Mix", "서명", "날짜"]
    assert list_found(check_pairs(fixed, ours)) == [("pair_flowchart_text", "warn", {"boxes": "[서명], [날짜]"})]


def test_an_answer_never_moves_to_the_other_arrow() -> None:
    """한국어에서 격리를 지워 "아니오"가 끝으로 가고 "예"에는 서명을 끼웠다 — 영어의 "Yes → End"는 이제 "아니오"의 화살표와 양 끝이 같다."""
    ko = """flowchart TD
    n1(["시작"])
    n2["원료를 30분 섞는다"]
    n3{"적합한가?"}
    n5(["끝"])
    n6["서명"]
    n1 --> n2
    n2 --> n3
    n3 -->|"예"| n6
    n6 --> n5
    n3 -->|"아니오"| n5"""
    ours, theirs = make_sides(ko, EN)

    [issue] = check_pairs(theirs, ours)
    fixed = fix_shape(theirs, ours)

    assert issue.args["lost"] == "[Quarantine], Pass? → End (Yes), Pass? → Quarantine (No)"
    assert [(arrow.target, arrow.text) for arrow in read_chart(fixed).arrows if arrow.source == "n3"] == [("n6", "예"), ("n5", "아니오")]
    assert list_found(check_pairs(fixed, ours)) == [("pair_flowchart_text", "warn", {"boxes": '[서명], "예", "아니오"'})]


def test_an_id_used_as_the_text_is_a_text() -> None:
    """ "Weigh --> Dry"처럼 id를 글로 쓴 흐름도 — 그림에 id가 찍히니 맞는 번역이다. 자리 표시(n4 · A)만 빈 글이고 따옴표로 적은 것도 같다."""
    words = "flowchart TD\n    Weigh --> Dry\n    Dry --> Pack"
    ko = 'flowchart TD\n    Weigh["칭량"] --> Dry["건조"]\n    Dry --> Pack["포장"]'
    assert check_both(ko, words) == ([], [])
    ours, theirs = make_sides(ko.replace("Pack", "QA"), words)
    [issue] = check_pairs(theirs, ours)
    assert dict(issue.args) == {"mine": "Pack [Pack]", "other": "QA [포장]", "lost": "[Pack]"}

    for blank in ("A --> B", 'A["A"] --> B["B"]', 'A[" "] --> B["&nbsp;"]'):
        from_ko, from_en = check_both('flowchart TD\n    A["가"] --> B["나"]', f"flowchart TD\n    {blank}")
        assert from_ko == [] and [(code, args["other"], args["lost"]) for code, _, args in from_en] == [("pair_flowchart_boxes", "[가], [나]", "")]


def test_an_arrow_with_a_blank_text_is_named_by_its_ends() -> None:
    boxes = 'flowchart TD\n    n1["가"]\n    n2["나"]\n    n3["다"]\n    '
    for blank in ('|" "|', '|"&nbsp;"|'):
        assert check_both(f"{boxes}n1 -->{blank} n2", f"{boxes}n1 --> n3")[0][0][2]["mine"] == "가 → 나"  # 빈 괄호가 붙지 않는다


def test_the_question_shows_every_line_of_a_text_and_where_it_was_cut() -> None:
    long = "Weigh the material<br>and write the weight down<br>before the next step"
    ko = 'flowchart TD\n    n1["칭량"]'
    [issue] = [found for found in check_pairs(*reversed(make_sides(ko, f'{ko}\n    n2["Sign<br>and date"]\n    n3["{long}"]'))) if found.code in SHAPE_CODES]

    assert issue.args["lost"] == "[Sign and date], [Weigh the material and write…]"


def test_only_three_names_are_shown_and_the_rest_is_counted() -> None:
    ko = KO + "".join(f'\n    m{n}["상자 {n}"]' for n in range(5))

    [(_, _, args)] = check_both(ko, EN)[1]

    assert args["other"] == "[상자 0], [상자 1], [상자 2] +2"


def test_an_arrow_to_another_box_blocks_and_is_named_by_both_ends() -> None:
    from_ko, from_en = check_both(KO.replace("n3 -->|\"아니오\"| n4", "n3 -->|\"아니오\"| n2"), EN)

    assert from_en == [
        ("pair_flowchart_arrows", "block", {"mine": "Pass? → Quarantine (No)", "other": "적합한가? → 원료를 30분 섞는다 (아니오)", "lost": "Pass? → End (Yes), Pass? → Quarantine (No)"})
    ]  # 갈 곳을 잃은 답이 하나라도 있으면 그 판단의 답은 모두 다시 번역한다
    assert from_ko == [
        ("pair_flowchart_arrows", "block", {"mine": "적합한가? → 원료를 30분 섞는다 (아니오)", "other": "Pass? → Quarantine (No)", "lost": "적합한가? → 끝 (예), 적합한가? → 원료를 30분 섞는다 (아니오)"})
    ]


def test_an_arrow_from_a_box_without_text_is_named_by_its_id() -> None:
    chart = 'flowchart TD\n    n1[" "]\n    n2["나"]'

    [(_, _, args)] = [found for found in check_both(chart + "\n    n1 --> n2", chart)[0] if found[0] == "pair_flowchart_arrows"]

    assert args["mine"] == "n1 → 나"


def test_two_arrows_between_the_same_boxes_are_counted() -> None:
    from_ko, from_en = check_both(KO + "\n    n2 --> n3", EN)

    assert from_en == [("pair_flowchart_arrows", "block", {"mine": "—", "other": "원료를 30분 섞는다 → 적합한가?", "lost": ""})]
    assert [code for code, _, _ in from_ko] == ["pair_flowchart_arrows"]


def test_a_text_missing_here_blocks_only_here() -> None:
    """상자나 화살표는 있는데 글이 없는 쪽 — 짝 없는 블록처럼 빠진 쪽에만. 고침이 다른 언어 글을 들여오고, 그 글은 번역할 것으로 드러난다."""
    ko = KO.replace("n1 --> n2", 'n1 -->|"5분 뒤"| n2')

    from_ko, from_en = check_both(ko, EN)

    assert from_ko == []
    assert from_en == [
        ("pair_flowchart_arrows", "block", {"mine": "Start → Mix the material for 30 min", "other": "시작 → 원료를 30분 섞는다 (5분 뒤)", "lost": ""})
    ]
    ours, theirs = make_sides(ko, EN)
    assert list_found(check_pairs(fix_shape(theirs, ours), ours)) == [("pair_flowchart_text", "warn", {"boxes": '"5분 뒤"'})]

    from_ko, from_en = check_both(KO, EN.replace('"Quarantine"', '" "'))
    assert from_ko == []
    assert from_en == [("pair_flowchart_boxes", "block", {"mine": "n4 [ ]", "other": "[격리]", "lost": ""})]


def test_a_box_whose_line_was_deleted_is_a_missing_text() -> None:
    """원문에서 상자 줄만 지우면 화살표의 id가 상자로 남아 그림에 "n4"가 찍힌다 — 상자 id는 두 쪽이 같아 글이 빠진 것으로 알려야 보인다."""
    ours, theirs = make_sides(KO, EN.replace('    n4["Quarantine"]\n', ""))

    [issue] = check_pairs(theirs, ours)

    assert (issue.code, dict(issue.args)) == ("pair_flowchart_boxes", {"mine": "[n4]", "other": "[격리]", "lost": ""})
    assert check_pairs(ours, theirs) == []
    assert list_found(check_pairs(fix_shape(theirs, ours), ours)) == [("pair_flowchart_text", "warn", {"boxes": "[격리]"})]
    bare = "flowchart TD\n    start --> finish"  # 두 쪽 다 글을 적지 않았으면 보이는 글이 같은 것이다
    assert check_both(bare, bare) == ([("pair_same_text", "warn", {})], [("pair_same_text", "warn", {})])


def test_direction_and_places_are_a_layout_warning() -> None:
    placed = "flowchart TD\n    %% grid n1:1,1 n2:2,1 n3:3,1 n4:4,1 n5:3,2"
    for ko in (KO.replace("TD", "LR"), KO.replace("flowchart TD", placed)):
        assert check_both(ko, EN) == ([("pair_flowchart_layout", "warn", {})], [("pair_flowchart_layout", "warn", {})])
        ours, theirs = make_sides(ko, EN)
        assert check_pairs(fix_shape(theirs, ours), ours) == []


def test_places_are_compared_as_drawn() -> None:
    """자리 줄이 있고 없고가 아니라 놓인 칸 — 옮겼다가 제자리에 둔 흐름도는 같은 그림이고, 줄 차례만 달라도 자동 배치가 갈리면 다른 그림이다."""
    for places in ("n1:1,1 n2:2,1 n3:3,1 n4:3,2 n5:4,1", "n1:2,3 n2:4,3 n3:5,3 n4:5,9 n5:8,3"):  # 빈 행 · 열은 접힌다
        assert check_both(KO.replace("flowchart TD", f"flowchart TD\n    %% grid {places}"), EN) == ([], [])

    swapped = EN.replace('    n3 -->|"Yes"| n5\n    n3 -->|"No"| n4', '    n3 -->|"No"| n4\n    n3 -->|"Yes"| n5')
    assert list_codes(KO, swapped) == (["pair_flowchart_layout"], ["pair_flowchart_layout"])


def test_an_id_changed_by_hand_is_shown_with_the_ids() -> None:
    """다른 것이 id뿐이면 "[Quarantine] ↔ [격리]"는 맞는 번역으로 읽힌다 — 무엇이 다른지 id로 보인다."""
    ours, theirs = make_sides(KO, EN.replace("n4", "q4"))
    [issue] = check_pairs(theirs, ours)
    assert dict(issue.args) == {"mine": "q4 [Quarantine]", "other": "n4 [격리]", "lost": "[Quarantine], Pass? → End (Yes), Pass? → Quarantine (No)"}
    assert [found.code for found in check_pairs(fix_shape(theirs, ours), ours)] == ["pair_flowchart_text"]

    from_ko, _ = check_both(KO, KO.replace("n4", "q4"))  # 번역하기 전의 사본 — 같은 글이 다시 들어오니 지워지는 글이 없다
    assert from_ko[0] == ("pair_flowchart_boxes", "block", {"mine": "n4 [격리]", "other": "q4 [격리]", "lost": ""})

    # 같은 글의 상자 사이라 이름이 같은 화살표도
    twins = 'flowchart TD\n    n1["확인"]\n    n2["확인"]\n    n3["확인"]\n    '
    assert check_both(twins + "n1 --> n2", twins + "n1 --> n3")[0][0][2]["mine"] == "n1 [확인] → n2 [확인]"


def test_an_unreadable_side_rests_the_pair_checks() -> None:
    """한쪽을 다 읽지 못했으면 견줄 것이 없다 — 그쪽 방언 검사(flowchart_syntax · flowchart_empty · flowchart_too_big)가 이미 막는다."""
    more = KO.replace("30분", "45분") + '\n    n6["새 상자"]'
    for broken in (more + "\n    subgraph x\n    end", more + "\n    n6 -.-> n1", "그냥 글", more + "".join(f'\n    m{n}["상자"]' for n in range(60))):
        assert check_both(broken, EN) == ([], []) and check_both(EN, broken) == ([], [])


def test_a_flowchart_against_another_kind_of_block_is_only_a_kind_issue() -> None:
    flow = make_side("ko", wrap(KO))
    for body, kind in (("Mix for 45 minutes. {#b-flow}\n", "para"), ("{#b-flow}\n```text\n45\n```\n", "code")):
        other = make_side("en", body)
        assert list_found(check_pairs(flow, other)) == [("pair_kind", "block", {"mine": "flowchart", "other": kind})]
        assert list_found(check_pairs(other, flow)) == [("pair_kind", "block", {"mine": kind, "other": "flowchart"})]


# --- 고침 -------------------------------------------------------------------------------------------------


def test_the_fix_takes_the_other_shape_and_keeps_the_text_here() -> None:
    """고친 원문 전체 — 안쪽 줄만 바뀌고 이쪽 주석과 글은 그대로, 새 상자만 다른 언어 글이다."""
    ko = KO.replace("flowchart TD", "flowchart LR\n    %% 한국어 메모").replace('    n5(["끝"])', '    n5(["끝"])\n    n6["10분 뒤 재시험"]') + "\n    n4 --> n6\n    n6 --> n3"
    en = EN.replace("flowchart TD", "flowchart TD\n    %% my note")
    ours, theirs = make_sides(ko, en)

    fixed = fix_shape(theirs, ours)

    assert fixed.parsed.source == FRONT_EN + wrap(
        """flowchart LR
    %% my note
    n1(["Start"])
    n2["Mix the material for 30 min"]
    n3{"Pass?"}
    n4["Quarantine"]
    n5(["End"])
    n6["10분 뒤 재시험"]
    n1 --> n2
    n2 --> n3
    n3 -->|"Yes"| n5
    n3 -->|"No"| n4
    n4 --> n6
    n6 --> n3"""
    )
    [left] = check_pairs(fixed, ours)
    assert (left.code, dict(left.args)) == ("pair_flowchart_text", {"boxes": "[10분 뒤 재시험]"})
    assert fixed.parsed.lines[left.line] == '    n6["10분 뒤 재시험"]'  # 줄이 그 상자다 — 눌러서 바로 번역한다


def test_a_box_put_on_an_answer_keeps_the_answer_here() -> None:
    """그리기 창의 "화살표에 끼우기" — 판단의 답은 새 상자로 가는 화살표에 남으므로 이쪽 "Yes"도 따라간다."""
    ko = KO.replace('    n5(["끝"])', '    n5(["끝"])\n    n6["서명"]').replace('n3 -->|"예"| n5', 'n3 -->|"예"| n6\n    n6 --> n5')
    ours, theirs = make_sides(ko, EN)

    [issue] = check_pairs(theirs, ours)
    fixed = fix_shape(theirs, ours)

    assert issue.args["lost"] == ""
    assert '    n3 -->|"Yes"| n6\n    n6 --> n5' in fixed.parsed.source
    assert list_found(check_pairs(fixed, ours)) == [("pair_flowchart_text", "warn", {"boxes": "[서명]"})]


def test_the_fix_tells_every_text_it_deletes() -> None:
    ko = KO.replace('    n4["격리"]\n', "").replace('\n    n3 -->|"아니오"| n4', "")
    ours, theirs = make_sides(ko, EN)

    [issue] = check_pairs(theirs, ours)
    fixed = fix_shape(theirs, ours)

    assert dict(issue.args) == {"mine": "[Quarantine]", "other": "—", "lost": "[Quarantine], Pass? → End (Yes), Pass? → Quarantine (No)"}
    assert not [text for text in ("Quarantine", "Yes", "No") if text in fixed.parsed.source]
    assert list_found(check_pairs(fixed, ours)) == [("pair_flowchart_text", "warn", {"boxes": '"예"'})]


def test_there_is_no_fix_when_the_result_would_be_too_long_to_open_again() -> None:
    """두 쪽은 저마다 한도(2만 자) 안이지만 이쪽 긴 글에 다른 쪽 긴 상자를 더하면 넘는다 — 넣으면 다음에 열 수 없다."""
    long_boxes = [Box(f"n{n}", "process", "가" * MAX_LABEL_CHARS) for n in range(40)]
    en = Flowchart("TD", tuple(long_boxes[:38]), ())
    ko = Flowchart("TD", (*(replace(box, text="짧다") for box in long_boxes[:38]), *long_boxes[38:]), ())
    ours, theirs = make_side("ko", format_block(ko)), make_side("en", format_block(en))

    [issue] = [found for found in check_pairs(theirs, ours) if found.code in SHAPE_CODES]

    assert issue.code == "pair_flowchart_boxes" and issue.fix == () and issue.args["lost"] == ""


def format_block(chart: Flowchart, block_id: str = "b-flow") -> str:
    return f"{{#{block_id}}}\n{format_flowchart_block(chart)}\n"


# 흐름도가 든 겹 — (앞의 글, 표지 줄 · 여는 줄 · 안쪽 줄의 머리, 뒤의 글). 표지는 저장이 다는 자리(ensure_block_ids)다
WRAPS = [
    pytest.param("", "", "", "", "", id="top"),
    pytest.param("1. 단계 {#b-step}\n\n", "   ", "   ", "   ", "\n2. 다음 {#b-next}\n", id="numbered step"),
    pytest.param("", "", "- ", "  ", "- 다음 {#b-next}\n", id="first line of an item"),
    pytest.param("- 하나 {#b-one1}\n  1. 둘 {#b-two2}\n\n", "     ", "     ", "     ", "", id="nested list"),
    pytest.param("> 인용 {#b-quot}\n>\n", "> ", "> ", "> ", ">\n> 뒤 {#b-next}\n", id="quote"),
    pytest.param("> 인용 {#b-quot}\n>\n", "> ", "> 1. ", ">    ", ">\n> 뒤 {#b-next}\n", id="first line of an item in a quote"),
    pytest.param("> 인용 {#b-quot}\n>\n", ">", ">- ", ">   ", "> 뒤 {#b-next}\n", id="marker glued to a quote"),
    pytest.param("", ">", ">1.\t", ">    ", ">2. 뒤 {#b-next}\n", id="number glued to a quote with a tab"),
    pytest.param("- 항목 {#b-item}\n\n  > 인용 {#b-quot}\n  >\n", "  > ", "  > ", "  > ", "", id="quote in a list"),
    pytest.param("1. 단계 {#b-step}\n\n   ::: note\n", "   ", "   ", "   ", "   :::\n2. 다음 {#b-next}\n", id="box in a list"),
]


@pytest.mark.parametrize("fence", ["```", "~~~~"])
@pytest.mark.parametrize(("before", "marker_head", "opening_head", "head", "after"), WRAPS)
def test_the_fix_stays_inside_its_container(before: str, marker_head: str, opening_head: str, head: str, after: str, fence: str) -> None:
    """줄 머리는 이쪽 것 — 얹은 뒤에도 같은 목록 항목 · 인용 · 상자에 든 한 블록이고 앞뒤 글은 글자까지 그대로다. 𝑥 · 😀는 UTF-16에서 둘이다."""
    ko = KO.replace("원료를", "😀 원료를").replace('    n5(["끝"])', '    n5(["끝"])\n    n6["둘째 줄<br>까지"]') + "\n    n4 --> n6"
    inner = "\n".join(head + line for line in EN.split("\n"))
    body = f"𝑥 {{#b-top1}}\n\n{before}{marker_head}{{#b-flow}}\n{opening_head}{fence}mermaid\n{inner}\n{head}{fence}\n{after}"
    ours, theirs = make_side("ko", wrap(ko)), make_side("en", body)
    [issue] = [found for found in check_pairs(theirs, ours) if found.code in SHAPE_CODES]

    fixed = fix_shape(theirs, ours)

    def read_shape(side: PairSide) -> list[tuple[Any, ...]]:
        return [(node["t"], node.get("id"), node.get("c")) for node in _iter_nodes(build_doc_tree(parse_document(side.parsed.source), steps="clause")["blocks"])]

    assert read_shape(fixed) == read_shape(theirs)
    assert [(box.id, box.text) for box in read_chart(fixed).boxes][-2:] == [("n5", "End"), ("n6", "둘째 줄\n까지")]
    assert not [found for found in check_pairs(fixed, ours) if found.code in SHAPE_CODES]
    inner_at = theirs.parsed.source.index(f"{head}flowchart TD")
    assert fixed.parsed.source.startswith(theirs.parsed.source[:inner_at])
    assert fixed.parsed.source.endswith(f"\n{head}{fence}\n{after}")
    utf16 = [{"start": edit.start, "end": edit.end, "text": edit.text} for edit in to_utf16_edits(theirs.parsed.source, issue.fix)]
    assert apply_utf16_edits(theirs.parsed.source, utf16) == fixed.parsed.source  # API가 내는 고침도 같은 글


def test_the_fix_leaves_an_unclosed_fence_unclosed() -> None:
    ours = make_side("ko", wrap(KO + '\n    n6["새 상자"]'))
    theirs = make_side("en", "{#b-flow}\n```mermaid\n" + EN + "\n\n")

    fixed = fix_shape(theirs, ours)

    assert fixed.parsed.source.endswith('    n3 -->|"No"| n4\n\n') and "```\n" not in fixed.parsed.source
    assert not [found for found in check_pairs(fixed, ours) if found.code in SHAPE_CODES]


def name_texts(chart: Flowchart, word: str) -> Flowchart:
    """글마다 다른 글로(빈 글은 그대로) — 고친 뒤 어느 글이 남았는지 글만 보고 안다."""
    boxes = tuple(replace(box, text=f"{word} {box.id}" if box.text else "") for box in chart.boxes)
    return replace(chart, boxes=boxes, arrows=tuple(replace(arrow, text=f"{word} arrow {n}" if arrow.text else "") for n, arrow in enumerate(chart.arrows)))


def count_names(names: str) -> int:
    """문구의 이름 줄에 든 수 — "[가], [나] +3"은 다섯."""
    shown, _, left = names.partition(" +")
    return (len(shown.split(", ")) if shown else 0) + int(left or 0)


@pytest.mark.parametrize("seed", range(4))
def test_any_two_flowcharts_agree_after_the_fix(seed: int) -> None:
    """무작위 흐름도 두 벌 — 고침 하나로 모양 이슈가 0이 되고, 이쪽 글은 하나도 바뀌지 않고 남거나 사라진다고 알린 것이다."""
    rng = random.Random(seed)
    makers = (build_flowchart, lambda rng: make_random(rng, rng.randint(1, 12)), lambda rng: scatter_cells(rng, make_structured(rng, rng.randint(2, 12))))
    quiet = asked = 0
    for _ in range(100):
        make = rng.choice(makers)
        ko, en = name_texts(make(rng), "가"), name_texts(make(rng), "a")
        ours, theirs = make_side("ko", format_block(ko)), make_side("en", format_block(en))
        found = [issue for issue in check_pairs(theirs, ours) if issue.code in SHAPE_CODES]
        if not found:
            continue
        [issue] = found

        fixed = fix_shape(theirs, ours)
        chart = read_chart(fixed)

        assert not [left for left in check_pairs(fixed, ours) if left.code in SHAPE_CODES]
        assert not {left.code for left in check_pairs(ours, fixed)} & {"pair_flowchart_boxes", "pair_flowchart_layout"}  # 다른 쪽에서 보아도
        texts = {part.text for part in (*en.boxes, *en.arrows) if part.text}
        kept = {part.text for part in (*chart.boxes, *chart.arrows)}
        lost = count_names(str(issue.args.get("lost", "")))
        assert len(texts - kept) == lost, issue.args
        assert kept - texts <= {part.text for part in (*ko.boxes, *ko.arrows)} | {""}
        quiet += lost == 0
        asked += lost > 0
    assert quiet > 5 and asked > 30  # 두 갈래를 다 봤다


@pytest.mark.parametrize("seed", range(4))
def test_what_the_drawing_dialog_does_on_one_side_is_followed_without_losing_text(seed: int) -> None:
    """한쪽에서 상자를 더하거나 화살표에 끼운 것 · 종류 · 방향 · 자리를 바꾼 것 — 다른 쪽 고침은 이쪽 글을 하나도 지우지 않는다."""
    rng = random.Random(seed)
    for _ in range(40):
        chart = make_structured(rng, rng.randint(3, 14))
        ko, en = name_texts(edit_like_the_dialog(rng, chart), "가"), name_texts(chart, "a")
        ours, theirs = make_side("ko", format_block(ko)), make_side("en", format_block(en))
        for issue in check_pairs(theirs, ours):
            if issue.code not in SHAPE_CODES:
                continue
            fixed = read_chart(fix_shape(theirs, ours))
            assert issue.args.get("lost", "") == ""
            assert {part.text for part in (*en.boxes, *en.arrows)} <= {part.text for part in (*fixed.boxes, *fixed.arrows)} | {""}


def edit_like_the_dialog(rng: random.Random, chart: Flowchart) -> Flowchart:
    """그리기 창의 고침 몇 번 — flow-model.ts의 insertBoxOnArrow(답은 앞 화살표에 남는다) · addNextBox · 방향, 종류는 한 상자만(이어진 두 상자의 종류가 함께
    바뀌면 번호가 엇갈린 것과 가릴 수 없어 묻는다)."""
    boxes, arrows, direction = list(chart.boxes), list(chart.arrows), chart.direction
    for action in rng.sample(("insert", "insert", "insert", "next", "next", "kind", "direction"), rng.randint(1, 4)):
        new = Box(f"x{len(boxes)}", rng.choice(("process", "decision", "terminal")), "새 상자")
        if action == "insert":
            at = rng.randrange(len(arrows))
            arrow = arrows[at]
            boxes.append(new)
            arrows[at : at + 1] = [replace(arrow, target=new.id), Arrow(new.id, arrow.target)]
        elif action == "next":
            boxes.append(new)
            arrows.append(Arrow(rng.choice(boxes[:-1]).id, new.id, rng.choice(("", "새 답"))))
        elif action == "kind":
            at = rng.randrange(len(chart.boxes))
            boxes[at] = replace(boxes[at], kind=new.kind)
        else:
            direction = "LR" if direction == "TD" else "TD"
    return Flowchart(direction, tuple(boxes), tuple(arrows))


HAND_IDS = ["Weigh", "Dry", "QA", "step_1", "Mix-2", "n1", "n2", "A", "b3"]  # 앞 다섯은 낱말, 뒤 넷은 자리 표시
HAND_TEXTS = {"en": ["Weigh it", "Dry", "Sign", "Pass?", "Weigh", "OK"], "ko": ["칭량한다", "건조", "서명", "맞나?", "Weigh", "OK"]}


def write_by_hand(rng: random.Random, lang: str) -> str:
    """손으로 쓴 흐름도 — 맨 id · id를 그대로 적은 글 · 따옴표 없는 글 · 공백뿐인 글 · 상자를 화살표 줄에서 적은 것이 섞인다."""

    def write_box(box_id: str) -> str:
        text = rng.choice(HAND_TEXTS[lang])
        form = rng.choice(("{id}", "{id}", "{id}", '{id}["{id}"]', '{id}["{text}"]', "{id}[{text}]", '{id}{{"{text}"}}', '{id}[" "]', '{id}["&nbsp;"]'))
        return form.format(id=box_id, text=text)

    ids = rng.sample(HAND_IDS, rng.randint(1, 6))
    lines = [f"    {write_box(box_id)}" for box_id in ids if rng.random() < 0.7]
    for _ in range(rng.randint(1, 6)):
        label = rng.choice(("", "", '|"{}"|', "|{}|", '|" "|', '|"&nbsp;"|')).format(rng.choice(HAND_TEXTS[lang]))
        lines.append(f"    {rng.choice(ids)} -->{label} {rng.choice(ids)}")
    rng.shuffle(lines)
    return "\n".join([f"flowchart {rng.choice(('TD', 'LR'))}", *lines])


@pytest.mark.parametrize("seed", range(4))
def test_flowcharts_written_by_hand_agree_after_the_fix(seed: int) -> None:
    """쓰개가 쓴 글에는 없는 꼴 — id가 곧 글인 상자를 빈 글로 보면 고침이 묻지도 않고 지웠다."""
    rng = random.Random(seed)
    fixed_count = 0
    for _ in range(150):
        ours, theirs = make_sides(write_by_hand(rng, "ko"), write_by_hand(rng, "en"))
        found = [issue for issue in check_pairs(theirs, ours) if issue.code in SHAPE_CODES]
        if not found:
            continue
        [issue] = found

        fixed = fix_shape(theirs, ours)

        assert not [left for left in check_pairs(fixed, ours) if left.code in SHAPE_CODES], theirs.parsed.source
        before, after = list_shown_texts(read_chart(theirs)), list_shown_texts(read_chart(fixed))
        gone = Counter(before) - Counter(after)
        assert count_names(str(issue.args.get("lost", ""))) == gone.total(), (theirs.parsed.source, issue.args)
        fixed_count += 1
    assert fixed_count > 100


def list_shown_texts(chart: Flowchart) -> list[tuple[str, str]]:
    """그림에 찍히는 글 가운데 사람의 글 — (화살표면 나가는 상자, 글). 공백뿐인 글과 자리 표시 id는 뺀다."""
    boxes = [("", box.text) for box in chart.boxes if box.text != box.id or box.id in HAND_IDS[:5]]
    return [(place, text) for place, text in (*boxes, *((arrow.source, arrow.text) for arrow in chart.arrows)) if text.strip()]


# --- 글 ---------------------------------------------------------------------------------------------------


def test_numbers_are_compared_box_by_box() -> None:
    ours, theirs = make_sides(KO.replace("30분", "45분"), EN)
    [issue] = check_pairs(theirs, ours)
    assert (issue.code, dict(issue.args), theirs.parsed.lines[issue.line]) == ("pair_numbers", {"mine": "30", "other": "45"}, '    n2["Mix the material for 30 min"]')

    # 두 상자의 값이 서로 바뀌었다 — 모아서 견주면 같은 수들이라 보이지 않는다
    swapped = check_both(KO.replace("격리", "10분 격리"), EN.replace("30 min", "10 min").replace("Quarantine", "Quarantine for 30 min"))
    assert swapped[0] == [("pair_numbers", "warn", {"mine": "30, 10", "other": "10, 30"})]

    arrow = check_both(KO.replace("아니오", "2 % 넘음"), EN.replace('"No"', '"Over 5 %"'))  # 화살표 글도 본다
    assert arrow[1] == [("pair_numbers", "warn", {"mine": "5", "other": "2"})]


def test_units_are_compared_box_by_box() -> None:
    from_ko, from_en = check_both(KO, EN.replace("30 min", "30 hours"))

    assert from_ko == [("pair_units", "warn", {"mine": "30 min", "other": "30 h"})]
    assert from_en == [("pair_units", "warn", {"mine": "30 h", "other": "30 min"})]


def test_two_boxes_with_the_same_text_are_paired_by_id() -> None:
    ko = 'flowchart TD\n    n1["확인"]\n    n2["확인"]\n    n1 --> n2'
    en = 'flowchart TD\n    n1["Check the label"]\n    n2["확인"]\n    n1 --> n2'

    from_ko, from_en = check_both(ko, en)

    assert from_ko == from_en == [("pair_flowchart_text", "warn", {"boxes": "[확인]"})]  # 옮긴 상자는 빼고 하나만
    [issue] = check_pairs(*reversed(make_sides(ko, en)))
    assert issue.line == FENCE_LINE + 3


def test_untranslated_texts_are_found_even_in_one_letter() -> None:
    """한 글자인 한글("예" · "끝")도 낱말이다 — 흐름도의 답과 끝 상자가 거의 이렇다."""
    from_ko, from_en = check_both(KO, EN.replace("End", "끝").replace("Yes", "예").replace('"No"', '"아니오"'))

    assert from_ko == from_en == [("pair_flowchart_text", "warn", {"boxes": '([끝]), "예", "아니오"'})]


def test_answers_that_korean_documents_also_use_stay_quiet() -> None:
    for yes, no in (("Yes", "No"), ("OK", "NG"), ("Pass", "Fail"), ("≥ 10 mg", "< 10 mg")):
        ko = KO.replace("아니오", no).replace('"예"', f'"{yes}"')
        assert check_both(ko, EN.replace('"No"', f'"{no}"').replace('"Yes"', f'"{yes}"')) == ([], [])
    sentence = "Out of the range twice"
    assert check_both(KO.replace("아니오", sentence), EN.replace('"No"', f'"{sentence}"'))[0] == [("pair_flowchart_text", "warn", {"boxes": f'"{sentence}"'})]


def test_text_of_the_other_language_is_found_in_one_box() -> None:
    """상자마다 본다 — 한국어 상자들 사이의 영어 상자 하나, 반만 옮긴 영어 상자. 남은 쪽에만, 줄은 그 상자."""
    ours, theirs = make_sides(KO.replace("격리", "Move it to the store"), EN)
    [issue] = check_pairs(ours, theirs)
    assert (issue.code, issue.line) == ("pair_wrong_lang", FENCE_LINE + 5) and check_pairs(theirs, ours) == []

    for left in ("Quarantine 구역", "격리한다", "끝"):
        ours, theirs = make_sides(KO, EN.replace("Quarantine", left))
        [issue] = check_pairs(theirs, ours)
        assert (issue.code, issue.line) == ("pair_wrong_lang", FENCE_LINE + 5) and check_pairs(ours, theirs) == []


def test_the_pair_check_does_not_draw() -> None:
    """미리보기마다 돈다 — 그림은 나무를 만들 때 한 번이고, 짝 검사는 읽어 둔 그래프만 본다."""
    ours, theirs = make_sides(KO + '\n    n6["새 상자"]', EN)

    with count_calls(view_module, "draw_flowchart") as count_drawn:
        check_pairs(theirs, ours)

    assert count_drawn() == 0


def test_every_flowchart_of_a_document_is_paired_by_its_marker() -> None:
    ko = make_side("ko", wrap(KO, "b-aaaa") + "\n" + wrap(KO.replace("30분", "45분"), "b-bbbb"))
    en = make_side("en", wrap(EN, "b-aaaa") + "\n" + wrap(EN, "b-bbbb"))

    assert [(issue.code, issue.block_id) for issue in check_pairs(ko, en)] == [("pair_numbers", "b-bbbb")]


# --- 상자의 링크(S13) — 두 언어가 같은 표지를 쓴다 ---------------------------------------------------------


def test_a_link_missing_in_one_language_is_told_there_and_the_fix_adds_it() -> None:
    ko = KO + '\n    click n2 href "#b-aaa1"\n    click n4 href "#b-bbb1"'

    from_ko, from_en = check_both(ko, EN)

    assert from_ko == []  # 이쪽 고침은 방금 단 링크를 지울 것이라 알리지 않는다
    assert from_en == [("pair_flowchart_links", "warn", {"boxes": "[Mix the material for 30 min], [Quarantine]"})]
    ours, theirs = make_sides(ko, EN)
    fixed = fix_shape(theirs, ours)
    assert [(box.text, box.link) for box in read_chart(fixed).boxes][1:4] == [("Mix the material for 30 min", "b-aaa1"), ("Pass?", None), ("Quarantine", "b-bbb1")]
    assert check_pairs(fixed, ours) == check_pairs(ours, fixed) == []


def test_links_to_different_clauses_are_told_on_both_sides() -> None:
    from_ko, from_en = check_both(KO + '\n    click n2 href "#b-aaa1"', EN + '\n    click n2 href "#b-bbb1"')

    assert [code for code, _, _ in from_ko] == [code for code, _, _ in from_en] == ["pair_flowchart_links"]


def test_the_fix_of_another_difference_keeps_a_link_only_here() -> None:
    ours, theirs = make_sides(KO + '\n    click n2 href "#b-aaa1"', EN.replace('n4["Quarantine"]', 'n4{"Quarantine"}'))

    fixed = fix_shape(ours, theirs)

    assert {box.id: box.link for box in read_chart(fixed).boxes}["n2"] == "b-aaa1"
