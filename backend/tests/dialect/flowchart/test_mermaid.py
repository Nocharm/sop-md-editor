"""Mermaid 부분 집합 읽기 · 쓰기 — 읽는 꼴 · 거절 꼴 · 이스케이프 · 되돌리기 고정점 · 병적인 입력 · 줄마다 이슈."""

import random
import time

import pytest

from app.dialect import parse_document
from app.dialect.flowchart.fence import format_flowchart_block
from app.dialect.flowchart.mermaid import (
    clean_label_text,
    escape_label,
    format_flowchart,
    read_flowchart,
    trace_label,
    unescape_label,
)
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_FLOWCHART_CHARS, MAX_LABEL_CHARS, Arrow, Box, Flowchart
from tests.dialect.flowchart.mermaid_samples import CASES, make_hard_text, make_structured_flowchart


def read_clean(source: str) -> Flowchart:
    chart, issues = read_flowchart(source)
    assert chart is not None
    assert issues == []
    return chart


def brief(chart: Flowchart) -> tuple:
    return (
        chart.direction,
        [(b.id, b.kind, b.text, b.link) for b in chart.boxes],
        [(a.source, a.target, a.text) for a in chart.arrows],
        dict(chart.cells),
        chart.comments,
    )


def codes(source: str) -> list[tuple[str, int]]:
    return [(issue.code, issue.line) for issue in read_flowchart(source)[1]]


# --- 읽는 꼴 ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", list(CASES))
def test_cases_read_without_issues(name: str) -> None:
    chart = read_clean(CASES[name])
    assert chart.boxes
    assert chart.arrows


READ_FORMS = {
    "own form": ('flowchart TD\n    A["가"]\n    B["나"]\n    A --> B', None),
    "box in arrow": ("flowchart TD\n    A[가] --> B[나]", None),
    "id only": ("flowchart TD\n    A[가] --> B", None),
    "chain": ("flowchart TD\n    A[가] --> B[나] --> C[다]", None),
    "inline label": ("flowchart TD\n    A[가] -- 글 --> B[나]", None),
    "pipe label": ("flowchart TD\n    A[가] -->|글| B[나]", None),
    "semicolon": ("flowchart TD;\n    A[가] --> B[나];", None),
    "graph and TB": ("graph TB\n    A[가] --> B[나]", None),
    "decision and terminal": ('flowchart LR\n    A(["시작"]) --> B{"되나?"}', None),
    "same line header": ("flowchart TD; A[가] --> B[나]", None),
    "crowded": ("flowchart TD\n  A[가]-->B[나]", None),
}


@pytest.mark.parametrize("name", list(READ_FORMS))
def test_wider_read_forms_read_cleanly(name: str) -> None:
    chart = read_clean(READ_FORMS[name][0])
    assert {box.id for box in chart.boxes} >= {"A", "B"}
    assert [(a.source, a.target) for a in chart.arrows][0] == ("A", "B")
    # 쓰면 쓰는 꼴 하나로 — 다시 읽어도 같다
    assert brief(read_clean(format_flowchart(chart))) == brief(chart)


def test_read_forms_values() -> None:
    chain = read_clean("flowchart TD\n    A[가] --> B[나] --> C[다]")
    assert [(a.source, a.target) for a in chain.arrows] == [("A", "B"), ("B", "C")]
    both = read_clean("flowchart TD\n    A & B --> C & D")
    assert sorted((a.source, a.target) for a in both.arrows) == [("A", "C"), ("A", "D"), ("B", "C"), ("B", "D")]
    inline = read_clean("flowchart TD\n    A -- 글 --> B")
    assert inline.arrows[0].text == "글"
    piped = read_clean('flowchart TD\n    A -->|" 둘째 "| B')
    assert piped.arrows[0].text == "둘째"
    assert read_clean("graph LR\n A --> B").direction == "LR"
    assert read_clean("flowchart TB\n A --> B").direction == "TD"
    bare = read_clean("flowchart TD\n    A")
    assert (bare.boxes[0].kind, bare.boxes[0].text) == ("process", "A")  # 모양 없는 id는 id가 글인 상자
    twice = read_clean('flowchart TD\n    A["첫째"]\n    B\n    A["둘째"]')
    assert [(b.id, b.text) for b in twice.boxes] == [("A", "둘째"), ("B", "B")]  # 여러 번 적으면 마지막 글, 차례는 처음 나온 곳


