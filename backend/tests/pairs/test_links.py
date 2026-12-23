"""Links that only one language has (S24) — told where they are missing, with a fix where one place in the text says the same."""

import pytest

from app.dialect import Issue, apply_edits
from app.pairs import check_pairs
from app.pairs.excerpts import read_excerpts
from tests.pairs import make_side

EN = "# Procedures {#b-c001}\n\n## Rinse {#b-h001}\n\n%s {#b-p001}\n\nTable 2. Limits {#b-t002}\n"
KO = "# 절차 {#b-c001}\n\n## 헹굼 {#b-h001}\n\n%s {#b-p001}\n\n표 2. 기준 {#b-t002}\n"


def check_links(en: str, ko: str) -> tuple[list[Issue], list[Issue]]:
    """(영어 쪽, 국문 쪽)의 pair_links."""
    sides = make_side("en", EN % en), make_side("ko", KO % ko)
    return tuple([issue for issue in check_pairs(mine, other) if issue.code == "pair_links"] for mine, other in (sides, sides[::-1]))  # type: ignore[return-value]


def fix_english(en: str, ko: str) -> str:
    """영어 쪽의 고침을 얹은 문단."""
    [issue], _ = check_links(en, ko)
    return apply_edits(make_side("en", EN % en).parsed.source, issue.fix).split("\n")[issue.line].removesuffix(" {#b-p001}")


@pytest.mark.parametrize(
    ("en", "ko"),
    [
        ("See [Table 2](#b-t002).", "[표 2](#b-t002)를 본다."),
        ("See [1.1](#b-h001) and [Table 2](#b-t002).", "[표 2](#b-t002)와 [1.1](#b-h001)을 본다."),  # the order of words differs between languages
        ("No link at all.", "링크가 없다."),
    ],
)
def test_the_same_places_in_both_languages_are_fine(en: str, ko: str) -> None:
    assert check_links(en, ko) == ([], [])


def test_only_the_side_without_the_link_is_told() -> None:
    from_en, from_ko = check_links("Rinse until it is within the limits.", "[표 2](#b-t002)의 기준에 들 때까지 헹군다.")

    assert from_ko == []
    assert [(issue.code, issue.severity, issue.block_id, dict(issue.args), issue.fix) for issue in from_en] == [("pair_links", "warn", "b-p001", {"links": "표 2"}, ())]


def test_links_to_different_places_are_told_on_both_sides() -> None:
    from_en, from_ko = check_links("See [Table 2](#b-t002).", "[1.1](#b-h001)을 본다.")

    assert [dict(issue.args) for issue in (*from_en, *from_ko)] == [{"links": "1.1"}, {"links": "Table 2"}]


def test_more_than_three_are_counted() -> None:
    links = " ".join(f"[이름{n}](https://example.test/{n})" for n in range(5))

    [issue], _ = check_links("Nothing.", links)

    assert issue.args["links"] == "이름0, 이름1, 이름2 +2"


@pytest.mark.parametrize(
    ("en", "ko", "fixed"),
    [
        ("Within the limits in Table 2.", "[표 2](#b-t002)의 기준.", "Within the limits in [Table 2](#b-t002)."),
        ("Rinse as in 1.1, twice.", "[1.1](#b-h001)처럼 두 번.", "Rinse as in [1.1](#b-h001), twice."),
        ("See 1.1 and Table 2.", "[1.1](#b-h001)과 [표 2](#b-t002).", "See [1.1](#b-h001) and [Table 2](#b-t002)."),
        ("Follow SOP-QA-0074.", "[SOP-QA-0074](https://example.test/a)를 따른다.", "Follow [SOP-QA-0074](https://example.test/a)."),
        ("Table 2 and Table 2.", "[표 2](#b-t002)와 표 2.", "Table 2 and Table 2."),  # which of the two only a person knows
        ("Add 1.1 mL.", "[1.1](#b-h001)처럼 넣는다.", "Add 1.1 mL."),  # a value, not a clause
        ("Table 20 and `Table 2`.", "[표 2](#b-t002)를 본다.", "Table 20 and `Table 2`."),
        ("[Table 2](https://example.test/old).", "[표 2](#b-t002)를 본다.", "[Table 2](https://example.test/old)."),
    ],
)
def test_the_fix_links_the_one_place_that_says_the_same(en: str, ko: str, fixed: str) -> None:
    assert fix_english(en, ko) == fixed


def test_a_fixed_paragraph_is_fine_and_keeps_its_marker() -> None:
    mine, other = make_side("en", EN % "Within the limits in Table 2."), make_side("ko", KO % "[표 2](#b-t002)의 기준.")
    [issue] = [found for found in check_pairs(mine, other) if found.code == "pair_links"]
    fixed = mine.reparse(apply_edits(mine.parsed.source, issue.fix))

    assert "pair_links" not in {found.code for found in check_pairs(fixed, other)}
    assert fixed.blocks["b-p001"].plain == "Within the limits in Table 2."


def test_a_missing_link_is_not_told_again_as_a_number_that_differs() -> None:
    sides = make_side("en", EN % "Rinse as in 1.1, twice."), make_side("ko", KO % "[1.1](#b-h001)처럼 두 번.")
    wrong = make_side("en", EN % "Rinse as in 1.1 for 30 min."), make_side("ko", KO % "[1.1](#b-h001)처럼 20분.")

    told = [[dict(found.args) for found in check_pairs(mine, other) if found.code == "pair_numbers"] for mine, other in (sides, sides[::-1], wrong)]

    assert told == [[], [], [{"mine": "30", "other": "20"}]]  # a number besides the link still counts


def test_links_in_the_cells_of_a_table_count_together() -> None:
    en = "{#b-g001}\n| Item | Where |\n| --- | --- |\n| Rinse | Table 2 |\n"
    ko = "{#b-g001}\n| 항목 | 어디 |\n| --- | --- |\n| 헹굼 | [표 2](#b-t002) |\n"
    sides = make_side("en", EN % "x" + "\n" + en), make_side("ko", KO % "x" + "\n" + ko)

    [issue] = [found for found in check_pairs(*sides) if found.code == "pair_links"]

    assert issue.block_id == "b-g001" and "| Rinse | [Table 2](#b-t002) |" in apply_edits(sides[0].parsed.source, issue.fix)


def test_the_report_marks_the_link_in_the_language_that_has_it() -> None:
    sides = {"en": make_side("en", EN % "Within the limits in Table 2."), "ko": make_side("ko", KO % "[표 2](#b-t002)의 기준.")}

    shown = read_excerpts(sides, "b-p001", "pair_links", lang="en")

    assert (shown["en"].marks, [shown["ko"].text[slice(*mark)] for mark in shown["ko"].marks]) == ((), ["표 2"])
