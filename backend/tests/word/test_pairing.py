"""번역 짝 — 맞춘 짝과 비워 둔 자리, 물려받은 번호, "짝 확인"(D58 · D59). 문서는 pair_docs.py · number_cases.py · shapes.py."""

import itertools
import re
from collections.abc import Sequence

import pytest

from app.dialect.flowchart.mermaid import read_flowchart
from app.word.pairing import SURE_POSTERIOR, WINDOW, Match, align
from tests.word import docx_factory as f
from tests.word.converting import convert, convert_body, get_source, list_codes, list_issues, list_pair_issues, read_body, read_pairs
from tests.word.number_cases import CASES, NumberCase, build_case
from tests.word.pair_docs import build_doc, convert_doc, measure_pairs
from tests.word.shapes import build_shapes, flow_shapes, icon, para, row, table

SHAPES = {name: f"SHAPE_{name}.docx" for name in ("1_band_step_ko_then_en", "2_auto_number_interleaved", "3_ko_en_two_columns")}
GUESSED_TABLES = {"2_auto_number_interleaved": [("3.2 점검", 1)], "asis_interleaved": [("7.3 세척", 1)]}  # 칸마다 "로터 Rotor"인 표는 짐작으로 가른다 — 그 조항만 보게 한다


def convert_lines(text: str, **options: object):  # type: ignore[no-untyped-def]  # noqa: ANN201
    return convert(build_case(NumberCase(text, "")), **options)


def list_checks(draft) -> list[tuple[str, str, int]]:  # type: ignore[no-untyped-def]  # noqa: ANN001
    """사람이 짝을 볼 조항 — (조항 제목의 표지, 글, 짝 없는 블록과 약한 짝의 수)."""
    assert all(item.level == "must" for item in draft.report if item.code == "pair_check")
    return [(item.block_id, item.text, item.count) for item in draft.report if item.code == "pair_check"]


# --- 다 옮긴 문서 ---


@pytest.mark.parametrize("name", [*SHAPES, "ko_en_alternating", "asis_interleaved", "demo_balance", "showcase_equipment", "showcase_tobe_sop", "tobe_wi", "wi_chapter_letters", "wi_front_tables"])
def test_a_fully_translated_document_has_no_blocking_pair_issue(name: str) -> None:
    """두 원문을 앱의 짝 검사로 재면 막는 것이 없다 — 표지 · 제목 번호 · 표 모양 · 아이콘 · 차례가 만들 때 같아진다."""
    draft = convert(build_shapes()[SHAPES[name]] if name in SHAPES else build_case(CASES[name]))

    assert [source.lang for source in draft.sources] == ["en", "ko"]
    assert [issue for issue in list_pair_issues(draft) if issue[1] == "block"] == []
    assert list_issues(draft) == []
    assert [(text, count) for _, text, count in list_checks(draft)] == GUESSED_TABLES.get(name, [])


def test_lines_follow_each_other_one_by_one_and_take_the_number_of_their_pair() -> None:
    draft = convert_doc("interleaved")

    assert read_pairs(draft) == [
        ("1 목적", "1 Purpose"),
        ("저울 사용 방법을 정한다.", "Describes how to use the balance."),
        ("2 준비", "2 Preparation"),
        ("전원을 켜고 30분 동안 예열한다.", "Switch on the balance and warm it up for 30 minutes."),
        ("부위 | 방법 | 시간 | 저울판 | 닦는다 | 5 min", "Part | Method | Time | Pan | Wipe | 5 min"),
        ("수평계의 기포를 가운데에 맞춘다.", "Center the bubble of the level indicator."),
        ("3 기록", "3 Records"),
        ("SOP-QA-0004 기록 관리", "SOP-QA-0004 Record management"),
        ("FRM-QA-0001", "FRM-QA-0001"),
    ]
    assert "- Describes how to use the balance." in read_body(draft, "en")  # 목록 표시도 앞 줄의 것
    assert list_checks(draft) == [("b-0003", "2 준비", 1)]  # 표의 칸을 가른 것은 짐작이다


def test_paragraphs_grouped_by_language_are_paired_in_order() -> None:
    assert read_pairs(convert_doc("blockwise")) == [
        ("1 목적", "1 Purpose"),
        ("이 절차는 저울 사용 방법을 정한다.", "This procedure describes how to use the balance."),
        ("시험실의 모든 저울에 적용한다.", "It applies to all balances in the laboratory."),
        ("2 준비", "2 Preparation"),
        ("전원을 켜고 30분 동안 예열한다.", "Switch on the balance and warm it up for 30 minutes."),
        ("수평계의 기포를 가운데에 맞춘다.", "Center the bubble of the level indicator."),
        ("저울판을 닦는다.", "Wipe the pan."),
    ]


def test_a_line_that_holds_both_languages_becomes_a_pair() -> None:
    assert read_pairs(convert_doc("inline")) == [
        ("1 목적", "1 Purpose"),
        ("이 절차는 저울 사용 방법을 정한다.", "This procedure describes how to use the balance."),
        ("2 준비물", "2 Materials"),
        ("보안경", "Safety glasses"),
        ("마른 천", "Dry wipes"),
        ("3 준비", "3 Preparation"),
        ("전원을 켠다.", "Switch on the power."),
        ("START 단추를 누른다.", "Press the START button."),
    ]


