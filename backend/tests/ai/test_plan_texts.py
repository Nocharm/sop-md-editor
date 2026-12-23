"""A person's words put in the place of the old ones (plan_texts) — only the pieces that changed, read again as a whole: nothing outside moves, the table and the flowchart keep their shape, and what the
person typed is what the source says. Whatever would become markup of its own is refused, not repaired."""

import random

import pytest

from app.ai.insert import TextPlan, plan_texts
from app.ai.segments import read_segments
from app.dialect import check_dialect
from app.dialect.flowchart.types import MAX_LABEL_CHARS
from app.pairs import PairSide, check_pairs
from tests.ai.test_insert import list_blocking
from tests.ai.test_segments import RICH_KO
from tests.pairs import FRONT_EN, make_side
from tests.synthetic import MARKUP_PIECES, build_flowchart_source, build_random_source

TABLE = "{#b-t001}\n| Item | Time |\n|---|---|\n| Mix | 10 min |\n| ^^ |  |\n"
LINKED = "# One {#b-h001}\n\n## Wash {#b-h002}\n\nRinse as in [the washing step](#b-h002), see [1.1](#b-h002). {#b-p001}\n"
CHART = '{#b-flow}\n```mermaid\nflowchart TD\n    n1["Weigh"]\n    n2{"Right?"}\n    n1 --> n2\n    n2 -->|"No"| n1\n```\n'


def change(en: str, block_id: str, texts: list[str], *, ko: str | None = None, is_confirmed: bool = False) -> tuple[TextPlan | None, str]:
    """(계획, 고친 뒤의 영어 원문에서 머리를 뺀 것)."""
    mine = make_side("en", en)
    plan = plan_texts(mine, make_side("ko", en if ko is None else ko), block_id, texts, is_confirmed=is_confirmed)
    return plan, (plan.side if plan is not None else mine).parsed.source.removeprefix(FRONT_EN)


def get_problem(en: str, block_id: str, texts: list[str], *, ko: str | None = None) -> str | None:
    plan, source = change(en, block_id, texts, ko=ko)
    assert plan is not None and (plan.problem is None or source == en)
    return plan.problem


def test_only_the_words_of_the_paragraph_change() -> None:
    en = "# One {#b-h001}\n\n> 1. Turn it **on**.\n>    Then wait. {#b-p001}\n>\n> 2. Next. {#b-p002}\n"

    plan, source = change(en, "b-p001", ["Turn it **off**, then wait 5 minutes."])

    assert plan is not None and plan.problem is None
    assert source == "# One {#b-h001}\n\n> 1. Turn it **off**, then wait 5 minutes. {#b-p001}\n>\n> 2. Next. {#b-p002}\n"


def test_a_table_changes_cell_by_cell() -> None:
    plan, source = change(TABLE, "b-t001", ["Item", "Time", "Mix | stir", "20 min<br>at most", "5 min"])

    assert plan is not None and plan.problem is None
    assert source == "{#b-t001}\n| Item | Time |\n|---|---|\n| Mix \\| stir | 20 min<br>at most |\n| ^^ | 5 min |\n"


def test_a_flowchart_keeps_its_boxes_and_arrows() -> None:
    plan, source = change(CHART, "b-flow", ['Weigh "it" <now>', "Right?", "Not yet"])

    assert plan is not None and plan.problem is None and source.count("-->") == 2
    assert [segment.text for segment in read_segments(plan.side, "b-flow") or ()] == ['Weigh "it" <now>', "Right?", "Not yet"]


@pytest.mark.parametrize(("typed", "written"), [("- one", "\\- one"), ("1. one", "1\\. one"), ("# one", "\\# one"), ("> one", "\\> one"), ("::: why", "\\::: why"), ("---", "\\---")])
def test_marks_at_the_start_of_a_line_are_shown_as_typed(typed: str, written: str) -> None:
    assert change("Two {#b-p001}\n", "b-p001", [typed])[1] == f"{written} {{#b-p001}}\n"


