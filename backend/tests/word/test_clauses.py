"""번호 — 한 줄의 번호 읽기와 문서 전체의 조항 줄기(D54 · D55)."""

import pytest

from app.word.clauses import Candidate, Chain, find_clauses, read_mark
from app.word.text import detect_lang
from app.word.types import ListNumber


@pytest.mark.parametrize(
    ("text", "kind", "parts"),
    [
        ("6.1.2 점검", "clause", (6, 1, 2)), ("6.1.2. 점검", "clause", (6, 1, 2)), ("1. 목적", "clause", (1,)), ("1.목적", "clause", (1,)), ("2.0 적용", "clause", (2,)),
        ("제1장 총칙", "clause", (1,)), ("Chapter 3. 세척", "clause", (3,)), ("Chapter 3.", "clause", (3,)),
        ("7.2 kg", "value", (7, 2)), ("2.5 mL 보다 적게 남은 시료", "value", (2, 5)), ("0.5 M 염화칼륨 용액", "value", (0, 5)), ("7.4 ± 0.2", "value", (7, 4)),
        ("① 결과를 적는다.", "item", (1,)), ("2) 라벨", "item", (2,)), ("(3) 라벨", "item", (3,)),
        ("가. 전원", "letter", ()), ("a) 전원", "letter", ()), ("- 밸브를 연다.", "bullet", ()), ("• 밸브를 연다.", "bullet", ()),
        ("Appendix 1 점검표", "appendix", ()), ("부록 2. 기록지", "appendix", ()), ("Attachment", "appendix", ()),
    ],
)
def test_a_number_at_the_front_of_a_line(text: str, kind: str, parts: tuple[int, ...]) -> None:
    mark = read_mark(text, None, is_styled=False)

    assert mark is not None
    assert (mark.kind, mark.parts) == (kind, parts)


@pytest.mark.parametrize("text", ["1. 일반", "5.2 배출", "3.1 분석", "4.2 도구"])
def test_a_title_that_starts_like_a_unit_is_not_a_measure(text: str) -> None:
    mark = read_mark(text, None, is_styled=False)

    assert mark is not None
    assert (mark.kind, mark.is_weak) == ("clause", False)  # "일" · "배" · "분" · "도"는 단위이기도 하다


@pytest.mark.parametrize(
    "text",
    ["- 20 °C 이하에서 보관한다.", "□ 적합", "● 켜짐", "2026.12.22 개정", "제1공장 위치", "Appendix 3에 따라 기록을 보관한다.", "3 명이 함께 작업한다.", "보통 문장이다."],
)
def test_lines_that_only_look_numbered_stay_text(text: str) -> None:
    assert read_mark(text, None, is_styled=False) is None


def _auto(label: str, **changes: object) -> ListNumber:
    base = {"label": label, "fmt": "decimal", "level": 0, "list_id": "7", "is_clause_text": True, "is_multi_level": False, "has_clause_below": False}
    return ListNumber(**{**base, **changes})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("number", "kind", "source"),
    [
        (_auto("6.1."), "clause", "auto"), (_auto("6.", is_multi_level=True), "clause", "auto"), (_auto("6."), "clause", "list"), (_auto("6)", is_clause_text=False), "item", "auto"),
        (_auto("•", fmt="bullet"), "bullet", "auto"), (_auto("a.", fmt="lowerLetter", is_clause_text=False), "letter", "auto"),
        (_auto("Chapter 2.", is_clause_text=False), "clause", "chapter"), (_auto("Appendix 2", is_clause_text=False), "appendix", "auto"),
    ],
)
def test_word_list_numbers(number: ListNumber, kind: str, source: str) -> None:
    mark = read_mark("준비", number, is_styled=False)

    assert mark is not None
    assert (mark.kind, mark.source, mark.length) == (kind, source, 0)


def test_a_number_typed_again_after_an_auto_number_is_taken_off_once() -> None:
    mark = read_mark("6.1 점검", _auto("6.1."), is_styled=False)

    assert mark is not None
    assert "6.1 점검"[mark.length :] == "점검"


# --- 줄기 ---


