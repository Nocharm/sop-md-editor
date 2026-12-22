"""Left untranslated or not (D78, D82) — the one judgement behind the warnings and behind what an AI draft may replace, the hash of a block's words, and the outline two versions of a source are held against."""

import unicodedata

import pytest

from app.dialect import TextEdit, apply_edits
from app.pairs import check_pairs
from app.pairs.check import find_untranslated, list_insert_anchors, rewrite_block_text
from app.pairs.wrong_lang import has_translatable_text, is_mostly_wrong_lang
from tests.pairs import check_bodies, make_side


@pytest.mark.parametrize(
    ("ko", "en", "expected"),
    [
        ("저울을 확인한다. {#b-p001}\n", "저울을 확인한다. {#b-p001}\n", "same_text"),
        ("저울을 다시 확인한다. {#b-p001}\n", "저울을 확인한다. {#b-p001}\n", "wrong_lang"),
        ("저울을 다시 확인한다. {#b-p001}\n", "SOP-QA-001에 따라 HPLC를 확인한다. {#b-p001}\n", "wrong_lang"),  # codes and abbreviations are not English words
        ("저울을 확인한다. {#b-p001}\n", "Check the 저울. {#b-p001}\n", None),  # warned about, but someone was translating it
        ("저울을 확인한다. {#b-p001}\n", "Check the scale. {#b-p001}\n", None),
        ("{#b-p001}\n```text\n가\n```\n", "{#b-p001}\n```text\n가\n```\n", None),  # code has no words to translate
    ],
)
def test_untranslated_is_what_the_pair_check_says_and_more_than_half(ko: str, en: str, expected: str | None) -> None:
    assert find_untranslated(make_side("en", en), make_side("ko", ko), "b-p001") == expected


def test_a_half_translated_text_still_gets_its_warning() -> None:
    codes = {issue.code for issue in check_pairs(make_side("en", "Check the 저울. {#b-p001}\n"), make_side("ko", "저울을 확인한다. {#b-p001}\n"))}

    assert codes == {"pair_wrong_lang"} and check_bodies("저울 {#b-p001}\n", "저울 {#b-p001}\n") == [("pair_same_text", "warn", {})]


def test_most_of_the_letters_decide() -> None:
    assert is_mostly_wrong_lang("저울을 확인하고 the 기록한다", "en") and not is_mostly_wrong_lang("Check the scale 저울", "en")
    assert is_mostly_wrong_lang("Check the scale 저", "ko") and not is_mostly_wrong_lang("저울을 확인한다", "ko")
    assert not is_mostly_wrong_lang("HPLC 10 mL", "ko") and not is_mostly_wrong_lang("", "en")


def test_decomposed_hangul_counts_as_hangul() -> None:
    text = unicodedata.normalize("NFD", "저울을 확인한다")

    assert has_translatable_text(text, "en") and not has_translatable_text(text, "ko") and is_mostly_wrong_lang(text, "en")


def test_the_hash_is_of_the_words_with_the_cells_kept_apart() -> None:
    def read(body: str) -> str:
        return make_side("ko", body).blocks["b-p001"].text_hash

    assert read("## 1.1 저울 {#b-p001}\n") == read("### 4.2.1. **저울** {#b-p001 .ai-draft}\n") == read("저울 {#b-p001}\n")
    assert read("둘째  줄 {#b-p001}\n") == read("둘째\n줄 {#b-p001}\n")
    table = "{#b-p001}\n| %s |\n|---|---|\n| 1 | 2 |\n"
    assert read(table % "가 | 나") == read(table % "가    |    나") != read(table % "가 나 | ")  # a word moved to the next cell is another text
    chart = "{#b-p001}\n```mermaid\nflowchart TD\n    n1[\"%s\"]\n```\n"
    assert read(chart % "가") != read(chart % "나")


CHART = '{#b-p001}\n```mermaid\nflowchart TD\n    n1["가"]\n    n2%s\n    %s\n```\n'
TABLE = "{#b-p001}\n| 가 | 나 | 다 |\n|---|---|---|\n%s\n"


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("가 :icon[goggles] 나 {#b-p001}\n", "가 나 {#b-p001}\n"),
        (TABLE % "| :icon[goggles] 1 | 2 | 3 |", TABLE % "| 1 :icon[gloves] | 2 | 3 |"),
        (TABLE % "| 1 | 2 ||", TABLE % "| 1 || 2 |"),  # which cells are one cell
        (CHART % ('["나"]', "n1 --> n2"), CHART % ('{"나"}', "n2 --> n1")),  # where an arrow goes, and the kind of a box
        ("[가](https://a.b) {#b-p001}\n", "**가** {#b-p001}\n"),
        ("## 가 {#b-p001}\n", "### 가 {#b-p001}\n"),
        ("![가](asset:a-abcd1234) {#b-p001}\n", "![가](asset:a-zzzz1234) {#b-p001}\n"),
    ],
    ids=["icon", "icon-in-a-cell", "merge", "arrow-and-box", "link", "level", "picture"],
)
def test_the_hash_is_blind_to_what_is_not_words(one: str, other: str) -> None:
    """The contract says so (ai-api.md) — the pair checks look at these, and a confirm or a result of the translation check does not notice them."""
    assert make_side("ko", one).blocks["b-p001"].text_hash == make_side("ko", other).blocks["b-p001"].text_hash


def test_the_outline_sees_what_changed_and_not_where_it_stands() -> None:
    before = make_side("ko", "가 {#b-p001}\n\n- 나 {#b-p002}\n")

    assert make_side("ko", "앞 {#b-p000}\n\n가 {#b-p001}\n\n- 나 {#b-p002}\n").outline["b-p002"] == before.outline["b-p002"]
    for body in ("나 {#b-p002}\n", "- 나 {#b-p002 .ai-draft}\n", "- 다 {#b-p002}\n", "> - 나 {#b-p002}\n", "- # 나 {#b-p002}\n"):
        assert make_side("ko", body).outline["b-p002"] != before.outline["b-p002"], body


def test_a_block_text_can_be_rewritten_by_places_in_the_source() -> None:
    side = make_side("ko", "앞 {#b-p000}\n\n{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n")
    at = side.parsed.source.index("나")

    text = rewrite_block_text(side.parsed, side.blocks["b-t001"].ref, [TextEdit(at, at + 1, "다")])

    assert text == "{#b-t001}\n| 가 | 다 |\n|---|---|\n| 1 | 2 |"
    assert text in apply_edits(side.parsed.source, [TextEdit(at, at + 1, "다")])


def test_the_place_of_a_missing_block_is_after_the_closest_pair_before_it() -> None:
    en, ko = make_side("en", "A {#b-p001}\n\nD {#b-p004}\n"), make_side("ko", "가 {#b-p001}\n\n나 {#b-p002}\n\n다 {#b-p003}\n\n라 {#b-p004}\n")

    assert list_insert_anchors(en, ko) == {"b-p001": None, "b-p002": "b-p001", "b-p003": "b-p001", "b-p004": "b-p001"}