@pytest.mark.parametrize(
    ("typed", "problem"),
    [
        ("One\ntwo", "line_break"), ("One\N{LINE SEPARATOR}two", "line_break"),
        ("One\N{ZERO WIDTH SPACE}two", "hidden"), ("One &#x202E;two", "hidden"),
        ("", "empty"), ("  ", "empty"), ("&nbsp;", "empty"),
        ("One <b>two</b>", "markup"), ("One<br>two", "markup"), ("One {#b-p002}", "markup"), ("![x](http://a.example/b.png)", "markup"),
        ("One ꙮ", "glyph"),
    ],
)
def test_what_cannot_be_written_there_is_refused_with_a_reason(typed: str, problem: str) -> None:
    assert get_problem("Two {#b-p001}\n\nThree {#b-p002}\n", "b-p001", [typed]) == problem


def test_a_cell_cannot_be_merged_or_emptied_by_typing() -> None:
    assert get_problem(TABLE, "b-t001", ["Item", "Time", "Mix", "^^", ""]) == "markup"
    assert get_problem(TABLE, "b-t001", ["Item", "Time", "", "10 min", ""]) == "empty"
    assert get_problem(TABLE, "b-t001", ["Item", "Time", "Mix", "10 min", ""]) is None  # the cell that was empty may stay empty


def test_a_heading_is_written_without_its_number() -> None:
    en = "# One {#b-h001}\n\n## Two {#b-h002}\n"

    assert get_problem(en, "b-h002", ["1.1 Three"]) == "number" and get_problem(en, "b-h002", ["2.5 mL syringe"]) is None
    assert change(en, "b-h002", ["Three"])[1] == "# One {#b-h001}\n\n## Three {#b-h002}\n"


def test_icons_stay_the_same_as_in_the_other_language() -> None:
    en = "Wear :icon[goggles] goggles {#b-p001}\n"

    assert get_problem(en, "b-p001", ["Wear goggles"]) == "icons" and get_problem(en, "b-p001", ["Put on :icon[goggles] goggles"]) is None
    assert get_problem("Wear goggles {#b-p001}\n", "b-p001", ["Wear :icon[goggles] them"], ko=en) is None  # the difference goes away
    assert get_problem("Wear goggles {#b-p001}\n", "b-p001", ["Wear them"], ko=en) is None  # and one that was there does not stop another change


def test_a_link_keeps_the_words_a_person_gave_it() -> None:
    [shown] = read_segments(make_side("en", LINKED), "b-p001", keeps_labels=True) or ()

    assert shown.text == "Rinse as in [the washing step](#b-h002), see [1.1](#b-h002)."  # for a translation the first link would be [1.1](#b-h002) too
    assert change(LINKED, "b-p001", [shown.text.replace("Rinse", "Rinse twice")])[1] == LINKED.replace("Rinse", "Rinse twice")


def test_a_link_has_to_lead_somewhere() -> None:
    assert get_problem(LINKED, "b-p001", ["Rinse as in [1.1](#b-gone)."]) == "links" and get_problem(LINKED, "b-p001", ["Rinse as in [1.1](#1.1)."]) == "links"
    assert get_problem(LINKED, "b-p001", ["Rinse as in 1.1."]) is None and get_problem(LINKED, "b-p001", ["Rinse as in [the first chapter](#b-h001)."]) is None
    assert get_problem(LINKED.replace("[1.1](#b-h002)", "[1.1](#b-gone)"), "b-p001", ["Rinse twice, see [1.1](#b-gone)."]) is None  # it was broken before


def test_a_box_text_has_a_limit() -> None:
    assert get_problem(CHART, "b-flow", ["a" * (MAX_LABEL_CHARS + 1), "Right?", "No"]) == "too_long"