def test_text_spans_point_into_the_source() -> None:
    source = 'flowchart TD\n  A["온도 #quot;25#quot; <br> 둘째"] --> B[bare 글 ]\n  B -->|" 예 "| A\n'
    chart = read_clean(source)
    for item in [*chart.boxes, *chart.arrows]:
        if item.span is None:
            continue
        raw = source[item.span[0] : item.span[1]]
        assert unescape_label(raw) == item.text
        assert "".join(piece[0] for piece in trace_label(raw, item.span[0])) == item.text


def test_a_code_right_after_an_ampersand_is_its_own_piece() -> None:
    """"&"와 "#quot;"는 따로 풀린다 — 한 조각으로 묶으면 그 사이의 글 자리를 잃어 따옴표 하나를 고치지 못한다."""
    assert trace_label("A&#quot;B#quot; &amp;", 10) == [
        ("A&", 10, 12, True), ('"', 12, 18, False), ("B", 18, 19, True), ('"', 19, 25, False), (" ", 25, 26, True), ("&", 26, 31, False)
    ]


# --- 거절 꼴 — 읽은 만큼 그리고 줄마다 이슈 -----------------------------------------------------


REJECTED = {
    "subgraph": "flowchart TD\n    A --> B\n    subgraph one\n    B --> C\n    end",
    "style": "flowchart TD\n    A --> B\n    style A fill:#f9f",
    "click": "flowchart TD\n    A --> B\n    click A callback",
    "classDef": "flowchart TD\n    A --> B\n    classDef big fill:#fff",
    "class": "flowchart TD\n    A --> B\n    class A big",
    "init directive": "%%{init: {'theme': 'dark'}}%%\nflowchart TD\n    A --> B",
    "dotted link": "flowchart TD\n    A -.-> B",
    "thick link": "flowchart TD\n    A ==> B",
    "plain link": "flowchart TD\n    A --- B",
    "circle box": "flowchart TD\n    A((원)) --> B",
    "round box": "flowchart TD\n    A(둥근) --> B",
    "hexagon": "flowchart TD\n    A{{육각}} --> B",
    "markdown label": 'flowchart TD\n    A["`굵게`"] --> B',
    "html label": 'flowchart TD\n    A["<b>굵게</b>"] --> B',
    "reversed direction": "flowchart RL\n    A --> B",
    "class shorthand": "flowchart TD\n    A:::big --> B",
    "reserved id": "flowchart TD\n    A --> end-1",
    "garbage": "flowchart TD\n    A --> B\n    ??? !!!",
    "unterminated quote": 'flowchart TD\n    A --> B\n    C["끝나지 않음 --> D',
}


@pytest.mark.parametrize("name", list(REJECTED))
def test_rejected_forms_report_their_line(name: str) -> None:
    chart, issues = read_flowchart(REJECTED[name])
    assert issues, name
    assert {issue.code for issue in issues} <= {"flowchart_syntax", "flowchart_empty"}
    assert all(issue.severity == "block" for issue in issues)
    syntax = [issue for issue in issues if issue.code == "flowchart_syntax"]
    assert syntax
    assert all(0 <= issue.line < len(REJECTED[name].split("\n")) for issue in syntax)
    assert all("text" in issue.args for issue in syntax)
    if chart is not None:  # 읽은 만큼은 남는다
        assert {"A"} <= {box.id for box in chart.boxes} or name in ("reserved id", "garbage", "unterminated quote", "init directive")


