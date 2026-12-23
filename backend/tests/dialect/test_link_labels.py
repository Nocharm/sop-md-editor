"""Labels of links inside a document (S13) — which labels follow the number of their target, and which are a person's words or a value and stay."""

import pytest

from app.dialect.link_labels import find_number_spot, follow_number, read_link_target


@pytest.mark.parametrize(
    ("label", "number", "shown"),
    [
        ("5.3.2", "5.4.1", "5.4.1"), ("5.3.2 Rinse", "5.4.1", "5.4.1 Rinse"), ("5.3.9 세척", "5.3.10", "5.3.10 세척"), (" 5.3.2 ", "5.4.1", " 5.4.1 "),
        ("5.3.2.", "5.4.1", "5.4.1."), ("5.3.2, 5.3.3", "5.4.1", "5.4.1, 5.3.3"),
        ("5.3 세척", "5.3.1", "5.3.1 세척"),  # 단계가 깊어져 마디 수가 달라져도
        ("5", "6", "6"), ("5. 절차", "6", "6. 절차"), ("5 절차", "6", "6 절차"), ("5장 참조", "6", "6장 참조"),
        ("5.3.2항에 따라", "5.4.1", "5.4.1항에 따라"), ("5.3절", "5.4.1", "5.4.1절"), ("5.3에 따라", "5.4", "5.4에 따라"),
    ],
)  # fmt: skip
def test_a_leading_clause_number_follows_the_target(label: str, number: str, shown: str) -> None:
    assert follow_number(label, number) == shown
    assert follow_number(shown, number) == shown


@pytest.mark.parametrize(
    ("label", "number"),
    [
        ("the rinse step", "5.4.1"), ("Section 5.3.2", "5.4.1"), ("표 2", "5.4.1"), ("", "5"),
        ("2.5 mL 주입", "5.3"), ("2.5 배 농축", "5.3"), ("0.5 M NaOH", "5.3"), ("7.0에 맞춘다", "5.3"), ("2.5~3.5 mL", "5.3"), ("30분 세척", "5"), ("2-8 ℃ 보관", "5"),
        ("10,000 L 탱크", "5"), ("2026 계획", "5"), ("3 way valve", "5.3.2"), ("3상 모터", "5"), ("5.3.2a", "5.4.1"),
    ],
)  # fmt: skip
def test_words_and_values_are_never_touched(label: str, number: str) -> None:
    """A value that turned into a clause number would change the procedure without a sound."""
    assert follow_number(label, number) == label


def test_only_a_block_marker_of_the_document_is_a_target() -> None:
    assert [read_link_target(address) for address in ("#b-x7k2", "#b-x7", "#b-X7K2", "#5.3.2", "b-x7k2", "https://a.b/#b-x7k2", None)] == ["b-x7k2", *[None] * 6]


def test_a_number_cut_by_markup_is_left_alone() -> None:
    whole = [{"t": "strong", "c": [{"t": "text", "v": "5.3.2 세척"}]}]
    cut = [{"t": "strong", "c": [{"t": "text", "v": "5"}]}, {"t": "text", "v": ".3.2"}]

    spot = find_number_spot(whole, "5.4.1")

    assert spot is not None and spot.nodes[spot.at]["v"][spot.start : spot.end] == "5.3.2"
    assert find_number_spot(cut, "5.4.1") is None and find_number_spot([{"t": "code", "v": "5.3.2"}], "5.4.1") is None
