"""언어 배치 — 국문 · 영문이 어떻게 놓였는지, 두 언어가 함께 쓰는 표지와 꼬리, 사람이 못 박은 배치(D58). 문서는 pair_docs.py · number_cases.py · shapes.py."""

import random
import re

import pytest

from app.word.draft import ImportDraft
from tests.word import docx_factory as f
from tests.word.converting import convert, convert_body, get_source, list_codes, list_issues, list_pair_issues, list_shown, read_outline, read_pairs, read_word_numbers
from tests.word.number_cases import CASES, build_case
from tests.word.pair_docs import DOCS, build_doc, convert_doc
from tests.word.sentence_pairs import draw_clauses, write_sets
from tests.word.shapes import MEDIA, icon, para, row, table

# 번호 정답 사례의 배치 — 사람이 문서를 보고 정했다
CASE_LAYOUTS = {
    "fake_front_number": "ko_only", "line_front_numbers": "ko_only", "toc_history": "ko_only", "appendix": "ko_only", "golden_step_table": "ko_only",
    "no_output_language": "en_only", "golden_cover_spec_appendix": "en_only", "asis_messy": "en_only",
    "ko_en_alternating": "interleaved", "asis_interleaved": "interleaved", "demo_balance": "interleaved", "showcase_equipment": "interleaved",
    "ko_en_halves": "sets_ko_en", "asis_separate": "sets_ko_en", "tobe_wi": "sets_ko_en", "wi_chapter_letters": "sets_ko_en", "wi_front_tables": "sets_ko_en",
    "showcase_tobe_sop": "sets_en_ko", "tobe_sop": "sets_en_ko",
}
DOC_LAYOUTS = {
    "sets_en_ko": "sets_en_ko", "sets_ko_en_missing": "sets_ko_en", "sets_with_titles": "sets_ko_en", "sets_numbered_once": "sets_ko_en", "interleaved": "interleaved", "blockwise": "interleaved",
    "inline": "interleaved", "korean_with_english": "ko_only", "korean_with_both_titles": "ko_only", "korean_with_glossary": "ko_only", "english_with_names": "en_only",
}


def read_layout(draft: ImportDraft) -> tuple[str, list[str]]:
    return draft.layout, [source.lang for source in draft.sources]


@pytest.mark.parametrize("name", CASES)
def test_the_layout_of_the_number_cases(name: str) -> None:
    draft = convert(build_case(CASES[name]))

    langs = {"ko_only": ["ko"], "en_only": ["en"]}.get(CASE_LAYOUTS[name], ["en", "ko"])
    assert read_layout(draft) == (CASE_LAYOUTS[name], langs)
    assert "layout_guessed" not in list_codes(draft)
    assert list_issues(draft) == []
    assert "text_lost" not in list_codes(draft)


@pytest.mark.parametrize("name", DOCS)
def test_the_layout_of_each_shape(name: str) -> None:
    draft = convert_doc(name)

    assert (draft.layout, draft.layout_origin) == (DOC_LAYOUTS[name], "read")
    assert ("layout_guessed" in list_codes(draft)) is (name == "sets_numbered_once")  # 번호로 확인할 수 없는 세트만 묻는다
    assert list_issues(draft) == []
    assert "text_lost" not in list_codes(draft)


def test_english_titles_tables_and_abbreviations_do_not_make_a_second_language() -> None:
    """한국어 문서를 두 언어로 가르면 국문 원문에서 영어 제목 · 표가 통째로 빠진다."""
    draft = convert_doc("korean_with_english")

    shown = list_shown(get_source(draft, "ko"))
    assert [text for text in ("1 Purpose", "QA: Quality Assurance", "Temperature", "4 Document Change History") if text not in shown] == []
    assert get_source(convert_doc("korean_with_both_titles")).count(" (") == 3  # 제목에 덧붙인 영어는 그대로 둔다


def test_a_glossary_table_in_a_korean_document_stays_a_table() -> None:
    draft = convert_doc("korean_with_glossary")

    assert "| 영점      | The zero point of the balance" in get_source(draft)
    assert dict(draft.counts)["table.data"] == 1


def convert_lines(*lines: str) -> ImportDraft:
    return convert_body("".join(f.p(line, "Heading1" if line[0].isdigit() else "") for line in lines))


