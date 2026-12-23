"""Position tests — visible block text and where every piece of it comes from in the source."""

import random
from collections.abc import Iterator
from typing import Any

import pytest

from app.dialect import build_doc_tree, parse_document
from app.dialect.positions import TracedText, read_visible_text, trace_block
from app.dialect.tree import read_block_node
from app.dialect.types import ParsedDocument
from tests.synthetic import build_flowchart_source, build_long_source, build_random_source, mark_blocks

LEAF_TOKENS = ("heading_open", "paragraph_open", "table_open", "fence")


def find_leaves(parsed: ParsedDocument) -> list[int]:
    return [index for index, token in enumerate(parsed.tokens) if token.type in LEAF_TOKENS]


def join(traced: list[TracedText]) -> str:
    return "".join(text.lead + "".join(span.text for span in text.spans) for text in traced)


def trace_pieces(source: str, block: int = 0) -> list[tuple[str, str]]:
    """(화면 글 조각, 그 조각의 원문) — 글자 그대로인 조각은 둘이 같아야 한다."""
    parsed = parse_document(source)
    traced = trace_block(parsed, find_leaves(parsed)[block])
    assert traced is not None
    spans = [span for text in traced for span in text.spans]
    assert all(parsed.source[span.start : span.end] == span.text for span in spans if span.is_verbatim)
    return [(span.text, parsed.source[span.start : span.end]) for span in spans]


@pytest.mark.parametrize(
    ("source", "pieces"),
    [
        pytest.param("1. **1** kg\n", [("1", "1"), (" kg", " kg")], id="the list number is not the text 1"),
        pytest.param("[a](b)b\n", [("a", "a"), ("b", "b")], id="the link address is not the text b"),
        pytest.param('[a [b] c](u "b")b\n', [("a [b] c", "a [b] c"), ("b", "b")], id="brackets in a label and a title"),
        pytest.param("[r][b]b [r][]b [r]b\n\n[r]: /u\n[b]: /v\n", [("r", "r"), ("b ", "b "), ("r", "r"), ("b ", "b "), ("r", "r"), ("b", "b")], id="reference links"),
        pytest.param("[![b](b)](b)b\n", [("b", "b")], id="an image inside a link has no text"),
        pytest.param("<http://b.c/b>b\n", [("http://b.c/b", "http://b.c/b"), ("b", "b")], id="autolink"),
        pytest.param("`` a ` b `` ` c\nd `\n", [("a ` b", "a ` b"), (" ", " "), ("c", "c"), (" ", "\n"), ("d", "d")], id="code spans"),
        pytest.param("2\\*3 A&amp;B \\a & c\n", [("2", "2"), ("*", "\\*"), ("3 A", "3 A"), ("&", "&amp;"), ("B ", "B "), ("\\a", "\\a"), (" ", " "), ("&", "&"), (" c", " c")], id="escapes and entities are whole pieces"),
        pytest.param("> - 가 \n>   나  \n>   다\\\n>   라\n", [("가", "가"), (" ", " \n>   "), ("나", "나"), ("\n", "  \n>   "), ("다", "다"), ("\n", "\\\n>   "), ("라", "라")], id="line breaks take the head of the next line"),
        pytest.param("- 가\n\t나\n", [("가", "가"), (" ", "\n\t"), ("나", "나")], id="a tab across the list indent"),
        pytest.param("## *가* # {#b-aaaa} ##\n", [("가", "가"), (" #", " #")], id="heading marker and closing sequence"),
        pytest.param("가\n나 {#b-aaaa}\n---\n", [("가", "가"), (" ", "\n"), ("나", "나")], id="setext heading"),
        pytest.param("![가 **나**](asset:a-abcd1234) {#b-aaaa}\n", [("가 ", "가 "), ("나", "나")], id="figure caption"),
        pytest.param("***~~a~~** b*\n", [("a", "a"), (" b", " b")], id="nested emphasis"),
        pytest.param("a :icon[goggles] b \\:icon[x] c\n", [("a ", "a "), (" b ", " b "), (" c", " c")], id="icons have no text"),
        pytest.param("a <b>c</b> d<br>e\n", [("a ", "a "), ("c", "c"), (" d", " d"), ("e", "e")], id="raw html has no text"),
        pytest.param("1. 가\n\n   ```text\n   나\n     다\n   ```\n", [("나", "나"), ("\n", "\n   "), ("  다", "  다")], id="fence lines lose the list indent"),
        pytest.param(
            '1. 가\n\n   ```mermaid\n   flowchart TD\n     n1[" 가#quot;  <br> 나 "] -->|예| n2\n     n2 -- 아니오 --> n1\n   ```\n',
            [("가", "가"), ('"', "#quot;"), ("\n", "  <br> "), ("나", "나"), ("n2", "n2"), ("예", "예"), ("아니오", "아니오")],
            id="flowchart texts, a line break takes the spaces the reader drops",
        ),
    ],
)
def test_trace_finds_where_text_comes_from(source: str, pieces: list[tuple[str, str]]) -> None:
    assert trace_pieces(source, block=1 if "```" in source else 0) == pieces


