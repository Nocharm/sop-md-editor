"""The line of a paragraph the check report shows, and what it marks in it — the cells that differ, not the first cells, and a window around a number that stands far back."""

from collections.abc import Mapping

import pytest

from app.pairs.excerpts import MAX_EXCERPT_CHARS, read_excerpts
from tests.pairs import make_side

TABLE = "{#b-t001}\n| %s | %s | %s |\n|---|---|---|\n| %s | %s | %s |\n| %s | %s | %s |\n"
EN_TABLE = TABLE % ("Step", "Time", "Note", "Mix", "10 minutes", "a", "Dry", "30 minutes", "b")
KO_TABLE = TABLE % ("단계", "시간", "비고", "혼합", "10분", "가", "건조", "20분", "나")
CHART = '{#b-flow}\n```mermaid\nflowchart TD\n    n1["%s"]\n    n2["%s"]\n    n1 --> n2\n```\n'

Shown = dict[str, tuple[str, list[str]]]


def show(en: str | None, ko: str | None, block_id: str, code: str = "", *, lang: str | None = None, words: Mapping[str, str] | None = None) -> Shown:
    """언어마다 (보이는 글, 칠한 글들)."""
    sides = {name: make_side(name, body) for name, body in (("en", en), ("ko", ko)) if body is not None}
    found = read_excerpts(sides, block_id, code, lang=lang, words=words)
    return {name: (one.text, [one.text[start:end] for start, end in one.marks]) for name, one in found.items()}


def test_a_paragraph_marks_the_numbers_without_a_partner() -> None:
    found = show("Install it within **30** minutes, in 2 steps. {#b-p001}\n", "2단계로 20분 안에 설치한다. {#b-p001}\n", "b-p001", "pair_numbers")

    assert found == {"en": ("Install it within 30 minutes, in 2 steps.", ["30"]), "ko": ("2단계로 20분 안에 설치한다.", ["20"])}


def test_a_value_with_another_unit_is_marked_with_its_unit() -> None:
    found = show("Dry for 24 hours, then 5 minutes. {#b-p001}\n", "24분 말리고 5분 둔다. {#b-p001}\n", "b-p001", "pair_units")

    assert found == {"en": ("Dry for 24 hours, then 5 minutes.", ["24 hours"]), "ko": ("24분 말리고 5분 둔다.", ["24분"])}


def test_a_table_shows_the_row_of_the_cell_that_differs() -> None:
    assert show(EN_TABLE, KO_TABLE, "b-t001", "pair_numbers") == {"en": ("Dry | 30 minutes | b", ["30"]), "ko": ("건조 | 20분 | 나", ["20"])}


def test_a_repeated_value_is_marked_in_the_cell_that_is_wrong() -> None:
    """칸을 모아 견주면 남는 수는 맨 뒤의 30인데, 틀린 것은 첫 줄이다."""
    en, ko = TABLE % ("a", "30", "", "b", "30", "", "c", "30", ""), TABLE % ("가", "20", "", "나", "30", "", "다", "30", "")

    assert show(en, ko, "b-t001", "pair_numbers") == {"en": ("a | 30", ["30"]), "ko": ("가 | 20", ["20"])}


def test_the_other_language_shows_the_same_row_when_it_has_nothing_to_mark() -> None:
    assert show(EN_TABLE, KO_TABLE.replace("20분", "바로"), "b-t001", "pair_numbers")["ko"] == ("건조 | 바로 | 나", [])


def test_a_value_the_other_language_left_out_is_marked() -> None:
    assert show(EN_TABLE, KO_TABLE.replace("20분", " "), "b-t001", "pair_numbers") == {"en": ("Dry | 30 minutes | b", ["30"]), "ko": ("건조 | 나", [])}


def test_a_unit_in_a_column_of_its_own_is_marked_in_both_cells() -> None:
    en, ko = TABLE % ("Step", "Time", "Unit", "Mix", "10", "min", "Dry", "30", "h"), TABLE % ("단계", "시간", "단위", "혼합", "10", "분", "건조", "30", "분")

    assert show(en, ko, "b-t001", "pair_units") == {"en": ("Dry | 30 | h", ["30", "h"]), "ko": ("건조 | 30 | 분", ["30", "분"])}


def test_tables_of_another_shape_show_their_own_rows() -> None:
    ko = "{#b-t001}\n| 단계 | 시간 |\n|---|---|\n| 건조 | 20분 |\n"

    assert show(EN_TABLE, ko, "b-t001", "pair_numbers") == {"en": ("Mix | 10 minutes | a / Dry | 30 minutes | b", ["10", "30"]), "ko": ("건조 | 20분", ["20"])}


def test_a_row_that_is_too_long_shows_only_the_cell_that_differs() -> None:
    en = TABLE % ("Step", "Time", "Note", "Mix", "10 minutes", "a", "Dry", "30 minutes", "b" * MAX_EXCERPT_CHARS)

    assert show(en, KO_TABLE, "b-t001", "pair_numbers") == {"en": ("30 minutes", ["30"]), "ko": ("건조 | 20분 | 나", ["20"])}


