"""번호 정답 사례 열아홉 — 조항 · 목록 번호가 사람이 읽은 것과 같다(D54). 두 언어 문서도 한 원문으로 못 박아 번호만 본다 — 가르는 것은 test_languages.py."""

import pytest

from tests.word.converting import get_source, list_codes, list_issues, read_outline, read_word_numbers
from tests.word.number_cases import CASES, build_case


@pytest.mark.parametrize("name", CASES)
def test_numbers_are_read_like_a_person_reads_them(name: str) -> None:
    draft, numbers = read_word_numbers(build_case(CASES[name]), layout="ko_only")

    assert read_outline(get_source(draft), numbers["ko"]) == CASES[name].outline.strip("\n").split("\n")
    assert list_issues(draft) == []
    assert "text_lost" not in list_codes(draft)


def test_there_are_nineteen_cases() -> None:
    assert len(CASES) == 19
