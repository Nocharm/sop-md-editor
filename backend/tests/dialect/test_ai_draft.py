"""AI draft mark tests (D73) — the `.ai-draft` class inside a block marker: read on every block kind, the blocking check and its confirm fix,
the mark following a copied or merged paragraph, and random sources where marking a source never takes the mark off the text it was on. A mark that lost its
text to an edit is found again by comparing with the source saved before — test_draft_marks.py."""

import random
from collections.abc import Iterable
from typing import Any

import pytest

from app.dialect import (
    DRAFT_MARK,
    ParsedDocument,
    add_draft_mark,
    apply_edits,
    build_confirm_edits,
    build_doc_tree,
    check_dialect,
    ensure_block_ids,
    find_draft_mark,
    parse_document,
    remove_draft_marks,
    render_html,
    restore_draft_marks,
)
from app.dialect.markers import MARKER_RE
from tests.synthetic import build_random_markup, mark_blocks

KINDS = {
    "heading": ("# 목적 {#b-aaaa .ai-draft}\n", "heading"),
    "paragraph": ("칭량한다. {#b-aaaa .ai-draft}\n", "paragraph"),
    "setext heading": ("목적 {#b-aaaa .ai-draft}\n====\n", "heading"),
    "multi-line paragraph": ("첫 줄\n둘째 줄 {#b-aaaa .ai-draft}\n", "paragraph"),
    "table": ("{#b-aaaa .ai-draft}\n| a | b |\n|---|---|\n| 1 | 2 |\n", "table"),
    "fence": ("{#b-aaaa .ai-draft}\n```text\n코드\n```\n", "fence"),
    "flowchart": ('{#b-aaaa .ai-draft}\n```mermaid\nflowchart TD\n    n1["가"]\n```\n', "fence"),
    "paragraph in a quote": ("> 칭량한다. {#b-aaaa .ai-draft}\n", "paragraph"),
    "table in a list item": ("1. 단계 {#b-bbbb}\n\n   {#b-aaaa .ai-draft}\n   | a |\n   |---|\n   | 1 |\n", "table"),
    "paragraph in a box": ("::: note\n칭량한다. {#b-aaaa .ai-draft}\n:::\n", "paragraph"),
}


def strip_draft(node: Any, *, with_cell_text: bool = False) -> Any:
    """The doc tree without its draft flags — what the same source reads as once the mark is gone. A marker inside a table cell is text there, and confirming
    takes the mark out of that text too: with_cell_text leaves it out on both sides."""
    if isinstance(node, dict):
        is_cells = with_cell_text and node.get("t") == "table"
        left_out = ("draft", "shares") if is_cells else ("draft",)  # the widths follow the text of the cells
        return {key: strip_mark_text(value) if is_cells else strip_draft(value, with_cell_text=with_cell_text) for key, value in node.items() if key not in left_out}
    if isinstance(node, list):
        return [strip_draft(value, with_cell_text=with_cell_text) for value in node]
    return node


def strip_mark_text(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: strip_mark_text(value) for key, value in node.items()}
    if isinstance(node, list):
        return [strip_mark_text(value) for value in node]
    return node.replace(DRAFT_MARK, "") if isinstance(node, str) else node


def find_drafts(node: Any) -> list[str]:
    if isinstance(node, dict):
        return ([str(node["id"])] if node.get("draft") else []) + [found for value in node.values() for found in find_drafts(value)]
    if isinstance(node, list):
        return [found for value in node for found in find_drafts(value)]
    return []


@pytest.mark.parametrize("source, kind", KINDS.values(), ids=KINDS.keys())
def test_a_draft_marker_is_read_on_every_block_kind(source: str, kind: str) -> None:
    parsed = parse_document(source)

    [block] = [block for block in parsed.blocks if block.id == "b-aaaa"]
    assert (block.kind, block.is_draft) == (kind, True)
    assert [other.is_draft for other in parsed.blocks if other.id != "b-aaaa"] in ([], [False])
    tree = build_doc_tree(parsed, steps="clause")
    assert find_drafts(tree) == ["b-aaaa"]
    assert 'data-block-id="b-aaaa" data-ai-draft="true"' in render_html(tree, icons={})
    assert strip_draft(tree) == strip_draft(build_doc_tree(parse_document(remove_draft_marks(source)), steps="clause"))  # the mark is the only difference


