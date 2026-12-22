"""Carrying the other anchors of a block through an accepted or undone change — exact, where a later search would have to guess."""

import random
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from os.path import commonprefix

import pytest

from app.dialect.flowchart.fence import format_flowchart_block
from app.dialect.flowchart.types import Arrow, Box, Flowchart
from app.review import (
    Anchor,
    AppliedSuggestion,
    CarriedAnchor,
    ReviewBlock,
    ReviewSource,
    SourceChange,
    apply_suggestion,
    build_anchor,
    build_review_source,
    can_revert,
    carry_anchor,
    is_same_suggestion,
    resolve_anchor,
    restore_anchor,
    revert_suggestion,
)
from tests.review import pick
from tests.synthetic import build_long_source, mark_blocks


def accept(review: ReviewSource, quote: str, suggestion: str, *, nth: int = 0) -> SourceChange:
    change = apply_suggestion(review, pick(review, quote, nth=nth), suggestion)
    assert isinstance(change, SourceChange) and change.applied is not None
    return change


def undo(review: ReviewSource, change: SourceChange) -> SourceChange:
    assert change.applied is not None
    back = revert_suggestion(review, change.applied)
    assert back is not None
    return back


def show(review: ReviewSource, anchor: Anchor) -> str | None:
    """지금 글에서 닻이 가리키는 곳에 표시해 — 못 찾으면 까닭."""
    resolved = resolve_anchor(review, anchor)
    if resolved.block is None or resolved.text_range is None:
        return resolved.reason
    start, end = resolved.text_range
    return resolved.block.text[:start] + "[" + resolved.block.text[start:end] + "]" + resolved.block.text[end:]


def test_a_short_text_beside_the_change_is_not_lost() -> None:
    review = build_review_source("주 3회, 월 3회 {#b-p001}\n")
    change = accept(review, "주", "매주")
    times = pick(review, "3회", nth=1)

    assert show(change.review, times) == "text_changed"  # "3회"가 둘이라 문맥으로는 근거가 모자란다
    assert show(change.review, carry_anchor(review, change, times).anchor) == "매주 3회, 월 [3회]"


def test_a_row_among_identical_rows_keeps_its_comment() -> None:
    review = build_review_source("\n".join(["{#b-p001}", "| 단계 | 횟수 |", "|---|---|", *["| 세척 | 3회 |"] * 12]) + "\n")
    change = accept(review, "세척", "정제수 세척")
    seventh = pick(review, "3회", nth=6)

    assert show(change.review, seventh) == "text_changed"
    assert resolve_anchor(change.review, carry_anchor(review, change, seventh).anchor).text_range == (seventh.start + 4, seventh.start + 6)


@pytest.mark.parametrize(
    ("text", "quote", "first", "second"),
    [
        pytest.param("교반기를 30분 동안 돌린다.", "30", "300", "45", id="a digit put behind the number"),
        pytest.param("교반기를 30분 동안 돌린다.", "30", "130", "45", id="and in front"),
        pytest.param("pH를 7로 맞춘다.", "7", "7.5", "8", id="a decimal"),
        pytest.param("온도를 25 °C로 유지한다.", "25", "-25", "20", id="a minus sign"),
        pytest.param("승인된 원료만 받는다.", "승인", "미승인", "등록", id="a prefix"),
    ],
)
def test_two_suggestions_on_one_number_do_not_add_up(text: str, quote: str, first: str, second: str) -> None:
    """"30"에 "300"과 "45"를 제안했다 — 앞의 것을 받은 뒤 뒤의 것까지 받으면 "450분"이 된다."""
    source = f"{text} {{#b-p001}}\n"
    review = build_review_source(source)
    change = accept(review, quote, first)

    carried = carry_anchor(review, change, pick(review, quote))

    assert show(change.review, carried.anchor) == "text_changed"
    assert apply_suggestion(change.review, carried.anchor, second) == "stale"
    assert carried.covered_at is not None
    back = undo(change.review, change)
    assert back.review.parsed.source == source
    assert restore_anchor(back, carried.anchor, carried.covered_at) == pick(review, quote)


