"""한 줄 · 한 칸에 든 두 언어 — 번역이 확실한 꼴만 가르고, 이름 · 단위가 낀 한국어 줄은 그대로 둔다(D58)."""

import pytest

from app.word.bilingual import split_line, split_table
from app.word.blocks import CellText, TableText
from app.word.text import Piece, make_pieces, read_plain

SURE, GUESS = True, False


@pytest.mark.parametrize(
    ("text", "ko", "en", "is_sure"),
    [
        ("목적 (Purpose)", "목적", "Purpose", SURE),
        ("Purpose (목적)", "목적", "Purpose", SURE),
        ("정의 Definitions", "정의", "Definitions", SURE),  # "정의"의 "의"는 조사가 아니다
        ("적용 범위 (Scope) / Scope", "적용 범위 (Scope)", "Scope", SURE),
        ("QA 검토자 / QA reviewer", "QA 검토자", "QA reviewer", SURE),
        ("적합 / 부적합 / Pass / Fail", "적합 / 부적합", "Pass / Fail", SURE),
        ("그림 1. 로터 위치 (Figure 1. Rotor position)", "그림 1. 로터 위치", "Figure 1. Rotor position", SURE),
        ("매일 2회 점검한다. / Check twice a day.", "매일 2회 점검한다.", "Check twice a day.", SURE),
        ("전원을 켠다. (Switch on the power.)", "전원을 켠다.", "Switch on the power.", SURE),
        ("SOP-QA-0004 기록 관리 / Record management", "SOP-QA-0004 기록 관리", "SOP-QA-0004 Record management", SURE),  # 하나뿐인 문서 번호는 두 언어가 함께 쓴다
        ("SOP-QA-0004 기록 관리 / SOP-QA-0004 Record management", "SOP-QA-0004 기록 관리", "SOP-QA-0004 Record management", SURE),
        ("필터를 끼운다. (Pall Kleenpak) Install the filter. (Pall Kleenpak)", "필터를 끼운다. (Pall Kleenpak)", "Install the filter. (Pall Kleenpak)", SURE),
        ("탱크를 비운다. 밸브를 닫는다. Drain the tank. Close the valve.", "탱크를 비운다. 밸브를 닫는다.", "Drain the tank. Close the valve.", SURE),
        ("탱크를 비운다. Drain the tank. 밸브를 닫는다. Close the valve.", "탱크를 비운다. 밸브를 닫는다.", "Drain the tank. Close the valve.", SURE),
        ("로터 Rotor", "로터", "Rotor", GUESS),
        ("Rotor 로터", "로터", "Rotor", GUESS),
        ("시료 5 mL Sample 5 mL", "시료 5 mL", "Sample 5 mL", GUESS),
        ("표시가 0인 상태 The display shows 0", "표시가 0인 상태", "The display shows 0", GUESS),
        ("결과 Results", "결과", "Results", GUESS),
        ("시스템 담당자의 책임은, The subject matter expert shall:", "시스템 담당자의 책임은,", "The subject matter expert shall:", GUESS),
        # 국문에 딸린 이름은 영문에도 있다 — 이름 속이나 괄호 · 따옴표 안에서 자르지 않는다
        ("시료 A, B Sample A, B", "시료 A, B", "Sample A, B", GUESS),
        ("시료 보관 (Cold Room) Sample storage (Cold Room)", "시료 보관 (Cold Room)", "Sample storage (Cold Room)", GUESS),
        ('상태 표시 "Run Mode" Status display "Run Mode"', '상태 표시 "Run Mode"', 'Status display "Run Mode"', GUESS),
    ],
)
def test_a_line_in_two_languages_is_split(text: str, ko: str, en: str, is_sure: bool) -> None:
    found = split_line(make_pieces(text))

    assert found is not None
    assert (read_plain(found.ko), read_plain(found.en), found.is_sure) == (ko, en, is_sure)


@pytest.mark.parametrize(
    ("text", "en"),
    [("세척제 (Ethanol)", "Ethanol"), ("용기 (Stainless)", "Stainless"), ("탱크 세척 (Buffer Tank)", "Buffer Tank")],
)
def test_what_stands_in_brackets_may_be_a_name_and_stays_in_the_korean_line(text: str, en: str) -> None:
    """괄호 속이 번역인지 이름인지 꼴로는 모른다 — 떼면 그 이름이 영문에만 남고, 뒤의 어느 검사도 그것을 모른다."""
    found = split_line(make_pieces(text))

    assert found is not None
    assert (read_plain(found.ko), read_plain(found.en), found.is_sure, found.keeps_all) == (text, en, GUESS, True)


@pytest.mark.parametrize(
    "text",
    [
        "START 단추를 누른다.", "Instrument X의 전원을 끈다.", "Plant A 기록지에 적는다.", "작업(Operation)을 시작한다", "사용 설명서(User Manual)를 본다.",  # 문장 속의 이름
        "표준 작업 절차서 (SOP)", "고성능 필터 (HEPA)", "세척제 (Ethanol 70 %)", "사용 장비: Instrument X", "제조사의 User Manual", "노즐을 점검한다 (daily)",  # 약어 · 값 · 이름표
        "로터를 끼운다 (Fixed angle)", "노즐을 세척한다 (Purified water)", '화면에 뜨는 글: "Process Complete" Message on the screen: "Process Complete"',  # 문장 뒤의 이름
        "모든 시약의 유효 기간과 보관 조건 확인 (daily)",  # 길이가 너무 다르다
        "24시간/day", "압력 0.5 bar", "mg/L 이하", "그림 1. Rotor", "그림 1. 로터 (Figure 2. Rotor)", "적합/부적합", "Form: FRM-QA-0001 (기록지)", "Appendix 1. 점검표",  # 단위 · 번호
        "Contact 홍길동 for help.", "화면에 글이 뜬다. Press START to begin. 단추를 누른다.",  # 한쪽이 다른 쪽의 번역이 아니다
        "국문만 있는 줄이다.", "English only.", "", "12.5",
    ],
)
def test_a_name_or_a_unit_is_not_a_translation(text: str) -> None:
    assert split_line(make_pieces(text)) is None