def test_numbers_that_start_again_in_one_language_are_not_a_second_set() -> None:
    """한국어 문서 뒤에 붙은 둘째 절차 — 번호가 1로 돌아가도 언어가 바뀌지 않았으면 세트가 아니다."""
    first = [line for number in range(1, 5) for line in (f"{number} 점검 {number}", *[f"통 {number}의 라벨을 확인하고 값을 기록지에 적는다."] * 4)]

    draft = convert_lines(*first, "1 붙임 절차", "기록지를 정리한다.", "2 보관", "기록지를 문서실에 보낸다.")

    assert (draft.layout, list_codes(draft).count("layout_guessed")) == ("ko_only", 0)


def test_an_english_attachment_with_its_own_numbers_is_not_the_english_set() -> None:
    """국문 문서 뒤의 영어 붙임 — 번호가 1부터 다시 시작하고 언어도 바뀌지만, 조항도 글도 국문의 반이 안 된다."""
    ko = [line for number in range(1, 9) for line in (f"{number} 점검 {number}", f"통 {number}의 라벨을 확인한다.", "값을 기록지에 적는다.")]

    draft = convert_lines(*ko, "1 Vendor form", "Fill in the form.", "2 Return", "Send it to the vendor.", "3 Contact", "Call the vendor for help.")

    assert draft.layout == "ko_only"


def test_a_document_that_quotes_some_messages_in_english_is_a_guess() -> None:
    """화면에 뜨는 영어를 옮겨 적은 국문 문서 — 바로 앞 국문 줄의 번역처럼 보인다. 짝이 여럿이어도 적은 쪽이 너무 적으면 묻는다."""
    lines = ["1 경보"]
    for number, message in enumerate(("Close the front door.", "Check the water level.", "Replace the main filter.", "Call the service team."), start=1):
        lines += [f"경보 {number}이 울리면 작업을 멈춘다.", "담당자에게 바로 알린다.", "기록지에 시각을 적는다.", "아래 글이 뜨는지 본다.", message]

    draft = convert_lines(*lines)

    assert (draft.layout, list_codes(draft)[0]) == ("interleaved", "layout_guessed")


def test_a_change_of_language_without_the_same_clauses_is_not_a_translation() -> None:
    """앞 세 장은 국문, 뒤 세 장은 영문 — 서로의 번역이 아니라 한 문서의 앞뒤다. 가르면 두 원문이 다 반쪽이 된다."""
    ko = ("1 목적", "저울 사용 방법을 정한다.", "2 범위", "모든 저울에 적용한다.", "3 준비", "전원을 켜고 30분 동안 예열한다.")
    en = ("4 Weighing", "Place the sample on the center of the pan.", "5 Cleaning", "Wipe the pan with a dry cloth.", "6 Records", "Keep the record for five years.")

    draft = convert_lines(*ko, *en)

    assert len(draft.sources) == 1
    assert "layout_guessed" in list_codes(draft)


def test_a_list_of_names_in_brackets_does_not_make_two_languages() -> None:
    """재료마다 영어 이름을 덧붙인 국문 문서 — 줄마다 두 언어로 쓴 것처럼 보이지만 괄호 속은 번역이 아니다."""
    draft = convert_lines("1 목적", "세척 재료를 정한다.", "2 재료", "세척제 (Ethanol)", "완충액 (Phosphate)", "용기 (Stainless)", "이음쇠 (Swagelok)", "마개 (Silicone)")

    assert (draft.layout, list_codes(draft)) == ("ko_only", [])


def test_two_lines_in_both_languages_do_not_make_the_whole_document_two_languages() -> None:
    """겉장 두 줄만 두 언어로 쓴 국문 문서 — 뒤의 영어 목록에는 번역이 없다."""
    cover = ("표준 작업 절차서", "Standard operating procedure", "저울 사용", "Balance use")
    body = ("1 목적", "이 절차는 저울로 시료의 무게를 재는 방법을 정한다.", "2 절차", "전원을 켜고 30분 동안 예열한 뒤 수평계의 기포를 가운데에 맞춘다.", "시료를 저울판 가운데에 올리고 값을 적는다.")
    references = ("3 참고 문서", "Balance user manual", "Certificate of calibration", "Weights and measures handbook", "Laboratory safety guide", "Site quality manual")

    assert convert_lines(*cover, *body, *references).layout == "ko_only"


