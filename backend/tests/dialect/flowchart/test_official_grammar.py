"""공식 문법 대조 — 우리가 쓴 글을 Mermaid 공식 문법 파일(flowchart.ebnf)의 렉서 규칙으로 따로 읽어 같은 상자 · 모양 · 글 · 화살표인지 본다.

문법 파일: tests/dialect/flowchart/flowchart.ebnf — mermaid-js/mermaid packages/diagram-flowchart/grammar/flowchart.ebnf(13.0.0)의 사본.
라이선스 MIT(Copyright (c) 2014 - 2026 Knut Sveidqvist) — 저작권 표시와 허락문 원문을 사본 머리에 그대로 두었다.
우리 읽개와 따로 짠 확인이다: 렉서 규칙 107개를 파일에서 그대로 읽어 토큰으로 나누고 문법의 Chain · Link · node 규칙으로 문장을 읽는다. 렉서 앞의 손질(주석 · 글자 코드 ·
"style…:…#…;"의 마지막 ";")은 파일 머리말대로다.
"""

import html
import random
import re
from pathlib import Path

import pytest

from app.dialect.flowchart.mermaid import format_flowchart, read_flowchart
from app.dialect.flowchart.types import Arrow, Box, Flowchart
from tests.dialect.flowchart.mermaid_samples import CASES, make_hard_text, make_structured_flowchart

STRICTER_IDS = {"default"}  # 공식 문법은 id로 읽지만 classDef · linkStyle의 낱말이라 우리는 거절한다(일부러 더 엄격)
GRAMMAR = Path(__file__).with_name("flowchart.ebnf")
SHAPES = {"SQS": ("SQE", "process"), "DIAMOND_START": ("DIAMOND_STOP", "decision"), "STADIUMSTART": ("STADIUMEND", "terminal")}
ID_TOKENS = {"NUM", "NODE_STRING", "DOWN", "MINUS", "DEFAULT", "COMMA", "COLON", "AMP", "BRKT", "MULT", "UNICODE_TEXT"}


def load_lexer_rules() -> list[tuple[list[str], str, re.Pattern[str], str]]:
    source = GRAMMAR.read_text(encoding="utf-8")
    lexer = source[source.index("@lexer") : source.index("@trivia")]
    lexer = re.sub(r"\(\*.*?\*\)", "", lexer, flags=re.S)
    rules = []
    for found in re.finditer(r"^(?:<([^>]+)>\s+)?([A-Za-z_]+|-)\s+/((?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\])+)/([^;]*);", lexer, flags=re.M | re.S):
        modes, name, pattern, action = found.groups()
        mode_list = [mode.strip() for mode in modes.split(",")] if modes else ["INITIAL"]
        pattern = re.sub(r"\n\s+", "", pattern) if name == "UNICODE_TEXT" else pattern
        pattern = pattern.replace('[^[\\](){}|"]', '[^\\[\\](){}|"]')  # JS 정규식의 [ 를 파이썬에 맞게
        rules.append((mode_list, name, re.compile(pattern), action))
    return rules


RULES = load_lexer_rules()


def lex(text: str) -> list[tuple[str, str]]:
    pos, stack, tokens, pushed_once = 0, ["INITIAL"], [], False
    while pos < len(text):
        for modes, name, pattern, action in RULES:
            if stack[-1] not in modes and "*" not in modes:
                continue
            found = pattern.match(text, pos)
            if not found or (found.end() == pos and name != "NODIR"):
                continue
            pushed = re.search(r"push(?:-once)?\((\w+)\)", action)
            if re.search(r"\bpop\b", action) and len(stack) > 1:  # 처음 상태는 빠지지 않는다(jison popState)
                stack.pop()
            if pushed and not ("push-once" in action and pushed_once):
                stack.append(pushed.group(1))
                pushed_once = pushed_once or "push-once" in action
            if name != "-":
                tokens.append((name, found.group()))
            pos = found.end()
            break
        else:
            raise SyntaxError(f"no lexer rule at {pos}: {text[pos : pos + 30]!r} in {stack}")
    return tokens


