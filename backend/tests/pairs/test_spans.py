"""Where a number stands (read_numbers · read_unit_spans) — the same reading as the pair checks, with places in the text as written."""

import random

import pytest

from app.pairs.numbers import extract_numbers, match_numbers, read_numbers
from app.pairs.units import read_unit_spans, read_unit_values


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Install it within 30 minutes.", ["30"]),
        ("2–8 ℃, -20 ℃, 2026-12-23", ["2", "8", "-20", "2026", "12", "23"]),
        ("1.2.3 and 1,000.5", ["1", "2", "3", "1,000.5"]),
        ("SOP-QA-001 Step-2", ["001", "2"]),
        ("없음", []),
    ],
)
def test_a_number_is_found_where_it_is_written(text: str, found: list[str]) -> None:
    numbers = read_numbers(text)

    assert [text[number.start : number.end] for number in numbers] == found
    assert [number.value for number in numbers] == extract_numbers(text)


def test_matching_tells_which_of_the_numbers_are_left() -> None:
    assert match_numbers([5, 30, 5], [5, 20]) == ([(0, 0)], [1, 2], [1])


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Install it within 30 minutes.", [("30 minutes", "minutes")]),
        ("20분 안에", [("20분", "분")]),
        ("2-8 ℃", [("2", "℃"), ("8 ℃", "℃")]),  # the unit of a range belongs to both ends
        ("a 15-mL tube", [("15-mL", "mL")]),
        ("1,000 ㎖ · ５분", [("1,000 ㎖", "㎖"), ("５분", "분")]),  # one letter as written, two once it is folded
        ("3회", [("3", "")]),
    ],
)
def test_a_unit_is_found_with_its_number(text: str, found: list[tuple[str, str]]) -> None:
    assert [(text[span.start : span.end], span.unit) for span in read_unit_spans(text)] == found


@pytest.mark.parametrize("seed", range(3))
def test_the_places_are_those_of_the_values_the_check_compares(seed: int) -> None:
    rng = random.Random(seed)
    pieces = ["30", "1,000", "2.5", "-", "~", " ", " ", "분", "시간", " min", " mL", "㎖", "℃", " °C", "10⁶", "가", "동안", "a", ", ", "１２", "\N{ZERO WIDTH SPACE}", "\N{COMBINING ACUTE ACCENT}", "😀"]
    for _ in range(2_000):
        text = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 12)))
        spans, values = read_unit_spans(text), read_unit_values(text)
        if not spans and values:  # a text that cannot be traced back is not marked at all
            continue
        assert [span.label for span in spans] == [label for _, label in values], text
        assert all(0 <= span.start < span.end <= len(text) for span in spans) and all(left.end <= right.start for left, right in zip(spans, spans[1:], strict=False)), text
        assert all(span.unit in text for span in spans), text