def test_a_marker_without_the_mark_has_no_draft_flag() -> None:
    tree = build_doc_tree(parse_document("칭량한다. {#b-aaaa}\n\n{#b-bbbb}\n| a |\n|---|\n"), steps="clause")

    assert find_drafts(tree) == [] and "data-ai-draft" not in render_html(tree, icons={})


@pytest.mark.parametrize("marker", ["{#b-aaaa .other}", "{#b-aaaa .ai-draft .other}", "{#b-aaaa .ai-draft2}", "{#b-aaaa  .ai-draft}", "{#b-aaaa .AI-draft}", "{#b-aaaa.ai-draft}"])
def test_another_class_in_a_marker_stays_text(marker: str) -> None:
    parsed = parse_document(f"칭량한다. {marker}\n")

    assert [(block.id, block.is_draft) for block in parsed.blocks] == [(None, False)]
    assert marker in render_html(build_doc_tree(parsed, steps="clause"), icons={}).replace("&amp;", "&")
    assert check_dialect(parsed) == []


@pytest.mark.parametrize("source, kind", KINDS.values(), ids=KINDS.keys())
def test_an_unconfirmed_draft_blocks_and_its_fix_only_removes_the_mark(source: str, kind: str) -> None:
    parsed = parse_document(source)

    [issue] = [issue for issue in check_dialect(parsed) if issue.code == "ai_draft"]

    assert (issue.severity, issue.block_id, dict(issue.args)) == ("block", "b-aaaa", {})
    [edit] = issue.fix
    assert parsed.source[edit.start : edit.end] == DRAFT_MARK and edit.text == ""
    confirmed = apply_edits(source, issue.fix)
    assert confirmed == source.replace(DRAFT_MARK, "")
    after = parse_document(confirmed)
    assert [block.is_draft for block in after.blocks] == [False] * len(after.blocks)
    assert [i.code for i in check_dialect(after)] == [i.code for i in check_dialect(parsed) if i.code != "ai_draft"]  # a code fence is blocked by its own check
    assert ensure_block_ids(after) == []


def test_the_draft_check_is_one_per_marked_block_and_leaves_other_checks_alone() -> None:
    parsed = parse_document("가 {#b-aaaa .ai-draft}\n\n나 {#b-bbbb}\n\n다 {#b-cccc .ai-draft}\n\n<div>x</div>\n")

    codes = [(issue.code, issue.block_id) for issue in check_dialect(parsed)]

    assert sorted(codes, key=str) == sorted([("ai_draft", "b-aaaa"), ("ai_draft", "b-cccc"), ("raw_html", None)], key=str)


def test_confirm_edits_take_all_or_only_the_given_blocks() -> None:
    source = "가 {#b-aaaa .ai-draft}\n\n나 {#b-bbbb .ai-draft}\n\n{#b-cccc .ai-draft}\n| a |\n|---|\n\n다 {#b-dddd}\n"
    parsed = parse_document(source)

    assert apply_edits(source, build_confirm_edits(parsed)) == source.replace(DRAFT_MARK, "")
    assert apply_edits(source, build_confirm_edits(parsed, {"b-bbbb", "b-dddd", "b-nope"})) == source.replace("b-bbbb .ai-draft", "b-bbbb")
    assert build_confirm_edits(parsed, set()) == []
    assert [find_draft_mark(parsed, block) is not None for block in parsed.blocks] == [True, True, True, False]


def test_save_keeps_the_mark_when_a_marker_is_copied_or_added() -> None:
    copied = "가 {#b-aaaa .ai-draft}\n\n가 {#b-aaaa .ai-draft}\n\n다 {#b-aaaa}\n\n{#b-aaaa .ai-draft}\n| a |\n|---|\n"
    ids = iter(["b-0001", "b-0002", "b-0003"])

    saved = apply_edits(copied, ensure_block_ids(parse_document(copied), make_id=lambda: next(ids)))

    assert saved == "가 {#b-aaaa .ai-draft}\n\n가 {#b-0001 .ai-draft}\n\n다 {#b-0002}\n\n{#b-0003 .ai-draft}\n| a |\n|---|\n"
    assert ensure_block_ids(parse_document(saved)) == []


