"""Mermaid 부분 집합 읽기 · 쓰기 — 읽는 꼴 · 거절 꼴 · 이스케이프 · 되돌리기 고정점 · 병적인 입력 · 줄마다 이슈."""

import random
import time

import pytest

from app.dialect.flowchart.mermaid import escape_label, format_flowchart, read_flowchart, trace_label, unescape_label
from app.dialect.flowchart.types import Arrow, Box, Flowchart
from tests.dialect.flowchart.mermaid_samples import CASES, make_hard_text, make_structured_flowchart


def read_clean(source: str) -> Flowchart:
    chart, issues = read_flowchart(source)
    assert chart is not None
    assert issues == []
    return chart


def brief(chart: Flowchart) -> tuple:
    return (
        chart.direction,
        [(b.id, b.kind, b.text) for b in chart.boxes],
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
    chart = read_clean(
        'flowchart TD\n    %% 번역하지 마세요\n    %% grid A:1,1 B:2,1 C:2,2 GONE:3,3\n    A["가"] --> B["나"]\n    B --> C["다"]\n    %%\n    %% 마지막'
    )
    assert dict(chart.cells) == {"A": (1, 1), "B": (2, 1), "C": (2, 2)}  # 없는 상자의 칸은 버린다
    assert chart.comments == ("%% 번역하지 마세요", "%% 마지막")  # 글 없는 %%는 주석이 아니다
    written = format_flowchart(chart)
    assert written.split("\n")[:3] == ["flowchart TD", "    %% 번역하지 마세요", "    %% 마지막"]  # %% 줄은 머리 아래로 모은다
    assert "    %% grid A:1,1 B:2,1 C:2,2" in written
    assert brief(read_clean(written)) == brief(chart)


def test_same_cell_is_kept_by_the_first_box() -> None:
    chart = read_clean("flowchart TD\n    %% grid A:1,1 B:1,1 C:2,1\n    A --> B --> C")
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
    "20k one line": "flowchart TD\n" + "A" * 20_000,
    "20k spaces in bracket": "flowchart TD\nA[" + " " * 20_000 + "x",
    "20k spaces then text": "flowchart TD\nA[x" + " " * 20_000 + "y",
    "nested brackets": "flowchart TD\nA" + "[" * 5_000 + "x" + "]" * 5_000,
    "open parens": "flowchart TD\nA" + "(" * 20_000,
    "shape openers": "flowchart TD\n" + "A[[[[[[[[[[[[[[[[[[[[" * 1_000,
    "unterminated quote": 'flowchart TD\nA["' + "x" * 20_000,
    "quote storm": 'flowchart TD\nA[' + '"a' * 10_000,
    "inline label spaces": "flowchart TD\nA -- " + " " * 20_000 + " x",
    "inline label dashes": "flowchart TD\nA -- " + "a- " * 7_000,
    "pipe label spaces": "flowchart TD\nA -->|" + " " * 20_000 + "x",
    "pipes": "flowchart TD\nA -->|" + "x |" * 7_000,
    "long chain": "flowchart TD\n" + " --> ".join(f"n{k}" for k in range(3_000)),
    "long ampersands": "flowchart TD\n" + " & ".join(f"n{k}" for k in range(3_000)) + " --> z",
    "many lines": "flowchart TD\n" + "\n".join("??? " * 10 for _ in range(3_000)),
    "many dashes": "flowchart TD\nA " + "-" * 20_000 + "> B",
    "many comments": "flowchart TD\n" + "%% 주석\n" * 5_000 + "A --> B",
}


@pytest.mark.parametrize("name", list(PATHOLOGICAL))
def test_pathological_input_finishes(name: str) -> None:
    started = time.perf_counter()
    chart, issues = read_flowchart(PATHOLOGICAL[name])
    assert time.perf_counter() - started < 5  # 보통은 0.1초 안 — 느린 기계에서도 넉넉하게
    assert chart is not None or issues  # 읽었거나 까닭을 낸다
    if chart is not None:
        format_flowchart(chart)
