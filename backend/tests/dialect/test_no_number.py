"""The `.no-number` class inside a heading's marker (S9) — which markers carry it, and that every way of writing, copying or repairing a marker keeps it. What it does to the
numbers is in test_numbers.py."""

import random

import pytest

from app.dialect import (
    DRAFT_MARK,
    NO_NUMBER_MARK,
    add_draft_mark,
    apply_edits,
    build_confirm_edits,
    build_doc_tree,
    build_number_edit,
    ensure_block_ids,
    find_draft_mark,
    format_marker,
    parse_document,
    remove_draft_marks,
    render_html,
    restore_draft_marks,
)
from tests.synthetic import mark_blocks

BOTH = ("{#b-aaaa .no-number .ai-draft}", "{#b-aaaa .ai-draft .no-number}")


@pytest.mark.parametrize(
    "source, is_unnumbered, is_draft",
    [
        ("# 목적 {#b-aaaa .no-number}\n", True, False),
        (f"# 목적 {BOTH[0]}\n", True, True),
        (f"# 목적 {BOTH[1]}\n", True, True),
        ("## 목적 {#b-aaaa .no-number} ##\n", True, False),
        ("목적 {#b-aaaa .no-number}\n===\n", True, False),
        ("> # 목적 {#b-aaaa .no-number}\n", True, False),
        ("# 목적 {#b-aaaa}\n", False, False),
        ("목적 {#b-aaaa .no-number}\n", False, False),  # nothing but a heading has a number to leave out
        ("{#b-aaaa .ai-draft .no-number}\n| 가 |\n|---|\n", False, True),
    ],
)
def test_the_class_belongs_to_a_heading(source: str, is_unnumbered: bool, is_draft: bool) -> None:
    parsed = parse_document(source)

    assert [(block.id, block.is_unnumbered, block.is_draft) for block in parsed.blocks] == [("b-aaaa", is_unnumbered, is_draft)]
    html = render_html(build_doc_tree(parsed, steps="clause"), icons={})
    assert "no-number" not in html and "{#" not in html


@pytest.mark.parametrize(
    "marker",
    ["{#b-aaaa .no-number .other}", "{#b-aaaa .no-number .no-number}", "{#b-aaaa .no-number .ai-draft .no-number}", "{#b-aaaa  .no-number}", "{#b-aaaa .no-number }", "{#b-aaaa .no-numbers}", "{.no-number}"],
)
def test_another_class_or_another_spelling_stays_text(marker: str) -> None:
    """The person sees the wrong marker in the preview — a marker read by half would drop a class without a word."""
    parsed = parse_document(f"# 목적 {marker}\n")

    assert [(block.id, block.is_unnumbered) for block in parsed.blocks] == [(None, False)]
    assert marker in render_html(build_doc_tree(parsed, steps="clause"), icons={})


# --- the save ---


@pytest.mark.parametrize(
    "source, saved",
    [
        ("# 가 {#b-aaaa .no-number}\n\n# 가 {#b-aaaa .no-number}\n", "# 가 {#b-aaaa .no-number}\n\n# 가 {#b-0000 .no-number}\n"),  # copied
        ("# 가 {#b-aaaa}\n\n# 가 {#b-aaaa .ai-draft .no-number}\n", "# 가 {#b-aaaa}\n\n# 가 {#b-0000 .no-number .ai-draft}\n"),
        ("가 {#b-aaaa .no-number}\n", "가 {#b-aaaa}\n"),  # a heading that became a paragraph
        (f"가 {BOTH[0]}\n\n나 {BOTH[1].replace('aaaa', 'bbbb')}\n", "가 {#b-aaaa .ai-draft}\n\n나 {#b-bbbb .ai-draft}\n"),
        ("{#b-aaaa .no-number}\n| 가 |\n|---|\n", "{#b-aaaa}\n| 가 |\n|---|\n"),
        ("가 {#b-aaaa .no-number}\n\n가 {#b-aaaa .no-number}\n", "가 {#b-aaaa}\n\n가 {#b-0000}\n"),
        ("가 {#b-aaaa .ai-draft}\n나 {#b-bbbb .no-number}\n", "가\n나 {#b-bbbb .ai-draft}\n"),  # the mark comes and the class goes in one marker
        (f"{BOTH[0]}\n# 새 제목\n", f"\n# 새 제목 {BOTH[0]}\n"),  # the text of a draft was deleted, a new heading stands next to its marker
        (f"{BOTH[1]}\n새 글\n", "\n새 글 {#b-aaaa .ai-draft}\n"),
    ],
)
def test_the_save_keeps_the_class_on_headings_and_takes_it_off_other_blocks(source: str, saved: str) -> None:
    assert mark_blocks(source) == saved
    assert ensure_block_ids(parse_document(saved)) == []


