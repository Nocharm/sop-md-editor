"""변경 추적 — 모두 수락한 모습으로 읽고 수를 센다(지운 문단은 번호를 먹지 않는다)."""

from app.word.types import Run
from tests.word import docx_factory as f
from tests.word.helpers import iter_paragraphs, iter_tables, read_body, text_of


def texts(tree) -> list[str]:  # type: ignore[no-untyped-def]
    return [text_of(p) for p in iter_paragraphs(tree.body)]


def test_insertions_are_kept_and_deletions_are_dropped_and_counted() -> None:
    body = f.tracked_paragraph(f.run("세척 노즐을 ") + f.inserted("매일") + f.deleted("매주") + f.run(" 점검한다."))

    tree = read_body(body)

    assert texts(tree) == ["세척 노즐을 매일 점검한다."]
    assert (tree.revisions.insertions, tree.revisions.deletions, tree.revisions.get_total()) == (1, 1, 2)


def test_moves_count_once_per_named_range_and_keep_the_new_place() -> None:
    body = (
        f.move_range("moveFrom", "mv1", f.moved_paragraph("moveFrom", "옛 자리"))
        + f.p("가운데")
        + f.move_range("moveTo", "mv1", f.moved_paragraph("moveTo", "새 자리"))
    )

    tree = read_body(body)

    assert texts(tree) == ["가운데", "새 자리"]
    assert tree.revisions.moves == 1


def test_format_change_records_are_dropped_and_counted() -> None:
    tree = read_body(f.tracked_paragraph(f.format_changed("서식만 바뀜")))

    assert tree.revisions.format_changes == 1
    assert first_run(tree) == Run("서식만 바뀜", bold=True)


def first_run(tree):  # type: ignore[no-untyped-def]
    return next(iter_paragraphs(tree.body)).runs[0]


def test_a_paragraph_deleted_whole_vanishes_and_does_not_take_a_number() -> None:
    lists = f.make_list(1, [("decimal", "%1.")], [1])
    gone = f.tracked_paragraph(f.deleted("지운 문단"), mark_kind="del", num_id=1)
    body = f.numbered("첫째", 1) + gone + f.numbered("둘째", 1)

    tree = read_body(body, numbering=lists)

    assert [(text_of(p), p.number.label) for p in iter_paragraphs(tree.body)] == [("첫째", "1."), ("둘째", "2.")]  # type: ignore[union-attr]


def test_deleted_table_row_is_dropped() -> None:
    kept = f.make_row(["남는", "행"])
    gone = '<w:tr><w:trPr><w:del w:id="5" w:author="S" w:date="2026-12-01T00:00:00Z"/></w:trPr><w:tc>' + f.p("지운") + "</w:tc></w:tr>"

    (table,) = iter_tables(read_body(f.make_grid_table(2, kept + gone)).body)

    assert len(table.rows) == 1


def test_inserted_paragraph_mark_with_no_text_change_counts() -> None:
    tree = read_body(f.tracked_paragraph("", mark_kind="ins") + f.p("본문"))

    assert tree.revisions.insertions == 1
