"""Dialect check tests — what falls outside the SOP dialect (D5) and the merge or front matter issues."""

import pytest

from app.dialect import check_dialect, parse_document


@pytest.mark.parametrize(("src", "code", "severity", "line"), [
    ("<div>x</div>\n", "raw_html", "block", 0), ("문단 <b>x</b>\n", "raw_html", "block", 0),
    ("    코드\n", "indented_code", "block", 0), ("```python\nx\n```\n", "code_fence", "block", 0),
    ("```mermaid\nflowchart TD\n```\n", "flowchart_pending", "block", 0),
    ("![a](http://x/y.png)\n", "image_not_asset", "block", 0),
    ("::: why\n이유\n:::\n", "why_outside_list", "warn", 0), ("아이콘 :icon[Goggles]\n", "icon_malformed", "warn", 0),
    ("---\na: [1]\n---\n", "front_matter_invalid", "block", 0),
    ("| a | b |\n|---|---|\n| ^^ | x |\n", "table_merge_no_above", "block", 2)])
def test_check_dialect(src: str, code: str, severity: str, line: int) -> None:
    assert [(i.code, i.severity, i.line) for i in check_dialect(parse_document(src))] == [(code, severity, line)]


def test_check_dialect_args() -> None:
    issues = check_dialect(parse_document("```python\nx\n```\n\n문단 ![a](http://x/y.png)\n"))

    assert [(i.code, dict(i.args)) for i in issues] == [("code_fence", {"lang": "python"}), ("image_not_asset", {"src": "http://x/y.png"})]


def test_br_only_inside_table_cell() -> None:
    assert check_dialect(parse_document("| a |\n|---|\n| x<br>y |\n")) == []
    assert [i.code for i in check_dialect(parse_document("줄<br>바꿈\n"))] == ["raw_html"]


def test_why_inside_numbered_step_is_fine() -> None:
    src = "1. 단계\n\n   ::: why\n   이유\n   :::\n\n- 글머리\n\n  ::: why\n  이유\n  :::\n"

    assert [(i.code, i.line) for i in check_dialect(parse_document(src))] == [("why_outside_list", 8)]


def test_clean_dialect_has_no_issues() -> None:
    src = (
        "---\ndoc_no: SOP-001\n---\n## 1 목적 {#b-aaaa}\n\n:icon[goggles] 착용 ![그림](asset:a-abcd1234) {#b-bbbb}\n\n"
        "::: note\n참고\n:::\n\n| a | b |\n|---|---|\n| x || \n"
    )

    assert check_dialect(parse_document(src)) == []
