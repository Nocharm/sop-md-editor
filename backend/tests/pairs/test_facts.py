"""What the app compared before a person reads a paragraph — numbers and units the way the pair check reads them, terms only from what people wrote or confirmed in this document."""

import pytest

from app.pairs.facts import MAX_TERMS, MAX_VALUE_FACTS, list_facts
from tests.pairs import make_side

GLOSSARY_KO = "{#b-t001}\n| 이름 | 뜻 |\n|---|---|\n| 세척액 | 탱크를 씻는 액 |\n| 세척 | 씻는 일 |\n\n## 배출 밸브 {#b-h001}\n\n"
GLOSSARY_EN = "{#b-t001}\n| Name | Meaning |\n|---|---|\n| Cleaning solution | The liquid |\n| Rinse | The work |\n\n## Drain valve {#b-h001}\n\n"


def compare(en: str, ko: str, *, block_id: str = "b-p001", source_lang: str = "ko") -> list[tuple[str, str, str, bool]]:
    facts = list_facts({"en": make_side("en", en), "ko": make_side("ko", ko)}, block_id, source_lang=source_lang)
    return [(fact.kind, fact.en, fact.ko, fact.is_same) for fact in facts]


def compare_terms(en: str, ko: str, *, source_lang: str = "ko", glossary: tuple[str, str] = (GLOSSARY_EN, GLOSSARY_KO)) -> list[tuple[str, str, bool]]:
    found = compare(glossary[0] + en + " {#b-p001}\n", glossary[1] + ko + " {#b-p001}\n", source_lang=source_lang)
    return [(en_text, ko_text, is_same) for kind, en_text, ko_text, is_same in found if kind == "term"]


def test_numbers_and_units_are_shown_as_they_are_written() -> None:
    assert compare("Circulate it for 1,000 minutes. {#b-p001}\n", "1000분 동안 순환한다. {#b-p001}\n") == [("number", "1,000", "1000", True), ("unit", "minutes", "분", True)]


def test_what_differs_comes_first_and_the_same_thing_is_said_once() -> None:
    found = compare("Wait 5 minutes, then 5 minutes, then 30 minutes. {#b-p001}\n", "5분, 다시 5분 기다리고 20분 둔다. {#b-p001}\n")

    assert found == [("number", "30", "", False), ("number", "", "20", False), ("number", "5", "5", True), ("unit", "minutes", "분", True)]


def test_a_unit_that_differs_shows_both() -> None:
    assert compare("Dry for 24 hours. {#b-p001}\n", "24분 말린다. {#b-p001}\n") == [("number", "24", "24", True), ("unit", "hours", "분", False)]


def test_a_unit_only_one_language_has_is_not_compared_as_in_the_check() -> None:
    assert compare("Take 10 mL. {#b-p001}\n", "10 밀리리터를 뺀다. {#b-p001}\n") == [("number", "10", "10", True)]


def test_a_table_with_many_numbers_does_not_fill_the_screen() -> None:
    rows = range(1, MAX_VALUE_FACTS + 20)
    en, ko = ("{#b-p001}\n| A | B |\n|---|---|\n" + "".join(f"| {row} | x |\n" for row in rows) + f"| {last} | x |\n" for last in (900, 700))

    numbers = compare(en, ko)

    assert len(numbers) == MAX_VALUE_FACTS and numbers[:3] == [("number", "900", "", False), ("number", "", "700", False), ("number", "1", "1", True)]


def test_flowchart_boxes_are_compared_one_by_one() -> None:
    chart = '{#b-p001}\n```mermaid\nflowchart TD\n    n1["%s"]\n    n2["%s"]\n    n1 --> n2\n```\n'

    found = compare(chart % ("Weigh 5 g", "Wait 9 min"), chart % ("9 g 칭량", "5분 대기"))

    assert [fact[:3] for fact in found if not fact[3]] == [("number", "5", ""), ("number", "", "9"), ("number", "9", ""), ("number", "", "5")]


