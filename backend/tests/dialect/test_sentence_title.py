"""Sentence title tests (D54) — a heading that ends like a sentence is marked in the tree and drawn at normal weight; it stays a heading for everything else."""

import pytest

from app.dialect import build_doc_tree, parse_document, render_html
from app.templates.numbering import check_numbering
from tests.pairs import check_bodies


def read_headings(source: str) -> list[dict]:
    return [block for block in build_doc_tree(parse_document(source), steps="clause")["blocks"] if block["t"] == "heading"]


@pytest.mark.parametrize(
    ("title", "is_sentence"),
    [
        ("Weigh the sample.", True),
        ("시료를 칭량한다.", True),
        ("시료를 칭량한다。", True),
        ("Is the balance level?", True),
        ("Weigh the sample", False),  # 끝맺음이 없다
        ("5.1.6.", False),  # 글자가 없다
        ("**Weigh**", False),
        ("2.5 mL", False),
        ("Weighing, sieving, etc.", False),  # 줄임말의 마침표
        ("Form No.", False),
        ("Adjust to pH 7.", True),
        ("**Weigh** the sample.", True),
    ],
)
def test_only_a_title_that_ends_like_a_sentence_is_marked(title: str, is_sentence: bool) -> None:
    [heading] = read_headings(f"## {title}\n")

    assert heading.get("sentence", False) is is_sentence


def test_the_preview_marks_the_heading_with_a_class_and_keeps_its_tag() -> None:
    html = render_html(build_doc_tree(parse_document("## Weigh the sample. {#b-h001}\n\n## Scope {#b-h002}\n"), steps="clause"), icons={})

    assert '<h2 data-line="0" data-block-id="b-h001" class="md-sentence">Weigh the sample.</h2>' in html
    assert '<h2 data-line="2" data-block-id="b-h002">Scope</h2>' in html


def test_the_numbering_and_pair_checks_still_read_it_as_a_heading() -> None:
    parsed = parse_document("# Purpose.\n\n### Weigh the sample.\n")

    assert [issue.code for issue in check_numbering(parsed, severity="block")] == ["heading_skip_level"]
    assert check_bodies("## 시료를 칭량한다. {#b-h001}\n", "## Weigh the sample. {#b-h001}\n") == []
    assert [code for code, _, _ in check_bodies("# 시료를 칭량한다. {#b-h001}\n", "## Weigh the sample. {#b-h001}\n")] == ["pair_heading"]
