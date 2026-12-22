"""번호 정답 사례 열아홉 — 조항 · 목록 번호가 사람이 읽은 것과 같다(D54)."""

import pytest

from tests.word.converting import convert, list_codes, list_issues, read_outline
from tests.word.number_cases import CASES, build_case


@pytest.mark.parametrize("name", CASES)
def test_numbers_are_read_like_a_person_reads_them(name: str) -> None:
    draft = convert(build_case(CASES[name]))

    assert read_outline(draft.sources[0].text) == CASES[name].outline.strip("\n").split("\n")
    assert list_issues(draft) == []
    assert "text_lost" not in list_codes(draft)


def test_there_are_nineteen_cases() -> None:
    assert len(CASES) == 19