def test_a_korean_line_that_starts_with_an_english_word_is_not_split() -> None:
    """줄마다 "국문 / 영문"인 문서의 "Filter 교체" — 차례가 반대인 번역이 아니라 영어 낱말로 시작하는 국문이고, 번역이 없다."""
    draft = convert_lines("""
# 1 목적 / Purpose
이 절차는 저울 사용 방법을 정한다. / This procedure describes how to use the balance.
# 2 준비 / Preparation
작업대를 비운다. / Clear the bench.
Filter 교체
열쇠를 돌려준다. / Return the key.
""")

    assert read_pairs(draft)[3:] == [("작업대를 비운다.", "Clear the bench."), ("Filter 교체", ""), ("열쇠를 돌려준다.", "Return the key.")]
    assert [(text, count) for _, text, count in list_checks(draft)] == [("2 준비", 1)]


def test_a_set_without_numbers_takes_them_from_the_other_set() -> None:
    draft = convert_doc("sets_numbered_once")

    assert [(ko, en) for ko, en in read_pairs(draft) if ko[:1].isdigit() or en[:1].isdigit()] == [("1 목적", "1 Purpose"), ("2 절차", "2 Procedure"), ("3 기록", "3 Records")]
    assert [issue for issue in list_pair_issues(draft) if issue[1] == "block"] == []


# --- 한쪽에만 있는 글 ---


def test_a_clause_in_one_language_only_stays_unpaired() -> None:
    """국문에만 있는 2.2의 글이 앞뒤 조항의 영문과 짝지어지지 않는다."""
    draft = convert_doc("sets_ko_en_missing")

    assert read_pairs(draft) == [
        ("1 목적", "1 Purpose"),
        ("이 절차는 시료의 무게를 재는 방법을 정한다.", "This procedure describes how to weigh a sample."),
        ("2 절차", "2 Procedure"),
        ("2.1 준비", "2.1 Preparation"),
        ("저울을 켜고 30분 동안 기다린다.", "Switch on the balance and wait for 30 minutes."),
        ("수평계를 확인한다.", "Check the level indicator."),
        ("2.2 청소", ""),
        ("저울판을 마른 천으로 닦는다.", ""),
        ("쓴 천을 지정된 통에 버린다.", ""),
        ("2.3 칭량", "2.2 Weighing"),  # 영문에는 2.2가 없어 앞당겨 센다 — 짝은 Word의 번호로 맺었다
        ("시료를 저울판에 올린다.", "Place the sample on the pan."),
        ("3 기록", "3 Records"),
        ("기록은 5년 동안 보관한다.", "Keep the record for five years."),
        ("", "4 Attachments"),
        ("", "Attach the record sheet."),
    ]
    assert list_checks(draft) == [("b-0007", "2.2 청소", 3), ("b-0014", "4 Attachments", 2)]
    assert {issue for issue in list_pair_issues(draft) if issue[1] == "block"} == {("pair_missing", "block")}


def test_a_title_is_not_paired_with_the_first_sentence_of_the_other_set() -> None:
    """국문 세트의 제목은 머리 칸으로 갔고 영문 세트의 제목은 본문에 남았다 — 첫 조항 앞의 빈자리도 그 자리에서 알린다."""
    drafts = [convert(build_case(CASES[name])) for name in ("asis_separate", "ko_en_halves")]

    assert [sorted(read_pairs(draft)[:2])[0] for draft in drafts] == [("", "Synthetic filter change procedure"), ("", "Synthetic filter change")]
    assert [[(text, count) for _, text, count in list_checks(draft)] for draft in drafts] == [  # 영문에만 있는 끝 조항 때문에 그 앞의 조항도 번호가 밀렸을 수 있다
        [("Synthetic filter change procedure", 2), ("7.2 교체", 3), ("7.3 확인", 2), ("7.4 Disposal", 2)], [("Synthetic filter change", 1), ("2.2 교체", 3), ("2.3 Disposal", 2)],
    ]


@pytest.mark.parametrize(
    "text",
    [
        """
# 1 목적
저울 사용 방법을 정한다.
# 2 준비
전원을 켜고 30분 동안 예열한다.
수평계의 기포를 가운데에 맞춘다.
# 4 기록
값을 기록지에 적는다.
# 1 Purpose
Describes how to use the balance.
# 2 Preparation
Switch on the balance and warm it up for 30 minutes.
# 3 Cleaning
Wipe the pan with a dry cloth.
# 4 Records
Write the value on the record sheet.
""",
        """
# 1 목적
Purpose
저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 준비
Preparation
전원을 켜고 30분 동안 예열한다.
Switch on the balance and warm it up for 30 minutes.
수평계의 기포를 가운데에 맞춘다.
# 3 Cleaning
Wipe the pan with a dry cloth.
# 4 기록
Records
값을 기록지에 적는다.
Write the value on the record sheet.
""",
        """
# 1 목적
Purpose
저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 준비
Preparation
전원을 켜고 30분 동안 예열한다.
Switch on the balance and warm it up for 30 minutes.
청소 도구
# 3 Cleaning
Wipe the pan with a dry cloth.
# 4 기록
Records
값을 기록지에 적는다.
Write the value on the record sheet.
""",
    ],
    ids=["sets", "lines", "title_like_line"],
)
def test_a_line_and_a_clause_left_side_by_side_are_not_a_pair(text: str) -> None:
    """국문에만 있는 줄(2장)과 영문에만 있는 조항(3장)이 이웃한다 — 짝짓지 않고 두 조항을 다 알린다. 줄이 남의 조항으로 밀리면 2장은 멀쩡해 보인다."""
    draft = convert_lines(text)

    assert read_pairs(draft)[2:7] == [
        ("2 준비", "2 Preparation"), ("전원을 켜고 30분 동안 예열한다.", "Switch on the balance and warm it up for 30 minutes."), ("청소 도구" if "청소" in text else "수평계의 기포를 가운데에 맞춘다.", ""),
        ("", "3 Cleaning"), ("", "Wipe the pan with a dry cloth."),
    ]
    assert [(text, count) for _, text, count in list_checks(draft)] == [("2 준비", 1), ("3 Cleaning", 2)]