def test_the_cover_of_the_second_set_belongs_to_that_set() -> None:
    """세트마다 제 표지(문서 이름 · 결재 표)가 있다 — 둘째 표지를 앞 세트의 글로 세면 짧은 문서에서 경계를 놓친다."""
    ko = f.p("합성 표준 절차서") + table(2, row("승인", "합성팀")) + "".join(
        f.p(text, "Heading1" if text[0].isdigit() else "") for text in ("1 목적", "탱크 세척 방법을 정한다.", "2 범위", "합성 공정에 적용한다.")
    )
    en = f.p("Synthetic standard procedure") + table(2, row("Approved", "Synthetic team")) + "".join(
        f.p(text, "Heading1" if text[0].isdigit() else "") for text in ("1 Purpose", "Defines how to clean the tank.", "2 Scope", "Applies to the synthetic process.")
    )

    draft = convert_body(ko + f.p("첨부 1 기록지", "Heading1") + table(2, row("항목", "값"), row("온도", "측정")) + en)

    assert (draft.layout, "layout_guessed" in list_codes(draft)) == ("sets_ko_en", False)
    assert read_pairs(draft)[:3] == [("합성 표준 절차서", "Synthetic standard procedure"), ("승인 | 합성팀", "Approved | Synthetic team"), ("1 목적", "1 Purpose")]


def test_a_document_that_could_be_either_is_kept_whole_and_the_person_is_asked() -> None:
    """번역이 뒤에 몰린 조항 하나뿐이면 어느 줄의 번역인지 차례만으로 정할 수 없다 — 가르지 않고 묻는다."""
    body = "".join(f.p(text) for text in ("탱크를 비운다.", "밸브를 잠근다.", "압력계를 읽는다.", "기록지를 정리한다.", "Empty the synthetic tank.", "Record the range."))

    draft = convert_body(f.p("1 절차", "Heading1") + body)

    assert (draft.layout, len(draft.sources)) == ("ko_only", 1)
    assert [(item.code, item.level, item.count) for item in draft.report] == [("layout_guessed", "must", 2)]


# --- 사람이 고른 배치 ---


def test_a_person_can_pin_each_layout() -> None:
    data = build_doc("sets_en_ko")

    drafts = {layout: convert(data, layout=layout) for layout in ("ko_only", "en_only", "sets_ko_en", "sets_en_ko", "interleaved", "columns")}

    assert {layout: read_layout(draft) for layout, draft in drafts.items()} == {
        layout: (layout, {"ko_only": ["ko"], "en_only": ["en"]}.get(layout, ["en", "ko"])) for layout in drafts
    }
    assert {draft.layout_origin for draft in drafts.values()} == {"pinned"}
    assert [layout for layout, draft in drafts.items() if "layout_guessed" in list_codes(draft) or "text_lost" in list_codes(draft)] == []
    assert get_source(drafts["ko_only"]).split("---\n", 2)[2] == get_source(drafts["en_only"]).split("---\n", 2)[2]  # 한 언어로 읽으면 글은 모두 그 원문에
    assert read_pairs(drafts["sets_en_ko"]) == read_pairs(convert(data))


def test_pinning_reads_what_the_shape_alone_could_not_tell() -> None:
    body = f.p("1 절차", "Heading1") + table(2, row("덮개를 닫는다.", "Close the cover."), row("전원을 켠다.", "Switch on the power."))

    guessed, pinned = convert_body(body), convert_body(body, layout="columns")

    assert (guessed.layout, dict(guessed.counts)["table.data"]) == ("ko_only", 1)  # 두 행뿐인 표는 두 열 문서라고 보기에 모자란다
    assert read_pairs(pinned) == [("1 절차", ""), ("덮개를 닫는다.", "Close the cover."), ("전원을 켠다.", "Switch on the power.")]


# --- 함께 쓰는 것 ---


def test_the_cover_the_history_and_the_last_table_are_in_both_sources() -> None:
    draft = convert_doc("sets_en_ko")

    pairs = read_pairs(draft)
    assert pairs[0] == ("Document No. | Ver. | Title | SOP-QA-0101 | 2.0 | 저울 사용", "Document No. | Ver. | Title | SOP-QA-0101 | 2.0 | Balance use")  # 두 언어로 적은 칸은 제 언어만
    assert pairs[1] == ("Rev | Change | 01 | New document",) * 2
    assert pairs[2] == ("1 목적", "1 Purpose")
    assert pairs[-2:] == [("Document Relationships",) * 2, ("Form | FRM-QA-0001 | SOP | SOP-QA-0004",) * 2]
    assert [(item.code, item.level, item.count) for item in draft.report] == [("copied_to_both", "note", 4)]


