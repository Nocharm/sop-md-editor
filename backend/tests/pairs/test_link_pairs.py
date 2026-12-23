"""Links inside a document and the two languages — the numbers in the labels follow the same target, so they are neither compared nor part of what makes a text the same text."""

from app.pairs.verdicts import format_check_text
from app.pairs.wrong_lang import has_translatable_text
from tests.pairs import check_bodies, make_side

HEAD = "# 목적 {#b-a001}\n\n## 세척 {#b-b001}\n\n"
HEAD_EN = "# Purpose {#b-a001}\n\n## Rinse {#b-b001}\n\n"


def test_label_numbers_are_not_compared() -> None:
    """ko에는 이름표가 번호, en에는 글 — 번호는 두 언어가 같은 곳을 따라가니 견줄 것이 없다."""
    ko = HEAD + "[1.1](#b-b001)에 따라 3회 헹군다. {#b-p001}\n"

    assert check_bodies(ko, HEAD_EN + "Rinse 3 times as in [the rinse step](#b-b001). {#b-p001}\n") == []
    assert check_bodies(ko, HEAD_EN + "Rinse 3 times as in [9.9 Rinse](#b-b001). {#b-p001}\n") == []
    assert check_bodies(ko, HEAD_EN + "Rinse 5 times as in [1.1](#b-b001). {#b-p001}\n") == [("pair_numbers", "warn", {"mine": "3", "other": "5"})]


def test_a_value_inside_a_label_is_still_compared() -> None:
    ko, en = HEAD + "[1.1 30분 세척](#b-b001) {#b-p001}\n", HEAD_EN + "[1.1 Rinse for 45 minutes](#b-b001) {#b-p001}\n"

    assert [code for code, _, _ in check_bodies(ko, en)] == ["pair_numbers"]


def test_the_hash_of_a_text_does_not_move_with_the_number() -> None:
    body = HEAD + "[1.1 세척](#b-b001)을 따른다. {#b-p001}\n"
    here, later = make_side("ko", body), make_side("ko", "# 앞 {#b-n001}\n\n" + body)

    before, after = here.blocks["b-p001"], later.blocks["b-p001"]
    assert (before.plain, after.plain) == ("1.1 세척을 따른다.", "2.1 세척을 따른다.")
    assert before.text_hash == after.text_hash and here.outline["b-p001"] == later.outline["b-p001"]
    others = [make_side("ko", body.replace(*change)).blocks["b-p001"].text_hash for change in (("세척](", "헹굼]("), ("#b-b001)", "#b-a001)"))]
    assert before.text_hash not in others


def test_a_copy_is_the_same_text_while_the_two_structures_differ() -> None:
    """영어 쪽에 앞 장이 아직 없어 번호가 어긋난 동안에도 옮기지 않은 문단은 옮기지 않은 문단이다."""
    body = "## 세척 {#b-b001}\n\n[9.9](#b-b001)에 따라 헹군다. {#b-p001}\n"

    found = check_bodies("# 앞 {#b-n001}\n\n# 목적 {#b-a001}\n\n" + body, "# Purpose {#b-a001}\n\n" + body)

    assert ("pair_same_text", "warn", {}) in found


def test_a_model_sees_the_number_of_the_target_in_both_languages() -> None:
    ko, en = make_side("ko", HEAD + "[세척 단계](#b-b001)와 [표 1](#b-t001) {#b-p001}\n\n{#b-t001}\n| [1.1](#b-b001) | 가 |\n|---|---|\n| 1 | 2 |\n"), make_side(
        "en", HEAD_EN + "[9.9 Rinse](#b-b001) and [Table 1](#b-t001) {#b-p001}\n\n{#b-t001}\n| [the step](#b-b001) | A |\n|---|---|\n| 1 | 2 |\n"
    )  # fmt: skip

    assert [format_check_text(side.blocks["b-p001"]) for side in (ko, en)] == ["1.1와 표 1", "1.1 and Table 1"]
    assert [format_check_text(side.blocks["b-t001"]) for side in (ko, en)] == ["1.1 | 가 / 1 | 2", "1.1 | A / 1 | 2"]


def test_a_paragraph_of_one_link_has_nothing_to_translate() -> None:
    assert check_bodies(HEAD + "[1.1](#b-b001) {#b-p001}\n", HEAD_EN + "[1.1](#b-b001) {#b-p001}\n") == []
    assert not has_translatable_text(make_side("ko", HEAD + "[1.1](#b-b001) {#b-p001}\n").blocks["b-p001"].plain, "en")
