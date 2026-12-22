"""보고 없이 사라지거나 바뀌던 것들 — W2 검토가 재현한 꼴(2026-12-23). 글 · 수 · 부호 · 그림 · 각주 · 줄과 열의 짝은 그대로 있거나, 아니면 꼭 볼 것에 있어야 한다."""

import hashlib
import itertools
from dataclasses import replace

import pytest

from app.word import convert as convert_module
from app.word.draft import ImportDraft
from app.word.tables import build_grid, classify_table
from tests.word import docx_factory as f
from tests.word.converting import convert_body, list_codes, list_issues, list_shown, read_body
from tests.word.helpers import iter_tables
from tests.word.helpers import read_body as read_tree
from tests.word.shapes import ALPHA, BULLET, CLAUSE, MEDIA, PAREN, bl, cell, cl, icon, lists, order_nums, para, row, sup, table

PHOTO = f.make_drawing_run("photo1.png")
STRIKE = "<w:strike/>"
SAFETY, KEY = (f":icon[w-{hashlib.sha256(MEDIA[name]).hexdigest()[:12]}]" for name in ("icon_safety.png", "icon_key.png"))
SHOWN_PHOTO = f"![](asset:a-{hashlib.sha256(MEDIA['photo1.png']).hexdigest()[:8]})"
NOTE = '<w:r><w:footnoteReference w:id="1"/></w:r>'
STEPS = f.p("7. 절차", "Heading1") + f.p("7.1 세척", "Heading2")
WI = {"headers": [f.p("Work Instruction")]}


def h1(text: str) -> str:
    return f.p(text, "Heading1")


def h2(text: str) -> str:
    return f.p(text, "Heading2")


def lines(*texts: str) -> str:
    return "".join(map(f.p, texts))


def convert(xml: str, **options: object) -> ImportDraft:
    draft = convert_body(xml, **options)
    assert list_issues(draft) == []
    assert "text_lost" not in list_codes(draft)
    return draft


def body_of(xml: str, **options: object) -> list[str]:
    return read_body(convert(xml, **options)).split("\n\n")


def musts(draft: ImportDraft) -> list[tuple[str, str]]:
    return [(item.code, item.text) for item in draft.report if item.level == "must"]


def struck(text: str) -> str:
    return f.run(text, STRIKE)


# --- 1. N.0인 수 ---


VALUES = [
    "5.0 mL를 취한다.", "25.0 ℃에서 보관한다.", "7.0 이상이어야 한다.", "1.0 g을 달아 녹인다.", "1.0 M NaOH 용액", "2.0 L 비커에 담는다.", "10.0 mL 메스플라스크", "3.0 N HCl", "30.0분간 방치한다.",
    "5.0 %로 희석한다.", "10.0(±0.5) mm", "5.0N 나사", "4.0V", "7.0에 맞춘다.", "3.0 (w/v)% 용액", "2.0–8.0 °C에서 보관한다.", "2.5 mL를 더 넣는다.",
]


@pytest.mark.parametrize("value", VALUES)
def test_a_decimal_that_starts_a_line_is_never_a_list_number_or_a_chapter(value: str) -> None:
    draft = convert(h1("1. 시약") + f.p("아래와 같이 만든다.") + f.p(value) + h1("2. 절차") + f.p("섞는다."))

    assert list_shown(draft.sources[0].text) == ["1 시약", "아래와 같이 만든다.", value, "2 절차", "섞는다."]


def test_a_decimal_kept_as_text_is_on_the_list_to_check() -> None:
    draft = convert(h1("1. 시약") + lines("5.0 mL를 취한다.", "7.0 이상이어야 한다."))

    assert musts(draft) == [("value_not_clause", "5.0 mL를 취한다."), ("value_not_clause", "7.0 이상이어야 한다.")]


def test_chapters_written_as_one_point_zero_are_still_chapters() -> None:
    body = body_of(lines("1.0 목적", "정한다.", "2.0 범위", "쓴다.", "3.0 절차", "3.1 준비", "5.0 mL를 취한다.", "4.0 기록", "적는다."))

    assert body == ["# 1 목적", "정한다.", "# 2 범위", "쓴다.", "# 3 절차", "## 3.1 준비", "5.0 mL를 취한다.", "# 4 기록", "적는다."]


def test_auto_numbers_like_one_point_zero_are_chapters() -> None:
    numbering = f.make_list(20, [("decimal", "%1.0"), ("decimal", "%1.%2")], [21])

    body = body_of(
        f.numbered("Purpose", 21) + f.p("Defines it.") + f.numbered("Procedure", 21) + f.numbered("Preparation", 21, 1) + f.p("Wear gloves.") + f.numbered("Records", 21) + f.p("Write."),
        numbering=numbering,
    )

    assert body == ["# 1 Purpose", "Defines it.", "# 2 Procedure", "## 2.1 Preparation", "Wear gloves.", "# 3 Records", "Write."]


# --- 2. 보통 값 표 ---