def test_each_set_keeps_its_own_part_titles() -> None:
    """WI 템플릿 — 표지 셋은 함께, "Process Flow" · "Instruction"은 세트마다 하나씩, 끝의 관계 표는 함께. 번호가 없던 부분 제목은 번호 없이 남아 장이 Word처럼 1부터다."""
    draft, numbers = read_word_numbers(build_case(CASES["tobe_wi"]))

    outlines = [read_outline(get_source(draft, lang), numbers[lang]) for lang in ("ko", "en")]
    assert [outline[:4] for outline in outlines] == [["# Document Information", "# Process Flow", "# Instruction", "1 준비"], ["# Document Information", "# Process Flow", "# Instruction", "1 Preparation"]]
    assert [outline[-2:] for outline in outlines] == [["# Appendix 1. 점검표", "# Document Relationships"], ["# Appendix 1. Checklist", "# Document Relationships"]]
    assert dict(draft.counts)["pair.shared"] == 5
    shown = [[text for text in list_shown(get_source(draft, lang)) if re.match(r"\d+(\.\d+)* |Instruction|Appendix", text)] for lang in ("ko", "en")]
    assert [texts[:2] for texts in shown] == [["Instruction", "1 준비"], ["Instruction", "1 Preparation"]] and [texts[-1] for texts in shown] == ["Appendix 1. 점검표", "Appendix 1. Checklist"]
    assert {"clause_renumbered", "number_added"}.isdisjoint(list_codes(draft)) and "block" not in dict(list_pair_issues(draft)).values()


def test_the_end_of_the_first_set_stays_in_that_set() -> None:
    """국문 세트의 끝이 영어 표 · 약어 목록이어도 그 세트의 것이다 — 바로 뒤가 영문 세트라 영문의 표지처럼 보인다."""
    grid = table(2, row("Item", "Limit"), row("Temperature", "20 to 25 °C"))
    heads = {text: f.p(text, "Heading1") for text in ("1 목적", "2 기준", "3 약어", "1 Purpose", "2 Limits", "3 Abbreviations")}
    ko = heads["1 목적"] + f.p("이 절차는 저울 사용 방법을 정한다.") + heads["2 기준"] + f.p("기준은 아래 표와 같다.") + grid
    en = heads["1 Purpose"] + f.p("This procedure describes how to use the balance.") + heads["2 Limits"] + f.p("The limits are in the table below.") + grid

    with_table = convert_body(ko + en)
    abbreviations = ("QA: Quality Assurance", "HEPA: High Efficiency Particulate Air")
    cover = f.p("합성 표준 절차서") + table(2, row("승인", "홍보팀"))  # 국문 표지뿐이다 — 차례로만 짝이 되는 줄을 영문의 표지로 보지 않게
    with_lists = [convert_body(front + ko + heads["3 약어"] + "".join(map(f.p, abbreviations)) + en + heads["3 Abbreviations"] + f.p("See the list above.")) for front in ("", cover)]

    assert read_pairs(with_table)[-1] == ("Item | Limit | Temperature | 20 to 25 °C",) * 2
    assert "pair_check" not in list_codes(with_table)
    for draft in with_lists:
        assert [[text for text in abbreviations if text in list_shown(get_source(draft, lang))] for lang in ("ko", "en")] == [list(abbreviations), []]


