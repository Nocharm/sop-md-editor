"""글 조각 — 첨자 · 기호 · 언어 판정 · 견주는 꼴이 뜻과 수를 바꾸지 않는다(D60)."""

import pytest

from app.pdf.glyphs import load_font_coverage
from app.word.text import (
    SUBSCRIPTS,
    SUPERSCRIPTS,
    SWAPPED_CHARS,
    SYMBOL_TABLES,
    UNKNOWN_CHAR,
    clean_text,
    detect_lang,
    map_script,
    map_symbols,
    squash_text,
)

COVERAGE = load_font_coverage()


def test_every_char_we_write_can_be_printed() -> None:
    written = {*SUPERSCRIPTS.values(), *SUBSCRIPTS.values(), *SWAPPED_CHARS.values(), *(char for table in SYMBOL_TABLES.values() for char in table.values())}

    assert sorted(char for char in written if ord(char) not in COVERAGE) == []


def test_only_unprintable_chars_are_swapped_and_the_loss_check_sees_no_difference() -> None:
    assert [char for char in SWAPPED_CHARS if ord(char) in COVERAGE] == []
    assert [char for char, new in SWAPPED_CHARS.items() if squash_text(f"가{char}3") != squash_text(f"가{new}3")] == []


def test_the_unknown_mark_cannot_be_printed_so_it_blocks_freezing() -> None:
    assert ord(UNKNOWN_CHAR) not in COVERAGE


@pytest.mark.parametrize(
    ("font", "code", "char"),
    [
        ("symbol", 0xF0B1, "±"), ("symbol", 0xF0B3, "≥"), ("symbol", 0xF0A3, "≤"), ("symbol", 0xF0B0, "°"), ("symbol", 0xF06D, "μ"), ("symbol", 0xF044, "Δ"),
        ("symbol", ord("m"), "μ"), ("wingdings", 0xF0FE, "■"), ("wingdings", 0xF0FD, "⊠"), ("wingdings", 0xF0FC, "✓"), ("wingdings", 0xF06F, "□"),
        ("wingdings", 0xF0E0, "→"), ("wingdings2", 0xF052, "■"), ("", 0xF0B7, "•"),
    ],
)
def test_symbol_font_chars_become_unicode(font: str, code: int, char: str) -> None:
    assert map_symbols(f"가 {chr(code)}", font) == (f"가 {char}", [])


def test_an_unknown_symbol_is_marked_and_named_instead_of_guessed() -> None:
    assert map_symbols(f"가{chr(0xF04A)}", "wingdings") == (f"가{UNKNOWN_CHAR}", ["wingdings U+F04A"])
    assert map_symbols("5", "wingdings") == (UNKNOWN_CHAR, ["wingdings U+0035"])  # 이 글꼴에서 5는 숫자가 아니라 그림이다
    assert map_symbols("5", "symbol") == ("5", [])


def test_checked_and_crossed_boxes_stay_different() -> None:
    assert clean_text("☑ 적합 ☒ 부적합 ☐ 해당 없음") == "■ 적합 ⊠ 부적합 □ 해당 없음"


@pytest.mark.parametrize(
    ("text", "kind", "before", "after", "expected"),
    [
        ("6", "sup", "10", " CFU", ("⁶", True)), ("-3", "sup", "10", "", ("⁻³", True)), ("2", "sub", "H", "O", ("₂", True)), ("max", "sub", "C", "", ("ₘₐₓ", True)),
        ("o", "sup", "25", "C", ("°", True)), ("o", "sup", "N", ".", ("º", True)), ("TM", "sup", "X", "", ("™", True)), ("th", "sup", "5", " day", ("th", True)),
        ("0.5", "sup", "10", "", ("^0.5", False)), ("γ", "sub", "A", "", ("_γ", False)), ("주 1", "sup", "값", "", ("^(주 1)", False)), (" 2 ", "sup", "m", "", (" ² ", True)),
    ],
)
def test_scripts_never_melt_into_the_number_before_them(text: str, kind: str, before: str, after: str, expected: tuple[str, bool]) -> None:
    assert map_script(text, kind, before, after) == expected


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("0.5 mL", "05 mL"), ("0.5 mL", "5 mL"), ("-20 °C", "20 °C"), ("- 20 °C", "20 °C"), ("2~8 °C", "28 °C"), ("2-8 °C", "28 °C"), ("± 2", "2"), ("≥ 95", "≤ 95"), ("95 %", "95"),
        ("1,000", "1.000"), ("■ 적합", "적합"), ("■", "□"), ("(주의)", "주의"), ("10⁶", "106"), ("H₂O", "H2O"), ("m²", "m2"), ("10⁶", "10₆"),
    ],
)
def test_texts_that_mean_something_else_never_compare_equal(one: str, other: str) -> None:
    assert squash_text(one) != squash_text(other)


@pytest.mark.parametrize(
    ("one", "other"),
    [("영하  −20 °C", "영하 -20 ℃"), ("2 ～ 8", "2~8"), ("①", "1"), ("점검  >  10", "점검 > 10"), ("ＡＢ", "AB"), ("☑ 적합", "■ 적합")],
)
def test_spacing_and_width_do_not_matter(one: str, other: str) -> None:
    assert squash_text(one) == squash_text(other)


def test_clean_text_composes_hangul_and_drops_invisible_chars() -> None:
    assert clean_text(f"{chr(0x1112)}{chr(0x1161)}{chr(0x11AB)}글{chr(0xAD)}{chr(0x200B)} \t 끝") == "한글 끝"


@pytest.mark.parametrize(
    ("text", "lang"),
    [("저울 Balance", "ko"), ("Balance use", "en"), ("SOP-QA-0004 Preventive Maintenance", ""), ("SOP-QA-0004 describes how the balance is used in every laboratory of the plant", "en"), ("12.5 / 3", "")],
)
def test_language_of_a_line(text: str, lang: str) -> None:
    assert detect_lang(text) == lang
