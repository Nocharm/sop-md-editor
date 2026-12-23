"""What the help of the check report sends to the model (S16) — where the work is, the pieces that differ with evidence from the same chapter, and short pairs for the terms. The field names are those of
the two prompts."""

import json
import re
from types import SimpleNamespace
from typing import Any

import pytest

from app.ai import help_payloads, report_help
from app.ai.help_payloads import (
    ASK_KINDS,
    MAX_ASKS,
    MAX_EVIDENCE,
    MAX_PIECE_CHARS,
    MAX_TERMS_CHARS,
    FixAsk,
    HelpContext,
    TermPair,
    build_correct_payload,
    build_terms_payload,
    list_fix_asks,
    list_term_pairs,
    pick_term_pairs,
)
from app.ai.llm import load_prompt
from app.checks.report import build_report
from app.checks.report_schemas import RevisionReportOut
from app.pairs import check_pairs
from app.pairs.verdicts import PairVerdict
from tests.pairs import make_side

KO = (
    "# 준비 {#b-h001}\n\n기준은 20분이다. {#b-p001}\n\n"
    "# 절차 {#b-h002}\n\n## 필터 설치 {#b-h021}\n\n필터를 20분 안에 설치한다. {#b-p002}\n\n"
    "{#b-t001}\n| 일 | 시간 |\n|---|---|\n| 필터 설치 | 20분 |\n| 배지 여과 | 24시간 |\n\n20 mL를 더한다. {#b-p003}\n\n## 세척 {#b-h022}\n\n세척한다. {#b-p004}\n"
)
EN = (
    "# Preparation {#b-h001}\n\nThe standard is 20 minutes. {#b-p001}\n\n"
    "# Procedures {#b-h002}\n\n## Filter installation {#b-h021}\n\nInstall the filter within 30 minutes. {#b-p002}\n\n"
    "{#b-t001}\n| Work | Time |\n|---|---|\n| Filter installation | 20 minutes |\n| Medium filtration | 24 minutes |\n\nAdd 20 mL. {#b-p003}\n"
)


def build(ko: str = KO, en: str = EN, *, suspects: dict[str, tuple[str, str]] | None = None) -> tuple[RevisionReportOut, HelpContext]:
    """보고서와 재료 — 짝 검사만으로(템플릿 · 확정 검사는 빼고). suspects는 문단 → 모델이 말한 (영어, 한국어) 낱말."""
    sides = {"en": make_side("en", en), "ko": make_side("ko", ko)}
    verdicts = {
        (sides["en"].blocks[block_id].text_hash, sides["ko"].blocks[block_id].text_hash): PairVerdict(1, "meaning", *words, "They differ.", "다릅니다.")
        for block_id, words in (suspects or {}).items()
    }
    issues = {"en": check_pairs(sides["en"], sides["ko"]), "ko": check_pairs(sides["ko"], sides["en"])}
    report = build_report(sides, issues, verdicts, created_lang="ko", versions={})
    view: Any = SimpleNamespace(stored={lang: SimpleNamespace(side=side) for lang, side in sides.items()}, created_lang="ko", doc_type="SOP")
    return report, report_help._build_context(view)


def list_asks(*args: Any, **kwargs: Any) -> list[FixAsk]:
    return list_fix_asks(*build(*args, **kwargs))


def read_field_names(prompt: str) -> set[str]:
    listed = load_prompt(prompt).split("The data object has these fields:")[1].split("## How to answer")[0]
    return {name for line in listed.splitlines() if line.startswith("- ") for name in re.findall(r"`(\w+)`", line.split(":")[0])}


# --- 프롬프트와 칸 ---------------------------------------------------------------------------------------------------------------------


def test_the_prompts_name_exactly_the_fields_that_are_sent() -> None:
    report, context = build(suspects={"b-p001": ("standard", "기준")})
    asks = list_fix_asks(report, context)
    payload = build_correct_payload(report, context, {f"k{n:02d}": ask for n, ask in enumerate(asks)})

    assert read_field_names("correct") == set(payload)
    lines = {name: next(line for line in load_prompt("correct").splitlines() if line.startswith(f"- `{name}`")) for name in ("counts", "chapters", "groups", "items")}
    assert set(re.findall(r"`(\w+)`", lines["items"])) - {"items"} == {*payload["items"][0], *ASK_KINDS.values()} and {item["kind"] for item in payload["items"]} == set(ASK_KINDS.values())
    assert set(re.findall(r"`(\w+)`", lines["counts"])) - {"counts"} == set(payload["counts"]) - {"total"}
    assert set(re.findall(r"`(\w+)`", lines["chapters"])) - {"chapters"} <= set(payload["chapters"][0]) and set(re.findall(r"`(\w+)`", lines["groups"])) - {"groups"} <= set(payload["groups"][0])
    terms = build_terms_payload(context, [TermPair("b-p001", "배지", "media")])
    assert read_field_names("terms") == set(terms) and set(terms["pairs"][0]) == {"ko", "en"}


