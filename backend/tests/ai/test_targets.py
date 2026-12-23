"""Which blocks may get a draft (D78) — only untranslated ones. Text a person wrote, half-translated text included, is never one of them; and how they are cut into batches (D79)."""

import json
from pathlib import Path

import pytest

from app.ai.targets import MAX_BATCH_CHARS, MAX_BATCH_PIECES, MAX_BLOCK_CHARS, build_batches, list_targets, pack
from app.templates.rules import RuleSet, parse_rules
from tests.pairs import make_side

RULES: RuleSet = parse_rules(json.loads((Path(__file__).resolve().parents[2] / "app/templates/defaults/sop.json").read_text(encoding="utf-8"))["rules"])


def find_targets(ko: str, en: str, *, to_lang: str = "en", created_lang: str = "ko") -> dict[str, tuple[bool, tuple[int, ...]]]:
    """block → (it is already in this language's source, the pieces to ask for)."""
    sides = {"ko": make_side("ko", ko), "en": make_side("en", en)}
    targets = list_targets(sides[to_lang], sides["en" if to_lang == "ko" else "ko"], created_lang=created_lang, rules=RULES)
    return {block_id: (target.spots is not None, target.asked) for block_id, target in targets.items()}


def test_missing_copied_and_left_over_blocks_are_targets() -> None:
    ko = "사본 그대로. {#b-same}\n\n고친 뒤의 문장이다. {#b-left}\n\n한국어에만 있다. {#b-miss}\n"
    en = "사본 그대로. {#b-same}\n\n고치기 전의 문장이다. {#b-left}\n"

    assert find_targets(ko, en) == {"b-same": (True, (0,)), "b-left": (True, (0,)), "b-miss": (False, (0,))}


@pytest.mark.parametrize(
    ("ko", "en"),
    [
        ("저울을 확인한다. {#b-p001}\n", "Check the scale. {#b-p001}\n"),  # translated
        ("저울을 확인한다. {#b-p001}\n", "Check the scale 저울. {#b-p001}\n"),  # half done — someone was writing it
        ("저울을 확인한다. {#b-p001}\n", "Check 저울 {#b-p001}\n"),
        ("저울을 확인한다. {#b-p001}\n", "Check the scale. {#b-p001 .ai-draft}\n"),  # a draft waiting for a person
        ("N/A {#b-p001}\n", "N/A {#b-p001}\n"),  # nothing to translate
        ("SOP-QA-001 {#b-p001}\n", "SOP-QA-001 {#b-p001}\n"),
        (":icon[goggles] 5 mL {#b-p001}\n", ":icon[goggles] 5 mL {#b-p001}\n"),
        ("Purpose of the scale {#b-p001}\n", "Purpose of the scale {#b-p001}\n"),  # already English in both
        ("## 저울 {#b-p001}\n", "저울 {#b-p001}\n"),  # not the same kind of block
        ("{#b-p001}\n| 가 |\n|---|\n| 나 |\n", "{#b-p001}\n| 가 | 다 |\n|---|---|\n| 나 | 라 |\n"),  # another table shape
        ("첫 줄\\\n둘째 줄 {#b-p001}\n", "첫 줄\\\n둘째 줄 {#b-p001}\n"),  # cannot be taken apart
        ("{#b-p001}\n```text\n코드\n```\n", ""),  # code is not text
    ],
    ids=["translated", "half", "mostly", "draft", "no-words", "code-name", "icon", "english-in-both", "kind", "table-shape", "hard-break", "code"],
)
def test_what_a_person_wrote_or_nobody_can_place_is_never_a_target(ko: str, en: str) -> None:
    assert find_targets(ko, en) == {}


def test_a_flowchart_whose_arrows_share_a_text_differently_in_the_two_languages_is_not_a_target() -> None:
    chart = '{#b-f001}\n```mermaid\nflowchart TD\n    n1["칭량"]\n    n2["확인"]\n    n3["기록"]\n    %s\n```\n'
    shared, apart = chart % 'n1 & n2 -->|"예"| n3', chart % 'n1 -->|"예"| n3\n    n2 -->|"예"| n3'

    assert find_targets(shared, shared) == {"b-f001": (True, (0, 1, 2, 3))} == find_targets(shared, shared.replace("n1 & n2", "n2 & n1"))
    assert find_targets(shared, apart) == {} == find_targets(apart, shared)  # one text on one side has no single place on the other