@pytest.mark.parametrize(
    "rows",
    [
        [("항목", "기준"), ("온도", "2 ~ 8 °C"), ("압력", "0.5 ~ 1.0 bar"), ("시간", "30 ± 5 min"), ("유량", "100 ± 10 L/min")],
        [("전원", "AC 220 V, 60 Hz"), ("재질", "SUS 316L (Ra 0.4 um)"), ("용량", "300 L (max. 350 L)")],
        [("상한", "8.0 °C (경보 없음)"), ("하한", "2.0 °C or less"), ("차압", "12.5 Pa or more"), ("풍속", "0.45 ± 0.09 m/s")],
        [("성상", "Clear and colorless liquid"), ("함량", "95.0 - 105.0 % of label claim"), ("수분", "Not more than 5.0 %")],
        [("무균 공정", "Process that keeps the product sterile"), ("교차 오염", "Contamination from another product"), ("청정 구역", "Room with controlled particle count")],
        [("Good Manufacturing Practice (GMP)", "의약품 제조 및 품질관리 기준"), ("Out of Specification (OOS)", "시험 결과가 규격을 벗어난 것"), ("Corrective and Preventive Action", "시정 및 예방 조치")],
        [("국문", "영문"), ("무균", "Aseptic"), ("세척", "Cleaning")],
    ],
    ids=["conditions", "equipment", "limits", "specification", "definitions", "terms", "glossary"],
)
def test_a_table_of_names_and_values_stays_a_table(rows: list[tuple[str, str]]) -> None:
    draft = convert(h1("5. 조건") + table(2, *(row(*pair) for pair in rows)))

    assert dict(draft.counts)["table.data"] == 1
    assert list_shown(draft.sources[0].text)[1:] == [text for pair in rows for text in pair]


def test_opening_a_two_language_table_is_on_the_list_to_check() -> None:
    rows = [("시료를 저울에 올린다.", "Place the sample on the balance."), ("표시된 값을 적는다.", "Write the displayed value down."), ("문을 닫는다.", "Close the front door.")]

    draft = convert(h1("5. 절차") + table(2, *(row(*pair) for pair in rows)))

    assert "lang_columns_opened" in [code for code, _ in musts(draft)]


# --- 3. 자동 번호 ---


def auto(number: int, level: int = 0) -> str:
    return cell(f.numbered("", number, level))


NUMBERS = order_nums(
    lists() + f.make_list(40, [("decimal", "그림 %1.")], [41]) + f.make_list(50, [("decimal", "%1")], [51]) + f.make_list(60, [("upperLetter", "%1")], [61])
    + f.make_list(70, [("bullet", "•")], [71]) + f.make_list(80, [("decimal", "%1)")], [81])
)


@pytest.mark.parametrize(("list_id", "shown"), [(51, ["1", "2", "3"]), (PAREN, ["1)", "2)", "3)"]), (CLAUSE, ["1.", "2.", "3."])])
def test_a_column_numbered_by_word_keeps_its_numbers(list_id: int, shown: list[str]) -> None:
    draft = convert(h1("1. 점검") + table(3, row("No.", "점검 항목", "기준"), *(row(auto(list_id), name, "없음") for name in ("압력", "온도", "누설"))), numbering=NUMBERS)

    assert list_shown(draft.sources[0].text)[4::3] == shown


def test_numbers_of_an_opened_table_become_a_numbered_list() -> None:
    nested = table(2, row("탱크", "용량"), row("A", "3 L"))

    body = read_body(convert(h1("7. 절차") + table(2, row("순서", "내용"), row(auto(51), "밸브를 연다."), row(auto(51), cell(f.p("아래 값") + nested))), numbering=NUMBERS))

    assert body == "# 7 절차\n\n1. 밸브를 연다.\n2. 아래 값\n\n   | 탱크 | 용량 |\n   | ---- | ---- |\n   | A    | 3 L  |"


def test_letters_of_a_work_instruction_may_come_from_word() -> None:
    steps = (row(auto(61), "수평을 맞춘다."), row(auto(61), "문을 닫는다."))

    assert body_of(table(2, row(cell("Chapter 1. 준비", span=2)), *steps), numbering=NUMBERS, **WI) == ["# 1 준비", "1. 수평을 맞춘다.\n2. 문을 닫는다."]


def test_a_letter_beside_one_bullet_or_drawn_in_a_shape_loses_nothing() -> None:
    chapter = row(cell("Chapter 1. 준비", span=2))
    shape = cell(para(f.make_canvas_run(f.make_flow_shape_xml("rect", (0, 0, 100000, 100000), "B"))))

    assert body_of(table(2, chapter, row("A", cell(bl("연다."))), row("B", "닫는다.")), **WI) == ["# 1 준비", "1. 연다.\n2. 닫는다."]
    assert body_of(table(2, chapter, row("A", "연다."), row(shape, "닫는다.")), **WI) == ["# 1 준비", "1. 연다.", "〔도형: B〕", "닫는다."]


def test_captions_numbered_by_word_keep_their_number() -> None:
    body = body_of(h1("1. 밸브") + para(PHOTO) + f.numbered("배출 밸브", 41, 0, "Caption") + f.p("그림 1의 밸브를 연다."), numbering=NUMBERS)

    assert body == ["# 1 밸브", SHOWN_PHOTO.replace("[]", "[그림 1. 배출 밸브]"), "그림 1의 밸브를 연다."]


def test_a_picture_with_a_letter_keeps_the_letter() -> None:
    picture = f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{ALPHA}"/></w:numPr></w:pPr>{PHOTO}</w:p>'

    assert body_of(h1("1. 순서") + f.numbered("전원을 켠다.", ALPHA) + picture + f.numbered("끈다.", ALPHA)) == ["# 1 순서", "a. 전원을 켠다.", "b.", SHOWN_PHOTO, "c. 끈다."]