@pytest.mark.parametrize("name", ["correct", "terms"])
def test_the_reply_example_of_the_prompt_is_the_shape_that_is_read(name: str) -> None:
    example = json.loads(load_prompt(name).strip().splitlines()[-1])

    if name == "correct":
        assert set(example) == {"summary", "items"} and set(example["summary"]) == {"ko", "en"}
        assert all(set(item) == {"key", "side", "text", "note_ko", "note_en"} and re.fullmatch(r"[a-z]\d\d", item["key"]) for item in example["items"])
    else:
        assert set(example) == {"items"} and all(set(item) == {"ko", "en"} and len(item["en"]) > 1 for item in example["items"])


# --- 고칠 자리 -------------------------------------------------------------------------------------------------------------------------


def test_the_piece_that_differs_is_sent_with_what_the_chapter_says_about_it() -> None:
    by_block = {ask.block_id: ask for ask in list_asks()}

    ask = by_block["b-p002"]
    assert (ask.code, ask.differs, ask.clause) == ("pair_numbers", {"en": "30 minutes", "ko": "20분"}, "2.1 필터 설치 / Filter installation")
    assert ask.evidence == ({"clause": "2.1 필터 설치 / Filter installation", "en": "Filter installation | 20 minutes", "ko": "필터 설치 | 20분"},)  # not 20 mL, not the other chapter


def test_a_link_is_sent_as_it_is_written_and_its_number_is_no_value() -> None:
    en = EN.replace("Install the filter within", "As in [the preparation](#b-h001) and [2.1 Filter installation](#b-h021), install it within")
    ko = KO.replace("# 준비 {#b-h001}\n\n기준은 20분이다. {#b-p001}\n\n", "").replace("필터를 20분", "[1.1 필터 설치](#b-h021)처럼 20분")

    ask = next(ask for ask in list_asks(ko, en) if ask.block_id == "b-p002")

    assert ask.pieces["en"].text == "As in [the preparation](#b-h001) and [2.1 Filter installation](#b-h021), install it within 30 minutes."
    assert ask.pieces["ko"].text == "[1.1 필터 설치](#b-h021)처럼 20분 안에 설치한다." and ask.differs == {"en": "30 minutes", "ko": "20분"}


def test_a_table_is_asked_by_the_cell() -> None:
    ask = next(ask for ask in list_asks() if ask.block_id == "b-t001")

    assert (ask.code, ask.pieces["en"].text, ask.pieces["ko"].text, ask.differs) == ("pair_units", "24 minutes", "24시간", {"en": "24 minutes", "ko": "24시간"})


def test_an_unconfirmed_draft_is_no_evidence() -> None:
    en = EN.replace("{#b-t001}", "{#b-t001 .ai-draft}")

    ask = next(ask for ask in list_asks(en=en) if ask.block_id == "b-p002")

    assert ask.evidence == ({"clause": "2.1 필터 설치 / Filter installation", "en": "", "ko": "필터 설치 | 20분"},)


def test_there_is_only_so_much_evidence() -> None:
    more = "".join(f"다시 20분 둔다 {n}. {{#b-q{n:03d}}}\n\n" for n in range(10))

    ask = next(ask for ask in list_asks(ko=KO + "\n" + more) if ask.block_id == "b-p002")

    assert len(ask.evidence) == MAX_EVIDENCE


def test_a_suspicion_is_asked_with_its_words_and_its_reason() -> None:
    asks = list_asks(suspects={"b-p003": ("Add", "더한다"), "b-t001": ("Medium filtration", "")})

    found = {ask.block_id: ask for ask in asks if ask.code == "ai_suspect"}
    assert (found["b-p003"].differs, found["b-p003"].reason) == ({"en": "Add", "ko": "더한다"}, "They differ.")
    assert found["b-t001"].pieces["en"].text == "Medium filtration"  # the cell with the words