def test_tables_and_pictures_of_different_clauses_are_not_a_pair_either() -> None:
    """2장의 국문 표와 영문에만 있는 3장의 표 — 모양이 같아도 다른 표다."""
    texts = ("1 목적", "저울 사용 방법을 정한다.", "2 준비", "1 Purpose", "Describes how to use the balance.", "2 Preparation", "3 Cleaning")
    lines = {text: f.p(text, "Heading1" if text[0].isdigit() else "") for text in texts}
    grids = [table(2, row("부품", "수량"), row("받침", "하나")), table(2, row("Part", "Method"), row("Pan", "Wipe"))]

    draft = convert_body("".join(lines[text] for text in texts[:3]) + grids[0] + "".join(lines[text] for text in texts[3:]) + grids[1])

    assert read_pairs(draft)[2:] == [("2 준비", "2 Preparation"), ("부품 | 수량 | 받침 | 하나", ""), ("", "3 Cleaning"), ("", "Part | Method | Pan | Wipe")]


def test_an_english_title_over_a_korean_line_is_not_its_translation() -> None:
    """번호 물려받기는 번역 짝일 때만 — "9 Document Change History" 아래 본문이 제목이 되면 안 된다."""
    draft = convert_lines("""
# 1 목적
Purpose
저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 범위
Scope
모든 시험실에 적용한다.
Applies to all laboratories.
# 9 Document Change History
개정 내용을 표에 적고 품질 부서의 확인을 받는다.
""")

    assert draft.layout == "interleaved"
    assert read_pairs(draft)[-2:] == [("", "3 Document Change History"), ("개정 내용을 표에 적고 품질 부서의 확인을 받는다.", "")]
    assert [text for _, text, _ in list_checks(draft)] == ["9 Document Change History"]


def test_a_missing_line_leaves_a_blank_instead_of_a_wrong_pair() -> None:
    """어느 줄이 빠졌는지 글만으로 모르는 짧은 목록 — 확실한 앞뒤만 맞추고 나머지는 비운다."""
    draft = convert_lines("""
# 1 준비물
@•0 보안경
@•0 장갑
@•0 안전화
@•0 마른 천
@•0 표준 분동
# 2 정리
저울판을 마른 천으로 닦는다.
# 1 Materials
@•0 Safety glasses
@•0 Gloves
@•0 Dry wipes
@•0 Check weights
# 2 Cleanup
Wipe the pan with a dry wipe.
""")

    truth = {"보안경": "Safety glasses", "장갑": "Gloves", "마른 천": "Dry wipes", "표준 분동": "Check weights"}
    items = [(ko, en) for ko, en in read_pairs(draft)[1:-2] if ko]
    assert [(ko, en) for ko, en in items if en and truth.get(ko) != en] == []
    assert ("안전화", "") in items
    assert [text for _, text, _ in list_checks(draft)] == ["1 준비물"]


def test_a_name_at_the_end_of_a_line_is_not_taken_for_its_translation() -> None:
    """번역이 다음 줄에 따로 있으면 이 줄의 영문은 이름이다 — 떼면 국문에서 이름이 빠지고 다음 줄은 짝을 잃는다."""
    draft = convert_lines("""
# 1 부품
Parts
로터 Fixed angle
Rotor: Fixed angle
# 2 점검
Check
로터를 돌려 본다.
Turn the rotor by hand.
로터의 금을 본다.
Look for cracks in the rotor.
""")

    assert draft.layout == "interleaved"
    assert read_pairs(draft)[1] == ("로터 Fixed angle", "Rotor: Fixed angle")
    assert list_checks(draft) == []


def test_an_untranslated_cell_leaves_its_line_alone() -> None:
    lines = [("덮개를 닫는다.", "Close the cover."), ("전원을 켠다.", "Switch on the power."), ("기록지에 서명한다.", ""), ("", "Return the key."), ("전원을 끈다.", "Switch off the power.")]

    draft = convert_body(table(2, row("국문", "English"), *(row(*line) for line in lines)))

    assert draft.layout == "columns"
    assert read_pairs(draft) == lines
    assert [count for _, _, count in list_checks(draft)] == [2]


def test_two_tables_of_different_shapes_are_not_forced_into_a_pair() -> None:
    """번역이 있는데 모양이 다른 표 — 하나를 두 쪽에 넣으면 다른 쪽 글이 사라진 것처럼 보인다."""
    grids = [table(2, row("부위", "방법"), row("저울판", "마른 천으로 닦는다.")), table(3, row("Part", "Method", "Time"), row("Pan", "Wipe with a dry cloth.", "5 min"))]
    lines = [f.p(text, "Heading1") for text in ("1 청소", "1 Cleaning")]
    more = "".join(f.p(text) for text in ("저울판을 비운다.", "Empty the pan.", "전원을 끈다.", "Switch off the power."))

    draft = convert_body("".join(lines) + more + "".join(grids))

    assert read_pairs(draft)[-2:] == [("부위 | 방법 | 저울판 | 마른 천으로 닦는다.", ""), ("", "Part | Method | Time | Pan | Wipe with a dry cloth. | 5 min")]
    assert [count for _, _, count in list_checks(draft)] == [2]