def test_a_number_with_nothing_after_it_is_still_there() -> None:
    assert body_of(h1("1. 순서") + f.numbered("켠다.", PAREN) + f.numbered("", PAREN) + f.numbered("끈다.", PAREN)) == ["# 1 순서", "1. 켠다.\n2. —\n3. 끈다."]


# --- 4. 그림 · 아이콘 · 각주 ---


def test_a_table_of_icons_is_not_an_empty_table() -> None:
    draft = convert(h1("1. 안전") + table(2, row(cell(para(icon("icon_safety.png"))), cell(para(icon("icon_key.png"))))) + f.p("위 보호구를 쓴다."))

    assert f"| {SAFETY} | {KEY} |" in read_body(draft)
    assert [item.count for item in draft.icons] == [1, 1]


@pytest.mark.parametrize(
    ("xml", "options", "expected"),
    [
        (STEPS + table(2, row(cell(para("7.1.1", icon("icon_safety.png"))), "밸브를 연다."), row("7.1.2", "끈다.")), {}, [f"### 7.1.1 {SAFETY}밸브를 연다.", "### 7.1.2 끈다."]),
        (STEPS + table(2, row(cell(f.p("7.1.1") + para(icon("icon_key.png"))), "밸브를 닫는다."), row("7.1.2", "끈다.")), {}, ["### 7.1.1 밸브를 닫는다.", KEY, "### 7.1.2 끈다."]),
        (table(2, row(cell("Chapter 1. 준비", span=2)), row(cell(para("A", icon("icon_safety.png"))), "산을 넣는다."), row("B", "닫는다.")), WI, [f"1. {SAFETY}산을 넣는다.\n2. 닫는다."]),
        (table(2, row(cell("Chapter 1. 준비", span=2)), row(cell(f.p("A") + para(PHOTO)), "산을 넣는다."), row("B", "닫는다.")), WI, ["1. 산을 넣는다.", f"   {SHOWN_PHOTO}", "2. 닫는다."]),
        (h1("5. 절차") + table(3, row("5.1", cell(para(icon("icon_safety.png"))), "산 취급")), {}, [f"## 5.1 {SAFETY}산 취급"]),
        (STEPS + table(2, row(cell(para(icon("icon_safety.png"), "단계")), "내용"), row("7.1.1 준비", "연다.")), {}, [f"{SAFETY}**단계**", "내용", "### 7.1.1 준비", "연다."]),
        (para(icon("icon_safety.png"), "SOP-QA-0101 저울 사용") + h1("1. 목적"), {}, [f"{SAFETY}SOP-QA-0101 저울 사용", "# 1 목적"]),
    ],
    ids=["step number", "below the step number", "letter", "picture by the letter", "band", "head row", "title line"],
)
def test_pictures_beside_a_number_or_a_name_are_not_dropped_with_it(xml: str, options: dict[str, object], expected: list[str]) -> None:
    assert body_of(xml, **options)[-len(expected) :] == expected


def test_a_table_with_only_a_chart_is_not_an_empty_table() -> None:
    chart = "<w:p><w:r><w:pict><v:rect/></w:pict></w:r></w:p>"

    draft = convert(h1("1. 결과") + table(1, row(cell(chart))) + f.p("뒤"))

    assert read_body(draft).split("\n\n") == ["# 1 결과", "〔그림을 넣으세요〕", "뒤"]
    assert [code for code, _ in musts(draft)] == ["graphic_lost"]


@pytest.mark.parametrize(
    ("xml", "expected"),
    [
        (STEPS + table(2, row("단계", cell(para("내용", NOTE))), row("7.1.1 준비", "연다.")), ["**단계**", "내용 (0.5 bar 이하)", "### 7.1.1 준비", "연다."]),
        (h1("5. 절차") + table(3, row(cell(para("5.1", NOTE)), "", "산 취급")), ["## 5.1 (0.5 bar 이하) 산 취급"]),
        (h1("5. 절차") + para(NOTE, "시료를 넣는다."), ["(0.5 bar 이하) 시료를 넣는다."]),
    ],
    ids=["head row", "band number", "start of a line"],
)
def test_footnotes_marked_in_dropped_places_are_kept(xml: str, expected: list[str]) -> None:
    assert body_of(xml, footnotes=[f.p("0.5 bar 이하")])[-len(expected) :] == expected


def test_a_table_inside_a_footnote_is_written_out() -> None:
    draft = convert(h1("1. 결과") + para("본문", NOTE, "."), footnotes=[f.p("각주 글") + table(2, row("압력", "5 bar"))])

    assert read_body(draft).split("\n\n")[1] == "본문 (각주 글 압력 | 5 bar)."
    assert [code for code, _ in musts(draft)] == ["table_reshaped"]


