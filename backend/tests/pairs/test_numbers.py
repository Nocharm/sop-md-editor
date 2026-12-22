"""Number reading tests — the numbers in a block's text and pairing them within ±0.5% (spec §6.4)."""

import pytest

from app.pairs import extract_numbers, find_unmatched_numbers


@pytest.mark.parametrize(
    ("mine", "other"),
    [
        ("30분 동안", "for 30 minutes"),
        ("1,000 mL", "1000 mL"),
        ("2–8 ℃", "2-8 °C"),
        ("−20 ℃", "-20 °C"),
        ("0.5% 이내", "within 0.5 %"),
        ("6.2항에 따라", "per section 6.2"),
        ("2026-12-22", "2026년 12월 22일"),
        ("1.2.3 절", "clause 1.2.3"),
        ("30.1", "30"),  # 0.33% — 허용 안
    ],
)
def test_extract_numbers_reads_matching_translations(mine: str, other: str) -> None:
    assert find_unmatched_numbers(extract_numbers(mine), extract_numbers(other)) == ([], [])


def test_extract_numbers_values() -> None:
    assert extract_numbers("2–8 ℃, −20 ℃, 1,000 mL") == [2, 8, -20, 1000]
    assert extract_numbers("2026-12-22") == [2026, 12, 22]
    assert extract_numbers("1.2.3") == [1, 2, 3]
    assert extract_numbers("pH 7.0") == [7.0]


def test_extract_numbers_signs_joins_and_sentence_dots() -> None:
    assert extract_numbers("SOP-QA-001, Step-2") == [1, 2]  # 낱말에 붙은 "-"는 부호가 아니라 잇는 표
    assert extract_numbers("(−20 ℃) to -5 ℃") == [-20, -5]
    assert extract_numbers("Weigh 30. See 6.2.") == [30, 6.2]  # 문장 끝 점은 수가 아니다
    assert extract_numbers("12,345.6 g, １２ mg") == [12345.6, 12]  # 전각 숫자도 수
    assert extract_numbers("9" * 400) == []  # float를 넘는 숫자 덩이(일련번호 같은 것)는 수로 세지 않는다


def test_find_unmatched_numbers_counts_and_tolerance() -> None:
    assert find_unmatched_numbers([45], [54]) == ([45], [54])
    assert find_unmatched_numbers([30, 30], [30]) == ([30], [])
    assert find_unmatched_numbers([0], [0.001]) == ([0], [0.001])  # 0은 같은 값만
    assert find_unmatched_numbers([100], [100.5]) == ([], [])


def test_find_unmatched_numbers_keeps_the_text_order() -> None:
    assert find_unmatched_numbers([45, 2, 30, 7], [30, 2]) == ([45, 7], [])
    assert find_unmatched_numbers([-5, 5], [5, -6]) == ([-5], [-6])
