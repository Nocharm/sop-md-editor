"""What is kept of the model's answer to the check report (S16) — a correction only when the app put it in and the reported problem was gone with no new one, a summary only with numbers that were sent, a
term only when the document really says so. Everything the model writes is someone else's text."""

from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest

from app.ai import help_replies
from app.ai.help_payloads import FixAsk, TermPair, build_correct_payload, list_fix_asks
from app.ai.help_replies import MAX_FIXES, Fix, SplitTerm, read_summary, take_fixes, take_terms
from app.ai.insert import plan_texts
from tests.ai.test_help_payloads import EN, KO, build

Answer = Callable[[FixAsk], dict[str, Any] | None]
NOTES = {"note_ko": "표에도 20분입니다.", "note_en": "The table also says 20 minutes."}


def say(side: str, text: str, **more: Any) -> dict[str, Any]:
    return {"side": side, "text": text, **NOTES, **more}


def take(answers: dict[str, dict[str, Any] | Answer], ko: str = KO, en: str = EN, **options: Any) -> tuple[list[Fix] | None, dict[str, int]]:
    """문단 → 그 자리의 답(함수면 물은 것을 받아). 답하지 않은 자리는 side none."""
    report, context = build(ko, en, **options)
    keyed = {f"k{n:02d}": ask for n, ask in enumerate(list_fix_asks(report, context))}
    items = []
    for key, ask in keyed.items():
        answer = answers.get(ask.block_id, say("none", ""))
        found = answer(ask) if callable(answer) else answer
        if found is not None:
            items.append({"key": key, **found})
    return take_fixes({"items": items}, keyed, context.sides)


# --- 수정안 ---------------------------------------------------------------------------------------------------------------------------


def test_a_correction_that_was_tried_is_offered_as_it_can_be_sent() -> None:
    fixes, reasons = take({"b-p002": say("en", "Install the filter within 20 minutes.")})

    _, context = build()
    en, ko = context.sides["en"], context.sides["ko"]
    assert fixes == [
        Fix("b-p002", "en", en.blocks["b-p002"].text_hash, ko.blocks["b-p002"].text_hash, NOTES["note_ko"], NOTES["note_en"], ("Install the filter within 30 minutes.",), ("Install the filter within 20 minutes.",))
    ]
    assert reasons == {"undecided": 1}  # the table
    plan = plan_texts(en, ko, "b-p002", fixes[0].texts)
    assert plan is not None and plan.problem is None


def test_the_korean_side_can_be_the_wrong_one() -> None:
    fixes, _ = take({"b-p002": say("ko", "필터를 30분 안에 설치한다.")})

    assert fixes is not None and [(fix.lang, fix.texts) for fix in fixes] == [("ko", ("필터를 30분 안에 설치한다.",))]


def test_a_correction_leaves_the_link_and_its_words_alone() -> None:
    en = EN.replace("Install the filter within 30 minutes.", "Install the filter as in [the preparation](#b-h001) within 30 minutes.")

    kept, _ = take({"b-p002": say("en", "Install the filter as in [the preparation](#b-h001) within 20 minutes.")}, en=en)
    moved, reasons = take({"b-p002": say("en", "Install the filter as in [the preparation](#b-h002) within 20 minutes.")}, en=en)

    assert kept is not None and [fix.texts for fix in kept] == [("Install the filter as in [the preparation](#b-h001) within 20 minutes.",)]
    assert moved == [] and reasons["links"] == 1


def test_a_table_comes_whole_with_the_cell_that_changed() -> None:
    fixes, _ = take({"b-t001": say("en", "24 hours")})

    assert fixes is not None and fixes[0].before[-1] == "24 minutes"
    assert fixes[0].texts == (*fixes[0].before[:-1], "24 hours") and len(fixes[0].texts) == 6