def build_random_blocks(rng: random.Random) -> str:
    """Headings, paragraphs and tables that share a few ids — copied, joined, with their marker lost or with a marker of another block, as edits leave them."""
    blocks: list[str] = []
    for _ in range(rng.randint(2, 12)):
        marker = format_marker(rng.choice(("b-aaaa", "b-bbbb", "b-cccc")), is_draft=rng.random() < 0.3, is_unnumbered=rng.random() < 0.5) if rng.random() < 0.8 else ""
        kind = rng.choice(("# 가", "## 나", "### 다 ###", "> # 라", "마", "마", "- 바", "table", "alone"))
        blocks.append({"table": f"{marker}\n| 가 |\n|---|\n| 1 |", "alone": marker}.get(kind, f"{kind} {marker}"))
    return "".join(block + rng.choice(("\n\n", "\n\n", "\n\n", "\n")) for block in blocks)


@pytest.mark.parametrize("seed", range(6))
def test_whatever_the_edits_left_the_class_stays_with_the_marker_of_its_heading(seed: int) -> None:
    rng = random.Random(seed)
    kept = 0
    for _ in range(400):
        raw = build_random_blocks(rng)
        saved = parse_document(mark_blocks(raw))
        after = {block.id: block for block in saved.blocks}
        first = {block.id: block for block in reversed(parse_document(raw).blocks) if block.id is not None}  # the first of two keeps the id
        for block_id, block in first.items():
            if block.kind == "heading" and after[block_id].kind == "heading":  # taking out a stray marker may turn a block into another kind
                assert after[block_id].is_unnumbered == block.is_unnumbered, raw
                kept += block.is_unnumbered
        for block in saved.blocks:
            if block.marker is not None:  # a block that only appeared by that gets its marker from the next save
                assert (NO_NUMBER_MARK in saved.source[slice(*block.marker)]) == block.is_unnumbered, raw
        copies = sum(block.is_unnumbered for block in saved.blocks) - sum(block.is_unnumbered for block in parse_document(raw).blocks if block.kind == "heading")
        assert copies >= 0, raw  # a copy with a new id keeps it as well
    assert kept > 100


# --- AI drafts ---


@pytest.mark.parametrize("marker", BOTH)
def test_the_draft_mark_comes_and_goes_beside_it_in_either_order(marker: str) -> None:
    source = f"# 목적 {marker}\n"
    parsed = parse_document(source)
    [block] = parsed.blocks

    mark = find_draft_mark(parsed, block)
    assert mark is not None and source[slice(*mark)] == DRAFT_MARK
    assert apply_edits(source, build_confirm_edits(parsed)) == remove_draft_marks(source) == "# 목적 {#b-aaaa .no-number}\n"
    assert add_draft_mark(source.rstrip("\n"), "heading") == source.rstrip("\n")
    assert add_draft_mark("# 목적 {#b-aaaa .no-number}", "heading") == f"# 목적 {BOTH[0]}"


def test_a_draft_that_lost_its_mark_gets_it_back_beside_the_class() -> None:
    before = f"# 작업 전 준비물과 확인할 것 {BOTH[0]}\n"
    edited = "# 작업 전 준비물과 확인할 것 {#b-bbbb .no-number}\n"

    assert apply_edits(edited, restore_draft_marks(parse_document(before), parse_document(edited))) == edited.replace("}", " .ai-draft}")


# --- switching it ---


@pytest.mark.parametrize("source", ["# 목적 {#b-aaaa}\n", "# 목적 {#b-aaaa .ai-draft}\n", "## 목적 {#b-aaaa} ##\n", "목적 {#b-aaaa}\n---\n"])
def test_a_heading_is_switched_off_and_on_inside_its_marker(source: str) -> None:
    parsed = parse_document(source)
    off = apply_edits(source, [build_number_edit(parsed, parsed.blocks[0], is_unnumbered=True)])
    again = parse_document(off)

    assert off == source.replace("{#b-aaaa", "{#b-aaaa .no-number")
    assert apply_edits(off, [build_number_edit(again, again.blocks[0], is_unnumbered=False)]) == source
    with pytest.raises(ValueError, match="says otherwise"):
        build_number_edit(again, again.blocks[0], is_unnumbered=True)


def test_every_marker_is_written_in_one_way() -> None:
    markers = [format_marker("b-aaaa", is_draft=is_draft, is_unnumbered=is_unnumbered) for is_draft in (False, True) for is_unnumbered in (False, True)]

    assert markers == ["{#b-aaaa}", "{#b-aaaa .no-number}", "{#b-aaaa .ai-draft}", BOTH[0]]
    for marker in markers:
        [block] = parse_document(f"# 목적 {marker}\n").blocks
        assert format_marker("b-aaaa", is_draft=block.is_draft, is_unnumbered=block.is_unnumbered) == marker