def test_trace_reads_table_cells_and_their_place() -> None:
    source = "> | 가 \\| 나 | `x\\|y` |\n> |---|---|\n> | a<br>b ||\n> |  | c |\n> | d | ^^ |\n> | 끝 |\n"
    parsed = parse_document(source)

    traced = trace_block(parsed, find_leaves(parsed)[0])

    assert traced is not None
    assert [(text.lead, [span.text for span in text.spans], source[text.start : text.end]) for text in traced] == [
        ("", ["가 ", "|", " 나"], "가 \\| 나"),
        ("\t", ["x", "|", "y"], "`x\\|y`"),
        ("\n", ["a", "\n", "b"], "a<br>b"),  # 옆 칸까지 합친 칸
        ("\n", [], "  "),  # 빈 칸도 자리가 있다
        ("\t", ["c"], "c"),
        ("\n", ["d"], "d"),
        ("\n", ["끝"], "끝"),
        ("\t", [], ""),  # 파서가 채운 칸
    ]


def test_trace_reads_flowchart_texts_in_the_order_of_the_drawing() -> None:
    source = '> ```mermaid\n> flowchart TD\n>   B{둘} --> A\n>   A & B -->|" 함께 "| C[" "]\n>   A["먼저 적은 글"]\n>   A["마지막 글"]\n> ```\n'
    parsed = parse_document(source)

    traced = trace_block(parsed, find_leaves(parsed)[0])

    assert traced is not None
    assert [(text.lead, [span.text for span in text.spans], source[text.start : text.end]) for text in traced] == [
        ("", ["둘"], "둘"),
        ("\n", ["마지막 글"], "마지막 글"),  # 상자는 처음 나온 차례, 글은 마지막에 적은 것 — 원문 자리는 뒤로 간다
        ("\n", [], " "),  # 글 없는 상자도 자리가 있다
        ("\n", ["함께"], " 함께 "),
        ("\n", ["함께"], " 함께 "),  # 두 화살표가 한 글을 나눠 쓴다
    ]


def test_a_flowchart_that_cannot_be_drawn_is_traced_as_its_source() -> None:
    source = "```mermaid\nflowchat TD\n  A[가] --> B\n```\n"
    parsed = parse_document(source)

    traced = trace_block(parsed, find_leaves(parsed)[0])

    assert traced is not None and join(traced) == read_visible_text(read_block_node(parsed, find_leaves(parsed)[0])) == "flowchat TD\n  A[가] --> B"


def test_a_drawn_flowchart_can_be_traced_as_its_source_too() -> None:
    source = "> ```mermaid\n> flowchart TD\n>   A[가] --> B\n> ```\n"
    parsed = parse_document(source)

    traced = trace_block(parsed, find_leaves(parsed)[0], as_source=True)

    assert traced is not None and join(traced) == "flowchart TD\n  A[가] --> B"
    assert [source[span.start : span.end] for text in traced for span in text.spans] == ["flowchart TD", "\n> ", "  A[가] --> B"]