def test_unread_lines_never_disappear_silently() -> None:
    unreadable = ["subgraph x", "style A fill:#f9f", "click A cb", "classDef a b", "A -.-> B", "??? !!!", "C((c))", 'D["끝나지 않음']
    lines = ["flowchart TD", "    A --> B"]
    wanted = []
    for line in unreadable:
        lines.append(f"    B --> A{len(lines)}")  # 읽히는 줄을 사이에 끼운다
        lines.append(f"    {line}")
        wanted.append(len(lines) - 1)
    chart, issues = read_flowchart("\n".join(lines))
    assert chart is not None
    assert sorted(issue.line for issue in issues if issue.code == "flowchart_syntax") == wanted
    assert len([issue for issue in issues if issue.code == "flowchart_syntax"]) == len(wanted)  # 줄마다 하나


def test_syntax_issue_snippet_is_cut() -> None:
    long = "    A --> B ??? " + "가" * 100
    issues = read_flowchart(f"flowchart TD\n{long}")[1]
    text = issues[0].args["text"]
    assert isinstance(text, str)
    assert len(text) <= 40
    assert text.endswith("…")


def test_empty_and_headerless() -> None:
    for source in ("", "   \n\n", "flowchart TD", "flowchart TD\n    %% 주석만", "A --> B", "sequenceDiagram\n    A->>B: hi"):
        chart, issues = read_flowchart(source)
        assert chart is None, source
        assert any(issue.code == "flowchart_empty" and issue.severity == "block" for issue in issues), source
    assert [issue.code for issue in read_flowchart("sequenceDiagram")[1]] == ["flowchart_syntax", "flowchart_empty"]


@pytest.mark.parametrize("box_id", ["end1", "end_1", "A-B", "n1", "x", "1a", "o1", "v", "graph2"])
def test_usable_ids(box_id: str) -> None:
    chart = read_clean(f"flowchart TD\n    {box_id} --> b")
    assert [a.source for a in chart.arrows] == [box_id]


@pytest.mark.parametrize("box_id", ["end", "end-1", "style-a", "default", "call", "_self", "class-1", "subgraph"])
def test_reserved_word_ids_are_refused(box_id: str) -> None:
    chart, issues = read_flowchart(f"flowchart TD\n    {box_id} --> b")
    assert any(issue.code == "flowchart_syntax" for issue in issues)
    assert chart is None or box_id not in {box.id for box in chart.boxes}


# --- 자리 줄과 %% 줄 -------------------------------------------------------------------------


def test_grid_line_and_comments() -> None:
    chart, issues = read_flowchart(
        'flowchart TD\n    %% 번역하지 마세요\n    %% grid A:1,1 B:2,1 C:2,2 GONE:3,3\n    A["가"] --> B["나"]\n    B --> C["다"]\n    %%\n    %% 마지막'
    )
    assert chart is not None and [(i.code, i.line) for i in issues] == [("flowchart_syntax", 2)]  # 없는 상자의 칸은 버리되 그 줄을 알린다
    assert dict(chart.cells) == {"A": (1, 1), "B": (2, 1), "C": (2, 2)}
    assert chart.comments == ("%% 번역하지 마세요", "%% 마지막")  # 글 없는 %%는 주석이 아니다
    written = format_flowchart(chart)
    assert written.split("\n")[:3] == ["flowchart TD", "    %% 번역하지 마세요", "    %% 마지막"]  # %% 줄은 머리 아래로 모은다
    assert "    %% grid A:1,1 B:2,1 C:2,2" in written
    assert brief(read_clean(written)) == brief(chart)


def test_same_cell_is_kept_by_the_first_box() -> None:
    chart, issues = read_flowchart("flowchart TD\n    %% grid A:1,1 B:1,1 C:2,1\n    A --> B --> C")
    assert chart is not None and [(i.code, i.line) for i in issues] == [("flowchart_syntax", 1)]  # 버린 항목을 알린다
    assert dict(chart.cells) == {"A": (1, 1), "C": (2, 1)}  # B는 자리 없는 상자