def test_the_kinds_take_turns_and_a_piece_is_asked_once() -> None:
    count = 40
    ko = "".join(f"{n}분 둔다. {{#b-p{n:03d}}}\n\n" for n in range(100, 100 + count)) + "전원을 켠다. {#b-q001}\n\n30분 말린다. {#b-q002}\n"
    en = "".join(f"Wait {n + 500} minutes. {{#b-p{n:03d}}}\n\n" for n in range(100, 100 + count)) + "Turn the power off. {#b-q001}\n\nDry it for 30 hours. {#b-q002}\n"

    asks = list_asks(ko, en, suspects={"b-q001": ("off", "켠다"), "b-q002": ("30 hours", "30분")})

    assert len(asks) == MAX_ASKS and [ask.code for ask in asks[:3]] == ["pair_numbers", "pair_units", "ai_suspect"]
    assert len({ask.block_id for ask in asks}) == MAX_ASKS and {"b-q001", "b-q002"} <= {ask.block_id for ask in asks}


@pytest.mark.parametrize(
    ("ko", "en"),
    [
        ("20분 " + "가" * MAX_PIECE_CHARS + " {#b-p001}\n", "30 minutes {#b-p001}\n"),
        ("{#b-t001}\n| 가 | 나 |\n|---|---|\n| 20 | 나 |\n", "{#b-t001}\n| A |\n|---|\n| 30 |\n"),  # tables of another shape: nobody knows which cells belong together
        ("20분\\\n둔다. {#b-p001}\n", "Wait\\\n30 minutes. {#b-p001}\n"),  # cannot be taken apart
        ("20분 둔다. {#b-p001}\n", "{#b-p002}\n| A |\n|---|\n| 30 |\n"),
    ],
)
def test_what_could_not_be_corrected_in_place_is_not_asked(ko: str, en: str) -> None:
    assert list_asks(ko, en) == []


def test_the_model_is_told_where_the_work_is() -> None:
    report, context = build()

    payload = build_correct_payload(report, context, {})

    assert payload["counts"] == {"block": 2, "warn": 2, "suspect": 0, "total": 4}
    assert payload["chapters"] == [{"number": "2", "ko": "절차", "en": "Procedures", "block": 2, "warn": 2, "suspect": 0}]  # the first chapter has nothing left
    assert payload["groups"][0] == {"kind": "paragraph missing in English", "severity": "block", "count": 2, "clauses": [{"clause": "2.2 세척", "count": 2}]}
    assert [group["kind"] for group in payload["groups"][1:]] == ["numbers differ", "units differ"]


# --- 용어를 볼 짝 ----------------------------------------------------------------------------------------------------------------------


def test_the_pairs_are_the_texts_that_stand_in_both_languages() -> None:
    _, context = build()

    pairs = [(pair.block_id, pair.ko, pair.en) for pair in list_term_pairs(context.sides)]

    assert ("b-t001", "배지 여과", "Medium filtration") in pairs and ("b-h021", "필터 설치", "Filter installation") in pairs
    assert not any(block_id in ("b-h022", "b-p004") for block_id, _, _ in pairs)
    same = {"en": make_side("en", "같다 {#b-p001}\n"), "ko": make_side("ko", "같다 {#b-p001}\n")}
    assert list_term_pairs(same) == []


def test_a_long_document_sends_the_pairs_whose_words_were_translated_in_two_ways() -> None:
    filler = [TermPair(f"b-{n:04d}", f"밸브를 잠그고 압력을 기록지에 적는다 {n}", f"Close the valve and write the pressure on the record sheet {n}") for n in range(400)]
    split = [TermPair("b-x001", "배지 온도를 잰다", "Measure the temperature of the media"), TermPair("b-x002", "배지 온도를 적는다", "Write down the medium temperature"), TermPair("b-x003", "배지를 버린다", "Discard the media")]

    picked = pick_term_pairs([*filler[:300], split[0], *filler[300:], split[1], split[2]])

    assert set(split) <= set(picked) and [pair for pair in picked if pair in split] == split  # in the order of the document
    assert 0 < sum(len(pair.ko) + len(pair.en) for pair in picked) <= MAX_TERMS_CHARS and len(picked) > 20


def test_long_texts_are_left_out() -> None:
    long, short = TermPair("b-p001", "배지 " * 100, "media"), TermPair("b-p002", "배지", "medium")

    assert pick_term_pairs([long, short]) == [short]


@pytest.mark.parametrize(("word", "stem"), [("세척액을", "세척액"), ("세척실에서는", "세척실"), ("온도", "온도"), ("온도는", "온도"), ("배지", "배지")])
def test_particles_come_off_but_a_word_of_two_letters_stays(word: str, stem: str) -> None:
    assert help_payloads._strip_particles(word) == stem