def test_objects_lost_on_the_way_are_counted_and_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """블록이 그림이나 각주를 떨어뜨려도 마지막 대조가 안다 — 나무에 있는 수와 원문에 있는 수를 견준다."""
    build = convert_module.build_blocks

    def drop_some(*args: object, **options: object) -> object:
        body = build(*args, **options)  # type: ignore[arg-type]
        body.blocks[:] = [block for block in body.blocks if block.kind != "figure" and not block.inserted]
        return body

    monkeypatch.setattr(convert_module, "build_blocks", drop_some)
    draft = convert_body(f.p("앞") + para(PHOTO) + para(PHOTO) + para("본문", NOTE), footnotes=[f.p("각주 글")])

    assert ("image_lost", 2) in [(item.code, item.count) for item in draft.report]
    assert {"본문", "각주 글"} <= {item.text for item in draft.report if item.code == "text_lost"}


# --- 5. 본문의 "첨부 1 …" ---


def test_an_attachment_line_inside_a_section_does_not_end_the_body() -> None:
    body = body_of(h1("5. 절차") + h2("5.1 준비") + f.p("Attachment 1 세척 기록지") + h2("5.2 세척") + f.p("닦는다.") + h1("6. 기록") + f.p("적는다."))

    assert body == ["# 5 절차", "## 5.1 준비", "Attachment 1 세척 기록지", "## 5.2 세척", "닦는다.", "# 6 기록", "적는다."]


def test_a_list_of_attachments_is_not_a_row_of_chapters() -> None:
    body = body_of(lines("1. 목적", "정한다.", "2. 첨부", "첨부 1. 세척 기록지", "첨부 2. 점검표", "3. 개정 이력", "아래와 같다.", "4. 관련 문서", "SOP-QA-0002"))

    assert body == ["# 1 목적", "정한다.", "# 2 첨부", "첨부 1. 세척 기록지", "첨부 2. 점검표", "# 3 개정 이력", "아래와 같다.", "# 4 관련 문서", "SOP-QA-0002"]


def test_an_attachment_line_inside_a_step_does_not_close_the_steps_after_it() -> None:
    band = f.make_band_table
    steps = table(2, row("단위 업무", "세부 업무 내용"), row("5.1.1 확인", cell(f.p("첨부 1 세척 기록지") + bl("본다."))), row("5.1.2 설치", bl("끼운다.")))

    body = body_of(band("5", "절차") + band("5.1", "준비") + steps + band("5.2", "배출") + band("6", "기록"))

    assert body == ["# 5 절차", "## 5.1 준비", "### 5.1.1 확인", "첨부 1 세척 기록지", "- 본다.", "### 5.1.2 설치", "- 끼운다.", "## 5.2 배출", "# 6 기록"]


def test_a_row_named_attachment_is_a_name() -> None:
    nested = table(2, row("탱크", "용량"), row("A", "3 L"))

    body = body_of(STEPS + table(2, row("구분", "내용"), row("작업", cell(f.p("아래 탱크") + nested)), row("첨부", "세척 기록지")) + h2("7.2 건조") + f.p("말린다."))

    assert body[-4:] == ["**첨부**", "세척 기록지", "## 7.2 건조", "말린다."]


def test_a_real_appendix_keeps_its_own_numbers_out_of_the_body() -> None:
    body = body_of(lines("1. 목적", "정한다.", "2. 절차", "섞는다.", "부록 1 점검표", "아래를 본다.", "1. 수평", "2. 라벨", "3. 전원"))

    assert body == ["# 1 목적", "정한다.", "# 2 절차", "섞는다.", "# 부록 1 점검표", "아래를 본다.", "1. 수평\n2. 라벨\n3. 전원"]


def test_a_number_that_goes_on_both_in_the_appendix_and_in_the_body_is_reported() -> None:
    draft = convert(lines("1. 목적", "정한다.", "2. 절차", "섞는다.", "부록 1 점검표", "아래를 본다.", "1. 수평", "설명", "2. 라벨", "설명", "3. 전원", "설명"))

    assert read_body(draft).split("\n\n")[4] == "# 부록 1 점검표"
    assert musts(draft) == [("chapter_unsure", "3. 전원")]


def test_a_styled_number_left_as_text_inside_an_appendix_is_reported() -> None:
    draft = convert(h1("1. 목적") + h1("부록 1 점검표") + f.p("아래를 본다.") + h2("1.1 수평"))

    assert ("clause_out_of_order", "1.1") in musts(draft)


# --- 6. 장 안의 목록이 장 번호에서 끝날 때 ---


CHAPTERS = ["목적", "적용 범위", "세척 순서", "세척액 관리", "세척 기록 관리", "문서 보관 방법", "부적합 처리"]


@pytest.mark.parametrize("is_auto", [True, False], ids=["auto", "typed"])
@pytest.mark.parametrize("has_gap", [True, False], ids=["with text between", "tight"])
@pytest.mark.parametrize("at", [2, 3, 4, 5])
def test_a_list_as_long_as_its_chapter_number_does_not_swallow_the_chapters_after_it(at: int, has_gap: bool, is_auto: bool) -> None:
    numbering = order_nums(f.make_list(20, [("decimal", "%1.")], [21]) + f.make_list(30, [("decimal", "%1.")], [31]))
    for count in (at - 1, at, at + 1):
        parts = []
        for number, name in enumerate(CHAPTERS, start=1):
            parts += [f.numbered(name, 21) if is_auto else f.p(f"{number}. {name}"), f.p("본문이 있다.")]
            for step in range(1, count + 1) if number == at else ():
                parts += [f.numbered(f"작업 {step}", 31) if is_auto else f.p(f"{step}. 작업 {step}"), *([f.p("설명이 붙는다.")] if has_gap else [])]

        heads = [line for line in read_body(convert("".join(parts), numbering=numbering)).split("\n") if line.startswith("#")]

        assert heads == [f"# {number} {name}" for number, name in enumerate(CHAPTERS, start=1)], count