def pick(*lines: str, has_titles: bool = False) -> list[str]:
    """줄들 가운데 조항으로 받은 것 — 앞의 #은 제목 스타일, 빈 글은 사이에 낀 본문 줄이다."""
    candidates, kept = [], []
    for number, line in enumerate(lines):
        text = line.removeprefix("#")
        mark = read_mark(text, None, is_styled=line != text)
        if mark is None or mark.kind not in ("clause", "appendix"):
            continue
        rest = text[mark.length :].strip()
        candidates.append(Candidate(mark, rest, detect_lang(rest), line != text, number))
        kept.append(text)
    return [kept[index] for index in sorted(find_clauses(candidates, has_titles=has_titles).clauses)]


def test_lists_that_restart_at_one_do_not_break_the_chapters() -> None:
    lines = ["1. 목적", "", "2. 절차", "2.1 준비", "1. 전원 켜기", "2. 압력 확인", "3. 밸브 열기", "2.2 실행", "", "3. 기록"]

    assert pick(*lines) == ["1. 목적", "2. 절차", "2.1 준비", "2.2 실행", "3. 기록"]


def test_one_stray_number_does_not_lose_the_clauses_after_it() -> None:
    assert pick("6.5.1 합성 장비 사용 기록", "", "1 목적".replace("1 ", "1. "), "", "2. 범위", "", "3. 절차", "3.1 준비") == ["1. 목적", "2. 범위", "3. 절차", "3.1 준비"]


def test_a_deleted_clause_leaves_a_gap_not_a_break() -> None:
    assert pick("#6. 절차", "6.1 준비", "", "6.2 점검", "", "6.4 정리", "") == ["6. 절차", "6.1 준비", "6.2 점검", "6.4 정리"]


def test_the_second_language_starts_over() -> None:
    lines = ["1. 목적", "", "2. 절차", "2.1 준비", "", "1. Purpose", "", "2. Procedure", "2.1 Preparation"]

    assert pick(*lines) == [line for line in lines if line]


def test_appendix_numbers_never_mix_with_the_body() -> None:
    body = ["#1. 목적", "#2. 절차", "2.1 준비"]

    assert pick(*body, "Appendix 1 점검표", "1. 수평", "2. 라벨", "3. 눈금", "3.1 확인") == ["1. 목적", "2. 절차", "2.1 준비"]
    assert pick(*body, "#Appendix 1 점검표", "", "2.1 수평", "#Appendix 2 기록지", "", "1.1 라벨") == ["1. 목적", "2. 절차", "2.1 준비"]


def test_an_appendix_line_is_text_when_the_clause_before_it_goes_on() -> None:
    """본문에 적은 "Appendix 1 …" 한 줄이 뒤의 조항을 모두 부록으로 끌고 가지 않는다 — 사이에 목록이 있어도 앞 조항의 바로 다음 번호면 본문이다."""
    lines = ["#1. 목적", "#2. 절차", "2.1 준비", "Appendix 1 점검표", "1. 수평", "2. 라벨", "2.2 눈금", "#3. 기록"]

    assert pick(*lines) == ["1. 목적", "2. 절차", "2.1 준비", "2.2 눈금", "3. 기록"]


def test_a_styled_number_is_kept_even_out_of_order() -> None:
    assert pick("#1. Purpose", "#2. Procedure", "#2.1 Preparation", "#1.4 Cleaning", "#3. Records") == ["1. Purpose", "2. Procedure", "2.1 Preparation", "1.4 Cleaning", "3. Records"]


def test_numbers_under_a_deeper_clause_are_not_its_chapters() -> None:
    assert pick("#6.3 정리", "1.1 저울판을 닦는다.", "1.2 쓴 천을 버린다.", "#6.4 재점검") == ["6.3 정리", "6.4 재점검"]


def test_a_document_that_only_has_a_list_has_no_chapters() -> None:
    assert pick("준비물은 아래와 같다.", "1. 보안경", "2. 장갑", "3. 안전화") == []
    assert pick("1. 보안경", "", "2. 장갑", "", has_titles=True) == []


def test_plain_chapters_with_text_between_them_are_found() -> None:
    assert pick("1. 목적", "", "2. 준비물", "", "3. 세척 순서", "") == ["1. 목적", "2. 준비물", "3. 세척 순서"]


def test_no_candidates() -> None:
    assert find_clauses([]) == Chain()


def test_many_candidates_stay_linear() -> None:
    lines = [f"{chapter}.{section} 점검" for chapter in range(1, 80) for section in range(1, 60)]

    assert len(pick(*lines)) == len(lines)
