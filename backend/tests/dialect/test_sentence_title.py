"""Sentence title tests (D54) — a numbered heading that ends like a sentence is marked in the tree and drawn at normal weight; it stays a heading for everything else."""

import pytest

from app.dialect import build_doc_tree, parse_document, render_html
from app.templates.numbering import check_numbering
from tests.pairs import check_bodies


def read_headings(source: str) -> list[dict]:
    return [block for block in build_doc_tree(parse_document(source))["blocks"] if block["t"] == "heading"]


@pytest.mark.parametrize(
    ("title", "is_sentence"),
    [
        ("5.1.1 Weigh the sample.", True),
        ("5.1.2. 시료를 칭량한다.", True),
        ("5.1.3 시료를 칭량한다。", True),
        ("5.1.4 Is the balance level?", True),
        ("5.1.5 Weigh the sample", False),  # 끝맺음이 없다
        ("Weigh the sample.", False),  # 번호가 없다
        ("5.1.6.", False),  # 번호뿐 — 끝 점은 번호의 것
        ("5.1.7 **Weigh**", False),
        ("2.5 mL", False),
        ("5.1.8 Weighing, sieving, etc.", False),  # 줄임말의 마침표
        ("5.1.9 Form No.", False),
        ("5.1.10 Adjust to pH 7.", True),
    ],
)
def test_only_a_numbered_title_that_ends_like_a_sentence_is_marked(title: str, is_sentence: bool) -> None:
    [heading] = read_headings(f"## {title}\n")

    assert heading.get("sentence", False) is is_sentence


def test_the_preview_marks_the_heading_with_a_class_and_keeps_its_tag() -> None:
    html = render_html(build_doc_tree(parse_document("## 5.1.1 Weigh the sample. {#b-h001}\n\n## 5.1.2 Scope {#b-h002}\n")), icons={})

    assert '<h2 data-line="0" data-block-id="b-h001" class="md-sentence">5.1.1 Weigh the sample.</h2>' in html
    assert '<h2 data-line="2" data-block-id="b-h002">5.1.2 Scope</h2>' in html


def test_the_numbering_and_pair_checks_still_read_it_as_a_heading() -> None:
    parsed = parse_document("# 1 Purpose.\n\n## 1.1 Weigh the sample.\n\n## 1.3 Skipped.\n")

    assert [issue.code for issue in check_numbering(parsed, severity="block")] == ["number_out_of_order"]
    assert check_bodies("## 1.1 시료를 칭량한다. {#b-h001}\n", "## 1.1 Weigh the sample. {#b-h001}\n") == []
    assert [code for code, _, _ in check_bodies("## 1.2 시료를 칭량한다. {#b-h001}\n", "## 1.1 Weigh the sample. {#b-h001}\n")] == ["pair_heading"]