def test_an_accepted_number_that_grew_is_undone_only_after_the_later_one() -> None:
    source = "교반기를 5분 동안 돌린다. {#b-p001}\n"
    review = build_review_source(source)
    first = accept(review, "5", "15")
    second = accept(first.review, "15", "150")
    assert first.applied is not None

    covered = carry_anchor(first.review, second, first.applied.anchor)

    assert covered.covered_at is not None and not can_revert(second.review, replace(first.applied, anchor=covered.anchor))  # "50분"이 될 뻔했다
    back = undo(second.review, second)
    restored = replace(first.applied, anchor=restore_anchor(back, covered.anchor, covered.covered_at))
    assert undo(back.review, replace(first, applied=restored)).review.parsed.source == source


def test_words_between_the_changed_ones_are_carried_and_changed_ones_are_not() -> None:
    """문장을 통째로 고쳐 쓴 제안 — 넉넉히 남은 글에 단 의견은 따라가고, 바뀐 낱말에 단 의견은 낡는다. 낱말 하나만 같은 곳은 다른 이야기일 수 있다."""
    review = build_review_source("원료는 정제수로 **3회** 씻어 표에 적고 5분 말린다. {#b-p001}\n")
    change = accept(review, "원료는 정제수로 3회 씻어 표에 적고 5분 말린다.", "부원료는 정제수로 3회 씻어 표에 적은 뒤 선반에서 5분 식힌다.")

    def carry(quote: str) -> str | None:
        return show(change.review, carry_anchor(review, change, pick(review, quote)).anchor)

    assert carry("3회") == "부원료는 정제수로 [3회] 씻어 표에 적은 뒤 선반에서 5분 식힌다."
    assert carry("적고 5분") == "text_changed"
    assert carry("5분") == "text_changed"  # "말리는 5분"과 "식히는 5분"


def test_a_word_left_between_two_changes_may_be_about_something_else() -> None:
    """글자는 남았어도 앞뒤가 다 바뀌었으면 다른 이야기다 — 온도 25에 단 의견이 습도 25로 가지 않는다."""
    review = build_review_source("온도는 25 ℃로 맞춘다. {#b-p001}\n")
    change = accept(review, "온도는 25 ℃로 맞춘다.", "습도는 25 %로 맞춘다.")

    assert show(change.review, carry_anchor(review, change, pick(review, "25")).anchor) == "text_changed"
    assert show(change.review, carry_anchor(review, change, pick(review, "맞춘다")).anchor) == "습도는 25 %로 [맞춘다]."  # 뒤는 끝까지 그대로다


def test_a_change_in_one_box_leaves_the_comments_on_the_others_alone() -> None:
    """상자를 눌러 단 의견은 상자 글 전체에 있다 — 그 상자의 제안을 받으면 덮이고, 취소하면 제자리로. 다른 상자는 글이 같아도 상관없다."""
    source = '{#b-p001}\n```mermaid\nflowchart TD\n    n1["확인"]\n    n2["확인"]\n    n1 -->|"예"| n2\n    n2 -->|"예"| n1\n```\n'
    review = build_review_source(source)
    change = accept(review, "확인", "점검 후 확인")
    covered, beside, answer = (carry_anchor(review, change, pick(review, quote, nth=nth)) for quote, nth in (("확인", 0), ("확인", 1), ("예", 0)))

    assert show(change.review, covered.anchor) == "text_changed" and covered.covered_at == 0  # 새 글에도 "확인"이 있지만 제안이 고쳐 쓴 글이다
    assert show(change.review, beside.anchor) == "점검 후 확인\n[확인]\n예\n예"
    assert show(change.review, answer.anchor) == "점검 후 확인\n확인\n[예]\n예"
    back = undo(change.review, change)
    assert back.review.parsed.source == source and restore_anchor(back, covered.anchor, 0) == pick(review, "확인")