@pytest.mark.parametrize(
    ("line", "pairs", "count"),
    [
        ("탱크의 밸브 V-101을 잠그고 압력이 0.5 bar 아래인지 확인한다.", [("", "Put on the gloves."), ("탱크의 밸브 V-101을 잠그고 압력이 0.5 bar 아래인지 확인한다.", "")], 2),
        ("밸브를 2회 돌린다.", [("", "Put on the gloves."), ("밸브를 2회 돌린다.", "")], 2),
        ("손잡이를 2회 돌린다.", [("손잡이를 2회 돌린다.", "Put on the gloves.")], 1),  # 차례로는 짝이라 맞춰 두지만 수가 다르다
    ],
)
def test_the_only_two_lines_left_in_a_clause_are_not_simply_taken_for_a_pair(line: str, pairs: list[tuple[str, str]], count: int) -> None:
    """양쪽에서 다른 줄이 하나씩 빠지면 남은 둘이 짝처럼 보인다 — 닮지 않았으면 비우고, 맞춰도 닮은 데가 모자라면 그 조항을 확인하게 한다."""
    draft = convert_lines(f"""
# 1 준비
{line}
# 2 정리
저울판을 닦는다.
# 3 기록
값을 기록한다.
# 1 Preparation
Put on the gloves.
# 2 Cleanup
Wipe the pan.
# 3 Records
Record the value.
""")

    assert read_pairs(draft)[1:-4] == pairs
    assert list_checks(draft) == [("b-0001", "1 준비", count)]


# --- 번호가 밀린 조항 ---


def test_a_missing_clause_moves_the_numbers_and_every_clause_after_it_is_shown() -> None:
    """영문에 "청소"가 없어 Word가 뒤의 번호를 당겼다 — 번호가 같은 남의 조항끼리 짝이 되고 빈자리는 끝에만 남는다. 뜻이 같은 제목("준비")까지는 밀리지 않았다."""
    draft = convert_lines("""
# 1 목적
이 절차는 저울 사용 방법을 정한다.
# 2 절차
## 2.1 준비
전원을 켜고 예열한다.
## 2.2 청소
작업대를 비운다.
## 2.3 칭량
두 사람이 함께 든다.
## 2.4 정리
열쇠를 돌려준다.
# 3 기록
값을 기록지에 적는다.
# 1 Purpose
This procedure describes how to use the balance.
# 2 Procedure
## 2.1 Preparation
Switch on the power and warm it up.
## 2.2 Weighing
Lift it in pairs.
## 2.3 Wrap-up
Return the key.
# 3 Records
Write the value on the record sheet.
""")

    assert [(text, count) for _, text, count in list_checks(draft)] == [("2.2 청소", 2), ("2.3 칭량", 2), ("2.4 정리", 2)]


def test_titles_with_other_words_show_a_shift_even_when_the_last_numbers_agree() -> None:
    """국문에는 교정이, 영문에는 세척이 없다 — 마지막 번호는 같아도 두 제목의 낱말이 어긋난다."""
    draft = convert_lines("""
# 1 목적
이 절차는 저울 사용 방법을 정한다.
# 2 절차
## 2.1 세척
작업대를 비운다.
## 2.2 정리
열쇠를 돌려준다.
# 1 Purpose
This procedure describes how to use the balance.
# 2 Procedure
## 2.1 Calibration
Lift it in pairs.
## 2.2 Wrap-up
Return the key.
""")

    assert [text for _, text, _ in list_checks(draft)] == ["2.1 세척", "2.2 정리"]


def test_a_clause_added_at_the_end_does_not_doubt_the_known_chapters_before_it() -> None:
    chapters = [("목적", "Purpose"), ("범위", "Scope"), ("절차", "Procedure")]
    ko, en = ("\n".join(f"# {number} {names[side]}\n{line}" for number, names in enumerate(chapters, start=1)) for side, line in enumerate(("값을 적는다.", "Write the value.")))

    draft = convert_lines(f"{ko}\n{en}\n# 4 Attachments\nAttach the sheet.")

    assert [(text, count) for _, text, count in list_checks(draft)] == [("4 Attachments", 2)]


# --- 확실하지 않은 짝 ---


@pytest.mark.parametrize(
    ("line", "other"),
    [("밸브를 2회 돌린다.", "Put on the gloves."), ("탱크 압력이 5 bar 아래인지 본다.", "See that the temperature is below 80 °C."), ("펌프를 끈다.", "Open the valve slowly.")],
    ids=["number_on_one_side", "other_numbers", "other_words"],
)
def test_two_neighbours_that_contradict_each_other_are_shown(line: str, other: str) -> None:
    """한 줄씩 번갈아 쓴 문서에서 국문에만 있는 줄 뒤에 영문에만 있는 줄이 왔다 — 이웃했다는 것만으로 멀쩡한 짝이 되면 안 된다."""
    draft = convert_lines(f"""
# 1 목적
Purpose
저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 점검
Check
전원을 켜고 30분 동안 예열한다.
Switch on the balance and warm it up for 30 minutes.
{line}
{other}
작업대를 비운다.
Clear the bench.
""")

    assert draft.layout == "interleaved"
    assert [text for _, text, _ in list_checks(draft)] == ["2 점검"]