def read_officially(text: str) -> tuple[str, dict[str, tuple[str, str]], list[tuple[str, str, str]], dict[str, str]]:
    """머리 → 문장들. 문장은 Chain 하나(node { Link node })나, 풍선 글 · 여는 창이 없는 Click 하나(click id href "주소")."""
    body = "\n".join(line.strip() for line in text.split("\n") if not re.match(r"^[^\S\n]*%%(?!\{)[^\n]+", line)) + "\n"  # 주석은 렉서 앞에서 없어진다
    for word in ("style", "classDef"):  # 색을 적는 줄을 고치려는 손질 — 글에 든 낱말도 가리지 않는다
        body = re.sub(word + r".*:\S*#.*;", lambda found: found.group()[:-1], body)
    body = re.sub(r"#(\w+);", lambda found: f"\x02{found.group(1)}\x03", body)  # "#name;"은 라벨 밖 규칙에 걸리지 않는 글로
    tokens = lex(body)
    pos = 0

    def peek() -> str:
        return tokens[pos][0] if pos < len(tokens) else "END"

    def take(name: str) -> str:
        nonlocal pos
        if peek() != name:
            raise SyntaxError(f"expected {name}, got {tokens[pos : pos + 3]}")
        pos += 1
        return tokens[pos - 1][1]

    def skip_spaces() -> None:
        nonlocal pos
        while peek() == "SPACE":
            pos += 1

    def read_label(end: str | None, kind: str = "TEXT") -> str:
        text_ = take("STR" if peek() == "STR" else kind)
        while peek() == kind:
            text_ += take(kind)
        if end is not None:
            take(end)
        parts = re.split(r"<br\s*/?>", text_)
        return "\n".join(html.unescape(re.sub("\x02(\\w+)\x03", lambda f: f"&#{f[1]};" if f[1].isdigit() else f"&{f[1]};", part)).strip() for part in parts)

    boxes: dict[str, tuple[str, str]] = {}
    arrows: list[tuple[str, str, str]] = []
    links: dict[str, str] = {}
    known: set[str] = set()

    def read_node() -> str:
        nonlocal pos
        name = ""
        while peek() in ID_TOKENS:
            name += tokens[pos][1]
            pos += 1
        if not name:
            raise SyntaxError(f"no id at {tokens[pos : pos + 3]}")
        if peek() in SHAPES:
            opener = peek()
            pos += 1
            end, kind = SHAPES[opener]
            boxes[name] = (kind, read_label(end))
        skip_spaces()
        known.add(name)
        return name

    take("GRAPH")
    direction = take("DIR").strip()
    while pos < len(tokens):
        if peek() in ("NEWLINE", "SPACE", "SEMI"):
            pos += 1
            continue
        if peek() == "CLICK":
            box_id = take("CLICK")
            if peek() == "HREF":
                take("HREF")
            address = take("STR")
            if box_id not in known:  # 앞에 없는 상자의 링크는 버려진다
                raise SyntaxError(f"click on an unknown box: {box_id}")
            links[box_id] = address
            if peek() not in ("NEWLINE", "SEMI", "END"):
                raise SyntaxError(f"another click: {tokens[pos : pos + 3]}")
            continue
        before = read_node()
        while peek() in ("LINK", "START_LINK"):
            label = ""
            if peek() == "START_LINK":  # A -- 글 --> B
                opening = take("START_LINK").strip()
                label = read_label(None, "EDGE_TEXT")
            else:
                opening = "--"
            link = take("LINK").strip()
            if opening != "--" or not re.fullmatch("--+>", link):  # 긴 화살표(--->)도 같은 화살표다
                raise SyntaxError(f"another link: {opening} {link}")
            if peek() == "PIPE":
                take("PIPE")
                label = read_label("PIPE")
                skip_spaces()
            after = read_node()
            arrows.append((before, after, label))
            before = after
        if peek() not in ("NEWLINE", "SEMI", "END"):
            raise SyntaxError(f"statement does not end: {tokens[pos : pos + 3]}")
    return direction, boxes, arrows, links


def is_read_the_same(chart: Flowchart) -> bool:
    direction, boxes, arrows, links = read_officially(format_flowchart(chart))
    return (
        direction == chart.direction
        and boxes == {b.id: (b.kind, b.text) for b in chart.boxes}
        and arrows == [(a.source, a.target, a.text) for a in chart.arrows]
        and links == {b.id: f"#{b.link}" for b in chart.boxes if b.link}
    )


def test_the_grammar_file_gives_all_lexer_rules() -> None:
    assert len(RULES) == 107  # 문법 파일을 바꿔 끼우면 렉서 규칙 수가 달라진다 — 아래 대조의 기준이 바뀌니 눈으로 본다