def test_a_value_left_in_a_rewritten_box_may_be_about_something_else() -> None:
    """문단에서와 같다 — 속도 25에 단 의견이 온실 25로 가지 않는다. 이웃 상자의 글이 그대로인 것은 근거가 아니다."""
    review = build_review_source('{#b-p001}\n```mermaid\nflowchart TD\n    n1["속도 25"]\n    n2["결과를 기록지에 적고 서명한다"]\n    n1 --> n2\n```\n')
    change = accept(review, "속도 25", "온실 25")

    assert show(change.review, carry_anchor(review, change, pick(review, "25")).anchor) == "text_changed"


def test_a_rewritten_sentence_does_not_hand_its_comment_to_another_value() -> None:
    source = "정제수로 3회 세척한다. {#b-p001}\n"
    review = build_review_source(source)
    change = accept(review, "3회 세척한다", "2회 세척한 뒤 3회 헹군다")
    carried = carry_anchor(review, change, pick(review, "3회"))

    assert show(change.review, carried.anchor) == "text_changed" and carried.covered_at == 0
    elsewhere = build_review_source(change.review.parsed.source.replace("헹군다", "세척한다. 정제수로 3회 세척한다"))
    assert show(elsewhere, carried.anchor) == "text_changed"  # 덮인 의견은 나중에 똑같은 문장이 생겨도 거기 붙지 않는다
    back = undo(change.review, change)
    assert show(back.review, restore_anchor(back, carried.anchor, 0)) == "정제수로 [3회] 세척한다."


def test_a_covered_comment_does_not_take_the_next_same_word() -> None:
    review = build_review_source("세척이 끝나면 배수 밸브를 닫고 밸브 상태를 기록한다. {#b-p001}\n")
    change = accept(review, "밸브를 닫고 ", "")

    first, second = (carry_anchor(review, change, pick(review, "밸브", nth=nth)) for nth in (0, 1))

    assert show(change.review, first.anchor) == "text_changed" and first.covered_at == 0
    assert second.covered_at is None and show(change.review, second.anchor) == "세척이 끝나면 배수 [밸브] 상태를 기록한다."
    back = undo(change.review, change)
    assert restore_anchor(back, first.anchor, 0) == pick(review, "밸브")
    assert carry_anchor(change.review, back, second.anchor).anchor == pick(review, "밸브", nth=1)


def test_an_undo_carries_them_back_and_a_deletion_can_still_be_undone() -> None:
    source = "정제수로 충분히 세척하고 건조한다. {#b-p001}\n"
    review = build_review_source(source)
    deleted = accept(review, "충분히", "")
    dried = accept(deleted.review, "건조한다", "말린다")
    assert deleted.applied is not None and dried.applied is not None

    assert revert_suggestion(dried.review, deleted.applied) is None  # 32자 안의 문맥이 바뀌어 그대로는 되돌릴 자리를 모른다
    carried = carry_anchor(deleted.review, dried, deleted.applied.anchor, deleted=deleted.applied.replaced)
    back = revert_suggestion(dried.review, replace(deleted.applied, anchor=carried.anchor))
    assert carried.covered_at is None and back is not None and back.review.parsed.source == source.replace("건조한다", "말린다")
    assert show(back.review, carry_anchor(dried.review, back, dried.applied.anchor).anchor) == "정제수로 충분히 세척하고 [말린다]."


def test_a_covered_comment_is_not_put_back_onto_a_grown_number() -> None:
    review = build_review_source("원료 10 kg을 단다. {#b-p001}\n")
    change = accept(review, "kg", "g")
    covered = carry_anchor(review, change, pick(review, "10 kg"))
    assert covered.covered_at == -3
    grown = build_review_source(change.review.parsed.source.replace("10 g", "110 g"))  # 받은 뒤 작성자가 앞의 수를 고쳤다

    back = undo(grown, change)

    assert back.review.get_block("b-p001").text == "원료 110 kg을 단다."
    assert restore_anchor(back, covered.anchor, -3) == covered.anchor and show(back.review, covered.anchor) == "text_changed"