def test_a_number_that_could_open_the_next_chapter_is_reported_when_it_stays_a_list() -> None:
    draft = convert(lines("1. 목적", "정한다.", "2. 준비물", "아래를 챙긴다.", "1. 보안경", "2. 장갑", "3. 안전화"))

    assert read_body(draft).split("\n\n")[-1] == "1. 보안경\n2. 장갑\n3. 안전화"
    assert musts(draft) == [("chapter_unsure", "3. 안전화")]


def test_chapters_whose_titles_are_sentences_follow_the_chapter_before_them() -> None:
    body = body_of(lines("1. 목적", "정한다.", "2. 작업자는 보호구를 착용한다.", "장갑 등.", "3. 세척한다.", "닦는다."))

    assert body == ["# 1 목적", "정한다.", "# 2 작업자는 보호구를 착용한다.", "장갑 등.", "# 3 세척한다.", "닦는다."]


# --- 7. 푸는 표의 줄 · 열 ---


@pytest.mark.parametrize(
    ("rows", "shown"),
    [
        (
            [row("단계", "온도(°C)", "압력(bar)", "사진", header=True), row("7.1.1", "80", "2", cell(para(PHOTO))), row("7.1.2", "121", "1.5", cell(para(PHOTO)))],
            ["단계", "온도(°C)", "압력(bar)", "사진", "7.1.1", "80", "2", "", "7.1.2", "121", "1.5", ""],
        ),
        (
            [row("단계", "내용", "기준"), row(cell("7.1.1 세척", vm="r"), "닦는다.", "얼룩 없음"), row(cell("", vm="c"), "헹군다.", "거품 없음")],
            ["단계", "내용", "기준", "7.1.1 세척", "닦는다.", "얼룩 없음", "헹군다.", "거품 없음"],
        ),
        (
            [row("단위 업무", "세부 업무 내용"), row("7.1.1 세척", cell("70 % 에탄올을 쓴다.", vm="r")), row("7.1.2 건조", cell("", vm="c"))],
            ["단위 업무", "세부 업무 내용", "7.1.1 세척", "70 % 에탄올을 쓴다.", "7.1.2 건조"],
        ),
        (
            [row("조항", "변경 전", "변경 후"), row(cell("제2장 절차", span=3)), row("2.1", "5분", "10분"), row("2.2", "3회", "5회")],
            ["조항", "변경 전", "변경 후", "제2장 절차", "2.1", "5분", "10분", "2.2", "3회", "5회"],
        ),
        ([row("변경 전", "변경 후"), row("7.1 세척 5분", "7.1 세척 10분"), row("7.2 헹굼 3회", "7.2 헹굼 5회")], ["변경 전", "변경 후", "7.1 세척 5분", "7.1 세척 10분", "7.2 헹굼 3회", "7.2 헹굼 5회"]),
        ([row("절 번호", "변경 내용"), row("7.2", "문구 수정"), row("7.3", "표 추가")], ["절 번호", "변경 내용", "7.2", "문구 수정", "7.3", "표 추가"]),
        ([row("개정", "Change"), row("7.2", "New document"), row("7.3", "Typo corrected")], ["개정", "Change", "7.2", "New document", "7.3", "Typo corrected"]),
    ],
    ids=["four columns", "three columns", "merged content", "comparison by chapter", "comparison", "changed clauses", "versions"],
)
def test_a_table_whose_rows_or_columns_carry_meaning_stays_a_table(rows: list[str], shown: list[str]) -> None:
    draft = convert(STEPS + table(4, *rows))

    assert dict(draft.counts)["table.data"] == 1
    assert list_shown(draft.sources[0].text)[2:] == shown


# --- 8. 문서 제목과 같은 줄 ---


@pytest.mark.parametrize(
    "first",
    [cl(0, f.run("저울 점검")), f.numbered("저울 점검", CLAUSE, 0, "Heading1"), f.make_band_table("1", "저울 점검"), f.p("1. 저울 점검")],
    ids=["auto", "styled auto", "band", "typed"],
)
def test_the_first_clause_may_have_the_name_of_the_document(first: str) -> None:
    assert body_of(first + f.p("본문"), file_name="SOP-QA-0101 저울 점검.docx") == ["# 1 저울 점검", "본문"]


def test_a_list_item_may_have_the_name_of_the_document() -> None:
    assert body_of(f.numbered("저울 점검", PAREN) + f.numbered("기록", PAREN), file_name="WI-QA-0101 저울 점검.docx") == ["1. 저울 점검\n2. 기록"]


def test_the_title_line_moved_to_the_front_matter_is_noted() -> None:
    draft = convert(f.p("SOP-QA-0101 저울 사용") + h1("1. 목적"))

    assert [(item.code, item.level, item.text) for item in draft.report] == [("head_line_dropped", "note", "SOP-QA-0101 저울 사용")]


# --- 9. 점줄 ---


