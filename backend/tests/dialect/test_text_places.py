"""Text places tests — every character drawn in the preview knows the source character it came from, in UTF-16."""

import random

from app.dialect import build_doc_tree, iter_nodes, list_text_places, parse_document
from app.dialect.positions import read_visible_text
from tests.synthetic import build_random_source


def cut(source: str, start: int, end: int) -> str:
    """The slice a browser string would give."""
    data = source.encode("utf-16-le")
    return data[start * 2 : end * 2].decode("utf-16-le")


def read_places(source: str) -> list[tuple[int, list[tuple[int, str]]]]:
    return [(place.line, [(at, cut(source, start, end)) for at, _, start, end in place.spans]) for place in list_text_places(parse_document(source))]


def test_marks_links_and_escapes_are_left_out_of_the_places() -> None:
    source = "# 배출 {#b-aaaa}\n\n😀 **배출 밸브**를 연다([5.1](#b-aaaa) 참조). a\\*b\n\n- 멈춘다\n"

    assert read_places(source) == [
        (0, [(0, "배출")]),
        (2, [(0, "😀 "), (3, "배출 밸브"), (8, "를 연다("), (13, "5.1"), (16, " 참조). a"), (23, "\\*"), (24, "b")]),
        (4, [(0, "멈춘다")]),
    ]


def test_table_cells_and_code_have_places_and_a_flowchart_has_none() -> None:
    source = "| 가 | 나 |\n|---|---|\n| x | **y** |\n\n```\nab\ncd\n```\n\n```mermaid\nflowchart TD\n  A[가] --> B[나]\n```\n"

    assert read_places(source) == [(0, [(0, "가"), (2, "나"), (4, "x"), (6, "y")]), (4, [(0, "ab\ncd")])]


def test_places_agree_with_the_drawn_text_on_random_markup() -> None:
    rng = random.Random(20261229)
    seen = 0
    for _ in range(400):
        source = build_random_source(rng)
        if source is None:
            continue
        parsed = parse_document(source)
        tree = build_doc_tree(parsed, steps=None)
        drawn = {node["line"]: read_visible_text(node) for kind in ("heading", "para", "figure", "table", "code") for node in iter_nodes(tree, kind)}
        for place in list_text_places(parsed):
            if place.line not in drawn:
                continue
            text = drawn[place.line]
            assert place.length == len(text.encode("utf-16-le")) // 2
            for at, size, start, end in place.spans:
                if size == end - start and size > 1:  # 한 글자짜리는 줄바꿈이 빈칸이 된 것일 수 있다
                    assert cut(text, at, at + size).replace(" ", "\n") == cut(parsed.source, start, end).replace(" ", "\n")
                    seen += 1
    assert seen > 200
