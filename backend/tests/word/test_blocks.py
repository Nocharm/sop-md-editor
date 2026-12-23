"""블록 — 단계 표 풀기 · 목록 겹침 · 캡션 · Why 상자 · 목차 · 머리 글이 원문에 어떻게 놓이는지(D54 ~ D57 · D68)."""

import hashlib
import re

import pytest

from tests.word import docx_factory as f
from tests.word.converting import convert_body, list_codes, list_issues, read_body, read_pairs
from tests.word.shapes import ALPHA, BULLET, CLAUSE, MEDIA, PAREN, bl, cell, cl, icon, lists, order_nums, para, row, table
from tests.word.view_samples import make_bullet

IMAGE = f.make_drawing_run("photo1.png")
PHOTO = f"asset:a-{hashlib.sha256(MEDIA['photo1.png']).hexdigest()[:8]}"
CHAPTER = f.p("7. 절차", "Heading1")


def body_of(xml: str, **options: object) -> str:
    draft = convert_body(xml, **options)
    assert list_issues(draft) == []
    assert "text_lost" not in list_codes(draft)
    return read_body(draft)


# --- 단계 표 ---


def test_a_step_table_becomes_clauses_with_their_text_below() -> None:
    steps = table(2, row("단위 업무", "세부 업무 내용"), row("7.1.1 준비", cell(f.p("아래 순서로 한다.") + bl("필터를 준비한다."))), row("7.1.2 설치", "필터를 끼운다."))
    draft = convert_body(CHAPTER + f.make_band_table("7.1", "필터") + steps)

    assert read_body(draft) == (
        "# 절차\n\n## 필터\n\n### 준비\n\n아래 순서로 한다.\n\n- 필터를 준비한다.\n\n### 설치\n\n필터를 끼운다."
    )
    assert [(item.code, item.text) for item in draft.report] == [("clause_renumbered", "7 → 1"), ("step_head_dropped", "단위 업무 | 세부 업무 내용")]


CHECKS = order_nums(lists() + make_bullet(91, "Wingdings", 0xF0A8) + make_bullet(92, "Wingdings", 0xF0FE) + make_bullet(93, "Wingdings", 0xF0D8) + f.make_list(94, [("koreanCounting", "%1.")], [94]))