def make_leader(name: str, value: str) -> str:
    tabs = '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="8000"/></w:tabs>'
    return f"<w:p><w:pPr>{tabs}</w:pPr>{f.run(name)}<w:r><w:tab/></w:r>{f.run(value)}</w:p>"


@pytest.mark.parametrize("make", [make_leader, lambda name, value: f.p(f"{name} ........ {value}")], ids=["tab leader", "typed dots"])
def test_dotted_lines_of_the_body_are_not_a_table_of_contents(make) -> None:  # type: ignore[no-untyped-def]
    draft = convert(make("1. 조성", "3") + make("2. 기록", "4") + h1("1. 조성") + make("염화나트륨 (g)", "8") + make("정제수 (mL)", "990") + h1("2. 기록"))

    shown = list_shown(draft.sources[0].text)
    assert [text.replace("........ ", "") for text in shown] == ["1 조성", "염화나트륨 (g) 8", "정제수 (mL) 990", "2 기록"]
    assert [(item.code, item.count) for item in draft.report] == [("toc_dropped", 2)]


def test_a_dotted_line_before_the_first_clause_is_kept_unless_it_names_a_clause() -> None:
    assert body_of(f.p("개정 번호 ........ 12") + h1("1. 목적")) == ["개정 번호 ........ 12", "# 1 목적"]


# --- 10. 첨자 ---


def test_scripts_survive_in_titles_and_dropped_rows() -> None:
    draft = convert(para("균수 10", sup("6"), " CFU 시험", ppr='<w:pStyle w:val="Title"/>') + h1("1. 목적"))

    assert {field.name: field.value for field in draft.meta}["title"] == "균수 10⁶ CFU 시험"
    assert read_body(draft) == "# 1 목적"


def test_a_script_written_as_a_plain_number_is_lost_text(monkeypatch: pytest.MonkeyPatch) -> None:
    build = convert_module.build_blocks

    def flatten(*args: object, **options: object) -> object:
        body = build(*args, **options)  # type: ignore[arg-type]
        for block in body.blocks:
            block.pieces = [replace(piece, text=piece.text.replace("⁶", "6")) for piece in block.pieces]
        return body

    monkeypatch.setattr(convert_module, "build_blocks", flatten)
    draft = convert_body(para("10", sup("6"), " CFU"))

    assert read_body(draft) == "106 CFU"
    assert musts(draft) == [("text_lost", "10⁶ CFU")]


# --- 11. 취소선 ---


def _list_struck(draft: ImportDraft) -> str:
    """화면에서 지워진 글 — 되읽은 나무에서."""
    from app.dialect import build_doc_tree, parse_document
    from app.dialect.positions import iter_visible_runs

    blocks = build_doc_tree(parse_document(draft.sources[0].text))["blocks"]
    return "".join(text for block in blocks if "c" in block for text, marks in iter_visible_runs(block) if any(name == "strike" for name, _ in marks))


@pytest.mark.parametrize(
    ("runs", "gone"),
    [
        ([struck("압력 2 bar"), "를 3 bar로", struck("맞춘다"), " 조정한다."], "압력 2 bar맞춘다"),
        ([f.run("압력 2 bar", "<w:b/>" + STRIKE), "를 3 bar로", struck("맞춘다"), " 조정한다."], "압력 2 bar맞춘다"),
        ([f.run("매주", "<w:i/>" + STRIKE), "매일", struck("점검"), " 확인한다."], "매주점검"),
        (["온도는 ", struck("-"), "5 °C 이하, 오차 ", struck("±"), "2 mm"], "-±"),
        (["농도 5", struck(" %"), "로 한다"], "%"),
        (["2", struck("–8"), " °C"], "–8"),
        (["값 ", struck("(10 %)"), "로"], "(10 %)"),
    ],
    ids=["two runs", "bold", "italic", "signs", "percent", "range", "brackets"],
)
def test_struck_text_is_struck_and_nothing_else_is_or_it_is_reported(runs: list[str], gone: str) -> None:
    draft = convert(h1("1. 기준") + para(*runs))

    assert _list_struck(draft).replace(" ", "") == gone.replace(" ", "") or "strike_lost" in [code for code, _ in musts(draft)]


def test_a_struck_word_beside_a_struck_sign_stays_struck() -> None:
    draft = convert(para("값 ", struck("(주의)"), "는"))

    assert "주의" in _list_struck(draft)


def test_struck_text_inside_a_shape_is_reported() -> None:
    shape = f.make_flow_shape_xml("rect", (0, 0, 100000, 100000), "글").replace(f.run("글"), struck("5분") + f.run("10분 젓는다"))

    assert ("strike_lost", "5분") in musts(convert(h1("1. 흐름") + para(f.make_canvas_run(shape))))


def test_a_struck_title_is_not_the_title() -> None:
    draft = convert(para(struck("옛 제목 "), "새 제목", ppr='<w:pStyle w:val="Title"/>') + h1("1. 목적"))

    assert {field.name: field.value for field in draft.meta}["title"] == "새 제목"
    assert read_body(draft).split("\n\n")[0] == "~~옛 제목~~ 새 제목"


# --- 12. 머리 행 표시 ---


def test_a_table_with_every_row_marked_as_a_header_keeps_its_rows() -> None:
    draft = convert(h1("5. 규격") + table(2, *(row(name, value, header=True) for name, value in (("항목", "값"), ("압력", "1 bar"), ("온도", "25 °C")))))

    assert list_shown(draft.sources[0].text)[1:] == ["항목", "값", "압력", "1 bar", "온도", "25 °C"]