def test_a_deleted_word_comes_back_beside_a_changed_number() -> None:
    """지운 글이 빈칸으로 끝나면 옆 수가 바뀌어도 섞이지 않는다 — 수의 일부를 지웠으면 그 수가 그대로일 때만 되돌린다."""
    review = build_review_source("하루 꼭 3회 세척한다. {#b-p001}\n")
    for quote, is_apart in (("꼭 ", True), ("꼭 3", False)):
        deleted = accept(review, quote, "" if is_apart else "1")
        deleted = deleted if is_apart else accept(build_review_source("하루 13회 세척한다. {#b-p001}\n"), "1", "")
        changed = accept(deleted.review, "3회", "5회")
        assert deleted.applied is not None
        carried = carry_anchor(deleted.review, changed, deleted.applied.anchor, deleted=deleted.applied.replaced)
        assert (carried.covered_at is None) is is_apart


def test_two_deletions_side_by_side_come_back_in_order() -> None:
    """앞 낱말을 지운 자리와 다음 낱말을 지운 자리가 한 점이 된다 — 나중 것을 되돌리면 앞의 것이 그 앞인지 뒤인지는 받을 때만 안다."""
    source = "매우 깨끗이 세척한다. {#b-p001}\n"
    first = accept(build_review_source(source), "매우 ", "")
    second = accept(first.review, "깨끗이 세척한다", "세척한다")
    assert first.applied is not None

    covered = carry_anchor(first.review, second, first.applied.anchor, deleted=first.applied.replaced)

    assert covered.covered_at == 0
    back = undo(second.review, second)
    restored = replace(first.applied, anchor=restore_anchor(back, covered.anchor, 0, deleted=first.applied.replaced))
    assert undo(back.review, replace(first, applied=restored)).review.parsed.source == source


def test_a_covered_deletion_is_not_undone_in_a_copy_of_its_sentence() -> None:
    before, after = "앞에서 준비한 도구와 원료를 작업대에 늘어놓고 수를 센다. ", " 뒤에서 쓸 도구는 다시 닦아 선반에 올려 두고 문을 닫는다."
    review = build_review_source(f"{before}정제수로 꼭 세척한다.{after} {{#b-p001}}\n")
    deleted = accept(review, "꼭 ", "")
    written = accept(deleted.review, "세척한다", "잘 세척한다")
    assert deleted.applied is not None
    covered = carry_anchor(deleted.review, written, deleted.applied.anchor, deleted=deleted.applied.replaced)

    copied = build_review_source(f"{before}정제수로 잘 세척한다.{after} {before}정제수로 세척한다.{after} {{#b-p001}}\n")

    assert not can_revert(copied, replace(deleted.applied, anchor=covered.anchor))


def test_text_written_where_something_was_deleted_makes_the_place_unclear() -> None:
    review = build_review_source("정제수로 꼭 세척한다. {#b-p001}\n")
    deleted = accept(review, "꼭 ", "")
    written = accept(deleted.review, "세척한다", "잘 세척한다")
    assert deleted.applied is not None

    covered = carry_anchor(deleted.review, written, deleted.applied.anchor, deleted=deleted.applied.replaced)

    assert covered.covered_at == 0 and not can_revert(written.review, replace(deleted.applied, anchor=covered.anchor))
    back = undo(written.review, written)
    restored = restore_anchor(back, covered.anchor, 0, deleted=deleted.applied.replaced)
    assert undo(back.review, replace(deleted, applied=replace(deleted.applied, anchor=restored))).review.parsed.source == review.parsed.source