@pytest.mark.parametrize("name", list(CASES))
def test_cases_are_read_the_same_by_the_official_lexer(name: str) -> None:
    chart, issues = read_flowchart(CASES[name])
    assert chart is not None and issues == []
    assert is_read_the_same(chart), format_flowchart(chart)


def test_hard_labels_are_read_the_same() -> None:
    rng = random.Random(5)
    for _ in range(3000):
        text = make_hard_text(rng)
        chart = Flowchart(
            rng.choice(("TD", "LR")),
            (Box("n1", rng.choice(("process", "decision", "terminal")), text, link=rng.choice((None, "b-a1b2"))), Box("n2", "process", "나", link="b-end1")),
            (Arrow("n1", "n2", text), Arrow("n2", "n1")),
        )
        assert is_read_the_same(chart), (text, format_flowchart(chart))


@pytest.mark.parametrize("text", ["direction TB", "Flow direction TBD", "redirection LR", "direction TB로 바꾼다", "direction\N{NO-BREAK SPACE}RL"])
def test_a_label_that_sounds_like_a_direction_is_read_the_same(text: str) -> None:
    """방향 지시 규칙에는 낱말 경계가 없다 — 글 어디에 있든 줄 전체를 방향으로 읽는다."""
    raw = f'flowchart TD\n    a["{text}"]'
    chart = Flowchart("TD", (Box("a", "process", text),), ())

    assert [issue.code for issue in read_flowchart(raw)[1]] == ["flowchart_syntax"]  # 손으로 그대로 적었으면 막고
    assert is_read_the_same(chart), format_flowchart(chart)  # 우리가 쓸 때는 코드로 적는다


@pytest.mark.parametrize("text", ['style:"가"', "lifestyle:<b>", 'classDef 가:"나" 다', "style::\\n", 'style &:"가"', "style:&lt;", "style 가:나"])
def test_a_code_after_a_colon_beside_a_style_word_is_read_the_same(text: str) -> None:
    """렉서 앞에서 마지막 ";"가 떨어지는 줄 — 그 낱말이 글에 있든 같은 줄의 상자 id에 있든 콜론까지 코드로 적는다."""
    boxes = (Box("a", "process", text), Box("style1", "decision", '가:"나"'))
    chart = Flowchart("TD", boxes, (Arrow("style1", "a", '다:"라"'), Arrow("a", "a", text)))

    assert is_read_the_same(chart), format_flowchart(chart)
    assert read_flowchart(format_flowchart(chart))[1] == []


def read_by_hand(line: str) -> tuple[list[str], bool]:
    """사람이 적은 줄 하나 — (우리가 낸 이슈, 공식 문법으로도 같은 상자 · 화살표인지)."""
    source = f"flowchart TD\n{line}"
    chart, issues = read_flowchart(source)
    assert chart is not None or issues
    boxes = {box.id: (box.kind, box.text) for box in chart.boxes if box.span is not None} if chart is not None else {}
    arrows = [(arrow.source, arrow.target, arrow.text) for arrow in chart.arrows] if chart is not None else []
    links = {box.id: f"#{box.link}" for box in chart.boxes if box.link} if chart is not None else {}
    try:
        is_same = read_officially(source)[1:] == (boxes, arrows, links)
    except SyntaxError:
        is_same = False
    return [issue.code for issue in issues], is_same


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("a[~~~가] --> b", id="three tildes are a link in every text"),
        pytest.param("a{ ~~~ } --> b", id="after a blank too"),
        pytest.param("a([~~~~가]) --> b", id="or four"),
        pytest.param("a -->|~~~가| b", id="and in an arrow text"),
        pytest.param("a -- No--> b", id="the o goes to the arrow head"),
        pytest.param('a["가"]--box--> b', id="and the x"),
        pytest.param("x--> b", id="even when it is the whole box id"),
        pytest.param('a["가"]--qa@나--> b', id="a link id ends at the at sign"),
        pytest.param('a["style:#quot;가#quot;"] --> b', id="the last semicolon of a style line is dropped"),
        pytest.param('style1["가:#quot;나#quot;"] --> b', id="the word may be in the box id"),
        pytest.param('a["classDef"] -->|"가:#35;"| b', id="or in another text of the line"),
    ],
)
def test_a_text_the_official_grammar_reads_differently_is_reported(line: str) -> None:
    assert read_by_hand(line) == (["flowchart_syntax"], False)


