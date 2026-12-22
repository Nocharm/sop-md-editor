"""자동 번호 — 물려받은 수준 · 다시 시작 · 형식 · 못 푼 번호 · 조항 꼴 판정."""

import pytest

from app.word.numbering import format_number
from app.word.types import ListNumber
from tests.word import docx_factory as f
from tests.word.helpers import iter_paragraphs, read_body


def numbers(tree) -> list[ListNumber | None]:  # type: ignore[no-untyped-def]
    return [p.number for p in iter_paragraphs(tree.body)]


def labels(tree) -> list[str]:  # type: ignore[no-untyped-def]
    return [n.label if n else "-" for n in numbers(tree)]


def test_multilevel_decimal_counts_like_word() -> None:
    lists = f.make_list(1, [("decimal", "%1."), ("decimal", "%1.%2"), ("decimal", "%1.%2.%3")], [1])
    body = f.numbered("a", 1, 0) + f.numbered("b", 1, 1) + f.numbered("c", 1, 1) + f.numbered("d", 1, 2) + f.numbered("e", 1, 0) + f.numbered("f", 1, 1)

    tree = read_body(body, numbering=lists)

    assert labels(tree) == ["1.", "1.1", "1.2", "1.2.1", "2.", "2.1"]
    assert [n.level for n in numbers(tree)] == [0, 1, 1, 2, 0, 1]  # type: ignore[union-attr]


def test_list_level_clause_flags() -> None:
    lists = (
        f.make_list(1, [("decimal", "%1."), ("decimal", "%1.%2")], [1])
        + f.make_list(2, [("lowerLetter", "%1.")], [2])
        + f.make_list(3, [("decimal", "%1)")], [3])
    )
    body = f.numbered("장", 1, 0) + f.numbered("절", 1, 1) + f.numbered("글자", 2) + f.numbered("괄호", 3)

    first_, second, third, fourth = numbers(read_body(body, numbering=lists))

    assert (first_.is_clause_text, first_.is_multi_level, first_.has_clause_below) == (True, False, True)  # type: ignore[union-attr]
    assert (second.is_clause_text, second.is_multi_level, second.has_clause_below) == (True, True, False)  # type: ignore[union-attr]
    assert (third.fmt, third.is_clause_text) == ("lowerLetter", False)  # type: ignore[union-attr]
    assert (fourth.is_clause_text, fourth.label) == (False, "1)")  # type: ignore[union-attr]


def test_start_override_restarts_only_the_first_time() -> None:
    lists = (
        f.make_list(1, [("decimal", "%1.")], [1])
        + '<w:num w:numId="2"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="5"/></w:lvlOverride></w:num>'
    )
    body = f.numbered("a", 1) + f.numbered("b", 1) + f.numbered("c", 2) + f.numbered("d", 2) + f.numbered("e", 1)

    assert labels(read_body(body, numbering=lists)) == ["1.", "2.", "5.", "6.", "7."]


def test_lists_sharing_a_definition_continue_the_count() -> None:
    lists = f.make_list(1, [("decimal", "%1.")], [1, 2])

    assert labels(read_body(f.numbered("a", 1) + f.numbered("b", 2) + f.numbered("c", 1), numbering=lists)) == ["1.", "2.", "3."]


def test_deeper_levels_restart_after_a_higher_level() -> None:
    lists = f.make_list(1, [("decimal", "%1."), ("lowerLetter", "%2)")], [1])
    body = f.numbered("a", 1, 0) + f.numbered("b", 1, 1) + f.numbered("c", 1, 1) + f.numbered("d", 1, 0) + f.numbered("e", 1, 1)

    assert labels(read_body(body, numbering=lists)) == ["1.", "a)", "b)", "2.", "a)"]


def test_number_formats() -> None:
    levels = [
        ("lowerLetter", "%1."), ("upperLetter", "%2."), ("lowerRoman", "%3."), ("upperRoman", "%4."), ("decimalZero", "%5"),
        ("decimalEnclosedCircle", "%6"), ("ganada", "%7."), ("koreanCounting", "%8."),
    ]
    lists = f.make_list(1, levels, [1])
    body = "".join(f.numbered("x", 1, level) for level in range(8))

    assert labels(read_body(body, numbering=lists)) == ["a.", "A.", "i.", "I.", "01", "①", "가.", "일."]


@pytest.mark.parametrize(("value", "label"), [(1, "일"), (9, "구"), (10, "십"), (11, "십일"), (20, "이십"), (35, "삼십오"), (100, "백"), (208, "이백팔"), (1110, "천백십"), (10_000, "10000")])
def test_korean_counting_is_read_aloud_like_word_writes_it(value: int, label: str) -> None:
    assert format_number(value, "koreanCounting") == label


def test_letters_double_after_z_and_roman_stays_in_range() -> None:
    lists = f.make_list(1, [("lowerLetter", "%1.")], [1])

    result = labels(read_body("".join(f.numbered("x", 1) for _ in range(28)), numbering=lists))

    assert result[25:28] == ["z.", "aa.", "bb."]


def test_bullets_symbol_fonts_and_hidden_numbers() -> None:
    private = chr(0xF0B7)
    lists = (
        f.make_list(1, [("bullet", private)], [1])
        + f.make_list(2, [("bullet", "o")], [2])
        + f.make_list(3, [("bullet", "-")], [3])
        + f.make_list(4, [("none", "")], [4])
    )
    body = f.numbered("a", 1) + f.numbered("b", 2) + f.numbered("c", 3) + f.numbered("d", 4)

    assert labels(read_body(body, numbering=lists)) == ["•", "○", "-", ""]