def test_save_gives_a_new_marker_the_mark_of_the_draft_it_replaces() -> None:
    source = "글 {#b-aaaa .ai-draft} 이어진 글\n"

    saved = apply_edits(source, ensure_block_ids(parse_document(source), make_id=lambda: "b-0001"))

    assert saved == "글 이어진 글 {#b-0001 .ai-draft}\n"
    assert ensure_block_ids(parse_document(saved)) == []


@pytest.mark.parametrize(
    "source, saved",
    [
        ("첫 문단 {#b-aaaa .ai-draft}\n둘째 줄 {#b-bbbb}\n", "첫 문단\n둘째 줄 {#b-bbbb .ai-draft}\n"),  # two paragraphs joined: the draft one is not the kept marker
        ("첫 문단 {#b-aaaa}\n둘째 줄 {#b-bbbb .ai-draft}\n", "첫 문단\n둘째 줄 {#b-bbbb .ai-draft}\n"),
        ("첫 문단 {#b-aaaa .ai-draft}\n둘째 줄 {#b-bbbb .ai-draft}\n", "첫 문단\n둘째 줄 {#b-bbbb .ai-draft}\n"),
        ("첫 문단 {#b-aaaa .ai-draft}\n둘째 줄 {#b-bbbb}\n\n끝 {#b-cccc}\n", "첫 문단\n둘째 줄 {#b-bbbb .ai-draft}\n\n끝 {#b-cccc}\n"),
    ],
)
def test_joining_two_paragraphs_moves_the_mark_to_the_marker_that_stays(source: str, saved: str) -> None:
    out = apply_edits(source, ensure_block_ids(parse_document(source)))

    assert out == saved
    assert [block.is_draft for block in parse_document(out).blocks][0] is True
    assert ensure_block_ids(parse_document(out)) == []


def test_splitting_a_paragraph_marks_the_front_that_has_no_marker_of_its_own() -> None:
    before = "원료를 칭량한다. 무게를 기록한다. {#b-aaaa .ai-draft}\n"
    split = before.replace(" 무게를", "\n\n무게를")  # Enter twice in the middle: the marker stays with the second half
    marked = mark_blocks(split)
    assert [(block.id, block.is_draft) for block in parse_document(marked).blocks] == [("b-0000", False), ("b-aaaa", True)]  # what the markers alone can tell

    saved = apply_edits(marked, restore_draft_marks(parse_document(before), parse_document(marked)))

    assert saved == "원료를 칭량한다. {#b-0000 .ai-draft}\n\n무게를 기록한다. {#b-aaaa .ai-draft}\n"


def test_new_ids_keep_the_mark_by_a_literal_search_not_a_pattern() -> None:
    source = "가 {#b-aaaa .ai-draft}\n\n나 {#b-aaaa .ai-draft}\n"
    edits = ensure_block_ids(parse_document(source), make_id=lambda: "b-bbbb")

    assert apply_edits(source, edits) == "가 {#b-aaaa .ai-draft}\n\n나 {#b-bbbb .ai-draft}\n"


def test_add_and_remove_the_mark_on_block_text() -> None:
    assert add_draft_mark("가 {#b-aaaa}", "paragraph") == "가 {#b-aaaa .ai-draft}"
    assert add_draft_mark("가 {#b-aaaa .ai-draft}", "heading") == "가 {#b-aaaa .ai-draft}"
    assert add_draft_mark("> {#b-aaaa}\n> | a |\n> |---|", "table") == "> {#b-aaaa .ai-draft}\n> | a |\n> |---|"
    assert add_draft_mark("{#b-aaaa .ai-draft}\n| a |", "table") == "{#b-aaaa .ai-draft}\n| a |"
    with pytest.raises(ValueError, match="marker"):
        add_draft_mark("가 {#b-aaaa}\n나", "paragraph")
    with pytest.raises(ValueError, match="marker"):
        add_draft_mark("가 {#b-aaaa}\n===", "paragraph")  # only a heading has an underline after its marker
    with pytest.raises(ValueError, match="marker line"):
        add_draft_mark("| a |\n|---|", "table")
    assert remove_draft_marks("가 {#b-aaaa .ai-draft}\n\n{#b-bbbb .ai-draft}\n| a |\n\n나 {#b-cccc}") == "가 {#b-aaaa}\n\n{#b-bbbb}\n| a |\n\n나 {#b-cccc}"
    assert remove_draft_marks("마크 없음 .ai-draft {#b-aaaa}") == "마크 없음 .ai-draft {#b-aaaa}"