def test_a_draft_stays_a_draft_until_it_is_confirmed() -> None:
    en = "Two {#b-p001 .ai-draft}\n\nThree {#b-p002 .ai-draft}\n"

    assert change(en, "b-p001", ["Four"])[1] == "Four {#b-p001 .ai-draft}\n\nThree {#b-p002 .ai-draft}\n"
    assert change(en, "b-p001", ["Four"], is_confirmed=True)[1] == "Four {#b-p001}\n\nThree {#b-p002 .ai-draft}\n"
    assert change(en, "b-p001", ["Two"], is_confirmed=True)[1] == "Two {#b-p001}\n\nThree {#b-p002 .ai-draft}\n"


def test_nothing_typed_is_nothing_to_write() -> None:
    mine = make_side("en", RICH_KO)
    for block_id in mine.blocks:
        texts = [segment.text for segment in read_segments(mine, block_id, keeps_labels=True) or ()]
        plan = plan_texts(mine, mine, block_id, [f" {text}\t" for text in texts], is_confirmed=False)
        assert plan is not None and plan.side is mine and plan.problem is None, block_id


def test_pieces_that_do_not_fit_are_not_guessed() -> None:
    assert change(TABLE, "b-t001", ["Item", "Time"])[0] is None
    assert change("One\\\ntwo {#b-p001}\n", "b-p001", ["One two"])[0] is None  # a hard break has no place in one line


@pytest.mark.parametrize("seed", range(4))
def test_whatever_a_person_types_stays_inside_its_paragraph(seed: int) -> None:
    rng = random.Random(seed)
    tried = written = 0
    while tried < 150:
        source = build_random_source(rng) if rng.random() < 0.7 else build_flowchart_source(rng)
        if source is None:
            continue
        mine, other = make_side("en", source), make_side("ko", source)
        picked = [(block_id, segments) for block_id in mine.blocks if (segments := read_segments(mine, block_id, keeps_labels=True))]
        if not picked:
            continue
        tried += 1
        block_id, segments = rng.choice(picked)
        texts = [type_something(rng, segment.text) if rng.random() < 0.6 else segment.text for segment in segments]
        plan = plan_texts(mine, other, block_id, texts, is_confirmed=False)
        assert plan is not None
        if plan.problem is not None or plan.side is mine:
            assert plan.side is mine
            continue
        written += 1
        check_only_this_paragraph_changed(mine, plan.side, block_id, texts, other)
    assert written > 20  # most of what is typed at random is refused, not all of it


def type_something(rng: random.Random, text: str) -> str:
    if rng.random() < 0.4:
        return rng.choice(["Weigh it", "5 g", "a | b", "- list", "C:\\data\\", "[a](https://a.example)", "**bold**"])
    at = rng.randint(0, len(text))
    return text[:at] + rng.choice(MARKUP_PIECES) + text[at:]


def check_only_this_paragraph_changed(before: PairSide, after: PairSide, block_id: str, texts: list[str], other: PairSide) -> None:
    source = after.parsed.source
    assert list(after.blocks) == list(before.blocks), source
    assert {name: seen for name, seen in after.outline.items() if name != block_id} == {name: seen for name, seen in before.outline.items() if name != block_id}, source
    ours, theirs = before.blocks[block_id], after.blocks[block_id]
    assert (ours.kind, ours.level, ours.table, ours.ref.is_draft) == (theirs.kind, theirs.level, theirs.table, theirs.ref.is_draft), source
    spots = read_segments(after, block_id, keeps_labels=True)
    assert spots is not None and len(spots) == len(texts), source
    assert set(list_blocking(after, other)) <= {(issue.code, issue.block_id) for issue in check_pairs(before, other)}, source
    assert sum(issue.severity == "block" for issue in check_dialect(after.parsed)) <= sum(issue.severity == "block" for issue in check_dialect(before.parsed)), source
    again = plan_texts(after, other, block_id, [spot.text for spot in spots], is_confirmed=False)
    assert again is not None and again.side is after, source  # what is read back is what would be written