def test_no_grid_line_without_cells() -> None:
    assert "grid" not in format_flowchart(read_clean(CASES["1-line6"]))


# --- 이스케이프 ------------------------------------------------------------------------------


ESCAPES = [
    ("pH < 7 (25℃) | 괄호 ; 세미콜론 --> 화살표", "pH < 7 (25℃) | 괄호 ; 세미콜론 --> 화살표"),
    ('말 "인용" 끝', "말 #quot;인용#quot; 끝"),
    ("첫째\n둘째", "첫째<br>둘째"),
    ("#3; 코드로 읽히는", "#35;3; 코드로 읽히는"),
    ("&lt; 와 &copy 와 &amp;", "#amp;lt; 와 #amp;copy 와 #amp;amp;"),
    ("a & b", "a & b"),
    ("<b>굵게</b> <i", "#lt;b>굵게#lt;/b> #lt;i"),
    ("경로 C:\\new", "경로 C:#92;new"),
    ("경로 C:\\ 끝", "경로 C:\\ 끝"),
    ("`코드`", "#96;코드`"),
    ("", " "),
    ("   ", " "),
]


@pytest.mark.parametrize(("text", "raw"), ESCAPES)
def test_escape_only_where_mermaid_reads_differently(text: str, raw: str) -> None:
    assert escape_label(text) == raw
    chart = Flowchart("TD", (Box("a", "process", text), Box("b", "process", "x")), (Arrow("a", "b", text),))
    back = read_clean(format_flowchart(chart))
    assert back.boxes[0].text == text.strip()
    assert back.arrows[0].text == text.strip()


def test_unescape_reads_once() -> None:
    assert unescape_label("#quot;a#quot;") == '"a"'
    assert unescape_label("a<br/>b<BR>c\\nd") == "a\nb\nc\nd"
    assert unescape_label("#35;3;") == "#3;"
    assert unescape_label("#amp;lt;") == "&lt;"
    assert unescape_label("#9731;") == "☃"


# --- 고정점 ----------------------------------------------------------------------------------


def test_read_write_read_is_a_fixed_point() -> None:
    for name, source in CASES.items():
        first = read_clean(source)
        written = format_flowchart(first)
        second = read_clean(written)
        assert brief(second) == brief(first), name
        assert format_flowchart(second) == written, name  # 쓴 글을 다시 쓰면 같은 글


def test_random_structured_charts_are_fixed_points() -> None:
    rng = random.Random(5)
    for _ in range(120):
        chart = make_structured_flowchart(rng, rng.randint(3, 40))
        written = format_flowchart(chart)
        again = read_clean(written)
        assert brief(again) == brief(Flowchart(chart.direction, chart.boxes, chart.arrows))
        assert format_flowchart(again) == written


def test_hard_labels_round_trip_and_trace_back() -> None:
    rng = random.Random(1)
    for _ in range(4000):
        text = make_hard_text(rng)
        chart = Flowchart("TD", (Box("a", "process", text), Box("b", "process", "x")), (Arrow("a", "b", text),))
        written = format_flowchart(chart)
        back, issues = read_flowchart(written)
        assert back is not None
        assert issues == [], (text, written)
        assert back.boxes[0].text == text, (text, written)
        assert back.arrows[0].text == text, (text, written)
        span = back.boxes[0].span
        assert span is not None
        raw = written[span[0] : span[1]]
        pieces = trace_label(raw, span[0])
        assert "".join(piece[0] for piece in pieces) == text, (text, raw, pieces)
        assert all(written[start:end] == piece for piece, start, end, exact in pieces if exact)


# --- 병적인 입력 — 멈추지 않는다 -----------------------------------------------------------------