@pytest.mark.parametrize("source", ["목적\n====\n", "첫 줄\n둘째 줄\n---\n", "## 제목 ##\n", "# 목적 #\n", "> 목적\n> ===\n", "> ## 제목 ##\n", "- # 제목 #\n"])
def test_add_the_mark_to_a_heading_whose_marker_is_not_at_the_end_of_its_text(source: str) -> None:
    saved = mark_blocks(source).removesuffix("\n")
    [block] = parse_document(saved).blocks
    assert (block.kind, block.id, block.line_start, block.line_end) == ("heading", "b-0000", 0, saved.count("\n") + 1)  # the whole text is this one heading

    marked = add_draft_mark(saved, "heading")

    assert marked == saved.replace("{#b-0000}", "{#b-0000 .ai-draft}")
    [after] = parse_document(marked).blocks
    assert (after.kind, after.id, after.is_draft) == ("heading", "b-0000", True)


@pytest.mark.parametrize(
    "joined",
    [
        "첫 문단 {#b-aaaa .ai-draft}\n둘째 문단 {#b-bbbb .ai-draft}\n",  # both drafts: the paragraph keeps two marks until the save
        "첫 문단 {#b-aaaa .ai-draft}둘째 문단 {#b-bbbb}\n",  # the kept marker has none, the paragraph is still a draft
        "첫 문단 {#b-aaaa .ai-draft} 이어진 글\n",  # no marker at the end at all
    ],
)
def test_joined_drafts_are_confirmed_by_one_press_before_the_save(joined: str) -> None:
    [issue] = [issue for issue in check_dialect(parse_document(joined)) if issue.code == "ai_draft"]

    confirmed = apply_edits(joined, issue.fix)

    assert confirmed == joined.replace(DRAFT_MARK, "")
    assert apply_edits(joined, build_confirm_edits(parse_document(joined))) == confirmed
    assert not any(block.is_draft for block in parse_document(mark_blocks(confirmed)).blocks)


def test_a_draft_paragraph_stuck_under_a_table_makes_the_table_a_draft_until_it_leaves() -> None:
    table = "{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n"
    stuck = table + "칭량한다. {#b-aaaa .ai-draft}\n"  # the blank line between them was deleted: the paragraph reads as a table row, its marker as cell text

    [block] = parse_document(stuck).blocks
    assert (block.id, block.kind, block.is_draft) == ("b-t001", "table", True)
    assert ensure_block_ids(parse_document(stuck)) == []  # the mark stays where its text is — moving it to the table would leave it there for good
    [issue] = [issue for issue in check_dialect(parse_document(stuck)) if issue.code == "ai_draft"]
    assert apply_edits(stuck, issue.fix) == stuck.replace(DRAFT_MARK, "")  # and it can still be confirmed
    apart = parse_document(table + "\n칭량한다. {#b-aaaa .ai-draft}\n")
    assert [(block.id, block.is_draft) for block in apart.blocks] == [("b-t001", False), ("b-aaaa", True)]


def test_a_confirmed_source_prints_the_same_pdf_text_as_a_draft_one() -> None:
    from tests.pdf import FRONT, read_pdf_text, tree_of  # noqa: PLC0415 -- the PDF engine is slow to load, only this test needs it
    from app.pdf.build import build_pdf  # noqa: PLC0415

    body = "# 목적 {#b-h001%s}\n\n칭량한다. {#b-p001%s}\n\n{#b-t001%s}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n"
    marked, plain = (FRONT + body % ((DRAFT_MARK,) * 3), FRONT + body % ("", "", ""))

    assert read_pdf_text(build_pdf([tree_of(marked)], kind="SOP", draft=False, files={})) == read_pdf_text(build_pdf([tree_of(plain)], kind="SOP", draft=False, files={}))