def test_anchors_without_a_place_stay_as_they_are() -> None:
    review = build_review_source("정제수로 세척한다. {#b-p001}\n")
    change = accept(review, "정제수로", "주사용수로")
    unplaced = (Anchor(), Anchor("b-gone", "글"), Anchor("b-p001"), Anchor("b-p001", "없는 글", "앞", "뒤", 3))

    assert [carry_anchor(review, change, anchor) for anchor in unplaced] == [CarriedAnchor(anchor) for anchor in unplaced]
    assert restore_anchor(change, Anchor("b-p001", "없는 글", "앞", "뒤", 3), 0) == Anchor("b-p001", "없는 글", "앞", "뒤", 3)


@pytest.mark.parametrize("seed", range(4))
def test_carried_anchors_stay_on_their_words(seed: int) -> None:
    """긴 문서의 아무 블록에서 낱말 몇을 고친 제안을 받는다 — 고른 글 밖의 의견은 꼭 그 자리로, 안의 의견은 제 낱말에 있거나 낡는다(똑같은 다른 낱말이 아니라)."""
    rng = random.Random(seed)
    review = build_review_source(mark_blocks(build_long_source(6_000)))
    seen: Counter[str] = Counter()
    for marked in review.parsed.blocks:
        block = review.get_block(str(marked.id))
        assert block is not None
        words = [found.span() for found in re.finditer(r"[^\s\t\n]+", block.text)]
        first, last = sorted(rng.choices(range(len(words)), k=2))
        start, end = words[first][0], words[last][1]
        moved: dict[tuple[int, int], int | None] = {span: span[0] for span in words[:first]}
        suggestion = ""
        for number, (low, high) in enumerate(words[first : last + 1]):
            suggestion += block.text[words[first + number - 1][1] : low] if number else ""
            is_changed = rng.random() < 0.3
            moved[low, high] = None if is_changed else start + len(suggestion)
            suggestion += f"바꾼글{number}" if is_changed else block.text[low:high]
        moved |= {span: span[0] + start + len(suggestion) - end for span in words[last + 1 :]}
        change = apply_suggestion(review, build_anchor(block, start, end), suggestion) if suggestion != block.text[start:end] else None
        if not isinstance(change, SourceChange):
            continue
        for (low, high), place in moved.items():
            carried = carry_anchor(review, change, build_anchor(block, low, high))
            found = resolve_anchor(change.review, carried.anchor).text_range
            if low < start or low >= end:
                assert found is not None and place is not None
            assert found is None or found[0] == place, (block.text[low:high], suggestion)
            assert (found is None) == (carried.covered_at is not None)
            seen["kept" if found is not None else "changed" if place is None else "unclear"] += 1
    assert seen["kept"] > 10 * seen["unclear"] and seen["changed"] > 50, dict(seen)


# ── 받기와 취소를 섞어 — 의견은 제 글자에 있거나 낡아 있고, 받은 차례의 거꾸로 취소하면 모두 처음 자리다

WORDS = ("칭량은", "3회", "30분", "세척한다.", "정제수로", "5", "25", "℃", "±0.5%", "이내로", "건조", "2–8", "😀", "(a)", "1.5", "10,000", "QA-001", "승인", "미승인", "pH", "300")
TYPO = "flowchat"  # 머리를 잘못 적어 그리지 못한 흐름도 — 원문이 글로 보이고, 이것을 고친 제안을 받으면 그림이 된다
Ids = list[int]


@dataclass
class Comment:
    """의견 하나 — 서비스(app/review/threads.py)가 행에 두는 것과, 고른 글자들의 번호."""

    anchor: Anchor
    ids: Ids
    applied: AppliedSuggestion | None = None
    covered: dict[int, int] = field(default_factory=dict)
    ids_before: Ids = field(default_factory=list)
    swapped: list[tuple[str, str]] = field(default_factory=list)  # 받을 때 바뀐 낱말들 — (빠진 글, 넣은 글)


