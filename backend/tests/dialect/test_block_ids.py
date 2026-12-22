"""Block marker tests — ensure_block_ids adds, renews and removes markers once."""

import random
from collections.abc import Callable

import pytest

from app.dialect import TextEdit, apply_edits, ensure_block_ids, new_block_id, parse_document

SRC = (
    "# 1 목적\n"
    "\n"
    "제목\n"
    "=====\n"
    "\n"
    "문단 첫 줄\n"
    "둘째 줄\n"
    "\n"
    "| a | b |\n"
    "|---|---|\n"
    "| 1 | 2 |\n"
    "\n"
    "```mermaid\n"
    "flowchart TD\n"
    "```\n"
    "\n"
    "1. 단계\n"
)


def ids(*values: str) -> Callable[[], str]:
    pending = iter(values)
    return lambda: next(pending)


def ensure(src: str, make_id: Callable[[], str] = new_block_id) -> str:
    return apply_edits(src, ensure_block_ids(parse_document(src), make_id=make_id))


def test_ensure_adds_markers_once() -> None:
    out = ensure(SRC, ids("b-0001", "b-0002", "b-0003", "b-0004", "b-0005", "b-0006"))

    assert all(b.id for b in parse_document(out).blocks) and ensure_block_ids(parse_document(out)) == []
    assert "제목 {#b-0002}\n=====" in out
    assert out == (
        "# 1 목적 {#b-0001}\n\n제목 {#b-0002}\n=====\n\n문단 첫 줄\n둘째 줄 {#b-0003}\n\n"
        "{#b-0004}\n| a | b |\n|---|---|\n| 1 | 2 |\n\n{#b-0005}\n```mermaid\nflowchart TD\n```\n\n1. 단계 {#b-0006}\n")


def test_ensure_copies_the_list_and_quote_head_for_line_markers() -> None:
    src = "1. 단계 {#b-aaaa}\n\n   | a |\n   |---|\n\n> | q |\n> |---|\n"

    out = ensure(src, ids("b-0001", "b-0002"))

    assert out == "1. 단계 {#b-aaaa}\n\n   {#b-0001}\n   | a |\n   |---|\n\n> {#b-0002}\n> | q |\n> |---|\n"
    assert {b.id: b.kind for b in parse_document(out).blocks} == {"b-aaaa": "paragraph", "b-0001": "table", "b-0002": "table"}


def test_ensure_puts_heading_marker_before_the_closing_sequence() -> None:
    assert ensure("## 제목 ##\n", ids("b-0001")) == "## 제목 {#b-0001} ##\n"


def test_ensure_renews_duplicate() -> None:
    src = "가 {#b-aaaa}\n\n나 {#b-aaaa}\n"

    assert apply_edits(src, ensure_block_ids(parse_document(src), make_id=ids("b-cccc"))) == "가 {#b-aaaa}\n\n나 {#b-cccc}\n"


def test_ensure_renews_a_duplicated_line_marker() -> None:
    src = "{#b-aaaa}\n| a |\n|---|\n\n가 {#b-aaaa}\n"

    assert ensure(src, ids("b-cccc")) == "{#b-aaaa}\n| a |\n|---|\n\n가 {#b-cccc}\n"


def test_ensure_draws_ids_that_are_not_in_the_source() -> None:
    src = "가 {#b-aaaa}\n나 {#b-bbbb}\n\n다\n"

    assert ensure(src, ids("b-aaaa", "b-bbbb", "b-dddd")) == "가\n나 {#b-bbbb}\n\n다 {#b-dddd}\n"


def test_ensure_drops_mid_paragraph_marker() -> None:
    src = "앞 {#b-aaaa}\n뒤 {#b-bbbb}\n"

    assert apply_edits(src, ensure_block_ids(parse_document(src))) == "앞\n뒤 {#b-bbbb}\n"


def test_ensure_removes_orphan_marker_line() -> None:
    src = "{#b-aaaa}\n\n문단 {#b-bbbb}\n"

    assert apply_edits(src, ensure_block_ids(parse_document(src))) == "\n문단 {#b-bbbb}\n"


def test_ensure_blanks_an_orphan_marker_line_between_paragraph_lines() -> None:
    # 지우면 두 문단이 하나로 붙는다 — 빈 줄로 남겨 저장 한 번에 끝나게 한다.
    src = "앞 {#b-aaaa}\n{#b-cccc}\n{#b-dddd}\n뒤 {#b-bbbb}\n"

    out = ensure(src)

    assert out == "앞 {#b-aaaa}\n\n뒤 {#b-bbbb}\n" and ensure_block_ids(parse_document(out)) == []


def test_ensure_leaves_a_clean_source_alone() -> None:
    clean = ensure(SRC)

    assert ensure_block_ids(parse_document(clean)) == []
    assert ensure(clean) == clean


def test_new_block_id_shape() -> None:
    made = {new_block_id() for _ in range(50)}

    assert all(len(i) == 6 and i.startswith("b-") and i[2:].isalnum() and i[2:] == i[2:].lower() for i in made)
    assert len(made) > 40


def test_apply_edits_rejects_overlap() -> None:
    assert apply_edits("abcdef", [TextEdit(4, 6, "X"), TextEdit(0, 1, "")]) == "bcdX"
    with pytest.raises(ValueError):
        apply_edits("abcdef", [TextEdit(0, 3, ""), TextEdit(2, 4, "")])
    with pytest.raises(ValueError):
        apply_edits("abc", [TextEdit(2, 9, "")])


@pytest.mark.parametrize("src", ["문단\n     >\n", "문단\n\t>\n", "- 항목\n        >\n", "문단\n     >\n     >\n"])
def test_ensure_keeps_the_marker_of_a_paragraph_that_ends_with_an_indented_quote_sign(src: str) -> None:
    """네 칸 넘게 들여쓴 ">"는 인용이 아니라 앞 문단에 이어진 글이다 — 그 뒤에 단 표지를 표지만 있는 줄로 읽으면 다음 저장이 같은 표지를 두 번 지우려다 깨졌다."""
    once = ensure(src, ids("b-0001"))

    assert [b.id for b in parse_document(once).blocks] == ["b-0001"]
    assert ensure_block_ids(parse_document(once)) == []


def test_ensure_never_builds_overlapping_edits() -> None:
    lines = [">", "     >", "문단", "", "- 항목", "  이어짐", "{#b-aaaa}", "> {#b-bbbb}", "     > {#b-cccc}", "글 {#b-dddd}", "| a |", "|---|", "```", ":::note", ":::", "1. x", "# h", "===", "\t>", "- >"]
    rng = random.Random(7)  # 고정 씨앗 — 줄을 아무렇게나 이어 붙여도 저장이 두 번 다 된다

    for _ in range(3_000):
        src = "\n".join(rng.choice(lines) for _ in range(rng.randint(1, 7))) + "\n"
        ensure(ensure(src))