def test_the_language_the_document_was_made_in_is_not_rewritten_from_its_own_copy() -> None:
    same = "저울을 확인한다. {#b-p001}\n"
    english = "Check the scale before use. {#b-p001}\n"

    assert find_targets(same, same, to_lang="ko") == {}  # the Korean text is the original
    assert find_targets(english, english, to_lang="ko") == {}  # so is an English sentence in the Korean original
    assert find_targets(english, english, to_lang="ko", created_lang="en") == {"b-p001": (True, (0,))}
    assert find_targets("", english, to_lang="ko") == {"b-p001": (False, (0,))}  # a block it never had may still be drafted


@pytest.mark.parametrize("created", ["ko", "en"])
def test_what_stands_in_the_original_language_is_never_replaced_whatever_language_it_is_in(created: str) -> None:
    english, korean = "Guideline on the validation of analytical methods. {#b-p001}\n", "분석법 밸리데이션에 대한 지침서이다. {#b-p001}\n"
    original, copy = (english, korean) if created == "ko" else (korean, english)  # a title the author left in the other language, and what the other side made of it
    sides = {created: original, "en" if created == "ko" else "ko": copy}

    assert find_targets(sides["ko"], sides["en"], to_lang=created, created_lang=created) == {}
    assert list(find_targets(sides["ko"], sides["en"], to_lang="en" if created == "ko" else "ko", created_lang=created)) == ["b-p001"]


def test_nothing_is_translated_from_a_draft_nobody_has_confirmed() -> None:
    assert find_targets("저울을 확인한다. {#b-p001 .ai-draft}\n", "") == {}


def test_cells_a_person_translated_are_kept_even_in_a_mostly_untranslated_table() -> None:
    ko = "{#b-t001}\n| 장비 | 시간 | 비고 |\n|---|---|---|\n| 저울 | 15분 | 매일 사용 전에 점검하고 기록한다 |\n| 건조기 | 20 | 사용한 뒤에 청소하고 기록한다 |\n"
    en = "{#b-t001}\n| 장비 | 시간 | 비고 |\n|---|---|---|\n| Scale | 10 | 매일 사용 전에 점검하고 적는다 |\n| 건조기 | 30 | 사용한 뒤에 청소하고 적는다 |\n"

    sides = make_side("en", en), make_side("ko", ko)
    [target] = list_targets(*sides, created_lang="ko", rules=RULES).values()

    assert target.kept == {3, 4, 7}  # "Scale", and the numbers — someone may have corrected them
    assert target.asked == (0, 1, 2, 5, 6, 8)


def test_a_table_with_nothing_left_but_what_a_person_wrote_is_not_a_target() -> None:
    ko = "{#b-t001}\n| 매일 20 mL로 세척한다 | 5 리터 |\n|---|---|\n"

    assert find_targets(ko, "{#b-t001}\n| 매일 10 mL로 세척한다 | 5 L |\n|---|---|\n") == {}  # the check still warns about the Korean left in it
    assert find_targets(ko, "{#b-t001}\n| 매일 10 mL로 세척한다 |  |\n|---|---|\n") == {"b-t001": (True, (1,))}  # the empty cell still can be filled


@pytest.mark.parametrize(("name", "to_lang", "expected"), [("목적", "en", "Purpose"), ("적용  범위", "en", "Scope"), ("목적 (Purpose)", "en", "Purpose"), ("Procedures", "ko", "절차"), ("PURPOSE", "ko", "목적")])
def test_chapter_names_come_from_the_template_and_are_not_asked(name: str, to_lang: str, expected: str) -> None:
    body = f"# {name} {{#b-h001}}\n"
    sides = make_side(to_lang, body), make_side("ko" if to_lang == "en" else "en", body)

    [target] = list_targets(*sides, created_lang=sides[1].lang, rules=RULES).values()

    assert (target.section_name, target.asked) == (expected, ())


