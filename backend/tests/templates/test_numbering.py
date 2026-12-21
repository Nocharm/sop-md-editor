"""Clause number tests — reading, checking and renumbering (headings and depth-seven paragraphs)."""

from app.dialect import apply_edits, parse_document
from app.templates.numbering import check_numbering, read_clause_number, renumber_clauses


def flags(src: str) -> list[tuple[str, int, dict]]:
    return [(i.code, i.line, dict(i.args)) for i in check_numbering(parse_document(src), severity="block")]


def test_read_clause_number() -> None:
    assert read_clause_number("1.2.3. 제목") == ((1, 2, 3), True, 6)
    assert read_clause_number("10 Scope") == ((10,), False, 2)
    assert read_clause_number("1.2제목") is None and read_clause_number("목적") is None and read_clause_number("1.") is None


def test_numbering_flags() -> None:
    src = "# 1 A\n\n## 1.1 B\n\n## 1.3 C\n\n## 1.3 D\n\n# 3 E\n"

    assert flags(src) == [
        ("number_out_of_order", 4, {"expected": "1.2", "found": "1.3"}),
        ("number_duplicate", 6, {"found": "1.3"}),
        ("number_out_of_order", 8, {"expected": "2", "found": "3"}),
    ]


def test_numbering_skip_level_and_level_mismatch() -> None:
    src = "# 1 A\n\n### 1.1.1 B\n\n## 1.1.1 C\n"

    assert flags(src) == [
        ("number_skip_level", 2, {"found": "1.1.1"}),
        ("number_level_mismatch", 4, {"level": 2, "depth": 3}),
        ("number_duplicate", 4, {"found": "1.1.1"}),
    ]


def test_numbering_ignores_unnumbered_and_list_items() -> None:
    src = "# 1 A\n\n# 목적\n\n- 1.1.1.1.1.1.9 목록 안\n\n1.2 짧은 번호 문단\n\n# 2 B\n"

    assert flags(src) == []  # 번호 없는 제목 · 목록 항목 · 7마디 밑 문단은 세지 않는다


def test_renumber_fixes_and_keeps_markers() -> None:
    src = "# 1 A {#b-a001}\n\n## 1.1 B {#b-a002}\n\n## 1.3. C {#b-a003}\n\n# 3 E {#b-a004}\n"

    assert apply_edits(src, renumber_clauses(parse_document(src))) == (
        "# 1 A {#b-a001}\n\n## 1.1 B {#b-a002}\n\n## 1.2. C {#b-a003}\n\n# 2 E {#b-a004}\n"
    )


def test_renumber_is_idempotent_and_clean_text_has_no_edits() -> None:
    src = "# 1 A\n\n## 1.1 B\n\n# 2 C\n"

    assert renumber_clauses(parse_document(src)) == []
    fixed = apply_edits("# 2 A\n\n## 2.4 B\n\n# 9 C\n", renumber_clauses(parse_document("# 2 A\n\n## 2.4 B\n\n# 9 C\n")))
    assert fixed == src and renumber_clauses(parse_document(fixed)) == []


def test_numbered_paragraph_depth_seven() -> None:
    src = "###### 1.1.1.1.1.1 F\n\n1.1.1.1.1.1.1 a\n\n1.1.1.1.1.1.3 b\n"
    issues = check_numbering(parse_document(src), severity="warn")

    assert [(i.code, i.line, dict(i.args)) for i in issues if i.code != "number_skip_level"] == [
        ("number_out_of_order", 4, {"expected": "1.1.1.1.1.1.2", "found": "1.1.1.1.1.1.3"})
    ]


def test_renumber_leaves_skipped_depth_paragraph_alone() -> None:
    src = "# 1 A\n\n1.1.1.1.1.1.1 x\n\n## 1.1 Y\n"

    assert apply_edits(src, renumber_clauses(parse_document(src))) == src
    assert renumber_clauses(parse_document(src)) == []


def test_renumber_depth_seven_paragraphs_under_full_chain() -> None:
    src = "# 1 A\n\n## 1.1 B\n\n### 1.1.1 C\n\n#### 1.1.1.1 D\n\n##### 1.1.1.1.1 E\n\n###### 1.1.1.1.1.1 F\n\n1.1.1.1.1.1.1 a\n\n1.1.1.1.1.1.3 b\n"
    fixed = apply_edits(src, renumber_clauses(parse_document(src)))

    assert fixed.endswith("1.1.1.1.1.1.1 a\n\n1.1.1.1.1.1.2 b\n")
    assert renumber_clauses(parse_document(fixed)) == [] and check_numbering(parse_document(fixed), severity="block") == []