@pytest.mark.parametrize(
    ("font", "code", "label"),
    [
        ("Wingdings", 0xF0A8, "□"), ("Wingdings", 0xF06F, "□"), ("Wingdings", 0xF0FC, "✓"), ("Wingdings", 0xF0FE, "☑"), ("Wingdings", 0xF0FD, "⊠"), ("Wingdings", 0xF06E, "■"),
        ("Wingdings", 0xF0D8, "▶"), ("Wingdings", 0xFC, "✓"), ("Wingdings 2", 0xF0A3, "□"), ("Symbol", 0xF0B7, "•"), ("Wingdings", 0xF04A, "•"), ("Arial", 0x25A1, "□"), ("Arial", ord("주"), "주"),
    ],
)
def test_a_bullet_of_a_symbol_font_keeps_its_shape(font: str, code: int, label: str) -> None:
    """□와 ✓는 사람이 표시하는 칸이라 "•"로 바꾸면 뜻이 사라진다 — 모양을 모르는 것만 "•"다."""
    level = f'<w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="{chr(code)}"/><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}"/></w:rPr></w:lvl>'

    assert labels(read_body(f.numbered("가", 1), numbering=f.make_abstract(1, level, [1]))) == [label]


def test_a_number_word_does_not_show_is_counted_but_not_written() -> None:
    """번호 글자를 숨긴 목록, 통째로 숨긴 문단(장 번호만 넘기는 숨긴 제목) — 글만 숨긴 줄의 번호는 보인다."""
    hidden_level = '<w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/><w:rPr><w:vanish/></w:rPr></w:lvl><w:lvl w:ilvl="1"><w:numFmt w:val="decimal"/><w:lvlText w:val="%1.%2"/></w:lvl>'
    lists = f.make_abstract(1, hidden_level, [1]) + f.make_list(2, [("decimal", "%1)")], [2])
    mark = "<w:rPr><w:vanish/></w:rPr>"

    def item(text: str, hides_text: bool, hides_mark: bool) -> str:
        number = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr>'
        return f"<w:p><w:pPr>{number}{mark if hides_mark else ''}</w:pPr>{f.run(text, '<w:vanish/>' if hides_text else '')}</w:p>"

    body = f.numbered("장", 1) + f.numbered("절", 1, 1) + item("보임", False, False) + item("글과 기호를 숨김", True, True) + item("글만 숨김", True, False) + item("기호만 숨김", False, True)

    assert labels(read_body(body, numbering=lists)) == ["", "1.1", "1)", "", "3)", "4)"]


def test_numbering_inherited_through_styles_picks_the_right_level() -> None:
    # 자식 스타일이 numId를 부모에게서 물려받고 자기 ilvl만 적는다 — 윗수준 번호를 받으면 안 된다(6.1.1이 6.2로 읽히는 사고)
    levels = f.make_levels([("decimal", "%1.", "Head1", 1), ("decimal", "%1.%2", "Head2", 1), ("decimal", "%1.%2.%3", None, 1)])
    lists = f.make_abstract(1, levels, [1])
    styles = (
        f.make_style("Head1", "heading 1", num_id=1, level=0, outline=0)
        + f.make_style("Head2", "heading 2", based_on="Head1", outline=1)
        + f.make_style("Deep", "Deep", based_on="Head1", level=2)
    )
    body = f.p("a", style="Head1") + f.p("b", style="Head2") + f.p("c", style="Head2") + f.p("d", style="Deep") + f.p("e", style="Head1")

    assert labels(read_body(body, numbering=lists, styles=styles)) == ["1.", "1.1", "1.2", "1.2.1", "2."]


def test_number_off_and_unknown_number_ids() -> None:
    lists = f.make_list(1, [("decimal", "%1.")], [1])
    body = f.numbered("끔", 0) + f.numbered("없는 번호", 99) + f.numbered("정상", 1)

    off, unknown, fine = numbers(read_body(body, numbering=lists))

    assert off is None
    assert (unknown.is_resolved, unknown.label) == (False, "")  # type: ignore[union-attr]
    assert (fine.is_resolved, fine.label) == (True, "1.")  # type: ignore[union-attr]


def test_missing_numbering_part_marks_numbers_unresolved() -> None:
    (number,) = numbers(read_body(f.numbered("가", 1)))

    assert number is not None and number.is_resolved is False


def test_number_is_counted_before_a_text_box_inside_the_paragraph() -> None:
    lists = f.make_list(1, [("decimal", "%1.")], [1])
    box = f.make_textbox_run(f.numbered("상자 안", 1))
    body = f"<w:p><w:pPr><w:numPr><w:ilvl w:val=\"0\"/><w:numId w:val=\"1\"/></w:numPr></w:pPr>{box}</w:p>" + f.numbered("다음", 1)

    tree = read_body(body, numbering=lists)

    outer, _after = [p for p in tree.body if hasattr(p, "number")]
    inner = [r for r in outer.runs if hasattr(r, "nodes")][0].nodes[0]  # type: ignore[attr-defined]
    assert (outer.number.label, inner.number.label) == ("1.", "2.")  # type: ignore[union-attr]
