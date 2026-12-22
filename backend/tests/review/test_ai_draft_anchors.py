"""AI draft marks and the comment anchors (D73) — a block with a mark reads and anchors like one without, accepting or undoing a suggestion keeps the mark, and an undo
that brings the AI's first text back brings its mark back too."""

import pytest

from app.dialect import apply_edits
from app.review import SourceChange, apply_suggestion, build_review_source, carry_anchor, resolve_anchor, revert_suggestion
from tests.review import pick

PLAIN = (
    "# 1 목적 {#b-h001}\n\n칭량은 ±0.5% 이내로 한다.\n둘째 줄 {#b-p001}\n\n{#b-t001}\n| 구분 | 값 |\n|---|---|\n| 온도 | 2–8 ℃ |\n\n"
    '{#b-f001}\n```mermaid\nflowchart TD\n    n1["확인"] --> n2["기록"]\n```\n'
)
MARKED = PLAIN.replace("{#b-h001}", "{#b-h001 .ai-draft}").replace("{#b-p001}", "{#b-p001 .ai-draft}").replace("{#b-t001}", "{#b-t001 .ai-draft}").replace("{#b-f001}", "{#b-f001 .ai-draft}")


def test_blocks_read_the_same_text_with_and_without_the_mark() -> None:
    plain, marked = build_review_source(PLAIN), build_review_source(MARKED)

    for block_id in ("b-h001", "b-p001", "b-t001", "b-f001"):
        left, right = plain.get_block(block_id), marked.get_block(block_id)
        assert left is not None and right is not None
        assert (left.text, left.labels, left.parts) == (right.text, right.labels, right.parts)
        for finder in ("find_source_range", "find_edit_range"):  # the places differ by the mark, the text they cover does not
            plain_range, marked_range = getattr(left, finder)(0, 3), getattr(right, finder)(0, 3)
            assert (plain_range is None) == (marked_range is None)
            if plain_range is not None and marked_range is not None:
                assert PLAIN[slice(*plain_range)] == MARKED[slice(*marked_range)]


@pytest.mark.parametrize(
    "block_id, quote, suggestion, expect_in",
    [
        ("b-p001", "이내로", "이하로", "이하로 한다.\n둘째 줄 {#b-p001 .ai-draft}"),
        ("b-h001", "목적", "범위", "# 1 범위 {#b-h001 .ai-draft}"),
        ("b-t001", "2–8 ℃", "5 ℃", "| 온도 | 5 ℃ |"),
        ("b-f001", "기록", "서명", '"서명"'),
    ],
)
def test_accepting_a_suggestion_keeps_the_mark_and_undoing_it_gives_the_source_back(block_id: str, quote: str, suggestion: str, expect_in: str) -> None:
    review = build_review_source(MARKED)

    change = apply_suggestion(review, pick(review, quote, block_id), suggestion)

    assert isinstance(change, SourceChange) and change.applied is not None
    after = change.review.parsed.source
    assert expect_in in after and after.count(".ai-draft") == MARKED.count(".ai-draft")
    assert apply_edits(MARKED, change.edits) == after
    assert [block.is_draft for block in change.review.parsed.blocks] == [True, True, True, True]
    back = revert_suggestion(build_review_source(after), change.applied)
    assert back is not None and back.review.parsed.source == MARKED


@pytest.mark.parametrize("block_id, quote, suggestion", [("b-h001", "목적", "범위"), ("b-p001", "이내로", "이하로"), ("b-p001", " 한다", ""), ("b-t001", "2–8 ℃", "5 ℃"), ("b-f001", "기록", "서명")])
def test_undoing_a_suggestion_after_the_confirm_brings_the_mark_back(block_id: str, quote: str, suggestion: str) -> None:
    """The person confirmed the text with the suggestion in it — what the undo puts back is the AI's own text, which nobody has read as final."""
    review = build_review_source(MARKED)
    change = apply_suggestion(review, pick(review, quote, block_id), suggestion)
    assert isinstance(change, SourceChange) and change.applied is not None and change.applied.is_draft
    confirmed = change.review.parsed.source.replace(f"{block_id} .ai-draft", block_id)

    back = revert_suggestion(build_review_source(confirmed), change.applied)

    assert back is not None and back.review.parsed.source == MARKED
    assert apply_edits(confirmed, back.edits) == MARKED


def test_undoing_a_suggestion_on_a_persons_text_leaves_it_plain() -> None:
    review = build_review_source(PLAIN)
    change = apply_suggestion(review, pick(review, "이내로", "b-p001"), "이하로")
    assert isinstance(change, SourceChange) and change.applied is not None and not change.applied.is_draft

    back = revert_suggestion(change.review, change.applied)

    assert back is not None and back.review.parsed.source == PLAIN


def test_an_anchor_finds_its_quote_again_after_the_mark_is_confirmed() -> None:
    review = build_review_source(MARKED)
    anchor = pick(review, "이내로", "b-p001")

    confirmed = build_review_source(MARKED.replace(" .ai-draft", ""))

    assert resolve_anchor(review, anchor).state == "ok" and resolve_anchor(confirmed, anchor).state == "ok"
    assert resolve_anchor(confirmed, anchor).text_range == resolve_anchor(review, anchor).text_range


def test_another_anchor_in_the_block_moves_with_an_accepted_suggestion_and_the_mark_stays() -> None:
    review = build_review_source(MARKED)
    other = pick(review, "한다", "b-p001")
    change = apply_suggestion(review, pick(review, "이내로", "b-p001"), "이하로")
    assert isinstance(change, SourceChange)

    carried = carry_anchor(review, change, other)

    assert carried.covered_at is None and resolve_anchor(change.review, carried.anchor).state == "ok"
    assert change.review.parsed.source.count(".ai-draft") == MARKED.count(".ai-draft")