def test_two_plain_header_rows_are_not_folded_into_one() -> None:
    draft = convert(h1("5. 규격") + table(2, row("항목", "값", header=True), row("압력", "1 bar", header=True), row("온도", "25 °C")))

    assert list_shown(draft.sources[0].text)[1:] == ["항목", "값", "압력", "1 bar", "온도", "25 °C"]


# --- 작은 것 ---


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([("문서번호", "SOP-QA-0101"), ("제목", "저울 사용"), ("시행일", "2026.01.01"), ("담당부서", "품질보증팀"), ("작성자", "홍길동")], ("저울 사용", "품질보증팀")),
        ([("문서번호", "제목", "담당부서", "시행일"), ("SOP-QA-0101", "저울 사용", "품질보증팀", "2026.01.01")], ("저울 사용", "품질보증팀")),
        ([("문서번호", "SOP-QA-0101", "개정번호", "3"), ("제목", "저울 사용", "시행일", "2026.01.01"), ("담당부서", "품질보증팀", "페이지", "10")], ("저울 사용", "품질보증팀")),
    ],
    ids=["down", "across", "two by two"],
)
def test_the_cover_table_may_run_down_or_across(rows: list[tuple[str, ...]], expected: tuple[str, str]) -> None:
    fields = {field.name: field.value for field in convert(table(len(rows[0]), *(row(*cells) for cells in rows)) + h1("1. 목적")).meta}

    assert (fields["doc_no"], fields["title"], fields["dept"]) == ("SOP-QA-0101", *expected)


def test_one_row_with_a_number_and_a_word_is_a_table() -> None:
    body = body_of(h1("1. 목적") + h1("2. 결과") + table(2, row("3", "부적합 건수")) + h1("3. 기록"))

    assert [line for line in body if line.startswith("#")] == ["# 1 목적", "# 2 결과", "# 3 기록"]
    assert list_shown(convert(h1("1. 시약") + table(3, row("2.0", "", "염화나트륨 (g)"))).sources[0].text)[1:] == ["2.0", "", "염화나트륨 (g)"]


@pytest.mark.parametrize("text", ["- 80도 이하에서 보관한다.", "- 20 이하로 유지한다.", "- 5회 헹군다."])
def test_a_dash_before_a_number_is_never_taken_off(text: str) -> None:
    assert list_shown(convert(h1("1. 보관") + f.p(text)).sources[0].text)[1] == text
    assert list_shown(convert(STEPS + table(2, row("7.1.1", text))).sources[0].text)[-1] == f"7.1.1 {text}"


def test_lists_that_look_the_same_stay_on_one_level() -> None:
    bullets = f.numbered("장갑", BULLET) + f.numbered("마스크", 71) + f.numbered("장화", BULLET)
    numbers = f.numbered("전원", PAREN) + f.numbered("압력", PAREN) + f.numbered("밸브", 81)

    assert body_of(h1("1. 준비물") + bullets, numbering=NUMBERS)[1] == "- 장갑\n- 마스크\n- 장화"
    assert body_of(h1("1. 준비") + numbers, numbering=NUMBERS)[1] == "1. 전원\n2. 압력\n1) 밸브"


def test_a_blank_form_stays_a_table() -> None:
    draft = convert(h1("1. 기록") + f.p("아래 칸에 적는다.") + table(3, row("", "", ""), row("", "", "")) + f.p("끝"))

    assert list_shown(draft.sources[0].text)[2:] == [""] * 6 + ["끝"]


def test_the_address_of_a_link_is_kept_or_reported() -> None:
    link = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>HYPERLINK "https://example.com/a"</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    end = '<w:r><w:fldChar w:fldCharType="end"/></w:r>'

    draft = convert(para(struck("지운 값 ~"), link, f.run("안내"), end))

    assert "https://example.com/a" in draft.sources[0].text


def test_a_link_the_source_cannot_hold_is_reported() -> None:
    begin = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>HYPERLINK "file:///share/log.xlsx"</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    draft = convert(para(begin, f.run("기록지"), '<w:r><w:fldChar w:fldCharType="end"/></w:r>'))

    assert (read_body(draft), musts(draft)) == ("기록지", [("link_lost", "file:///share/log.xlsx")])


def test_what_is_struck_or_pictured_deep_in_a_footnote_is_not_lost_quietly() -> None:
    inner = table(2, row(cell(para(struck("5분"), "10분")), cell(para(PHOTO))))
    draft = convert_body(para("본문", NOTE), footnotes=[f.p("각주") + inner])

    assert {"strike_lost", "table_reshaped", "image_lost"} <= {code for code, _ in musts(draft)}


def test_a_number_of_thousands_of_digits_does_not_stop_the_conversion() -> None:
    draft = convert(table(3, row("Language", "Chapter", "Description"), row("국문", "1" * 5000, "준비")) + h1("1. 목적"))

    assert read_body(draft) == "# 1 목적"