@pytest.mark.parametrize("lead", ["ko", "en"])
@pytest.mark.parametrize("title", ["저울 사용", ""], ids=["titled", "untitled"])
def test_values_and_references_at_the_end_of_the_first_set_stay_in_that_set(title: str, lead: str) -> None:
    """첫 세트의 마지막 줄이 "20 ~ 25 °C" · "FRM-QA-0001"처럼 어느 언어도 아니면 둘째 세트의 표지처럼 보인다 — 넘어가면 한 언어에서 값이 사라지고, 제목이 되기도 한다."""
    tails = ("SOP-QA-0004 Preventive Maintenance", "FRM-QA-0001", "20 ~ 25 °C", "pH 7.0 ~ 7.4", "USP 41 Balances", "Balance user manual", "0.5 bar", "SOP-QA-0010")
    for seed in range(40):
        rng = random.Random(seed)
        clauses, tail = draw_clauses(rng, rng.randint(3, 6), (2, 2)), rng.sample(tails, rng.randint(1, 3))
        ko, en = ([(f"{number} {names[side]}", [pair[side] for pair in lines]) for number, (names, lines) in enumerate(clauses, start=1)] for side in (0, 1))
        for side in (ko, en):
            side[-1][1].extend(tail)

        draft = convert_body((f.p(title, "Title") if title else "") + write_sets(ko, en, order=lead))

        assert draft.layout == {"ko": "sets_ko_en", "en": "sets_en_ko"}[lead], seed
        assert [[line for line in tail if line not in list_shown(get_source(draft, lang))] for lang in ("ko", "en")] == [[], []], seed
        assert {field.value for field in draft.meta if field.name == "title"} == {title}, seed


def test_a_value_only_the_first_set_has_is_not_moved_away() -> None:
    """국문 끝의 "-20 °C"가 영문에는 없다 — 영문의 표지나 문서 제목으로 보면 값이 국문에서 사라지고 부호까지 떨어진다."""
    ko = ("1 목적", "이 절차는 시료를 보관하는 방법을 정한다.", "2 준비", "라벨을 확인한다.", "3 보관", "시료를 받은 날에 바로 냉동고에 넣는다.", "-20 °C")
    en = ("1 Purpose", "This procedure describes how to store the sample.", "2 Preparation", "Check the label.", "3 Storage", "Put the sample in the freezer on the day it arrives.")

    draft = convert_body(f.p("시료 보관", "Title") + "".join(f.p(line, "Heading1" if line[0].isdigit() else "") for line in (*ko, *en)))

    assert read_pairs(draft)[-1] == ("-20 °C", "")
    assert [field.value for field in draft.meta if field.name == "title"] == ["시료 보관", "시료 보관"]
    assert [(item.code, item.text) for item in draft.report] == [("pair_check", "3 보관"), ("head_line_dropped", "시료 보관")]


def test_a_line_that_could_belong_to_either_set_is_kept_in_both() -> None:
    """앞 세트의 끝에 있는 영어 한 줄 — 국문의 마지막 줄인지 영문의 첫 줄인지 글만으로 모른다. 한쪽에서 조용히 사라지는 것보다 사람이 하나를 지우는 것이 낫다."""
    ko = ("1 목적", "저울 사용 방법을 정한다.", "2 준비", "전원을 켜고 30분 동안 예열한다.")
    en = ("1 Purpose", "Describes how to use the balance.", "2 Preparation", "Switch on the power and warm it up for 30 minutes.")
    before, after = ("".join(f.p(line, "Heading1" if line[0].isdigit() else "") for line in lines) for lines in (ko, en))

    draft = convert_body(before + para("Synthetic weighing guide ", icon("icon_safety.png")) + after)

    pairs = read_pairs(draft)
    first, last = pairs[0], pairs[-1]
    assert (first[0], last[1]) == ("", "")
    assert all("Synthetic weighing guide" in text for text in (first[1], last[0]))
    assert [item.block_id for item in draft.report if item.code == "pair_check"] == ["b-0001", "b-0004"]
    assert dict(draft.counts)["pair.both_sets"] == 1
    assert [found.count for found in draft.icons] == [1]  # Word에 놓인 수
    assert "image_lost" not in list_codes(draft)


def test_a_korean_appendix_behind_the_english_set_belongs_to_the_korean_source() -> None:
    body = ("1 목적", "저울 사용 방법을 정한다.", "2 준비", "전원을 켠다.", "1 Purpose", "Describes how to use the balance.", "2 Preparation", "Switch on the power.")

    draft = convert_body("".join(f.p(line, "Heading1" if line[0].isdigit() else "") for line in body) + f.p("부록 1. 개정 이력", "Heading1") + f.p("처음 만든 문서이다."))

    assert draft.layout == "sets_ko_en"
    assert read_pairs(draft)[-2:] == [("부록 1. 개정 이력", ""), ("처음 만든 문서이다.", "")]


