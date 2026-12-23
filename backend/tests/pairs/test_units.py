"""Unit reading tests (D82 pair_units) — unit groups, Korean unit words that are not units, ranges, and the pair rule through check_pairs."""

import pytest

from app.pairs.units import find_unit_mismatches, read_unit_values
from tests.pairs import check_bodies


@pytest.mark.parametrize(
    ("mine", "other"),
    [
        ("30분 동안 섞는다.", "Mix for 30 minutes."),
        ("30 min", "30 minutes"),
        ("2 hr", "2 hours"),
        ("2시간", "2 h"),
        ("10 ㎖를 취한다", "Take 10 mL"),
        ("10 ml", "10 milliliters"),
        ("5℃", "5 °C"),
        ("2~8 ℃", "2-8 °C"),
        ("2~8 ℃", "2 to 8 degrees C"),
        ("15 µL", "15 uL"),
        ("20 rpm", "20 RPM"),
        ("0.5%", "0.5 percent"),
        ("5 mL, 10 min", "10 min, 5 mL"),  # 차례만 다른 같은 짝
        ("5 mL, 5 min", "5 min, 5 mL"),  # 같은 수에 단위가 둘 — 꾸러미로 견준다
        ("30.0 min", "30 minutes"),
        ("37 ± 2 °C", "37 ± 2 ℃"),
        ("24시간의 정치 시간이 지난 뒤, 24시간 안에", "After a hold time of 24 hours, within 24 hours"),  # 같은 수가 두 번 — 한쪽에서 하나를 못 읽어도 조용하다
        ("24 시간 정치, 24 밀리초", "Hold 24 hours, 24 hours"),
        ("1, 2, 5 mL를 넣고 2 mL로 맞춘다", "Add 1, 2 and 5 mL, then bring to 2 mL"),
        ("2025년 03월 10일, 2~8 ℃, 10일", "2025-03-10, 2-8 °C, 10 days"),
        ("3,000 g로 10분", "10 min at 3,000 × g"),  # 원심력은 두 꼴로 적는다
    ],
)
def test_same_unit_in_different_spelling_is_quiet(mine: str, other: str) -> None:
    assert find_unit_mismatches(mine, other) == ([], [])


@pytest.mark.parametrize(
    ("mine", "other", "shown"),
    [
        ("30분", "30 hours", (["30 min"], ["30 h"])),
        ("2시간", "2 days", (["2 h"], ["2 day"])),
        ("10 mL", "10 L", (["10 mL"], ["10 L"])),
        ("5 mg", "5 µg", (["5 mg"], ["5 µg"])),
        ("20 rpm", "20 ×g", (["20 rpm"], ["20 g"])),
        ("2~8 ℃", "2 to 8 hours", (["2 ℃", "8 ℃"], ["2 h", "8 h"])),  # 범위는 앞 수에도 단위가 퍼진다
        ("30분의 정치 시간", "a hold time of 30 hours", (["30 min"], ["30 h"])),
        ("30분인 경우", "if it is 30 hours", (["30 min"], ["30 h"])),
        ("30분일 때", "when it is 30 hours", (["30 min"], ["30 h"])),
        ("30분뒤에", "after 30 hours", (["30 min"], ["30 h"])),
        ("10 min, 10 min", "10 min, 10 h", (["10 min"], ["10 h"])),  # 맞는 것은 빼고 다른 것만 보인다
        ("5 mL, 10 min", "5 min, 10 mL", (["5 mL", "10 min"], ["5 min", "10 mL"])),  # 수는 맞는데 짝이 바뀜
    ],
)
def test_changed_unit_is_found_on_both_sides(mine: str, other: str, shown: tuple[list[str], list[str]]) -> None:
    assert find_unit_mismatches(mine, other) == shown


@pytest.mark.parametrize(
    "text",
    ["6.1 분석 방법 3", "5.2 일반 사항 2", "수치 10 초과 금지 4", "7.1 주의 사항 5", "부분 3 일부", "3 시 현재", "30시", "10초과"],
)
def test_korean_words_that_only_start_like_units_are_not_units(text: str) -> None:
    assert all(label is None for _, label in read_unit_values(text))