def test_the_line_after_the_last_item_belongs_to_it_like_the_others() -> None:
    items = (("Glasses", "보안경"), ("Glove", "장갑"), ("Shoes", "안전화"))

    body = body_of(h1("1. 준비") + "".join(f.numbered(en, PAREN) + f.p(ko) for en, ko in items) + f.p("다음 문단이다."), layout="ko_only")

    assert body[1:] == list(itertools.chain.from_iterable((f"{number}. {en}", f"   {ko}") for number, (en, ko) in enumerate(items, start=1))) + ["다음 문단이다."]


def test_a_title_in_the_paragraph_below_its_number_is_its_title() -> None:
    steps = table(2, row(cell(f.p("7.1.1") + f.p("세척")), "닦는다."), row(cell(para("7.1.2", icon("icon_key.png"))), cell(bl("말린다.") + bl("둔다."))))

    assert body_of(STEPS + steps)[2:] == ["### 7.1.1 세척", "닦는다.", f"### 7.1.2 {KEY}—", "- 말린다.\n- 둔다."]


def test_a_why_mark_turned_into_a_box_is_not_a_lost_icon() -> None:
    why = para(icon("icon_key.png"), " 잔류물을 막는다.")
    icons = {hashlib.sha256(MEDIA["icon_key.png"]).hexdigest(): "why"}

    draft = convert(h1("1. 순서") + f.numbered("닦는다.", PAREN) + why + why + f.numbered("헹군다.", PAREN), icons=icons)

    assert ":::why" in read_body(draft)
    assert musts(draft) == []


def test_contents_with_dotted_lines_name_unnumbered_headings_too() -> None:
    draft = convert(make_leader("목적", "3") + make_leader("범위", "4") + h1("목적") + f.p("정한다.") + h1("범위") + f.p("쓴다."))

    assert read_body(draft).split("\n\n") == ["# 목적", "정한다.", "# 범위", "쓴다."]


def test_a_title_on_the_line_after_its_number_is_its_title() -> None:
    assert body_of(para("1.1", "<w:r><w:br/></w:r>", "준비", ppr='<w:pStyle w:val="Heading2"/>') + f.p("본문")) == ["## 1.1 준비", "본문"]


def test_an_item_on_the_line_after_its_number_is_that_item() -> None:
    assert body_of(h1("1. 순서") + para("2)", "<w:r><w:br/></w:r>", "압력을 본다.")) == ["# 1 순서", "2. 압력을 본다."]


def test_a_step_table_of_one_row_is_not_a_band() -> None:
    steps = table(2, row("7.1.1", cell(bl("밸브를 연다.") + bl("압력을 본다."))))

    assert body_of(STEPS + steps)[2:] == ["### 7.1.1 —", "- 밸브를 연다.\n- 압력을 본다."]
    assert body_of(STEPS + table(2, row("7.1.1", cell(f.p("세척") + f.p("Cleaning")))))[2:] == ["### 7.1.1 세척 Cleaning"]


def test_a_heading_that_starts_with_a_value_is_not_a_numbered_item() -> None:
    draft = convert(h1("1. 목적") + h1("2. 절차") + h1("10 분 동안 젓는다"))

    assert list_shown(draft.sources[0].text)[-1] == "10 분 동안 젓는다"
    assert [code for code, _ in musts(draft)] == ["clause_out_of_order"]


@pytest.mark.parametrize(
    ("line", "shown", "code"),
    [
        ("2.2 배로 희석한다.", "2.2 배로 희석한다.", "value_not_clause"), ("2.2배로 희석한다.", "2.2배로 희석한다.", "value_not_clause"),
        ("2.2 배 희석액", "## 2.2 배 희석액", "chapter_unsure"), ("2.2 세척", "## 2.2 세척", None),
    ],
)
def test_a_value_that_happens_to_follow_the_last_clause_is_not_taken_quietly(line: str, shown: str, code: str | None) -> None:
    draft = convert(h1("1. 목적") + h1("2. 절차") + f.p("2.1 준비") + f.p(line))

    assert read_body(draft).split("\n\n")[-1] == shown
    assert [found for found, _ in musts(draft)] == [code] * (code is not None)


def test_a_head_row_with_a_value_in_it_is_kept() -> None:
    steps = table(2, row("단계", "내용 (0.5 bar 이하)"), row("7.1.1 준비", "연다."))

    assert body_of(STEPS + steps)[2:] == ["**단계**", "내용 (0.5 bar 이하)", "### 7.1.1 준비", "연다."]


def test_a_picture_in_a_merged_head_is_shown_once() -> None:
    heads = row(cell(para("온도 ", icon("icon_safety.png")), span=2), cell("비고", vm="r")), row("하한", "상한", cell("", vm="c"))
    draft = convert(h1("1. 기준") + table(3, *heads, row("2 °C", "8 °C", "냉장")))

    assert read_body(draft).count(SAFETY) == 1


def test_a_struck_number_cannot_stay_struck_and_is_reported() -> None:
    draft = convert(STEPS + table(2, row(cell(para(struck("7.1.1"))), "닦는다."), row("7.1.2", "말린다.")))

    assert musts(draft) == [("strike_lost", "7.1.1")]


def test_every_column_table_of_a_work_instruction_is_judged_by_shape() -> None:
    grid = build_grid(next(iter_tables(read_tree(table(3, row("A", "수평을 맞춘다.", "수평계"), row("B", "문을 닫는다.", ""))).body)))

    assert classify_table(grid, is_wi=True) == "data"