class Page:
    """블록 하나와 그 의견들 — 원문 글자마다 번호를 매겨, 같은 글이 아니라 바로 그 글자에 있는지 본다."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.review = build_review_source(mark_blocks(build_block(rng)))
        self.ids = list(range(len(self.review.parsed.source)))
        self.comments: list[Comment] = []
        self.accepted: list[Comment] = []
        block = self.block
        spans = [found.span() for found in re.finditer(r"\S+", block.text)]
        for _ in range(rng.randint(2, 6)):
            first = 0 if self.block.text.startswith(TYPO) and rng.random() < 0.3 else rng.randrange(len(spans))
            part = block.find_part(*spans[first])  # 흐름도의 의견은 상자 하나를 넘지 않는다
            assert part is not None
            end = min(part.end, spans[min(len(spans) - 1, first + rng.choice((0, 0, 0, 1, 2, 5)))][1])
            anchor = build_anchor(block, spans[first][0], end)
            self.comments.append(Comment(anchor, self.read_ids(anchor) or []))

    @property
    def block(self) -> ReviewBlock:
        block = self.review.get_block(str(self.review.parsed.blocks[0].id))
        assert block is not None
        return block

    def read_ids(self, anchor: Anchor) -> Ids | None:
        """닻이 가리키는 글자들의 번호 — 낡았으면 None. 원문에 없는 글자(칸 사이)는 -1."""
        found = resolve_anchor(self.review, anchor)
        if found.block is None or found.text_range is None:
            return None
        spots = [found.block.find_source_range(at, at + 1) for at in range(*found.text_range)]
        return [self.ids[spot[0]] if spot is not None else -1 for spot in spots]

    def accept(self, comment: Comment) -> None:
        quote = comment.anchor.quote
        change = apply_suggestion(self.review, comment.anchor, rewrite(self.rng, quote))
        if not isinstance(change, SourceChange) or change.applied is None or change.applied.anchor.quote == change.applied.replaced:
            return
        low = change.source_range[0]
        comment.ids_before = self.ids[low : low + len(change.applied.source_before)]
        at, kept = 0, list[int]()
        for edit in change.edits:
            fresh = max(self.ids + kept) + 1
            kept += [*self.ids[at : edit.start], *range(fresh, fresh + len(edit.text))]
            at = edit.end
        comment.swapped = [(self.block.text[start:end], text) for start, end, text in change.changes]
        comment.covered = self.carry(comment, change, {})
        comment.applied = change.applied
        self.review, self.ids = change.review, kept + self.ids[at:]
        self.accepted.append(comment)

    def undo(self, comment: Comment) -> bool:
        applied = comment.applied
        assert applied is not None
        change = revert_suggestion(self.review, applied)
        assert can_revert(self.review, applied) is (change is not None)
        if change is None:
            return False
        block = self.block.undrawn if change.block.is_literal else self.block  # 그림이 되게 한 제안이면 울타리 글에서 되돌린다
        assert [(text, block.text[start:end]) for start, end, text in change.changes] == comment.swapped  # 받을 때의 비교를 그대로 뒤집는다
        self.carry(comment, change, comment.covered)
        low = change.edits[0].start - len(commonprefix([applied.source_after, applied.source_before]))
        self.review, self.ids = change.review, self.ids[:low] + comment.ids_before + self.ids[low + len(applied.source_after) :]
        start = change.target[0] + applied.replaced.index(comment.anchor.quote)
        comment.anchor, comment.applied = build_anchor(change.block, start, start + len(comment.anchor.quote)), None
        self.accepted.remove(comment)
        return True

    def carry(self, changed: Comment, change: SourceChange, covered: dict[int, int]) -> dict[int, int]:
        found: dict[int, int] = {}
        for number, other in enumerate(self.comments):
            if other is changed:
                continue
            anchor, deleted = (other.applied.anchor, other.applied.replaced) if other.applied is not None else (other.anchor, "")
            if number in covered:
                carried = CarriedAnchor(restore_anchor(change, anchor, covered[number], deleted=deleted))
            else:
                carried = carry_anchor(self.review, change, anchor, deleted=deleted)
            if carried.covered_at is not None:
                found[number] = carried.covered_at
            if other.applied is not None:
                other.applied = replace(other.applied, anchor=carried.anchor)
            else:
                other.anchor = carried.anchor
        return found

    def check(self) -> None:
        for comment in self.comments:
            found = self.read_ids(comment.anchor) if comment.applied is None else None
            assert found in (None, comment.ids), (comment.anchor.quote, self.review.parsed.source)


def build_block(rng: random.Random) -> str:
    if rng.random() < 0.25:
        return build_flowchart_block(rng)
    if rng.random() < 0.6:
        return " ".join(word if rng.random() < 0.85 else f"**{word}**" for word in rng.choices(WORDS, k=rng.randint(1, 24))) + "\n"
    row = f"| {rng.choice(WORDS)} | {rng.choice(WORDS)} |\n"
    return "| a | b |\n|---|---|\n" + "".join(row if rng.random() < 0.5 else f"| {rng.choice(WORDS)} | {rng.choice(WORDS)} |\n" for _ in range(rng.randint(1, 8)))


def build_flowchart_block(rng: random.Random) -> str:
    boxes = tuple(Box(f"n{number}", "process", " ".join(rng.choices(WORDS, k=rng.randint(1, 5))).replace(" 5", "\n5")) for number in range(rng.randint(1, 5)))
    ends = [(rng.choice(boxes).id, rng.choice(boxes).id) for _ in range(rng.randint(0, 4))]
    block = format_flowchart_block(Flowchart("TD", boxes, tuple(Arrow(source, target, rng.choice(("", "승인", "미승인", "5 25"))) for source, target in ends))) + "\n"
    return block.replace("flowchart", TYPO) if rng.random() < 0.3 else block


def rewrite(rng: random.Random, quote: str) -> str:
    if quote.startswith(TYPO) and rng.random() < 0.7:
        return quote.replace(TYPO, "flowchart")
    words = quote.split(" ")
    return rng.choice(
        [
            "",
            " ".join(rng.choice(WORDS) if rng.random() < 0.4 else word for word in words),
            " ".join(rng.sample(words, len(words))),
            quote + rng.choice(("0", "분", " 이상", "%", "a", ".")),
            rng.choice(("1", "약 ", "-", "미")) + quote,
            " ".join(rng.choices(WORDS, k=rng.randint(1, 8))),
        ]
    )


@pytest.mark.parametrize("seed", range(4))
def test_accepts_and_undos_never_move_a_comment(seed: int) -> None:
    rng = random.Random(seed)
    undone = 0
    for _ in range(500):
        page = Page(rng)
        texts = [page.review.parsed.source]
        for _ in range(rng.randint(1, 6)):
            waiting = [comment for comment in page.comments if comment.applied is None]
            if page.accepted and (not waiting or rng.random() < 0.3):
                assert page.undo(page.accepted[-1])
                texts.pop()
                assert page.review.parsed.source == texts[-1]
            else:
                taken = len(page.accepted)
                page.accept(rng.choice(waiting))
                texts += [page.review.parsed.source] if len(page.accepted) > taken else []
            page.check()
        while page.accepted:
            assert page.undo(page.accepted[-1])
            page.check()
            undone += 1
        assert page.review.parsed.source == texts[0]
        assert [page.read_ids(comment.anchor) for comment in page.comments] == [comment.ids for comment in page.comments]
    assert undone > 500


@pytest.mark.parametrize(
    ("quote", "suggestion", "is_same"),
    [("3회", "3회", True), ("온도\t2–8 ℃\n습도", "온도 2–8 ℃ 습도", True), ("3회", "3회 ", False), ("온도\t2–8 ℃", "온도  2–8 ℃", False), ("3회", "", False)],
)
def test_the_same_text_from_a_one_line_box_is_no_suggestion(quote: str, suggestion: str, is_same: bool) -> None:
    assert is_same_suggestion(quote, suggestion) is is_same