def test_two_lines_that_fit_better_crosswise_are_shown() -> None:
    """차례를 지키는 맞춤은 한 언어에서 뒤바뀐 두 줄을 모른다 — 수도 낱말도 없지만 길이가 엇갈려야 맞는다."""
    heads = ("# 1 정리", "# 1 Wrap-up")
    lines = [("쓴 도구를 제자리에 둔다.", "Put the used tools back in place."), ("작업대를 비운다.", "Clear the bench.")]
    ends = ("# 2 기록\n값을 적는다.", "# 2 Records\nWrite the value.")

    drafts = [
        convert_lines("\n".join((heads[0], *(ko for ko, _ in lines), ends[0], heads[1], *(en for _, en in order), ends[1]))) for order in (lines, lines[::-1])
    ]

    assert [[(text, count) for _, text, count in list_checks(draft)] for draft in drafts] == [[], [("1 정리", 2)]]


def test_a_word_in_common_does_not_make_two_lines_a_sure_pair() -> None:
    """한 조항의 줄들은 같은 물건을 말하기 쉽다 — 양쪽에서 다른 줄이 하나씩 빠지면 "시료"만 같은 남남이 남는다."""
    draft = convert_lines("""
# 1 점검
사용 전에 시료를 본다.
# 2 기록
값을 적는다.
# 1 Check
Write the number of the sample on the sheet of the day.
# 2 Records
Write the value.
""")

    assert [(text, count) for _, text, count in list_checks(draft)] == [("1 점검", 1)]


def test_two_lines_that_would_fit_as_well_one_step_apart_are_shown() -> None:
    """양쪽에서 다른 줄이 하나씩 빠졌다 — 남은 둘씩이 차례로 짝이 되지만, 한 칸 밀어 하나만 맞추는 쪽도 거의 그만큼 그럴듯하다."""
    draft = convert_lines("""
# 1 정리
작업대를 비운다.
압력계를 읽는다.
# 2 기록
값을 적는다.
# 1 Wrap-up
Read the pressure gauge.
Check that the pressure is below 0.5 bar.
# 2 Records
Write the value.
""")

    assert [(text, count) for _, text, count in list_checks(draft)] == [("1 정리", 2)]


def test_a_row_that_holds_a_name_and_its_value_is_not_quietly_a_translation() -> None:
    """두 열 표에 이름과 값이 나란한 행이 섞였다 — 가르면 값이 국문 원문에서 빠지므로 확인하게 한다."""
    lines = [("덮개를 닫는다.", "Close the cover."), ("전원을 켠다.", "Switch on the power."), ("전원을 끈다.", "Switch off the power."), ("열쇠를 돌려준다.", "Return the key.")]

    drafts = [convert_body(table(2, row("국문", "English"), *(row(*line) for line in [*lines, *more]))) for more in ([], [("저울 (3번 방)", "Sartorius Quintix 224")])]

    assert [draft.layout for draft in drafts] == ["columns", "columns"]
    assert [[count for _, _, count in list_checks(draft)] for draft in drafts] == [[], [1]]


def test_a_problem_inside_an_appendix_is_shown_at_that_appendix() -> None:
    """부록에는 조항 번호가 없다 — 마지막 조항에서 알리면 사람이 멀쩡한 "3 기록"을 들여다본다."""
    draft = convert_lines("""
# 1 목적
이 절차는 저울 사용 방법을 정한다.
# 2 기록
값을 기록지에 적는다.
# 부록 1. 청소 방법
저울판을 마른 천으로 닦는다.
# 부록 2. 점검 방법
수평계를 확인한다.
라벨에 적힌 유효 기간이 지났는지 확인하고 지났으면 폐기한다.
# 1 Purpose
This procedure describes how to use the balance.
# 2 Records
Write the value on the record sheet.
# Appendix 1. How to clean
Wipe the pan with a dry cloth.
# Appendix 2. How to check
Check the level indicator.
""")

    assert [(text, count) for _, text, count in list_checks(draft)] == [("부록 2. 점검 방법", 1)]


def test_appendices_are_matched_by_their_label() -> None:
    """영문에는 부록 B뿐이다 — 이름표를 보지 않으면 길이가 맞는 앞의 부록 A와 짝이 된다."""
    draft = convert_lines("""
# 1 목적
이 절차는 저울 사용 방법을 정한다.
# 부록 A. 정리 방법
작업대를 비운다.
# 부록 B. 드는 방법
두 사람이 함께 든다.
# 1 Purpose
This procedure describes how to use the balance.
# Appendix B. How to lift
Lift it in pairs.
""")

    assert read_pairs(draft)[2:] == [("2 부록 A. 정리 방법", ""), ("작업대를 비운다.", ""), ("3 부록 B. 드는 방법", "2 Appendix B. How to lift"), ("두 사람이 함께 든다.", "Lift it in pairs.")]
    assert [(text, count) for _, text, count in list_checks(draft)] == [("부록 A. 정리 방법", 2)]


# --- 배치마다 놓치기 쉬운 꼴 ---