@pytest.mark.parametrize("seed", range(6))
def test_random_sources_only_gain_or_lose_the_mark_with_their_marker(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(250):
        raw = build_random_markup(rng)
        marked = settle_marks(raw)
        if marked is None:  # marking never settles — such a save is refused anyway
            continue
        parsed = parse_document(marked)

        # confirming every draft leaves a source with no draft at all and nothing else changed — the mark is only its own flag
        after = parse_document(apply_edits(parsed.source, build_confirm_edits(parsed)))
        assert not any(block.is_draft for block in after.blocks), raw
        assert strip_draft(build_doc_tree(after, steps="clause"), with_cell_text=True) == strip_draft(build_doc_tree(parsed, steps="clause"), with_cell_text=True), raw
        assert [(block.id, block.kind) for block in parsed.blocks] == [(block.id, block.kind) for block in after.blocks], raw
        assert find_drafts(build_doc_tree(parsed, steps="clause")) == [str(block.id) for block in parsed.blocks if block.is_draft], raw
        # text that stood in a draft before the save stands in one after it — by the text, not the ids: a block that got a new id would pass unseen
        saved = parse_document(apply_edits(parsed.source, restore_draft_marks(parse_document(raw), parsed)))
        before, was_draft, _ = read_draft_letters(parse_document(raw))
        letters, is_draft, is_blocked = read_draft_letters(saved)
        assert letters == before, raw
        assert [letters[at] for at in sorted(was_draft - is_draft - is_blocked)] == [], (raw, saved.source)


DRAWN_TOKENS = ("heading_open", "paragraph_open", "table_open", "fence", "code_block", "html_block", "front_matter")


def read_draft_letters(parsed: ParsedDocument) -> tuple[str, set[int], set[int]]:
    """The letters outside the markers, the ones that stand in a draft block, and the ones a missing marker turned into indented code or HTML — those block freezing by
    a check of their own — or into a link definition, which nothing draws. A save only adds and removes markers, so the same letter has the same number before and after."""
    markers = {at for found in MARKER_RE.finditer(parsed.source) for at in range(*found.span())}
    places = [at for at, letter in enumerate(parsed.source) if letter.isalpha() and at not in markers]

    def number_letters(spans: Iterable[tuple[int, int]]) -> set[int]:
        inside = {at for start, end in spans for at in range(parsed.line_starts[start], parsed.line_starts[end - 1] + len(parsed.lines[end - 1]))}
        return {number for number, at in enumerate(places) if at in inside}

    drafts = [(block.line_start, block.line_end) for block in parsed.blocks if block.is_draft]
    blocked = [(token.map[0], token.map[1]) for token in parsed.tokens if token.type in ("code_block", "html_block") and token.map]
    drawn = {line for token in parsed.tokens if token.map and token.type in DRAWN_TOKENS for line in range(*token.map)}
    undrawn = [(line, line + 1) for line in range(len(parsed.lines)) if line not in drawn]
    return "".join(parsed.source[at] for at in places), number_letters(drafts), number_letters([*blocked, *undrawn])


def settle_marks(source: str) -> str | None:
    """The source as repeated saves leave it, or None when they never stop changing it."""
    for _ in range(4):
        try:
            marked = mark_blocks(source)
        except ValueError:  # a marker-only quote line joined to the paragraph before it — the save cannot settle that either
            return None
        if marked == source:
            return source
        source = marked
    return None


def test_the_mark_is_found_inside_its_own_marker_only() -> None:
    source = "문단에 .ai-draft 라는 글이 있다 {#b-aaaa}\n\n{#b-bbbb}\n```text\n{#b-cccc .ai-draft}\n```\n"
    parsed = parse_document(source)

    assert [find_draft_mark(parsed, block) for block in parsed.blocks if block.id in ("b-aaaa", "b-bbbb")] == [None, None]
    assert "ai_draft" not in {issue.code for issue in check_dialect(parsed) if issue.block_id in ("b-aaaa", "b-bbbb")}
