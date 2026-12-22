"""번역이 정해진 이름과 낱말 — 같은 낱말은 짝이라는 근거, 저마다 다른 낱말은 짝이 아니라는 근거이고, 여러 말로 옮기는 말은 없어도 흠이 아니다(D59)."""

import pytest

from app.word.glossary import compare_words, find_words, get_section


@pytest.mark.parametrize(
    ("ko", "en", "expected"),
    [
        ("밸브를 잠근다.", "Close the valves.", "same"), ("전원을 끈다.", "Switch off the power.", "same"), ("저울을 교정한다.", "Calibration of the balance", "same"),
        ("저울판을 닦는다.", "Wipe the pan.", "same"),  # 저울(balance)이 아니라 저울판이다
        ("펌프를 끈다.", "Open the valve slowly.", "other"), ("시료를 꺼낸다.", "Calibrate it.", "other"),
        ("필터를 세척한다.", "Calibrate the filter.", "mixed"), ("필터를 세척한다.", "Inspect the filter.", "same"),
        ("온도를 적는다.", "Record the value.", "alone"),  # 적는다도 record다 — 어긋난 것이 아니다
        ("펌프를 끈다.", "Switch it off.", "alone"), ("손을 뗀다.", "Release the valve.", "alone"), ("배관을 연다.", "Take a pipette.", "alone"),
        ("손을 뗀다.", "Release it.", ""),
    ],
)
def test_words_tell_whether_two_lines_can_be_a_pair(ko: str, en: str, expected: str) -> None:
    assert compare_words(find_words(ko, is_ko=True), find_words(en, is_ko=False)) == expected


@pytest.mark.parametrize(
    ("ko", "en", "is_same"),
    [
        ("목적", "Purpose", True), ("적용 범위", "SCOPE", True), ("목적 (Purpose)", "Purpose", True), ("[책임]", "[Responsibilities]", True), ("부록", "Attachments", True),
        ("범위", "Responsibilities", False), ("기록", "Procedure", False),
    ],
)
def test_common_section_names_have_one_meaning_in_both_languages(ko: str, en: str, is_same: bool) -> None:
    sections = (get_section(ko), get_section(en))

    assert all(sections)
    assert (sections[0] == sections[1]) is is_same


@pytest.mark.parametrize("text", ["세척 절차", "Purpose of the balance", "", "7.1"])
def test_any_other_title_has_no_known_meaning(text: str) -> None:
    assert get_section(text) == 0