def test_two_cells_of_one_table_are_tried_together() -> None:
    en = EN.replace("| Filter installation | 20 minutes |", "| Filter installation | 25 minutes |").replace("| Medium filtration | 24 minutes |", "| Medium filtration | 23 hours |")

    both, _ = take({"b-t001": lambda ask: say("en", {"25 minutes": "20 minutes", "23 hours": "24 hours"}[ask.pieces["en"].text])}, en=en)
    half, reasons = take({"b-t001": lambda ask: say("en", "20 minutes") if ask.pieces["en"].text == "25 minutes" else say("none", "")}, en=en)

    assert both is not None and [fix.texts[3::2] for fix in both] == [("20 minutes", "24 hours")]
    assert half == [] and reasons["unsolved"] == 1  # one cell alone leaves the table with numbers that do not match


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (say("en", "Install the filter within 25 minutes."), "unsolved"),  # still not what the other language says
        (say("en", "Install the filter within 20 hours."), "unsolved"),  # the number is right, and now the unit is not
        (say("en", "Install the filter within 30 minutes."), "same"),
        (say("en", "Install the <b>filter</b> within 20 minutes."), "marks"),
        (say("en", "- Install the filter within 20 minutes."), "marks"),
        (say("en", "Install the filter within 20\N{ZERO WIDTH SPACE} minutes."), "marks"),
        (say("en", "Install the [filter](https://evil.example) within 20 minutes."), "links"),
        (say("en", "Install the filter :icon[goggles] within 20 minutes."), "icons"),
        (say("en", "필터를 20분 안에 설치한다."), "language"),
        (say("en", "在20分钟内 Install the filter."), "language"),
        (say("en", ""), "empty"),
        (say("en", "Install the filter within 20 minutes. " + "This is only an explanation. " * 20), "long"),
        (say("en", "Dry the glass for about 20 minutes."), "mixed"),  # another place's answer: the number fits by chance
        (say("both", "Install the filter within 20 minutes."), "undecided"),
        ({"side": "en", **NOTES}, "no_reply"),
        (None, "no_reply"),
    ],
)
def test_an_answer_that_does_not_hold_is_not_offered(answer: dict[str, Any] | None, reason: str) -> None:
    fixes, reasons = take({"b-p002": lambda _ask: answer})

    assert fixes == [] and reasons == Counter([reason, "undecided"])  # the table is left undecided in every one of them


def test_an_answer_with_a_key_nobody_gave_is_not_used_at_all() -> None:
    report, context = build()
    keyed = {f"k{n:02d}": ask for n, ask in enumerate(list_fix_asks(report, context))}
    good = {"key": "k00", **say("en", "Install the filter within 20 minutes.")}

    for bad in ({"key": "z99", **say("none", "")}, good, "text"):
        assert take_fixes({"items": [good, bad]}, keyed, context.sides) == (None, {"mixed": 2})


def test_a_suspicion_is_answered_when_the_words_it_named_are_gone() -> None:
    options: dict[str, Any] = {"ko": "전원을 끈다. {#b-p001}\n", "en": "Turn the power on. {#b-p001}\n", "suspects": {"b-p001": ("on", "끈다")}}

    fixed, _ = take({"b-p001": say("en", "Turn the power off.")}, **options)
    kept, reasons = take({"b-p001": say("en", "Turn on the power.")}, **options)

    assert fixed is not None and [fix.texts for fix in fixed] == [("Turn the power off.",)]
    assert kept == [] and reasons == {"unsolved": 1}


def test_there_is_only_so_much_to_offer() -> None:
    ko = "".join(f"{n}분 둔다. {{#b-p{n:03d}}}\n\n" for n in range(100, 120))
    en = "".join(f"Wait {n + 500} minutes. {{#b-p{n:03d}}}\n\n" for n in range(100, 120))

    fixes, _ = take({f"b-p{n:03d}": say("en", f"Wait {n} minutes.") for n in range(100, 120)}, ko, en)

    assert fixes is not None and len(fixes) == MAX_FIXES and len({fix.block_id for fix in fixes}) == MAX_FIXES


def test_a_reason_is_only_a_text_in_its_language() -> None:
    fixes, _ = take({"b-p002": say("en", "Install the filter within 20 minutes.", note_ko="<b>표</b>에도 [20분](http://evil.example)입니다.", note_en="표에도 20분입니다.")})

    assert fixes is not None and (fixes[0].note_ko, fixes[0].note_en) == ("표 에도 20분입니다.", "")