def test_two_sets_that_do_not_translate_each_other_are_a_guess() -> None:
    """국문 절차 뒤에 붙은 영문 장비 설명서 — 장 번호는 다 같지만 글이 닮지 않았다. 흔한 장 이름("목적" · "Purpose")만 같은 두 문서도 마찬가지다."""
    ko = ("1 목적", "이 절차는 원심분리기의 사용 방법을 정한다.", "2 범위", "시험실의 모든 원심분리기에 적용한다.", "3 책임", "담당자는 기록을 매월 확인하고 서명한다.", "4 기록", "값을 적는다.")
    manual = ("1 Introduction", "Thank you for choosing this unit.", "2 Installation", "Place it on a level bench away from any heater.", "3 Operation", "Close the lid.", "4 Warranty", "It is covered for two years.")
    other = ("1 Purpose", "Clean the tank.", "2 Scope", "Every tank in buildings 3 and 4.", "3 Responsibilities", "Operators.", "4 Records", "Keep every record of the cleaning in the archive for five years.")

    drafts = [convert_lines(*ko, *en) for en in (manual, other)]

    assert [(draft.layout, list_codes(draft)[0]) for draft in drafts] == [("sets_ko_en", "layout_guessed")] * 2


def test_a_last_table_that_was_translated_in_another_shape_is_not_shared() -> None:
    """두 세트의 끝에 모양이 다른 표가 하나씩 — 둘째 세트의 표를 함께 쓰는 꼬리로 보면 국문 원문에 영문 표가 들어온다."""
    ko = "".join(f.p(line, "Heading1" if line[0].isdigit() else "") for line in ("1 목적", "이 절차는 저울 사용 방법을 정한다.", "2 청소"))
    en = "".join(f.p(line, "Heading1" if line[0].isdigit() else "") for line in ("1 Purpose", "This procedure describes how to use the balance.", "2 Cleaning"))

    draft = convert_body(ko + table(2, row("부위", "방법"), row("저울판", "마른 천으로 닦는다.")) + en + table(3, row("Part", "Method", "Time"), row("Pan", "Wipe with a dry cloth.", "5 min")))

    assert read_pairs(draft)[-2:] == [("", "Part | Method | Time | Pan | Wipe with a dry cloth. | 5 min"), ("부위 | 방법 | 저울판 | 마른 천으로 닦는다.", "")]
    assert "copied_to_both" not in list_codes(draft)


def test_a_single_picture_is_shared_and_each_language_keeps_its_caption() -> None:
    picture = para(f.make_drawing_run("photo1.png"))
    captions = (f.p("그림 1. 덮개") + f.p("Figure 1. Cover"), f.p("그림 2. 밸브 (Figure 2. Valve)"), f.p("그림 3. 노즐 Figure 3. Nozzle"), f.p("로터 (Fixed angle)", "Caption"))
    lines = (f.p("1 목적", "Heading1"), f.p("1 Purpose", "Heading1"), f.p("덮개를 닫는다."), f.p("Close the cover."), *(picture + caption for caption in captions))

    draft = convert_body("".join(lines), media=MEDIA)

    assert read_pairs(draft)[2:] == [
        ("그림 1. 덮개", "Figure 1. Cover"), ("그림 2. 밸브", "Figure 2. Valve"), ("그림 3. 노즐", "Figure 3. Nozzle"),
        ("로터 (Fixed angle)",) * 2,  # 괄호 속이 이름일 수 있다 — 떼지 않고 두 쪽에
    ]
    assert [image.block_ids for image in draft.images] == [("b-0003", "b-0004", "b-0005", "b-0006")]


# --- 머리 칸 ---


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (f.p("저울 사용 / Balance use", "Title"), [("en", "Balance use"), ("ko", "저울 사용")]),
        (f.p("SOP-QA-0101 저울 사용") + f.p("SOP-QA-0101 Balance use"), [("en", "Balance use"), ("ko", "저울 사용")]),  # 언어마다 한 줄 — 둘 다 문서 머리로 옮긴다
        (f.p("저울 Instrument X", "Title"), [("en", "저울 Instrument X"), ("ko", "저울 Instrument X")]),  # 이름일 수 있으면 가르지 않는다
    ],
)
def test_a_title_in_two_languages_goes_to_its_own_source(body: str, expected: list[tuple[str, str]]) -> None:
    lines = ("1 목적", "1 Purpose", "2 범위", "2 Scope")

    draft = convert_body(body + "".join(f.p(line, "Heading1") for line in lines))

    assert [(field.lang, field.value) for field in draft.meta if field.name == "title"] == expected
    assert [field.lang for field in draft.meta] == ["en"] * 5 + ["ko"] * 5
    assert all(f'title: "{value}"' in get_source(draft, lang) for lang, value in expected)
    assert "저울" not in get_source(draft, "ko").split("---\n", 2)[2]