PATHOLOGICAL = {
    "20k one line": "flowchart TD\n" + "A" * 19_000,
    "20k spaces in bracket": "flowchart TD\nA[" + " " * 19_000 + "x",
    "20k spaces then text": "flowchart TD\nA[x" + " " * 19_000 + "y",
    "nested brackets": "flowchart TD\nA" + "[" * 5_000 + "x" + "]" * 5_000,
    "open parens": "flowchart TD\nA" + "(" * 19_000,
    "shape openers": "flowchart TD\n" + "A[[[[[[[[[[[[[[[[[[[[" * 900,
    "unterminated quote": 'flowchart TD\nA["' + "x" * 19_000,
    "quote storm": 'flowchart TD\nA[' + '"a' * 9_000,
    "inline label spaces": "flowchart TD\nA -- " + " " * 19_000 + " x",
    "inline label dashes": "flowchart TD\nA -- " + "a- " * 6_000,
    "pipe label spaces": "flowchart TD\nA -->|" + " " * 19_000 + "x",
    "pipes": "flowchart TD\nA -->|" + "x |" * 6_000,
    "long chain": "flowchart TD\n" + " --> ".join(f"n{k}" for k in range(3_000)),
    "long ampersands": "flowchart TD\n" + " & ".join(f"n{k}" for k in range(1_500)) + " --> z",
    "many lines": "flowchart TD\n" + "\n".join("??? " * 10 for _ in range(400)),
    "many dashes": "flowchart TD\nA " + "-" * 19_000 + "> B",
    "inline label then letter": "flowchart TD\nA -- x" + " " * 19_000 + "y",
    "many comments": "flowchart TD\n" + "%% 주석\n" * 1_000 + "A --> B",  # 쓸 때 줄마다 들여쓰기가 붙어 글이 늘어난다 — 한도 가까이 못 쓰는 꼴은 아래 시험
}


@pytest.mark.parametrize("name", list(PATHOLOGICAL))
def test_pathological_input_finishes(name: str) -> None:
    started = time.perf_counter()
    chart, issues = read_flowchart(PATHOLOGICAL[name])
    assert time.perf_counter() - started < 5  # 보통은 0.1초 안 — 느린 기계에서도 넉넉하게
    assert chart is not None or issues  # 읽었거나 까닭을 낸다
    if chart is not None:
        format_flowchart(chart)


# --- 한도를 읽는 동안 건다 ----------------------------------------------------------------------


def test_text_over_the_char_limit_ends_before_reading() -> None:
    chart, issues = read_flowchart("flowchart TD\nA" + " " * 20_000)
    assert chart is None
    assert [(i.code, i.severity) for i in issues] == [("flowchart_too_big", "block")]
    exact = "flowchart TD\nA" + " " * (MAX_FLOWCHART_CHARS - len("flowchart TD\nA"))
    assert len(exact) == MAX_FLOWCHART_CHARS
    assert read_flowchart(exact)[0] is not None  # 한도 그대로는 읽는다


def test_arrow_product_is_counted_before_it_grows() -> None:
    sources = " & ".join(f"s{k}" for k in range(11))
    targets = " & ".join(f"t{k}" for k in range(11))
    chart, issues = read_flowchart(f"flowchart TD\n{sources} --> {targets}")
    assert chart is None
    assert [(i.code, i.args["arrows"]) for i in issues] == [("flowchart_too_big", 121)]
    ok = read_flowchart(f"flowchart TD\n{' & '.join(f's{k}' for k in range(10))} --> {' & '.join(f't{k}' for k in range(12))}")[0]
    assert ok is not None
    assert len(ok.arrows) == MAX_ARROWS


def test_boxes_over_the_limit_stop_the_reading() -> None:
    lines = "\n".join(f"n{k}" for k in range(MAX_BOXES + 1))
    chart, issues = read_flowchart("flowchart TD\n" + lines)
    assert chart is None
    assert [(i.code, i.args["boxes"]) for i in issues] == [("flowchart_too_big", MAX_BOXES + 1)]
    assert read_flowchart("flowchart TD\n" + "\n".join(f"n{k}" for k in range(MAX_BOXES)))[0] is not None