@pytest.mark.parametrize(
    ("en", "ko", "expected"),
    [
        ("Circulate the cleaning solution.", "세척액을 순환한다.", [("cleaning solution", "세척액", True)]),
        ("Circulate the cleaning solutions.", "세척액은 순환한다.", [("cleaning solutions", "세척액", True)]),
        ("Circulate the detergent.", "세척액을 순환한다.", [("Cleaning solution", "세척액", False)]),
        ("Close the drain valve.", "배출밸브를 잠근다.", [("drain valve", "배출밸브", True)]),  # spaces are written both ways
        ("Rinse it.", "세척액과 세척을 정한다.", [("Cleaning solution", "세척액", False), ("Rinse", "세척", True)]),
        ("Go to the washing room.", "세척실로 간다.", []),  # another word that begins with the term
        ("Wash it again.", "재세척한다.", []),
    ],
)
def test_a_term_of_the_original_is_looked_for_in_the_translation(en: str, ko: str, expected: list[tuple[str, str, bool]]) -> None:
    assert compare_terms(en, ko) == expected


def test_a_term_translated_in_two_ways_is_right_with_either() -> None:
    glossary = (GLOSSARY_EN + "Cleaning agent {#b-p009}\n\n", GLOSSARY_KO + "세척액 {#b-p009}\n\n")

    assert compare_terms("Drain the cleaning agent.", "세척액을 뺀다.", glossary=glossary) == [("cleaning agent", "세척액", True)]
    assert compare_terms("Drain the liquid.", "세척액을 뺀다.", glossary=glossary) == [("Cleaning solution", "세척액", False)]


def test_the_words_of_a_link_are_no_term_when_the_translation_gets_the_number() -> None:
    """옮길 때 링크의 이름표는 조항 번호로 보낸다 — 번호만 적힌 번역이 용어를 빠뜨린 것으로 보이지 않게."""
    ko, en = "# 절차 {#b-c001}\n\n## 배출 밸브 {#b-h001}\n\n%s {#b-p001}\n", "# Procedures {#b-c001}\n\n## Drain valve {#b-h001}\n\n%s {#b-p001}\n"

    assert compare(en % "Work as in [1.1](#b-h001).", ko % "[배출 밸브](#b-h001)처럼 한다.") == []
    assert compare(en % "Close it.", ko % "배출 밸브를 잠근다.") == [("term", "Drain valve", "배출 밸브", False)]


def test_the_original_can_be_english() -> None:
    assert compare_terms("Close the Drain Valves.", "배출 밸브를 잠근다.", source_lang="en") == [("Drain Valves", "배출 밸브", True)]
    assert compare_terms("Close it.", "배출 밸브를 잠근다.", source_lang="en") == []


@pytest.mark.parametrize(
    "glossary",
    [
        ("Cleaning solution {#b-p009 .ai-draft}\n\n", "세척액 {#b-p009}\n\n"),  # nobody confirmed it
        ("세척액 {#b-p009}\n\n", "세척액 {#b-p009}\n\n"),  # a copy nobody translated
        ("Use the solution. {#b-p009}\n\n", "세척액 {#b-p009}\n\n"),  # a sentence, not a name
        ("Solution 2 {#b-p009}\n\n", "세척액 2 {#b-p009}\n\n"),
        ("Solution {#b-p009}\n\n", "액 {#b-p009}\n\n"),  # one letter is found everywhere
        ("", "세척액 {#b-p009}\n\n"),
    ],
)
def test_what_people_did_not_settle_is_no_term(glossary: tuple[str, str]) -> None:
    assert compare_terms("Circulate it.", "세척액을 순환한다. 액 2.", glossary=glossary) == []


def test_at_most_six_terms_the_longest_first() -> None:
    names = [("가나다라마바사아자차"[: n + 2], f"Name {'abcdefghij'[n] * 3}") for n in range(8)]
    en = "".join(f"{name} {{#b-q{n:03d}}}\n\n" for n, (_, name) in enumerate(names))
    ko = "".join(f"{name} {{#b-q{n:03d}}}\n\n" for n, (name, _) in enumerate(names))

    found = compare_terms("Nothing.", ", ".join(name for name, _ in names), glossary=(en, ko))

    assert [ko_text for _, ko_text, _ in found] == [name for name, _ in reversed(names)][:MAX_TERMS]


def test_a_paragraph_in_one_language_has_nothing_to_compare() -> None:
    assert compare("One. {#b-p001}\n", "하나 5분. {#b-p002}\n", block_id="b-p002") == []
