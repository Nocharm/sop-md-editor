"""Clause number checks — numbers a person typed into headings, and headings that skip a level; each comes with a fix."""

import pytest

from app.dialect import apply_edits, parse_document
from app.dialect.numbers import number_clauses
from app.templates.numbering import check_numbering, split_typed_number


def run_check(source: str) -> list[tuple[str, int, dict]]:
    return [(issue.code, issue.line, dict(issue.args)) for issue in check_numbering(parse_document(source), severity="block")]


def fix(source: str, code: str) -> str:
    [issue, *_] = [issue for issue in check_numbering(parse_document(source), severity="block") if issue.code == code]
    return apply_edits(source, list(issue.fix))


@pytest.mark.parametrize(
    ("text", "level", "expected"),
    [
        ("5.3 세척", 2, ("5.3", "세척")),
        ("5.3. 세척", 2, ("5.3", "세척")),
        ("5  절차", 1, ("5", "절차")),
        ("5.3 세척", 1, ("", "5.3 세척")),  # a chapter with a two-part number — not the number of this heading
        ("3 way valve", 2, ("", "3 way valve")),
        ("2.5 mL 시린지", 2, ("", "2.5 mL 시린지")),  # a value with its unit, as the Word reader sees it
        ("0.2 단계", 2, ("", "0.2 단계")),
        ("2026 계획", 1, ("", "2026 계획")),
        ("5.3세척", 2, ("", "5.3세척")),
        ("5.3", 2, ("", "5.3")),
        ("목적", 1, ("", "목적")),
    ],
)
def test_a_typed_number_has_as_many_parts_as_the_level(text: str, level: int, expected: tuple[str, str]) -> None:
    assert split_typed_number(text, level) == expected


def test_typed_numbers_are_one_issue_and_one_fix_for_the_whole_document() -> None:
    source = "# 목적 {#b-a001}\n\n## 1.1 배경 {#b-a002}\n\n## 3 way valve {#b-a003}\n\n### **1.1.1 세부** {#b-a004}\n\n### **1.1.2** 끝 {#b-a005}\n\n# 2. 절차 ## {#b-a006}\n"

    assert run_check(source) == [("typed_numbers", 2, {"count": 4, "first": "1.1"})]
    assert fix(source, "typed_numbers") == (
        "# 목적 {#b-a001}\n\n## 배경 {#b-a002}\n\n## 3 way valve {#b-a003}\n\n### **세부** {#b-a004}\n\n### 끝 {#b-a005}\n\n# 절차 ## {#b-a006}\n"
    )


def test_text_that_is_not_a_counted_heading_keeps_its_number() -> None:
    assert run_check("# A\n\n1.1 번호로 시작하는 문단\n\n- ## 1.1 목록 안\n\n> # 1 인용\n\n1. 1.1.1 단계\n") == []


def test_a_number_typed_where_the_app_counts_none_is_the_text_of_the_title() -> None:
    """Under an appendix the numbers start again from 1 and only the author can write them — "numbers are added for you" would be wrong, and its fix would lose them."""
    source = "# 부록 {#b-h001 .no-number}\n\n## 1.1 표\n\n# 1 기록 {#b-h002 .no-number}\n\n# 1 절차\n\n## 1.1 준비\n"

    assert run_check(source) == [("typed_numbers", 6, {"count": 2, "first": "1"})]
    assert fix(source, "typed_numbers") == source.replace("# 1 절차", "# 절차").replace("## 1.1 준비", "## 준비")


def test_a_heading_without_a_number_still_has_a_level() -> None:
    assert run_check("# 부록 {#b-h001 .no-number}\n\n### 표\n") == [("heading_skip_level", 2, {"level": 3, "expected": 2})]
    assert fix("# A\n\n### 주의 {#b-h001 .no-number}\n", "heading_skip_level") == "# A\n\n## 주의 {#b-h001 .no-number}\n"


def test_a_typed_number_goes_from_an_underlined_title_too() -> None:
    assert fix("1 목적\n===\n\n1.1 배경\n---\n", "typed_numbers") == "목적\n===\n\n배경\n---\n"


def test_a_skipped_level_lifts_the_run_below_it() -> None:
    source = "# A\n\n### B {#b-b001}\n\n#### C\n\n### D\n\n## E\n\n### F\n\n# G\n"

    [issue] = check_numbering(parse_document(source), severity="warn")

    assert (issue.code, issue.severity, issue.line, dict(issue.args), issue.block_id) == ("heading_skip_level", "warn", 2, {"level": 3, "expected": 2}, "b-b001")
    fixed = apply_edits(source, list(issue.fix))
    assert fixed == "# A\n\n## B {#b-b001}\n\n### C\n\n## D\n\n## E\n\n### F\n\n# G\n"  # E already stood where it belongs, so it and what follows stay
    assert run_check(fixed) == []


def test_a_shallower_heading_in_the_run_never_becomes_a_new_chapter() -> None:
    assert fix("# A\n\n#### B\n\n### C\n\n#### D\n\n# E\n\n### F\n", "heading_skip_level") == "# A\n\n## B\n\n## C\n\n### D\n\n# E\n\n### F\n"


def test_the_first_heading_counts_from_level_one() -> None:
    assert run_check("### A\n\n#### B\n\n## C\n") == [("heading_skip_level", 0, {"level": 3, "expected": 1})]
    assert fix("### A\n\n#### B\n\n## C\n", "heading_skip_level") == "# A\n\n## B\n\n# C\n"
    assert fix("제목\n---\n\n### B\n", "heading_skip_level") == "제목\n===\n\n## B\n"


def test_every_skipped_level_can_be_fixed_one_by_one() -> None:
    source = "## A\n\n##### B\n\n###### C\n\n### D\n\n###### E\n\n# F\n\n### G\n"

    for _ in range(10):
        issues = check_numbering(parse_document(source), severity="block")
        if not issues:
            break
        source = apply_edits(source, list(issues[0].fix))

    assert run_check(source) == []
    assert [number.label for number in number_clauses(parse_document(source))][-1].count(".") == 1