def test_label_over_the_limit_is_reported_before_unescaping() -> None:
    chart, issues = read_flowchart('flowchart TD\n    A["' + "x" * (MAX_LABEL_CHARS + 1) + '"] --> B')
    assert [(i.code, i.line) for i in issues] == [("flowchart_syntax", 1)]
    assert chart is not None
    assert len(chart.boxes[0].text) == MAX_LABEL_CHARS
    assert read_flowchart('flowchart TD\n    A["' + "x" * MAX_LABEL_CHARS + '"] --> B')[1] == []


# --- 글자 참조 ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        ("&#65;", "A"),
        ("#65;", "A"),
        ("&#x41;", "A"),
        ("#x41;", "A"),
        ("&#0000065;", "A"),  # 7자리까지
        ("&#00000065;", "&#00000065;"),  # 8자리부터 그대로
        ("&#99999999;", "&#99999999;"),
        ("#99999999;", "#99999999;"),
        ("&#1114112;", "&#1114112;"),  # 유니코드 밖
        ("&#xD800;", "&#xD800;"),  # 서로게이트
        ("&#0;", "&#0;"),
        ("&#3;", "&#3;"),  # 제어 글자
        ("#127;", "#127;"),
        ("&#xFFFF;", "&#xFFFF;"),  # 비문자
        ("&#13;", "\n"),  # 줄바꿈은 풀려 \n 하나로
        ("a#13;b", "a\nb"),
        ("a&#x0d;b", "a\nb"),
        ("a#x0d;b", "a\nb"),
        ("a&#13;&#10;b", "a\nb"),
        ("a&#10;&#13;b", "a\n\nb"),
        ("a&#9731;b", "a☃b"),
    ],
)
def test_numeric_references_have_a_limit(raw: str, text: str) -> None:
    assert unescape_label(raw) == text
    assert "".join(piece[0] for piece in trace_label(raw, 0)) == text


def test_huge_digit_run_does_not_raise() -> None:
    raw = "&#" + "9" * 5_000 + ";"
    assert unescape_label(raw) == raw
    assert "".join(piece[0] for piece in trace_label(raw, 0)) == raw


def test_trace_matches_unescape_for_blank_and_cr_pieces() -> None:
    for raw in ("a&#32;", "&#32;a", "&#13;", "x&#13;&#10;y<br>&#13;z", "&#13;<br>&#10;", "a\tb", "a&#1;b&#9;c"):
        assert "".join(piece[0] for piece in trace_label(raw, 0)) == unescape_label(raw), raw


# --- 줄바꿈 · 제어 글자 ----------------------------------------------------------------------


def test_cr_and_controls_are_cleaned() -> None:
    assert clean_label_text("a\r\nb\rc\nd") == "a\nb\nc\nd"
    assert clean_label_text("a\x00b\x07c\x7fd\x85e") == "abcde"
    assert clean_label_text("a\tb") == "a b"  # 탭은 낱말을 붙이지 않게 빈칸으로


def test_raw_cr_never_reaches_the_source_and_the_fence_stays_whole() -> None:
    texts = ["첫째\r둘째\r\n셋째", "끝\r", "a\x00b", "&#13;x", "#13;x", "#x0d;x", "&#x0d;x"]
    for text in texts:
        chart = Flowchart("TD", (Box("a", "process", text), Box("b", "process", "x")), (Arrow("a", "b", text),))
        written = format_flowchart(chart)
        assert "\r" not in written
        assert "\x00" not in written
        back = read_clean(written)
        assert back.boxes[0].text == "\n".join(line.strip() for line in clean_label_text(text).split("\n")) or "\n".join(line.strip() for line in clean_label_text(text).split("\n")) == ""
        document = format_flowchart_block(back)
        parsed = parse_document(document)
        assert [block.kind for block in parsed.blocks] == ["fence"], text
        assert len(document.split("\n")) == len(written.split("\n")) + 2