@pytest.mark.parametrize(("text", "label"), [("5분과 10분", "min"), ("10 일 동안", "day"), ("3 주마다", "week"), ("10초 후", "sec"), ("5 분 이내", "min")])
def test_korean_units_are_read_before_their_particles(text: str, label: str) -> None:
    assert read_unit_values(text)[0][1] == label


def test_a_side_without_a_known_unit_is_not_compared() -> None:
    assert find_unit_mismatches("10 밀리리터를 취한다", "Take 10 mL") == ([], [])  # 모르는 철자는 틀렸다고 보지 않는다
    assert find_unit_mismatches("30", "30 minutes") == ([], [])


def test_pair_units_compares_each_shared_number() -> None:
    assert check_bodies("원료를 30분 동안 칭량한다. {#b-p001}\n", "Weigh for 30 hours. {#b-p001}\n") == [
        ("pair_units", "warn", {"mine": "30 min", "other": "30 h"})
    ]
    assert check_bodies("원료를 30분 동안 칭량한다. {#b-p001}\n", "Weigh for 45 hours. {#b-p001}\n") == [
        ("pair_numbers", "warn", {"mine": "30", "other": "45"})  # 그 수가 다르면 pair_numbers 하나만 — 단위는 겹쳐 말하지 않는다
    ]
    assert check_bodies("원료를 30분 동안 칭량한다. {#b-p001}\n", "Weigh for 30 minutes. {#b-p001}\n") == []
    assert check_bodies("1일 1회 30분 동안 가동한다. {#b-p001}\n", "Run it once a day for 30 hours. {#b-p001}\n") == [
        ("pair_numbers", "warn", {"mine": "1, 1", "other": "—"}),
        ("pair_units", "warn", {"mine": "30 min", "other": "30 h"}),  # 안 맞는 수가 따로 있어도 단위를 본다
    ]


def test_pair_units_in_a_table_reads_the_cells_joined() -> None:
    ko = "{#b-t001}\n| 단계 | 시간 |\n|---|---|\n| 혼합 | 10분 |\n| 정치 | 2~8 ℃ |\n"
    en = "{#b-t001}\n| Step | Time |\n|---|---|\n| Mix | 10 h |\n| Rest | 2-8 °C |\n"

    assert check_bodies(ko, en) == [("pair_units", "warn", {"mine": "10 min", "other": "10 h"})]


def test_pair_units_skips_code_blocks_and_clause_numbers() -> None:
    code = "{{#b-f001}}\n```text\n{n}\n```\n"
    assert check_bodies(code.format(n="30 min"), code.format(n="30 hours")) == []
    assert check_bodies("## 5.2 min {#b-h001}\n", "## 5.2 hours {#b-h001}\n") == [("pair_units", "warn", {"mine": "5.2 min", "other": "5.2 h"})]  # 단위가 붙은 수는 적어 둔 번호가 아니라 값이다


def test_pair_units_reads_flowchart_boxes() -> None:
    """전에는 흐름도를 건너뛰었다 — 상자 글을 읽게 되어 문단과 같은 함수로 본다(D49). 수만 보면 "30분" ↔ "30 hours"는 맞는 것으로 지나간다."""
    flow = "{{#b-f001}}\n```mermaid\nflowchart TD\nA[{n}] --> B\n```\n"
    assert check_bodies(flow.format(n="30 min"), flow.format(n="30 hours")) == [("pair_units", "warn", {"mine": "30 min", "other": "30 h"})]


def test_pair_units_is_reported_for_both_sides() -> None:
    from tests.pairs import list_found, make_side
    from app.pairs import check_pairs

    ko, en = make_side("ko", "30분 동안 섞는다. {#b-p001}\n"), make_side("en", "Mix for 30 hours. {#b-p001}\n")

    assert list_found(check_pairs(en, ko)) == [("pair_units", "warn", {"mine": "30 h", "other": "30 min"})]
