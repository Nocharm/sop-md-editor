"""실사례 꼴 일곱(합성)을 읽는다 — 꼴마다 나무에 남아야 하는 것."""

import pytest

from app.word.reader import read_word
from app.word.types import DrawingRef, ImageRef, Run, TextBox, WordTree
from tests.word.helpers import iter_paragraphs, iter_tables, text_of
from tests.word.shapes import build_shapes


@pytest.fixture(scope="module")
def trees() -> dict[str, WordTree]:
    return {name.split("_", 2)[1]: read_word(data) for name, data in build_shapes().items()}


def runs_of_kind(tree: WordTree, kind: type) -> list:  # type: ignore[type-arg]
    return [r for p in iter_paragraphs(tree.body) for r in p.runs if isinstance(r, kind)]


def test_there_are_seven_shapes_and_every_one_reads(trees: dict[str, WordTree]) -> None:
    assert sorted(trees) == ["1", "2", "3", "4", "5", "6", "7"]
    assert all(tree.body and tree.raw_texts for tree in trees.values())


def test_shape_1_band_and_step_tables_with_nested_tables_headers_and_icons(trees: dict[str, WordTree]) -> None:
    tree = trees["1"]

    tables = list(iter_tables(tree.body))
    assert len(tables) == 33
    assert any(row.is_header for table in tables for row in table.rows)
    assert any(c.v_merge == "restart" for table in tables for row in table.rows for c in row.cells)
    assert any(c.span > 1 for table in tables for row in table.rows for c in row.cells)
    assert [p.toc_reasons for p in iter_paragraphs(tree.body) if p.toc_reasons][0] == ("style",)
    assert [text_of(p) for h in tree.headers for p in iter_paragraphs(h)] == ["Standard Operating Procedure", "SOP-QA-7001", "Ver. 31.0"]
    assert sorted({i.kind for i in tree.images}) == ["png"]
    sizes = {r.cx for r in runs_of_kind(tree, ImageRef)}
    assert 216000 in sizes  # 두 변 1 cm 미만 — 아이콘 크기


def test_shape_2_interleaved_auto_numbers_superscripts_and_subscripts(trees: dict[str, WordTree]) -> None:
    tree = trees["2"]

    numbered = [(text_of(p), p.number) for p in iter_paragraphs(tree.body) if p.number and p.number.is_clause_text]
    assert [n.label for _, n in numbered][:6] == ["1.", "1.1.", "2.", "2.1.", "2.1.1.", "2.1.2."]
    assert max(n.level for _, n in numbered) == 7  # 8마디
    runs = runs_of_kind(tree, Run)
    assert {(r.text, r.vert) for r in runs if r.vert} == {("6", "sup"), ("o", "sup"), ("2", "sub")}
    assert any(r.bold and r.text in ("START", "시작") for r in runs)
    assert [p.number.label for p in iter_paragraphs(tree.body) if p.number and p.number.fmt == "decimal" and not p.number.is_clause_text][:3] == ["1)", "2)", "3)"]


def test_shape_3_two_column_table_is_the_body(trees: dict[str, WordTree]) -> None:
    tree = trees["3"]

    first_table = next(iter_tables(tree.body))
    assert [text_of(next(iter_paragraphs(c.nodes))) for c in first_table.rows[0].cells] == ["국문", "English"]
    assert first_table.rows[0].is_header is True
    assert first_table.rows[-1].cells[0].nodes[0].runs[0].text.startswith("3.2 측정")  # type: ignore[union-attr]


def test_shape_4_flowcharts_keep_connector_ends_and_the_photo_under_the_shapes(trees: dict[str, WordTree]) -> None:
    tree = trees["4"]

    drawings = [r.drawing for r in runs_of_kind(tree, DrawingRef)]
    assert [len(d.shapes) for d in drawings] == [14, 14, 9, 3]
    glued, loose = drawings[0], drawings[1]
    assert sum(1 for s in glued.shapes if s.is_connector and s.start_id and s.end_id) == 6
    assert sum(1 for s in loose.shapes if s.is_connector and (s.start_id or s.end_id)) == 0
    assert [s.geom for s in drawings[3].shapes][0] == "pic"  # 사진 위 도형 — 사진이 사라지지 않는다
    assert [i.part for i in tree.images] == ["word/media/photo1.png"]
    assert len(runs_of_kind(tree, TextBox)) == 1


def test_shape_5_format_traps_survive(trees: dict[str, WordTree]) -> None:
    tree = trees["5"]

    runs = runs_of_kind(tree, Run)
    symbols = [(r.font, r.text) for r in runs if r.is_symbol]
    assert [font for font, _ in symbols] == ["symbol"] * 4 + ["wingdings"] * 2
    assert [r.text for r in runs if r.hidden] == ["보이지 않는 글"]
    assert any(r.strike for r in runs) and any(r.italic for r in runs)
    assert (tree.revisions.insertions, tree.revisions.deletions) == (1, 1)
    assert "세척 노즐을 매일 점검한다." in [text_of(p) for p in iter_paragraphs(tree.body)]
    assert sorted(i.kind for i in tree.images) == ["emf", "png"]
    assert tree.counts.hidden_chars == len("보이지 않는 글")


def test_shape_6_frame_table_wraps_the_whole_body(trees: dict[str, WordTree]) -> None:
    tables = list(iter_tables(trees["6"].body))

    assert len(tables) == 2  # 틀 표 + 그 안의 값 표
    assert [p.heading_level for p in iter_paragraphs(tables[0].rows[1].cells[0].nodes) if p.heading_level] == [1, 1, 2, 2]


def test_shape_7_numbers_restart_inside_the_appendix(trees: dict[str, WordTree]) -> None:
    labels = [(text_of(p), p.number.label) for p in iter_paragraphs(trees["7"].body) if p.number]

    assert labels[-3:] == [("합성 광도계", "1."), ("모델: 합성-730", "1.1."), ("온도 조절", "1.2.")]
