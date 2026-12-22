"""Block marker tests — ensure_block_ids adds, renews and removes markers once and keeps the lone marker of an AI draft, a marker line glued to its table or fence is
split again, and two rounds of edits become one."""

import random
from collections.abc import Callable

import pytest

from app.dialect import TextEdit, apply_edits, compose_edits, ensure_block_ids, new_block_id, parse_document, split_glued_markers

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


def test_ensure_renews_the_whole_marker_not_only_its_id() -> None:
    src = "가 {#b-aaaa}\n\n가 {#b-aaaa .ai-draft}\n"

    [edit] = ensure_block_ids(parse_document(src), make_id=ids("b-cccc"))

    # the editor lays this outside its undo history: undoing the paste then takes the replaced marker away whole, while new letters inside the old marker would stay behind
    assert (src[edit.start : edit.end], edit.text) == ("{#b-aaaa .ai-draft}", "{#b-cccc .ai-draft}")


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


@pytest.mark.parametrize(
    "src, out",
    [
        ("글 {#b-aaaa}\n\n{#b-dddd .ai-draft}\n\n끝 {#b-bbbb}\n", None),  # only its text was deleted — an undo or new text there finds it again
        ("글 {#b-aaaa}\n\n {#b-dddd .ai-draft}\n", None),
        ("{#b-dddd .ai-draft}\n\n{#b-dddd .ai-draft}\n", "\n{#b-dddd .ai-draft}\n"),  # one is enough
        ("글\n{#b-dddd .ai-draft}\n", "글 {#b-dddd .ai-draft}\n"),  # touching: what is left of the paragraph it ended
        ("{#b-dddd .ai-draft}\n글\n", "\n글 {#b-dddd .ai-draft}\n"),
        ("글\n{#b-dddd .ai-draft}\n\n끝 {#b-dddd .ai-draft}\n", "글 {#b-0001 .ai-draft}\n\n끝 {#b-dddd .ai-draft}\n"),  # its id is in use: the mark stays, the id is new
        ("{#b-dddd .ai-draft}\n\n글 {#b-dddd}\n", "\n글 {#b-dddd}\n"),  # confirmed elsewhere under the same id
        ("{#b-dddd}\n\n글 {#b-aaaa}\n", "\n글 {#b-aaaa}\n"),  # a plain one belongs to nothing
    ],
)
def test_a_lone_draft_marker_waits_for_its_text(src: str, out: str | None) -> None:
    once = ensure(src, ids("b-0001"))

    assert once == (src if out is None else out)
    assert ensure_block_ids(parse_document(once)) == []


@pytest.mark.parametrize("mark", ["", " .ai-draft"])
@pytest.mark.parametrize(
    "apart",
    [
        "{#b-aaaa}\n| a |\n|---|\n| 1 |\n",
        "{#b-aaaa}\n```mermaid\nflowchart TD\n```\n",
        "글 {#b-bbbb}\n\n{#b-aaaa}\n~~~\n코드\n~~~\n",
        "- 항목 {#b-bbbb}\n\n  {#b-aaaa}\n  | a |\n  |---|\n",
        "> {#b-aaaa}\n> | a |\n> |---|\n",
    ],
    ids=["table", "flowchart", "fence", "table in a list item", "table in a quote"],
)
def test_a_marker_line_glued_to_its_block_is_split_again(apart: str, mark: str) -> None:
    apart = apart.replace("{#b-aaaa}", f"{{#b-aaaa{mark}}}")
    [line] = [line for line in apart.split("\n") if "b-aaaa" in line]
    head = line[: line.index("{")]
    glued = apart.replace(line + "\n" + head, line)  # Backspace at the start of the block's first line

    assert glued != apart and ensure(glued) != apart  # the markers alone cannot tell
    assert apply_edits(glued, split_glued_markers(parse_document(glued))) == apart
    assert split_glued_markers(parse_document(apart)) == []


def test_text_after_a_marker_is_only_split_off_when_a_block_starts_there() -> None:
    for src in ("{#b-aaaa} 글\n", "글 {#b-aaaa}| a |\n|---|\n", "{#b-aaaa}\n", "글 {#b-aaaa}\n", "{#b-aaaa} `코드`\n"):
        assert split_glued_markers(parse_document(src)) == []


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


def test_composed_edits_give_what_the_two_rounds_gave() -> None:
    rng = random.Random(3)

    def draw_edits(text: str) -> list[TextEdit]:
        places = sorted(rng.randint(0, len(text)) for _ in range(rng.randint(0, 4) * 2))
        return [TextEdit(start, end, rng.choice(("", "X", "YZ", text[start:end]))) for start, end in zip(places[::2], places[1::2], strict=True)]

    for _ in range(5_000):
        text = "abcdefghij"[: rng.randint(0, 10)]
        first = draw_edits(text)
        middle = apply_edits(text, first)
        second = draw_edits(middle)

        composed = compose_edits(len(text), first, second)

        assert apply_edits(text, composed) == apply_edits(middle, second), (text, first, second)
        assert composed == sorted(composed, key=lambda edit: (edit.start, edit.end))
        assert all(left.end < right.start for left, right in zip(composed, composed[1:], strict=False))  # edits that touch are one
    assert compose_edits(3, [], []) == []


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