def test_a_flowchart_shows_the_box_that_differs() -> None:
    en, ko = CHART % ("Weigh for 30 minutes", "Record"), CHART % ("20분 칭량", "기록")

    assert show(en, ko, "b-flow", "pair_numbers") == {"en": ("Weigh for 30 minutes", ["30"]), "ko": ("20분 칭량", ["20"])}
    assert show(en, ko, "b-flow", "pair_flowchart_layout") == {"en": ("Weigh for 30 minutes / Record", []), "ko": ("20분 칭량 / 기록", [])}


def test_a_number_far_back_is_shown_with_the_words_before_it() -> None:
    lead, tail = "This part says nothing about time. " * 12, " Nothing more follows here." * 12
    text, marks = show(f"{lead}Dry it for 30 minutes.{tail} {{#b-p001}}\n", "20분 말린다. {#b-p001}\n", "b-p001", "pair_numbers")["en"]

    assert marks == ["30"] and "Dry it for 30 minutes." in text and len(text) == MAX_EXCERPT_CHARS
    assert text.startswith("…") and text.endswith("…") and not text.startswith("… ")


def test_a_long_text_without_marks_is_cut_at_the_end() -> None:
    text, marks = show("word " * 100 + "{#b-p001}\n", None, "b-p001")["en"]

    assert (len(text), text[-1], text[:9], marks) == (MAX_EXCERPT_CHARS, "…", "word word", [])


def test_a_typed_number_is_marked_only_where_it_was_found() -> None:
    en, ko = "## 5.1 Material {#b-h001}\n", "## 5.1 원료 {#b-h001}\n"

    assert show(en, ko, "b-h001", "typed_numbers", lang="ko") == {"en": ("5.1 Material", []), "ko": ("5.1 원료", ["5.1"])}


def test_a_typed_number_is_not_one_of_the_numbers_that_differ() -> None:
    found = show("## 5.1 Dry for 30 minutes {#b-h001}\n", "## 20분 말리기 {#b-h001}\n", "b-h001", "pair_numbers")

    assert found == {"en": ("5.1 Dry for 30 minutes", ["30"]), "ko": ("20분 말리기", ["20"])}


def test_the_clause_number_in_a_link_is_not_one_of_the_numbers_that_differ() -> None:
    """한 언어에 장이 하나 덜 있는 동안 같은 링크의 번호가 다르다 — 짝 검사는 그것을 수로 치지 않는다."""
    en, ko = "# A {#b-h001}\n\n# B {#b-h002}\n\n", "# 나 {#b-h002}\n\n"

    line = show(en + "See [2 B](#b-h002), dry for 30 minutes. {#b-p001}\n", ko + "[1 나](#b-h002)를 보고 20분 말린다. {#b-p001}\n", "b-p001", "pair_numbers")
    table = show(en + TABLE % ("Step", "Time", "", "[2](#b-h002)", "1 h", "", "Dry", "30 minutes", ""), ko + TABLE % ("단계", "시간", "", "[1](#b-h002)", "1시간", "", "건조", "20분", ""), "b-t001", "pair_numbers")

    assert line == {"en": ("See 2 B, dry for 30 minutes.", ["30"]), "ko": ("1 나를 보고 20분 말린다.", ["20"])}
    assert table == {"en": ("Dry | 30 minutes", ["30"]), "ko": ("건조 | 20분", ["20"])}


@pytest.mark.parametrize(
    ("words", "marked"),
    [
        ({"en": "30 minutes", "ko": "20분"}, (["30 minutes"], ["20분"])),
        ({"en": "", "ko": "없는 말"}, ([], [])),
        ({"en": "0 minutes", "ko": ""}, ([], [])),  # the middle of a longer number is not what the model meant
        ({"en": "Dry | 30 minutes", "ko": "건조 | 20분"}, (["Dry", "30 minutes"], ["건조", "20분"])),
    ],
)
def test_the_words_the_model_named_are_marked(words: dict[str, str], marked: tuple[list[str], list[str]]) -> None:
    found = show(EN_TABLE, KO_TABLE, "b-t001", "ai_suspect", words=words)

    assert (found["en"][1], found["ko"][1]) == marked


def test_a_block_one_language_does_not_have_has_only_the_other_text() -> None:
    assert show("One. {#b-p001}\n", "하나. {#b-p001}\n\n둘. {#b-p002}\n", "b-p002", "pair_missing") == {"ko": ("둘.", [])}


def test_identical_words_around_icons_and_line_breaks_are_one_line() -> None:
    found = show("Wear :icon[goggles] goggles\nand gloves. {#b-p001}\n", None, "b-p001")

    assert found == {"en": ("Wear goggles and gloves.", [])}