def test_only_first_level_titles_with_a_template_name_are_chapters() -> None:
    ko = "# 목적 {#b-h001}\n\n## 목적 {#b-h002}\n\n# 부록 가 {#b-h003}\n"

    targets = list_targets(make_side("en", ko), make_side("ko", ko), created_lang="ko", rules=RULES)

    assert {block_id: target.section_name for block_id, target in targets.items()} == {"b-h001": "Purpose", "b-h002": None, "b-h003": None}


def test_a_chapter_that_already_has_the_name_is_done() -> None:
    assert find_targets("# 목적 {#b-h001}\n", "# Purpose {#b-h001}\n") == {}


def test_the_fingerprint_follows_the_text_not_the_place_or_the_number() -> None:
    def read(ko: str, en: str) -> object:
        return list_targets(make_side("en", en), make_side("ko", ko), created_lang="ko", rules=RULES)["b-p001"].fingerprint

    base = read("저울을 **확인**한다. {#b-p001}\n", "저울을 **확인**한다. {#b-p001}\n")

    assert read("앞 문단. {#b-p000}\n\n저울을 **확인**한다. {#b-p001}\n", "저울을 **확인**한다. {#b-p001}\n") == base
    assert read("저울을 확인한다. {#b-p001}\n", "저울을 **확인**한다. {#b-p001}\n") != base  # bold is part of what was translated
    assert read("저울을 **확인**한다. {#b-p001}\n", "") != base  # the block went away
    heading = [read(f"## {number} 저울 {{#b-p001}}\n", f"## {number} 저울 {{#b-p001}}\n") for number in ("1.1", "1.2")]
    assert heading[0] == heading[1]
    tables = [read("{#b-p001}\n| 가 |  |\n|---|---|\n", "{#b-p001}\n| 가 |" + " " * width + "|\n|---|---|\n") for width in (1, 9)]
    assert tables[0] == tables[1]  # the padding of an empty cell is not text
    assert read("{#b-p001}\n| 가 |  |\n|------|---|\n", "{#b-p001}\n| 가 |  |\n|---|------|\n") == tables[0]  # nor are the widths: someone may drag a column while the model thinks


# --- 묶기 --------------------------------------------------------------------------------------------------------------------------


def test_batches_hold_two_thousand_characters_or_forty_pieces_in_document_order() -> None:
    ko = "".join(f"{'가' * 700} {{#b-{n:04d}}}\n\n" for n in range(5)) + "".join(f"짧은 글 {n} {{#b-{n:04d}}}\n\n" for n in range(10, 95))
    targets = list_targets(make_side("en", ko), make_side("ko", ko), created_lang="ko", rules=RULES)

    batches = build_batches(targets.values())

    assert [block_id for batch in batches for block_id in batch] == list(targets)
    assert [len(batch) for batch in batches] == [2, 2, 40, 40, 6]
    assert all(sum(targets[block_id].chars for block_id in batch) <= MAX_BATCH_CHARS for batch in batches)
    assert all(sum(len(targets[block_id].asked) for block_id in batch) <= MAX_BATCH_PIECES for batch in batches)


def test_a_big_block_is_a_batch_of_its_own_and_one_past_the_limit_says_so() -> None:
    def table(rows: int) -> str:
        return "| 구분 | 방법 |\n|---|---|\n" + "".join(f"| 항목 {row} | {'가' * 200} |\n" for row in range(rows))

    ko = "앞 {#b-p001}\n\n{#b-t001}\n" + table(15) + "\n뒤 {#b-p002}\n\n{#b-t002}\n" + table(45)
    targets = list_targets(make_side("en", ko), make_side("ko", ko), created_lang="ko", rules=RULES)

    assert build_batches(targets.values()) == [["b-p001"], ["b-t001"], ["b-p002"], ["b-t002"]]
    assert [target.is_too_long for target in targets.values()] == [False, False, False, True]
    assert targets["b-t002"].chars > MAX_BLOCK_CHARS


def test_pack_never_splits_or_drops_an_item() -> None:
    assert pack([], lambda size: (size, 1)) == []
    assert pack([5000, 1, 1], lambda size: (size, 1)) == [[5000], [1, 1]]
    assert pack([1999, 1, 1], lambda size: (size, 1)) == [[1999, 1], [1]]