def test_an_english_line_that_comes_first_is_paired_with_the_korean_line_below_it() -> None:
    """영어가 앞서는 문서 — 국문 제목에 덧붙인 영어 이름은 바로 위 줄의 되풀이다. 뒤만 보고 가르면 문서가 통째로 한 줄씩 밀린다."""
    draft = convert_lines("""
# 1 Purpose
# 1 목적 (Purpose)
This procedure describes how to use the balance.
이 절차는 저울 사용 방법을 정한다.
# 2 Scope
# 2 적용 범위 (Scope)
Applies to all balances in the laboratory.
시험실의 모든 저울에 적용한다.
# 3 Materials
# 3 준비물
Cleaning agent (Ethanol)
세척제 (Ethanol)
""")

    assert (draft.layout, list_checks(draft)) == ("interleaved", [])
    assert read_pairs(draft) == [
        ("1 목적 (Purpose)", "1 Purpose"), ("이 절차는 저울 사용 방법을 정한다.", "This procedure describes how to use the balance."),
        ("2 적용 범위 (Scope)", "2 Scope"), ("시험실의 모든 저울에 적용한다.", "Applies to all balances in the laboratory."),
        ("3 준비물", "3 Materials"), ("세척제 (Ethanol)", "Cleaning agent (Ethanol)"),
    ]


def test_titles_that_read_like_sentences_do_not_turn_the_order_around() -> None:
    """조항마다 국문 뒤에 영문이 몰린 문서 — "1 Switch on the power." 다음의 국문 문장이 그 번역처럼 보여도 앞서는 언어는 국문이다."""
    draft = convert_lines("""
# 1 전원을 켠다.
# 1 Switch on the power.
덮개를 닫는다.
값을 적는다.
Close the cover.
Write the value.
# 2 필터를 바꾼다.
# 2 Replace the filter.
문을 잠근다.
손을 씻는다.
Lock the door.
Wash your hands.
# 3 필터를 버린다.
# 3 Discard the filter.
호스를 뺀다.
전원을 끈다.
Take off the hose.
Switch off the power.
# 4 적용 범위 (Scope)
# 4 Scope
시험실의 모든 저울에 적용한다.
Applies to all balances in the laboratory.
""")

    assert read_pairs(draft)[-2:] == [("4 적용 범위 (Scope)", "4 Scope"), ("시험실의 모든 저울에 적용한다.", "Applies to all balances in the laboratory.")]
    assert list_checks(draft) == []


@pytest.mark.parametrize("order", ["ko_en", "en_ko", "apart"])
@pytest.mark.parametrize("names", [("항목", "온도", "시간"), ("Item", "Temperature 온도", "Time")], ids=["korean", "mostly_english"])
def test_a_table_written_once_per_language_is_one_pair(names: tuple[str, str, str], order: str) -> None:
    """값이 대부분인 규격 표 둘 — "20 °C" · "10 min"을 영문으로 세면 두 표가 다 영문이 되어 원문마다 두 벌씩 들어간다."""
    values = (("하한", "상한"), ("20 °C", "25 °C"), ("10 min", "30 min"))
    ko = table(3, *(row(name, *line) for name, line in zip(names, values, strict=True)))
    en = table(3, *(row(name, *line) for name, line in zip(("Item", "Temperature", "Time"), (("Lower", "Upper"), *values[1:]), strict=True)))
    heads = "".join(f.p(text, "Heading1" if text[0].isdigit() else "") for text in ("1 목적", "1 Purpose", "저울 사용 방법을 정한다.", "Describes how to use the balance.", "2 기준", "2 Limits"))

    lines = [f.p("기준은 아래와 같다."), f.p("The limits are as follows.")]

    draft = convert_body(heads + {"ko_en": lines[0] + lines[1] + ko + en, "en_ko": lines[0] + lines[1] + en + ko, "apart": lines[0] + ko + lines[1] + en}[order])

    assert draft.layout == "interleaved"
    assert read_pairs(draft)[4:] == [(f"{names[0]} | 하한 | 상한 | {names[1]} | 20 °C | 25 °C | {names[2]} | 10 min | 30 min", "Item | Lower | Upper | Temperature | 20 °C | 25 °C | Time | 10 min | 30 min")]
    assert [code for code in list_codes(draft) if code in ("copied_to_both", "pair_check")] == []


def test_reference_lines_grouped_by_language_belong_to_their_own_language() -> None:
    """조항마다 국문 문단들 뒤에 영문 문단들 — "FRM-QA-0001"은 어느 언어도 아니지만 두 무리에 한 번씩 있다. 함께 쓰는 것으로 보면 원문마다 두 줄이 된다."""
    draft = convert_lines("""
# 1 목적
# 1 Purpose
이 절차는 저울 사용 방법을 정한다.
시험실의 모든 저울에 적용한다.
This procedure describes how to use the balance.
It applies to all balances in the laboratory.
# 2 관련 문서
# 2 Related documents
아래 문서를 함께 따른다.
SOP-QA-0004 기록 관리
FRM-QA-0001
Follow the documents below as well.
SOP-QA-0004 Record management
FRM-QA-0001
""")

    assert read_pairs(draft)[4:] == [("아래 문서를 함께 따른다.", "Follow the documents below as well."), ("SOP-QA-0004 기록 관리", "SOP-QA-0004 Record management"), ("FRM-QA-0001", "FRM-QA-0001")]
    assert [code for code in list_codes(draft) if code in ("copied_to_both", "pair_check")] == []


def read_boxes(source: str) -> list[dict[str, str]]:
    """원문의 흐름도마다 상자 글 → id."""
    charts = [read_flowchart(code)[0] for code in re.findall(r"```mermaid\n(.*?)\n```", source, re.DOTALL)]
    return [{box.text: box.id for box in chart.boxes} for chart in charts if chart is not None]