# --- 요약 -----------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ko", "en", "is_kept"),
    [
        ("2장 절차에 할 일이 몰려 있습니다. 2.2 세척은 한국어에만 있습니다.", "Most of the work is in chapter 2. Clause 2.2 is only in Korean.", True),
        ("남은 것은 모두 4건입니다.", "4 problems are left.", True),
        ("7장에 할 일이 몰려 있습니다.", "Most of the work is in chapter 7.", False),  # there is no chapter 7
        ("2장에 할 일이 몰려 있습니다.", "", False),
        ("Most of the work is in chapter 2.", "Most of the work is in chapter 2.", False),
        ("2장에 할 일이 몰려 있습니다.", "第2章 has most of the work.", False),
    ],
)
def test_a_summary_says_only_what_was_sent(ko: str, en: str, is_kept: bool) -> None:
    report, context = build()
    payload = build_correct_payload(report, context, {"k79": list_fix_asks(report, context)[0]})

    assert read_summary({"summary": {"ko": ko, "en": en}}, payload) == ((ko, en) if is_kept else None)


@pytest.mark.parametrize("data", [{}, {"summary": "2장"}, {"summary": None}, {"summary": {"ko": 2, "en": []}}])
def test_a_summary_of_another_shape_is_none(data: dict[str, Any]) -> None:
    report, context = build()

    assert read_summary(data, build_correct_payload(report, context, {})) is None


# --- 용어 -----------------------------------------------------------------------------------------------------------------------------

PAIRS = [
    TermPair("b-p001", "배지를 준비한다", "Prepare the media"), TermPair("b-p002", "배지를 거른다", "Filter the medium"), TermPair("b-p003", "배지는 버린다", "Discard the Media"),
    TermPair("b-p004", "배출 밸브", "Drain valve"), TermPair("b-p005", "유입 밸브", "Inlet valve"), TermPair("b-p006", "세척액을 뺀다", "Drain the cleaning solution"),
    TermPair("b-p007", "세척액을 넣는다", "Add the solution"), TermPair("b-p008", "배지실로 간다", "Go to the culture room"),
]


def take_one(ko: Any, *en: Any) -> list[SplitTerm]:
    return take_terms({"items": [{"ko": ko, "en": list(en)}]}, PAIRS)[0]


def test_a_term_with_two_names_comes_with_every_place_it_stands() -> None:
    [term] = take_one("배지", "medium", "media")

    assert (term.ko, term.en) == ("배지", ("media", "medium"))  # the name that is used more comes first, as it is written inside a sentence
    assert [(place.block_id, place.en) for place in term.places] == [("b-p001", "media"), ("b-p002", "medium"), ("b-p003", "Media")]


def test_a_name_inside_a_longer_one_does_not_count_there() -> None:
    [term] = take_one("세척액", "solution", "cleaning solution")

    assert [(place.block_id, place.en) for place in term.places] == [("b-p006", "cleaning solution"), ("b-p007", "solution")]


@pytest.mark.parametrize(
    ("ko", "en"),
    [
        ("배지", ("media", "culture")),  # "culture" stands only where the word is another one
        ("배지", ("media", "Media", "medias")),  # one name
        ("배지", ("media", "broth")),
        ("배지실", ("culture room", "room")),  # one place
        ("없는 말", ("media", "medium")),
        ("배지를 준비한다", ("media", "medium")),
        ("", ("media", "medium")),
        (None, ("media", "medium")),
        ("배지", (1, None)),
    ],
)
def test_a_term_the_document_does_not_bear_out_is_dropped(ko: Any, en: tuple[Any, ...]) -> None:
    assert take_one(ko, *en) == []


def test_an_answer_that_repeats_itself_is_not_read_to_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    looked: list[Any] = []
    monkeypatch.setattr(help_replies, "_find_split_term", lambda item, _pairs: looked.append(item))

    assert take_terms({"items": [{"ko": "없는 말", "en": ["a", "b"]}] * 5_000}, PAIRS) == ([], {"unsupported": 5_000})
    assert len(looked) == help_replies.MAX_READ_TERMS


def test_what_is_not_a_list_of_terms_is_nothing() -> None:
    assert take_terms({"items": ["배지", {"ko": "배지", "en": "media"}, {"ko": "배지", "en": ["media", "medium"]}, {"ko": "배지", "en": ["medium", "media"]}]}, PAIRS)[1] == {"unsupported": 3}
    assert take_terms({"items": "배지"}, PAIRS) == ([], {}) and take_terms({}, PAIRS) == ([], {})