def test_formats_stay_with_their_words_and_a_leading_icon_goes_to_both() -> None:
    found = split_line([Piece("icon", key="safety"), Piece("text", " "), Piece("text", "전원", bold=True), Piece("text", "을 끈다. / "), Piece("text", "Switch off", bold=True), Piece("text", " the power.")])

    assert found is not None
    assert found.ko == [Piece("icon", key="safety"), Piece("text", " "), Piece("text", "전원", bold=True), Piece("text", "을 끈다.")]
    assert found.en == [Piece("icon", key="safety"), Piece("text", " "), Piece("text", "Switch off", bold=True), Piece("text", " the power.")]


ICON = Piece("icon", key="safety")


@pytest.mark.parametrize(
    ("pieces", "ko", "en"),
    [
        ([Piece("text", "전원을 끈다. / Switch off the power. "), ICON], "전원을 끈다. ▲", "Switch off the power. ▲"),  # 줄 끝 — 어느 쪽 글의 것도 아니다
        ([Piece("text", "안전 (Safety) "), ICON], "안전 ▲", "Safety ▲"),
        ([Piece("text", "전원을 끈다. "), ICON, Piece("text", " Switch off the power.")], "전원을 끈다. ▲", "▲ Switch off the power."),
        ([Piece("text", "전원 "), ICON, Piece("text", "을 끈다. / Switch off the power.")], "전원 ▲을 끈다.", "Switch off the power."),  # 국문 글 속의 것
        ([Piece("text", "전원을 끈다. / Switch "), ICON, Piece("text", " off the power.")], "전원을 끈다.", "Switch ▲ off the power."),
    ],
    ids=["end", "after_bracket", "between", "inside_korean", "inside_english"],
)
def test_an_icon_that_belongs_to_neither_text_goes_to_both(pieces: list[Piece], ko: str, en: str) -> None:
    found = split_line(pieces)

    assert found is not None
    assert ["".join("▲" if piece.kind == "icon" else piece.text for piece in side) for side in (found.ko, found.en)] == [ko, en]


def grid_of(*rows: tuple[str, ...]) -> TableText:
    return TableText(tuple(tuple(CellText(tuple(tuple(make_pieces(line)) for line in text.split("\n"))) for text in row) for row in rows), 1, False)


def read_cells(table: TableText) -> list[list[str]]:
    return [["\n".join(map(read_plain, cell.lines)) for cell in row] for row in table.rows]


@pytest.mark.parametrize(
    ("rows", "ko", "en", "is_sure"),
    [
        (
            (("부위 Part", "방법\nMethod", "시간 Time"), ("로터 Rotor", "닦는다.\nWipe it.", "10 min")),
            [["부위", "방법\nMethod", "시간"], ["로터", "닦는다.\nWipe it.", "10 min"]], [["Part", "Method", "Time"], ["Rotor", "Wipe it.", "10 min"]], GUESS,
        ),
        (
            (("부위 / Part", "방법 / Method"), ("로터 / Rotor", "로터를 천으로 닦는다.\nWipe the rotor with a cloth.")),
            [["부위", "방법"], ["로터", "로터를 천으로 닦는다."]], [["Part", "Method"], ["Rotor", "Wipe the rotor with a cloth."]], SURE,
        ),
        (  # 아래 줄의 짧은 영문은 값일 수 있고("제조사" 아래의 "Eppendorf"), "Filter 교체"는 차례가 반대인 국문이다 — 국문 칸을 그대로 둔다
            (("항목 / Item", "내용 / Description"), ("이름 / Name", "제조사\nEppendorf"), ("작업 / Work", "Filter 교체")),
            [["항목", "내용"], ["이름", "제조사\nEppendorf"], ["작업", "Filter 교체"]], [["Item", "Description"], ["Name", "Eppendorf"], ["Work", "Filter 교체"]], GUESS,
        ),
    ],
    ids=["joined", "separated", "values"],
)
def test_a_table_with_both_languages_in_each_cell_becomes_two_of_the_same_shape(rows: tuple[tuple[str, ...], ...], ko: list[list[str]], en: list[list[str]], is_sure: bool) -> None:
    halves = split_table(grid_of(*rows))

    assert halves is not None
    assert (read_cells(halves[0]), read_cells(halves[1]), halves[2]) == (ko, en, is_sure)


@pytest.mark.parametrize(
    "rows",
    [
        (("항목", "값"), ("제조사", "Maker X")),  # 한 언어 표의 영어 이름
        (("제조사\nEppendorf", "5702R"),),  # 이름표와 그 아래 줄의 값
        (("제조사 Maker X", "모델 Model Y"), ("압력", "0.5 bar")),  # 이름인지 번역인지 모르는 칸 둘
        (("부위 Part", "방법"), ("로터 Rotor", "닦는다."), ("챔버 Chamber", "말린다."), ("뚜껑", "연다.")),  # 한글 칸의 절반만 두 언어
        (("시약", "농도"), ("에탄올 (Ethanol)", "70 %"), ("용매 (Methanol)", "10 %"), ("세제 (Alconox)", "1 %"), ("산 (Nitric)", "5 %")),  # 괄호 속 이름은 한 언어 표에도 흔하다
    ],
)
def test_a_table_is_kept_whole_when_most_cells_are_in_one_language(rows: tuple[tuple[str, ...], ...]) -> None:
    assert split_table(grid_of(*rows)) is None