def draw_flow(*, is_ko: bool, without: int = 0, is_mirrored: bool = False) -> str:
    """합성 흐름도 하나 — without은 뺄 도형(붙은 선도 뺀다), is_mirrored면 판단의 두 갈래("담당 부서에 알림" 4 · "작업 시작" 5)가 자리를 맞바꾼다."""
    shapes = {int(found[1]): found[0] for found in re.finditer(r'<wps:wsp><wps:cNvPr id="(\d+)".*?</wps:wsp>', flow_shapes(is_ko, glued=True), re.DOTALL)}
    if is_mirrored:
        spots = [re.search(r"<a:off [^>]*/><a:ext [^>]*/>", shapes[number])[0] for number in (4, 5)]  # type: ignore[index]
        shapes[4], shapes[5] = shapes[4].replace(spots[0], spots[1]), shapes[5].replace(spots[1], spots[0])
    return para(f.make_canvas_run("".join(shape for number, shape in shapes.items() if number != without and f' id="{without}" idx=' not in shape)))


def convert_flows(ko_flow: str, en_flow: str, *, is_by_line: bool):  # type: ignore[no-untyped-def]  # noqa: ANN201
    ko = [f.p("1 업무 흐름", "Heading1"), f.p("아래 차례로 일한다."), ko_flow, f.p("2 기록", "Heading1"), f.p("값을 적는다.")]
    en = [f.p("1 Work flow", "Heading1"), f.p("Work in the order below."), en_flow, f.p("2 Records", "Heading1"), f.p("Write the value.")]
    return convert_body("".join(itertools.chain.from_iterable(zip(ko, en, strict=True)) if is_by_line else [*ko, *en]))


@pytest.mark.parametrize("is_mirrored", [False, True], ids=["same_places", "mirrored"])
@pytest.mark.parametrize("is_by_line", [False, True], ids=["sets", "by_line"])
def test_a_flowchart_drawn_once_per_language_is_a_pair_with_the_same_box_ids(is_by_line: bool, is_mirrored: bool) -> None:
    """Word에는 두 언어의 상자를 잇는 이름이 없고, 그린 자리가 다르면 읽는 차례로 붙인 id도 다르다 — 짝 검사는 상자를 id로 견준다."""
    draft = convert_flows(draw_flow(is_ko=True), draw_flow(is_ko=False, is_mirrored=is_mirrored), is_by_line=is_by_line)

    [first], [second] = (read_boxes(get_source(draft, lang)) for lang in ("ko", "en"))
    names = {"시작": "Start", "장비 상태 확인": "Check the equipment", "이상 있음?": "Any problem?", "담당 부서에 알림": "Notify the owner", "작업 시작": "Start the work", "끝": "End"}
    assert {ko_text: first[ko_text] for ko_text in names} == {ko_text: second[en_text] for ko_text, en_text in names.items()}
    assert [item.code for item in draft.report if item.code in ("text_lost", "image_lost", "copied_to_both", "pair_check")] == []


@pytest.mark.parametrize("is_by_line", [False, True], ids=["sets", "by_line"])
def test_flowcharts_of_different_shapes_are_not_a_pair(is_by_line: bool) -> None:
    """영문에 상자가 하나 모자라다 — 어느 상자가 빠졌는지 잘못 짚으면 "예"와 "아니오"의 상자가 맞바뀐 채 이어지므로 짝짓지 않고 묻는다."""
    draft = convert_flows(draw_flow(is_ko=True), draw_flow(is_ko=False, without=2), is_by_line=is_by_line)

    assert [len(read_boxes(get_source(draft, lang))) for lang in ("ko", "en")] == [1, 1]
    assert [(text, count) for _, text, count in list_checks(draft)] == [("1 업무 흐름", 2)]


def test_a_single_flowchart_is_shared_by_both_languages() -> None:
    lines = "".join(f.p(text, "Heading1" if text[0].isdigit() else "") for text in ("1 업무 흐름", "1 Work flow", "아래 차례로 일한다.", "Work in the order below.", "값을 적는다.", "Write the value."))

    draft = convert_body(lines + draw_flow(is_ko=True))

    boxes = [read_boxes(get_source(draft, lang)) for lang in ("ko", "en")]
    assert boxes[0] == boxes[1]
    assert "시작" in boxes[0][0]
    assert [(item.code, item.count) for item in draft.report if item.code in ("text_lost", "image_lost", "copied_to_both", "pair_check")] == [("copied_to_both", 1)]


def test_an_icon_at_the_end_of_a_line_is_in_both_sources() -> None:
    body = f.p("1 목적 / Purpose", "Heading1") + f.p("이 절차는 저울 사용 방법을 정한다. This procedure describes how to use the balance.") + f.p("2 안전 / Safety", "Heading1")
    lines = para("전원을 끈다. / Switch off the power. ", icon("icon_safety.png")) + f.p("덮개를 닫는다. / Close the cover.") + f.p("장갑을 낀다. / Wear gloves.")

    draft = convert_body(body + lines)

    assert [get_source(draft, lang).count(":icon[") for lang in ("ko", "en")] == [1, 1]
    assert "image_lost" not in list_codes(draft)
    assert [icon.count for icon in draft.icons] == [2]


def test_titles_without_numbers_get_one_level_in_both_languages() -> None:
    """번호 없는 제목의 단계가 언어마다 다르면 짝 검사가 막는다 — 어느 쪽이 맞는지 모르니 앞에 온 언어의 것으로 맞춘다."""
    draft = convert_lines("""
# 1 목적
이 절차는 저울 사용 방법을 정한다.
## 안전 수칙
장갑과 보안경을 쓴다.
# 2 기록
값을 기록지에 적는다.
# 1 Purpose
This procedure describes how to use the balance.
### Safety rules
Wear gloves and goggles.
# 2 Records
Write the value on the record sheet.
""")

    assert [line.split(" {")[0] for lang in ("ko", "en") for line in get_source(draft, lang).splitlines() if line.startswith("##")] == ["## 안전 수칙", "## Safety rules"]
    assert [issue for issue in list_pair_issues(draft) if issue[1] == "block"] == []


