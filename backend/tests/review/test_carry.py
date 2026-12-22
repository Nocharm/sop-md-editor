"""Carrying the other anchors of a block through an accepted or undone change — exact, where a later search would have to guess."""

import random
import re
from dataclasses import replace

import pytest

from app.review import (
    Anchor,
    ReviewSource,
    SourceChange,
    apply_suggestion,
    build_anchor,
    build_review_source,
    carry_anchor,
    is_same_suggestion,
    resolve_anchor,
    revert_suggestion,
)
from tests.review import pick
from tests.synthetic import build_long_source, mark_blocks


def accept(review: ReviewSource, quote: str, suggestion: str, *, nth: int = 0) -> SourceChange:
    change = apply_suggestion(review, pick(review, quote, nth=nth), suggestion)
    assert isinstance(change, SourceChange) and change.applied is not None
    return change


def show(review: ReviewSource, anchor: Anchor) -> str | None:
    """지금 글에서 닻이 가리키는 곳에 표시해 — 못 찾으면 까닭."""
    resolved = resolve_anchor(review, anchor)
    if resolved.block is None or resolved.text_range is None:
        return resolved.reason
    start, end = resolved.text_range
    return resolved.block.text[:start] + "[" + resolved.block.text[start:end] + "]" + resolved.block.text[end:]


def test_a_short_text_beside_the_change_is_not_lost() -> None:
    review = build_review_source("주 3회 점검 {#b-p001}\n")
    change = accept(review, "주", "매주")
    times = pick(review, "3회")

    assert show(change.review, times) == "text_changed"  # 문맥으로는 근거가 모자란다
    assert show(change.review, carry_anchor(review, change, times)) == "매주 [3회] 점검"


def test_a_row_among_identical_rows_keeps_its_comment() -> None:
    review = build_review_source("\n".join(["{#b-p001}", "| 단계 | 횟수 |", "|---|---|", *["| 세척 | 3회 |"] * 12]) + "\n")
    change = accept(review, "세척", "정제수 세척")
    seventh = pick(review, "3회", nth=6)

    assert show(change.review, seventh) == "text_changed"
    assert resolve_anchor(change.review, carry_anchor(review, change, seventh)).text_range == (seventh.start + 4, seventh.start + 6)


def test_words_between_the_changed_ones_are_carried_and_changed_ones_are_not() -> None:
    """문장을 통째로 고쳐 쓴 제안 — 바뀌지 않은 낱말에 단 의견은 따라가고, 바뀐 낱말에 단 의견은 낡는다."""
    review = build_review_source("원료는 **3회** 달고 표에 적는다. {#b-p001}\n")
    change = accept(review, "원료는 3회 달고 표에 적는다.", "부원료는 3회 재고 기록서에 적는다.")

    def carry(quote: str) -> str | None:
        return show(change.review, carry_anchor(review, change, pick(review, quote)))

    assert carry("3회") == "부원료는 [3회] 재고 기록서에 적는다." and carry("적는다") == "부원료는 3회 재고 기록서에 [적는다]."
    changed = pick(review, "달고 표에")
    assert carry_anchor(review, change, changed) == changed and show(change.review, changed) == "text_changed"


def test_an_undo_carries_them_back_and_a_deletion_can_still_be_undone() -> None:
    source = "정제수로 충분히 세척하고 건조한다. {#b-p001}\n"
    review = build_review_source(source)
    deleted = accept(review, "충분히", "")
    dried = accept(deleted.review, "건조한다", "말린다")
    assert deleted.applied is not None and dried.applied is not None

    assert revert_suggestion(dried.review, deleted.applied) is None  # 32자 안의 문맥이 바뀌어 그대로는 되돌릴 자리를 모른다
    carried = carry_anchor(deleted.review, dried, deleted.applied.anchor)
    back = revert_suggestion(dried.review, replace(deleted.applied, anchor=carried))
    assert back is not None and back.review.parsed.source == source.replace("건조한다", "말린다")
    assert show(back.review, carry_anchor(dried.review, back, dried.applied.anchor)) == "정제수로 충분히 세척하고 [말린다]."


def test_text_written_where_something_was_deleted_makes_the_place_unclear() -> None:
    review = build_review_source("정제수로 꼭 세척한다. {#b-p001}\n")
    deleted = accept(review, "꼭 ", "")
    written = accept(deleted.review, "세척한다", "잘 세척한다")
    assert deleted.applied is not None

    assert carry_anchor(deleted.review, written, deleted.applied.anchor) == deleted.applied.anchor


def test_anchors_without_a_place_stay_as_they_are() -> None:
    review = build_review_source("정제수로 세척한다. {#b-p001}\n")
    change = accept(review, "정제수로", "주사용수로")
    stale = Anchor("b-p001", "없는 글", "앞", "뒤", 3)

    assert [carry_anchor(review, change, anchor) for anchor in (Anchor(), Anchor("b-gone", "글"), stale)] == [Anchor(), Anchor("b-gone", "글"), stale]


@pytest.mark.parametrize("seed", range(4))
def test_carried_anchors_point_at_the_same_words(seed: int) -> None:
    """긴 문서의 아무 블록에서 낱말 몇을 고친 제안을 받는다 — 고른 글 밖의 의견은 꼭 그 자리로, 안의 의견은 같은 글이거나 그대로."""
    rng = random.Random(seed)
    review = build_review_source(mark_blocks(build_long_source(6_000)))
    carried_inside = 0
    for marked in review.parsed.blocks:
        block = review.get_block(str(marked.id))
        assert block is not None
        words = [found.span() for found in re.finditer(r"[^\s\t\n]+", block.text)]
        first, last = sorted(rng.choices(range(len(words)), k=2))
        start, end = words[first][0], words[last][1]
        suggestion = re.sub(r"[^\s\t\n]+", lambda found: "바꾼글" if rng.random() < 0.3 else found.group(), block.text[start:end])
        if is_same_suggestion(block.text[start:end], suggestion):
            continue
        change = apply_suggestion(review, build_anchor(block, start, end), suggestion)
        if not isinstance(change, SourceChange):
            continue
        after = change.review.get_block(block.id)
        assert after is not None
        for low, high in words:
            anchor = build_anchor(block, low, high)
            carried = carry_anchor(review, change, anchor)
            found = resolve_anchor(change.review, carried).text_range
            if high <= start or low >= end:
                assert found is not None and found[0] == (low if high <= start else low + len(after.text) - len(block.text))
            elif carried != anchor:
                carried_inside += 1
                assert found is not None and after.text[slice(*found)] == block.text[low:high]
    assert carried_inside > 50


@pytest.mark.parametrize(
    ("quote", "suggestion", "is_same"),
    [("3회", "3회", True), ("온도\t2–8 ℃\n습도", "온도 2–8 ℃ 습도", True), ("3회", "3회 ", False), ("온도\t2–8 ℃", "온도  2–8 ℃", False), ("3회", "", False)],
)
def test_the_same_text_from_a_one_line_box_is_no_suggestion(quote: str, suggestion: str, is_same: bool) -> None:
    assert is_same_suggestion(quote, suggestion) is is_same