# 겹쳐 적은 글자 참조(&#35;)와 없는 이름(#a;)은 뺐다 — 우리는 풀거나 그대로 두고 Mermaid는 다르게 보이지만, 글자 하나의 차이라 막지 않는다
HAND_PIECES = ["/", "\\", "~~~", "~", "-", "--", "=", "==", ".", "<", ">", "x", "o", "v", "too", "#quot;", ";", ":", ":::", "@", "%", "*", "+", "'", "end", "style", "classDef", "click"]
HAND_PIECES += ["direction", " TB", " ", "가", "a", "1", "<br>", "#35;", "&lt;", "[", "]", "(", ")", "{", "}", "|", "?"]
HAND_LINES = ["a[{}] --> b", "a{{{}}} --> b", "a([{}]) --> b", 'a["{}"] --> b', "a -->|{}| b", 'a -->|"{}"| b', "a -- {} --> b", "a -- {}--> b", 'a["가"]--{}--> b', "a --> {}-->b"]


def test_a_text_written_by_hand_is_read_the_same_or_reported() -> None:
    """따옴표가 없거나 화살표 안에 적은 글이라도, 우리가 아무 말 없이 읽었으면 공식 문법도 같은 상자 · 글 · 화살표로 읽는다."""
    rng = random.Random(7)
    silent = 0
    for _ in range(12_000):
        line = rng.choice(HAND_LINES).format("".join(rng.choices(HAND_PIECES, k=rng.randint(1, 5))))
        issues, is_same = read_by_hand(line)
        assert issues or is_same, line
        silent += not issues
    assert silent > 5_000


CLICK_LINES = ['a --> b\nclick {}', 'click {}\na --> b', "a --> b; click {}", "a --> b\nclick {}; b --> a", "style1 --> b\nclick {}"]
# 자리마다 (맞는 것, 틀릴 수 있는 것들) — 상자 · 틈 · href · 주소 · 뒤에 붙은 것
CLICK_SLOTS = [
    ("a", ["b", "style1", "c", "end", "a,b", "가", ""]),
    (" ", ["  ", "\t", ""]),
    ("href ", ["", "href  ", "href\t", "href", "call ", "cb "]),
    ('"#b-a1b2"', ['"#b-A1"', '"#b-a1"', '"https://a.example"', '"#a1;"', '"글"', "#b-a1b2", '"', '"#b-a1b2" "글"']),
    ("", [" ", ";", " ;", " _blank", "_blank", '"글"', "%%", " --> b"]),
]


def test_a_click_line_written_by_hand_is_read_the_same_or_reported() -> None:
    """문서 안의 표지로 가는 것만 읽는다 — 말없이 읽은 줄은 공식 문법도 같은 상자의 같은 주소로 읽는다."""
    rng = random.Random(8)
    silent = 0
    for _ in range(6_000):
        body = "".join(good if rng.random() < 0.75 else rng.choice(others) for good, others in CLICK_SLOTS)
        line = rng.choice(CLICK_LINES).format(body)
        issues, is_same = read_by_hand(line)
        assert issues or is_same, line
        silent += not issues
    assert silent > 500


def test_structured_flowcharts_are_read_the_same() -> None:
    rng = random.Random(5)
    for _ in range(100):
        assert is_read_the_same(make_structured_flowchart(rng, rng.randint(3, 40)))


@pytest.mark.parametrize("box_id", ["end", "end1", "end_1", "end-1", "style-a", "a-end", "1", "1a", "1end", "x", "o1", "v", "A-B", "default", "call", "_self", "graph2", "class-1"])
def test_ids_we_accept_are_ids_the_official_grammar_accepts(box_id: str) -> None:
    source = f"flowchart TD\n{box_id} --> b"
    chart, _ = read_flowchart(source)
    ours = chart is not None and any(box.id == box_id for box in chart.boxes)
    try:
        theirs = read_officially(source)[2] == [(box_id, "b", "")]
    except SyntaxError:
        theirs = False
    if ours != theirs:  # 우리가 더 엄격한 것만 허용 — 공식이 못 읽는 id를 우리가 받으면 쓴 글이 다른 그림이 된다
        assert theirs and not ours and box_id in STRICTER_IDS, box_id