# --- 차례 맞춤 ---


def list_places(matches: Sequence[Match]) -> list[tuple[int, int]]:
    return [(match.row, match.col) for match in matches]


def score_words(left: Sequence[str], right: Sequence[str]):  # type: ignore[no-untyped-def]  # noqa: ANN201
    return lambda i, j: None if left[i] == "x" or right[j] == "x" else 4.0 if left[i] == right[j] else -4.0


@pytest.mark.parametrize(
    ("left", "right", "pairs"),
    [
        ("", "", []),
        ("abc", "", []),
        ("abc", "abc", [(0, 0), (1, 1), (2, 2)]),
        ("abcd", "abd", [(0, 0), (1, 1), (3, 2)]),
        ("ab", "ba", []),  # 엇갈린 둘은 어느 쪽이 맞는지 모른다
        ("axb", "axb", [(0, 0), (2, 2)]),  # 짝일 수 없는 둘
        ("aab", "ab", [(2, 1)]),  # 같은 a 둘 — 어느 것인지 모른다
    ],
)
def test_align_keeps_only_pairs_it_is_sure_of(left: str, right: str, pairs: list[tuple[int, int]]) -> None:
    assert list_places(align(len(left), len(right), score_words(left, right))) == pairs


def test_a_match_with_a_rival_is_less_sure() -> None:
    """바로 옆에 거의 그만큼 닮은 줄이 있으면 짝으로 받아도 확실하지 않다 — 그 조항을 확인하게 하는 근거다."""
    [alone] = align(1, 1, lambda i, j: 2.5)
    [rival] = align(1, 2, lambda i, j: (1.0, 2.5)[j])

    assert ((alone.row, alone.col), (rival.row, rival.col)) == ((0, 0), (0, 1))
    assert rival.chance < SURE_POSTERIOR < alone.chance


def test_align_goes_through_a_segment_longer_than_its_window() -> None:
    left = [str(number) for number in range(WINDOW * 3)]
    right = [text for text in left if int(text) % 7]

    pairs = align(len(left), len(right), score_words(left, right))

    assert list_places(pairs) == [(int(text), index) for index, text in enumerate(right)]


def test_a_line_missing_near_the_end_of_a_window_does_not_shift_the_pairs_after_it() -> None:
    """창 끝에서는 뒤가 보이지 않아 어긋난 채로도 그럴듯하다 — 그 짝은 다음 창에서 다시 봐야 한다."""
    left = list(range(WINDOW * 2))
    right = [number for number in left if not WINDOW - 6 <= number < WINDOW - 3]

    pairs = align(len(left), len(right), lambda i, j: 4.0 if left[i] == right[j] else 1.0)

    assert [(left[i], right[j]) for i, j in list_places(pairs)] == [(number, number) for number in right]


# --- 견딤 ---

SET_DOCS = ("1_band_step_ko_then_en", "showcase_tobe_sop", "tobe_wi", "wi_chapter_letters")
NOISE_DOCS = (*SET_DOCS, "2_auto_number_interleaved", "3_ko_en_two_columns", "showcase_equipment", "blockwise")
NOISE = {"lines": {}, "clauses": {"by_clause": True}, "renumbered": {"by_clause": True, "renumbers": True}}


@pytest.mark.parametrize(("name", "how"), [(name, how) for how in NOISE for name in (SET_DOCS if how == "renumbered" else NOISE_DOCS)])
def test_pairs_survive_missing_translations(name: str, how: str) -> None:
    """다 옮긴 문서에서 다섯에 하나를 언어마다 따로 빼도 남은 참 짝을 거의 찾고, 틀린 짝은 드물며, 틀린 짝이 난 조항은 거의 모두 알린다.

    한 줄기에 섞인 문서는 조항 번호가 두 언어에 하나라, 번호가 언어마다 밀리는 것(renumbered)은 세트 둘에만 있다.
    """
    data = build_shapes()[SHAPES[name]] if name in SHAPES else build_case(CASES[name]) if name in CASES else build_doc(name)

    counts = measure_pairs(data, 0.2, seeds=20, **NOISE[how])

    assert counts["total"] > 100
    assert counts["right"] >= 0.93 * counts["total"], dict(counts)
    assert counts["wrong"] <= 0.10 * counts["total"], dict(counts)
    assert counts["silent"] <= {"lines": 0.015, "clauses": 0.0, "renumbered": 0.005}[how] * counts["total"], dict(counts)


def test_each_language_reads_well_alone() -> None:
    """번역이 빠져도 원문 하나하나는 온전하다 — 짝이 비면 다른 쪽에만 있을 뿐이다."""
    draft = convert_doc("sets_ko_en_missing")

    assert [line for line in read_body(draft, "ko").splitlines() if line.startswith("#")] == ["# 목적", "# 절차", "## 준비", "## 청소", "## 칭량", "# 기록"]
    assert [line for line in read_body(draft, "en").splitlines() if line.startswith("#")] == ["# Purpose", "# Procedure", "## Preparation", "## Weighing", "# Records", "# Attachments"]