def test_a_bullet_people_tick_is_kept_as_text() -> None:
    """□ · ☑를 글머리표로 쓴 목록 — "-"로 바꾸면 사람이 표시하는 칸이 말없이 사라진다. 모양뿐인 것(▶)은 "-"다."""
    steps = table(2, row("7.1.1", cell(f.numbered("노즐을 씻는다.", 91))), row("7.1.2", cell(f.numbered("말린다.", 93))))
    form = table(2, row("항목", "확인"), row(cell(f.numbered("장갑", 91)), cell(f.numbered("", 91))), row("마스크", cell(f.numbered("", 93))))

    assert body_of(f.numbered("수평 확인", 91) + f.numbered("전원 확인", 91), numbering=CHECKS) == "- □ 수평 확인\n- □ 전원 확인"
    assert [body_of(f.numbered("전원", number), numbering=CHECKS) for number in (92, 93)] == ["- ■ 전원", "- 전원"]  # ☑는 인쇄할 수 있는 ■로
    assert body_of(f.p("준비") + form, numbering=CHECKS) == "준비\n\n| 항목   | 확인 |\n| ------ | ---- |\n| □ 장갑 | □    |\n| 마스크 |      |"
    assert body_of(CHAPTER + f.p("7.1 세척", "Heading2") + steps, numbering=CHECKS).split("\n\n")[2:] == ["### □ 노즐을 씻는다.", "### 말린다."]
    assert body_of(f.p("앞") + f.numbered("", 91) + f.numbered("", 93) + f.p("뒤"), numbering=CHECKS) == "앞\n\n□\n\n뒤"
    picture = para(IMAGE, ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="91"/></w:numPr>')
    assert body_of(f.p("앞") + picture, numbering=CHECKS) == f"앞\n\n□\n\n![]({PHOTO})"


def test_a_korean_counting_number_stays_what_word_shows() -> None:
    draft = convert_body(f.numbered("하나", 94) + f.numbered("둘", 94), numbering=CHECKS)

    assert read_body(draft) == "일. 하나\n\n이. 둘"
    assert [(item.code, item.count) for item in draft.report] == [("letter_list_plain", 2)]


def test_a_paragraph_word_does_not_show_leaves_no_line_and_no_number() -> None:
    """장 번호만 넘기는 숨긴 제목 — "—"를 만들면 Word에 없는 조항이 생긴다. Word의 다음 번호는 그것까지 센 것(2.1)이라 앱의 것(1.2)과 다르다고 알린다."""
    hidden = '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{}"/></w:numPr><w:rPr><w:vanish/></w:rPr></w:pPr>{}</w:p>'.format(CLAUSE, f.run("숨긴 장", "<w:vanish/>"))
    draft = convert_body(f.numbered("목적", CLAUSE) + f.numbered("첫 절", CLAUSE, 1) + hidden + f.numbered("둘째 장의 절", CLAUSE, 1))

    assert read_body(draft) == "# 목적\n\n## 첫 절\n\n## 둘째 장의 절"
    assert [(item.code, item.text) for item in draft.report] == [("clause_renumbered", "2.1 → 1.2"), ("hidden_dropped", "숨긴 장")]


def test_a_turned_picture_is_reported() -> None:
    turned = IMAGE.replace("<a:xfrm>", '<a:xfrm rot="5400000">')

    assert [(item.code, item.block_id) for item in convert_body(para("글") + para(turned)).report] == [("image_turned", "b-0002")]


def test_a_cell_with_only_a_number_takes_its_title_from_the_next_cell() -> None:
    steps = table(2, row("7.1.1", cell(f.p("노즐을 씻는다.") + f.p("얼룩이 없어야 한다."))), row("7.1.2", cell(bl("밸브를 연다.") + bl("압력을 본다."))))
    draft = convert_body(CHAPTER + f.p("7.1 세척", "Heading2") + steps)

    assert read_body(draft).split("\n\n")[2:] == ["### 노즐을 씻는다.", "얼룩이 없어야 한다.", "### —", "- 밸브를 연다.\n- 압력을 본다."]
    assert [(item.code, item.text) for item in draft.report] == [("clause_renumbered", "7 → 1"), ("title_missing", "7.1.2")]


def test_three_columns_stay_a_table_even_around_a_nested_table() -> None:
    """푸는 표는 두 열뿐이다(D56) — 셋째 열은 행과 열로만 어느 단계의 무엇인지 안다."""
    limits = table(2, row("탱크", "용량"), row("A", "300 L"))
    plain = table(3, row("단계", "내용", "기준"), row("7.1.1", "노즐을 씻는다.", "얼룩 없음"))
    nested = table(3, row("단계", "내용", "기준"), row("7.1.1", "노즐을 씻는다.", cell(f.p("아래 표") + limits)))
    head = CHAPTER + f.p("7.1 세척", "Heading2")

    assert "| 7.1.1 | 노즐을 씻는다. | 얼룩 없음 |" in body_of(head + plain)
    assert "| 7.1.1 | 노즐을 씻는다. | 아래 표<br>(↓) |" in body_of(head + nested).split("\n\n")[2]
    assert body_of(head + nested).split("\n\n")[3:] == ["| 탱크 | 용량  |\n| ---- | ----- |\n| A    | 300 L |"]


def test_one_bullet_per_language_next_to_a_number_is_the_title_in_both() -> None:
    steps = table(2, row("7.1.1", cell(f.p("• 노즐을 씻는다.") + f.p("• Wash the nozzle."))), row("7.1.2", cell(f.p("• 말린다.") + f.p("• Dry it."))))

    draft = convert_body(CHAPTER + f.p("7.1 세척", "Heading2") + steps)

    assert read_pairs(draft)[2:] == [("1.1.1 노즐을 씻는다.", "1.1.1 Wash the nozzle."), ("1.1.2 말린다.", "1.1.2 Dry it.")]


def test_numbers_that_do_not_continue_the_document_leave_the_table_alone() -> None:
    values = table(2, row("7.2", "합격"), row("6.8", "불합격"), row("9.1", "합격"))

    body = body_of(f.p("1. 목적", "Heading1") + f.p("2. 결과", "Heading1") + values)

    assert body.startswith("# 목적\n\n# 결과\n\n|")
    assert "| 7.2 | 합격   |" in body and "#" not in body.split("결과")[1]


def test_a_real_header_word_inside_the_table_is_kept_after_the_first_row() -> None:
    steps = table(2, row("7.1.1 준비", "준비한다."), row("작업", "내용"), row("7.1.2 정리", "정리한다."))

    assert "**작업**\n\n내용" in body_of(CHAPTER + f.p("7.1 세척", "Heading2") + steps)


def test_work_instruction_letters_become_two_levels_of_numbers() -> None:
    chapter = table(
        2, row(cell("Chapter 1. 준비", span=2)), row(cell("Key Point", span=2)), row(cell("장갑을 낀다.", span=2)),
        row("A", cell(f.p("수평을 맞춘다.") + f.p("기포를 본다."))), row("A-1", "움직이지 않으면 알린다."), row("B", "문을 닫는다."),
    )

    assert body_of(chapter, headers=[f.p("Work Instruction")]) == (
        "# 준비\n\n**Key Point**\n\n장갑을 낀다.\n\n1. 수평을 맞춘다.\n\n   기포를 본다.\n\n   1. 움직이지 않으면 알린다.\n2. 문을 닫는다."
    )


# --- 목록 ---


def test_list_numbers_are_kept_as_they_were_even_when_they_restart() -> None:
    body = body_of(CHAPTER + f.p("1. 전원을 켠다.") + f.p("2. 압력을 본다.") + f.p("1. 전원을 끈다.") + f.p("3. 문을 닫는다."))

    assert body == "# 절차\n\n1. 전원을 켠다.\n2. 압력을 본다.\n1) 전원을 끈다.\n3. 문을 닫는다."


def test_text_and_tables_between_two_numbers_stay_inside_the_item() -> None:
    body = body_of(CHAPTER + f.numbered("압력을 본다.", PAREN) + f.p("표를 따른다.") + table(2, row("항목", "값"), row("압력", "1 bar")) + f.numbered("값을 적는다.", PAREN) + f.p("끝낸다."))

    assert body == (
        "# 절차\n\n1. 압력을 본다.\n\n   표를 따른다.\n\n   | 항목 | 값    |\n   | ---- | ----- |\n   | 압력 | 1 bar |\n\n2. 값을 적는다.\n\n끝낸다."
    )


def test_a_bullet_list_goes_under_the_number_before_it() -> None:
    body = body_of(CHAPTER + f.numbered("준비한다.", PAREN) + bl("장갑") + bl("가죽", 1) + bl("보안경") + f.numbered("시작한다.", PAREN))

    assert body == "# 절차\n\n1. 준비한다.\n   - 장갑\n     - 가죽\n   - 보안경\n2. 시작한다."


def test_letter_items_keep_their_letters() -> None:
    draft = convert_body(CHAPTER + f.numbered("전원", ALPHA) + f.numbered("압력", ALPHA) + f.p("가. 손으로 친 항목"))

    assert read_body(draft) == "# 절차\n\na. 전원\n\nb. 압력\n\n가. 손으로 친 항목"
    assert [(item.code, item.count) for item in draft.report] == [("clause_renumbered", 1), ("letter_list_plain", 3)]


def test_unstyled_chapters_numbered_by_a_plain_word_list_are_headings() -> None:
    chapter = lambda text: f.numbered(text, 21)  # noqa: E731
    numbering = f.make_list(20, [("decimal", "%1.")], [21])

    body = body_of(chapter("목적") + f.p("방법을 정한다.") + chapter("범위") + f.p("시험실에 쓴다.") + chapter("절차") + f.p("아래와 같다."), numbering=numbering)

    assert body == "# 목적\n\n방법을 정한다.\n\n# 범위\n\n시험실에 쓴다.\n\n# 절차\n\n아래와 같다."


def test_clauses_past_six_levels_are_steps_that_hold_what_follows_them() -> None:
    """일곱 마디부터는 제목이 될 수 없다 — 여섯째 제목 아래의 단계로 겹치고, 다음 조항까지의 글 · 목록 · 표가 그 안에 있어야 번호가 이어진다."""
    grid = table(2, row("항목", "값"), row("압력", "1 bar"))
    deep = cl(6, f.run("7단")) + f.p("7단의 글이다.") + bl("장갑") + cl(7, f.run("8단")) + grid + cl(6, f.run("다시 7단")) + f.p("끝 글이다.")
    draft = convert_body("".join(cl(level, f.run(f"{level + 1}단")) for level in range(6)) + deep + cl(0, f.run("다음 장")) + f.p("밖의 글이다."))

    assert read_body(draft).split("\n\n", 5)[5] == (
        "###### 6단\n\n1. 7단\n\n   7단의 글이다.\n\n   - 장갑\n   1. 8단\n\n      | 항목 | 값    |\n      | ---- | ----- |\n      | 압력 | 1 bar |\n\n2. 다시 7단\n\n   끝 글이다.\n\n# 다음 장\n\n밖의 글이다."
    )
    assert (list_issues(draft), list_codes(draft)) == ([], [])  # Word의 1.1.1.1.1.1.1과 같은 번호로 세어진다


def test_a_why_line_inside_a_numbered_item_becomes_a_why_box() -> None:
    icons = {hashlib.sha256(MEDIA["icon_key.png"]).hexdigest(): "why"}
    xml = CHAPTER + f.numbered("문을 닫는다.", PAREN) + para(icon("icon_key.png"), " 온도가 오르지 않게 한다.") + f.numbered("값을 적는다.", PAREN)

    assert body_of(xml, icons=icons) == "# 절차\n\n1. 문을 닫는다.\n\n   :::why\n   온도가 오르지 않게 한다.\n   :::\n\n2. 값을 적는다."


def test_where_a_why_line_stands_is_decided_after_the_lists_are_joined() -> None:
    """설명 글 뒤의 Why도 항목 안에 들면 상자다. 글머리 목록만 있는 자리와 항목 밖은 상자가 아니고, 아이콘뿐인 줄은 상자로 만들며 잃지 않는다."""
    icons = {hashlib.sha256(MEDIA["icon_key.png"]).hexdigest(): "why"}
    why = para(icon("icon_key.png"), " 까닭이다.")
    steps = [f.numbered(text, PAREN) for text in ("연다.", "잠근다.")]

    nested = body_of(CHAPTER + steps[0] + f.p("천천히 연다.") + why + steps[1] + para(icon("icon_key.png")) + f.p("끝 글이다.") + why, icons=icons)
    listed = body_of(CHAPTER + bl("점검한다.") + why, icons=icons)

    assert nested == (
        "# 절차\n\n1. 연다.\n\n   천천히 연다.\n\n   :::why\n   까닭이다.\n   :::\n\n2. 잠근다.\n\n:icon[why]\n\n끝 글이다.\n\n:icon[why] 까닭이다."
    )
    assert listed == "# 절차\n\n- 점검한다.\n\n:icon[why] 까닭이다."


def test_a_why_line_after_a_step_written_in_two_languages_is_in_that_step() -> None:
    """마지막 단계 뒤의 Why — Word에서는 다른 언어의 줄이 사이에 있어, 언어를 가른 뒤에야 그 단계 바로 뒤다."""
    icons = {hashlib.sha256(MEDIA["icon_key.png"]).hexdigest(): "why"}
    steps = (("전원을 켠다.", "Switch on the power.", "예열이 필요하다.", "It needs warming up."), ("영점을 잡는다.", "Set the zero point.", "오차를 없앤다.", "It removes the error."))
    lines = (f.numbered(ko, PAREN) + f.p(en) + "".join(para(icon("icon_key.png"), f" {text}") for text in whys) for ko, en, *whys in steps)

    draft = convert_body(f.p("7. 절차", "Heading1") + f.p("7. Procedure", "Heading1") + "".join(lines), icons=icons)

    assert read_body(draft, "ko").split("\n\n")[2:] == ["   :::why\n   예열이 필요하다.\n   :::", "2. 영점을 잡는다.", "   :::why\n   오차를 없앤다.\n   :::"]
    assert read_body(draft, "en").count(":::why") == 2 and "text_lost" not in list_codes(draft)


def test_an_unknown_icon_never_takes_the_name_of_one_the_dictionary_knows() -> None:
    """한 원문에서 두 아이콘이 같은 표시가 되면, 사람이 하나를 바꿀 때 아는 아이콘까지 바뀐다."""
    unknown = hashlib.sha256(MEDIA["icon_key.png"]).hexdigest()
    icons = {hashlib.sha256(MEDIA["icon_safety.png"]).hexdigest(): f"w-{unknown[:12]}"}

    draft = convert_body(CHAPTER + para(icon("icon_safety.png"), " 아는 것") + para(icon("icon_key.png"), " 모르는 것"), icons=icons)

    [item] = draft.icons
    assert (item.sha256, item.count) == (unknown, 1) and item.key != f"w-{unknown[:12]}"
    assert read_body(draft) == f"# 절차\n\n:icon[w-{unknown[:12]}] 아는 것\n\n:icon[{item.key}] 모르는 것"


# --- 그림 · 글상자 · 버리는 글 ---


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (("[그림]", "그림 1. 밸브", "Figure 1. Valve"), ["![그림 1. 밸브 / Figure 1. Valve]"]),
        (("[그림]", "", "그림 1. 밸브"), ["![그림 1. 밸브]"]),
        (("그림 1. 밸브", "[그림]"), ["![그림 1. 밸브]"]),
        (("[그림]\n그림 1. 밸브",), ["![그림 1. 밸브]"]),
        (("[그림]", "그림 1. 밸브", "[그림]", "그림 2. 노즐"), ["![그림 1. 밸브]", "![그림 2. 노즐]"]),
        (("[그림]", "그림. 밸브"), ["![그림. 밸브]"]),
        (("[그림]", "<그림 1-2> 밸브를 연다."), ["![<그림 1-2> 밸브를 연다.]"]),
        (("[그림]", "그림 1 밸브 모양"), ["![그림 1 밸브 모양]"]),
        (("[그림]", "그림 1과 같이 끼운다."), ["![]", "그림 1과 같이 끼운다."]),
        (("[그림]", "그림 1 참조."), ["![]", "그림 1 참조."]),
        (("[그림]", "Figure 1 shows the valve."), ["![]", "Figure 1 shows the valve."]),
        (("[그림]", "표 1. 조건"), ["![]", "표 1. 조건"]),
    ],
)
def test_captions_join_their_own_picture(lines: tuple[str, ...], expected: list[str]) -> None:
    brk = "<w:r><w:br/></w:r>"
    xml = "".join(para(*(IMAGE if part == "[그림]" else brk if part == "\n" else f.run(part) for part in re.split(r"(\n)", line))) for line in lines)

    assert body_of(xml).replace(f"({PHOTO})", "").split("\n\n") == expected