def test_the_title_line_of_the_second_set_is_the_title_of_that_language() -> None:
    """둘째 세트의 제목 줄은 본문 가운데 있다 — 남겨 두면 영문 원문의 제목이 국문이고, 그 줄은 짝을 잃는다."""
    draft = convert_doc("sets_with_titles")

    assert [(field.lang, field.value) for field in draft.meta if field.name in ("doc_no", "title")] == [("en", "SOP-QA-0101"), ("en", "Balance use"), ("ko", "SOP-QA-0101"), ("ko", "저울 사용")]
    assert read_pairs(draft) == [
        ("1 목적", "1 Purpose"), ("이 절차는 시료의 무게를 재는 방법을 정한다.", "This procedure describes how to weigh a sample."),
        ("2 절차", "2 Procedure"), ("시료를 저울판에 올린다.", "Place the sample on the pan."),
    ]
    assert [(item.code, item.text, item.count) for item in draft.report] == [("head_line_dropped", "SOP-QA-0101 저울 사용 · SOP-QA-0101 Balance use", 2)]


@pytest.mark.parametrize(
    ("first", "second", "titles", "is_moved"),
    [
        ("저울 사용", f.p("Balance use", "Title"), ("Balance use", "저울 사용"), True),
        ("저울 사용 / Balance use", f.p("Balance use", "Title"), ("Balance use", "저울 사용"), True),
        ("Balance use", f.p("Balance use", "Title"), ("Balance use", "Balance use"), True),  # 제목을 영어로만 쓰는 문서
        ("SOP-QA-0101 저울 사용", f.p("SOP-QA-0101 Balance use"), ("Balance use", "저울 사용"), True),  # 이 문서의 번호로 시작하면 스타일이 없어도 제목이다
        ("Balance use", f.p("Approved version", "Title"), ("Balance use", "Balance use"), False),
        ("저울 사용", f.p("Balance use"), ("저울 사용", "저울 사용"), False),  # 제목의 꼴이 없는 줄은 앞 세트의 마지막 줄일 수도 있다
        ("저울 사용", f.p("This is a controlled copy."), ("저울 사용", "저울 사용"), False),
    ],
)
def test_the_first_line_of_the_second_set_is_a_title_only_when_it_reads_like_one(first: str, second: str, titles: tuple[str, str], is_moved: bool) -> None:
    """제목으로 옮긴 줄은 본문에서 빠지므로 늘 알린다. 둘째 제목이 표지로 보는 앞 스무 줄보다 뒤에 있는 문서다."""
    clauses = draw_clauses(random.Random(0), 10, (1, 1))
    ko, en = ([(f"{number} {names[side]}", [pair[side] for pair in lines]) for number, (names, lines) in enumerate(clauses, start=1)] for side in (0, 1))

    draft = convert_body(f.p(first, "Title") + write_sets(ko, []) + second + write_sets([], en))

    text = re.sub(r"<[^>]+>", "", second)
    assert tuple(field.value for field in draft.meta if field.name == "title") == titles
    assert (text not in list_shown(get_source(draft, "en"))) is is_moved
    assert [item.count for item in draft.report if item.code == "head_line_dropped"] == [1 + is_moved]
    assert "text_lost" not in list_codes(draft)


def test_a_part_title_of_the_second_set_is_not_taken_for_the_document_title() -> None:
    """WI의 "Process Flow"는 두 세트에 다 있다 — 짝이 있는 줄은 제목이 아니다."""
    body = "".join(
        f.p(text, "Heading1" if text[0].isdigit() else "") for text in (
            "Process Flow", "1 준비", "저울을 켠다.", "2 정리", "저울판을 닦는다.", "Process Flow", "1 Preparation", "Switch on the balance.", "2 Cleanup", "Wipe the pan.",
        )
    )

    draft = convert_body(f.p("저울 점검", "Title") + body)

    assert [field.value for field in draft.meta if field.name == "title"] == ["저울 점검", "저울 점검"]
    assert read_pairs(draft)[0] == ("Process Flow", "Process Flow")