def test_a_text_cut_at_the_limit_is_placed_as_a_whole() -> None:
    source = f'```mermaid\nflowchart TD\n  A["{"가" * 600}"] --> B["나"]\n```\n'
    parsed = parse_document(source)

    traced = trace_block(parsed, find_leaves(parsed)[0])

    assert traced is not None and [[(span.text, span.is_verbatim) for span in text.spans] for text in traced] == [[("가" * 500, False)], [("나", True)]]


def test_trace_gives_up_when_a_marker_is_left_inside_the_text() -> None:
    parsed = parse_document("앞 {#b-aaaa} 가운데 {#b-bbbb}\n")  # 저장 전 글 — 저장하면 가운데 표지가 지워진다

    assert trace_block(parsed, find_leaves(parsed)[0]) is None


def test_trace_covers_the_visible_text_of_a_long_document() -> None:
    check_document(mark_blocks(build_long_source(30_000)), random.Random(1), step=20)


@pytest.mark.parametrize("seed", range(4))
def test_trace_covers_the_visible_text_of_random_markup(seed: int) -> None:
    rng = random.Random(seed)
    sources = [source for _ in range(150) if (source := build_random_source(rng)) is not None]

    assert len(sources) > 100 and sum(check_document(source, rng) for source in sources) > 100


@pytest.mark.parametrize("seed", range(3))
def test_trace_covers_the_visible_text_of_random_flowcharts(seed: int) -> None:
    rng = random.Random(seed)
    sources = [build_flowchart_source(rng) for _ in range(60)]

    assert sum(check_document(source, rng) for source in sources) >= 60


def check_document(source: str, rng: random.Random, *, step: int = 1) -> int:
    """모든 블록: 노드 하나만 읽어도 (번호 · 깊이만 빼고) 나무의 그 노드와 같고, 조각을 이으면 화면 글이다. step마다 하나는 원문의 글자 하나를 바꿔 본다 — 화면 글의 바로 그 글자만 바뀐다."""
    parsed = parse_document(source)
    leaves, nodes = find_leaves(parsed), list(iter_marked_nodes(build_doc_tree(parsed, steps="clause")["blocks"]))
    placed = {"number", "depth", "table_title"}  # what only the whole document knows
    assert [read_block_node(parsed, index) for index in leaves] == [{name: value for name, value in node.items() if name not in placed} for node in nodes]
    checked = 0
    for position, (index, node) in enumerate(zip(leaves, nodes, strict=True)):
        visible, traced = read_visible_text(node), trace_block(parsed, index)
        assert traced is not None and join(traced) == visible, source
        letters = find_letters(traced)
        if not letters or position % step:
            continue
        at, spot = rng.choice(letters)
        changed = parse_document(source[:spot] + "Q" + source[spot + 1 :])
        assert read_visible_text(read_block_node(changed, find_leaves(changed)[position])) == visible[:at] + "Q" + visible[at + 1 :], source
        checked += 1
    return checked


def find_letters(traced: list[TracedText]) -> list[tuple[int, int]]:
    """글자마다 (화면 글 자리, 원문 자리) — 참조 링크의 이름 r은 바꾸면 링크가 풀리니 뺀다."""
    found: list[tuple[int, int]] = []
    at = 0
    for text in traced:
        at += len(text.lead)
        for span in text.spans:
            if span.is_verbatim:
                found += [(at + offset, span.start + offset) for offset, char in enumerate(span.text) if char.isalpha() and char != "r"]
            at += len(span.text)
    return found


def iter_marked_nodes(blocks: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for node in blocks:
        if node.get("id") is not None:
            yield node
        for item in node.get("items", ()):
            yield from iter_marked_nodes(item["blocks"])
        yield from iter_marked_nodes(node.get("blocks", []))