def test_a_text_box_lands_after_its_paragraph() -> None:
    draft = convert_body(para("밸브를 ", f.make_textbox_run(f.p("주의: 뜨겁다.")), "연다.") + f.p("다음 문단"))

    assert read_body(draft) == "밸브를 연다.\n\n주의: 뜨겁다.\n\n다음 문단"
    assert [(item.code, item.text, item.block_id) for item in draft.report] == [("textbox_placed", "주의: 뜨겁다.", "b-0002")]


def test_contents_lines_are_dropped_but_body_text_caught_in_the_field_is_not() -> None:
    begin = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>TOC</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    end = '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    draft = convert_body(para(begin, "1. 목적\t3") + para("필드 안에 갇힌 본문이다.", end) + f.p("1. 목적", "Heading1") + f.p("서명 ........ 1"))

    assert read_body(draft) == "필드 안에 갇힌 본문이다.\n\n# 목적\n\n서명 ........ 1"
    assert [(item.code, item.level, item.count) for item in draft.report] == [("toc_dropped", "note", 1)]


def test_the_document_number_line_moves_to_the_front_matter() -> None:
    draft = convert_body(f.p("SOP-QA-0101 저울 사용") + f.p("1. 목적", "Heading1") + f.p("SOP-QA-0101 저울 사용"))

    assert [field.value for field in draft.meta][:2] == ["SOP-QA-0101", "저울 사용"]
    assert read_body(draft) == "# 목적\n\nSOP-QA-0101 저울 사용"  # 본문 속의 같은 줄은 참조라 그대로 둔다


def test_a_list_definition_that_is_missing_is_reported_not_guessed() -> None:
    draft = convert_body(CHAPTER + f.numbered("번호를 잃은 줄", 99))

    assert read_body(draft) == "# 절차\n\n번호를 잃은 줄"
    assert list_codes(draft) == ["clause_renumbered", "number_unresolved"]


def test_auto_numbered_clauses_and_bullets_inside_a_cell_keep_their_marks() -> None:
    body = body_of(CHAPTER + table(2, row("항목", "내용"), row("준비", cell(f.numbered("장갑", PAREN) + f.numbered("보안경", PAREN) + f.numbered("전원", BULLET) + f.numbered("조항", CLAUSE)))))

    assert "1) 장갑<br>2) 보안경<br>• 전원<br>1. 조항" in body