def test_references_that_decode_to_cr_survive_a_rewrite_as_one_fence() -> None:
    for raw in ("a&#13;b", "a#13;b", "a#x0d;b", "a&#x0d;b", "a&#13;&#10;b"):
        chart = read_clean(f'flowchart TD\n    A["{raw}"] --> B')
        assert chart.boxes[0].text == "a\nb"
        written = format_flowchart(chart)
        assert "\r" not in written
        assert read_clean(written).boxes[0].text == "a\nb"
        assert [block.kind for block in parse_document(format_flowchart_block(chart)).blocks] == ["fence"]


# --- 상자의 링크(S13) -------------------------------------------------------------------------


def test_a_link_of_a_box_is_read_and_written_after_the_arrows() -> None:
    source = 'flowchart TD\n    n1["세척"]\n    n2["건조"]\n    n1 --> n2\n    click n2 href "#b-a1b2"\n    click n1 href "#b-c3d4"'
    chart = read_clean(source)

    assert [(box.id, box.link) for box in chart.boxes] == [("n1", "b-c3d4"), ("n2", "b-a1b2")]
    assert [source[slice(*box.link_span)] for box in chart.boxes if box.link_span] == ['click n1 href "#b-c3d4"', 'click n2 href "#b-a1b2"']
    assert format_flowchart(chart).split("\n")[-2:] == ['    click n1 href "#b-c3d4"', '    click n2 href "#b-a1b2"']  # 상자를 적은 차례로
    assert brief(read_clean(format_flowchart(chart))) == brief(chart)


@pytest.mark.parametrize(
    "line",
    ['click A "#b-a1b2"', 'click  A href "#b-a1b2"', 'A --> C; click A href "#b-a1b2"; C --> B', 'click A href "#b-zzzz"\n    click A href "#b-a1b2"', 'click A href "#b-a1b2"\n    A["다시 적은 상자"]'],
    ids=["without href", "wide gap after click", "between statements", "the last one wins", "box written again below"],
)
def test_wider_link_forms_read_cleanly(line: str) -> None:
    chart = read_clean(f"flowchart TD\n    A --> B\n    {line}")

    assert {box.id: box.link for box in chart.boxes}["A"] == "b-a1b2"


@pytest.mark.parametrize(
    "line",
    [
        'click A href "https://a.example"', 'click A href "#top"', 'click A href "#b-1"', 'click A href "b-a1b2"', 'click A href "#b-a1b2" "풍선 글"', 'click A href "#b-a1b2" _blank',
        'click A call go("#b-a1b2")', "click A go", 'click A,B href "#b-a1b2"', 'click A href  "#b-a1b2"', 'click A href "#b-a1b2" ; B --> A', 'click Z href "#b-a1b2"', "click",
    ],
)  # fmt: skip
def test_other_click_lines_are_reported_and_leave_no_link(line: str) -> None:
    chart, issues = read_flowchart(f"flowchart TD\n    A --> B\n    {line}")

    assert chart is not None and [(issue.code, issue.severity, issue.line) for issue in issues] == [("flowchart_syntax", "block", 2)]
    assert all(box.link is None for box in chart.boxes) and "click" not in format_flowchart(chart)


def test_a_link_above_its_box_is_read_but_reported() -> None:
    """진짜 Mermaid는 아직 없는 상자의 링크를 버린다 — 그리기 창에서 적용하면 제자리로 간다."""
    chart, issues = read_flowchart('flowchart TD\n    click A href "#b-a1b2"\n    A --> B')

    assert chart is not None and [(issue.code, issue.line) for issue in issues] == [("flowchart_syntax", 1)]
    assert chart.boxes[0].link == "b-a1b2" and read_clean(format_flowchart(chart)).boxes[0].link == "b-a1b2"


def test_a_link_that_is_not_a_block_is_never_written() -> None:
    with pytest.raises(ValueError, match="block id"):
        format_flowchart(Flowchart("TD", (Box("A", "process", "가", link='b-a1b2" _blank'),), ()))
