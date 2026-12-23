"""Flowchart compare tests — marks on the old and new drawings of a changed flowchart block, layout-only changes, and the plain text compare when a drawing is missing."""

from fastapi.testclient import TestClient

from app.dialect import parse_document
from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.svg import FlowMarks, render_svg
from app.dialect.flowchart.view import read_flowchart_block
from app.documents.compare import BlockDiff, CompareText, compare_documents
from app.documents.models import Revision
from app.documents.router import _build_block_diff_outs
from app.documents.schemas import BlockDiffOut
from tests.documents import as_user, get_source, list_snapshots, post_doc, save_and_read

BASE = 'flowchart TD\n    a(["시작"])\n    b["칭량한다"]\n    c{"적합한가"}\n    d(["끝"])\n    a --> b\n    b --> c\n    c -->|"예"| d'


def build_source(chart: str) -> str:
    return f"# 목적 {{#b-h001}}\n\n{{#b-f001}}\n```mermaid\n{chart}\n```\n"


def compare_charts(old: str, new: str) -> BlockDiff:
    diffs = compare_documents(parse_document(build_source(old)), parse_document(build_source(new)), icons={}, old_steps="clause", new_steps="clause")
    return next(diff for diff in diffs if diff.block_id == "b-f001")


def read_out(old: str, new: str) -> BlockDiffOut:
    """원문 둘에서 그 흐름도의 응답 꼴 — 글과 번호 세는 법만 본다."""
    sides = (CompareText(Revision(), None, source, "clause") for source in (old, new))
    return next(block for block in _build_block_diff_outs(*sides, {}) if block.block_id == "b-f001")


def read_classes(html: str | None) -> list[str]:
    assert html is not None
    names = [part.split('"')[0] for part in html.split('class="')[1:]]
    return [name for name in names if any(f"md-flow-{kind}" in name for kind in ("added", "removed", "changed"))]


def test_an_added_box_and_arrow_are_marked_on_the_new_drawing_only() -> None:
    new = BASE.replace("c -->|", 'e["새 단계"]\n    c --> e\n    c -->|')

    diff = compare_charts(BASE, new)

    assert diff.layout_only is False
    assert diff.old_marks == ()
    assert [(note.kind, note.part, note.text) for note in diff.new_marks or ()] == [("added", "box", "새 단계"), ("added", "arrow", "적합한가 → 새 단계")]
    assert 'md-flow-box md-flow-added" data-box-id="e"' in (diff.new_html or "")
    assert "md-flow-added" not in (diff.old_html or "")
    assert read_classes(diff.new_html).count("md-flow-line md-flow-added") == 1


def test_a_removed_box_is_marked_on_the_old_drawing_only() -> None:
    old = BASE.replace("c -->|", 'e["지울 단계"]\n    c --> e\n    c -->|')

    diff = compare_charts(old, BASE)

    assert [(note.kind, note.part) for note in diff.old_marks or ()] == [("removed", "box"), ("removed", "arrow")]
    assert diff.new_marks == ()
    assert 'md-flow-box md-flow-removed" data-box-id="e"' in (diff.old_html or "")
    assert "md-flow-removed" not in (diff.new_html or "")


def test_a_box_whose_text_changed_is_marked_changed_on_both_drawings() -> None:
    diff = compare_charts(BASE, BASE.replace("칭량한다", "정확히 칭량한다"))

    assert [(note.kind, note.text) for note in diff.old_marks or ()] == [("changed", "칭량한다")]
    assert [(note.kind, note.text) for note in diff.new_marks or ()] == [("changed", "정확히 칭량한다")]
    assert 'md-flow-box md-flow-changed" data-box-id="b"' in (diff.old_html or "")
    assert 'md-flow-box md-flow-changed" data-box-id="b"' in (diff.new_html or "")


def test_a_box_whose_kind_changed_is_marked_changed() -> None:
    diff = compare_charts(BASE, BASE.replace('b["칭량한다"]', 'b{"칭량한다"}'))

    assert [(note.kind, note.part) for note in diff.old_marks or ()] == [("changed", "box")]
    assert 'md-flow-box md-flow-changed" data-box-id="b"' in (diff.new_html or "")


def test_a_box_whose_link_changed_is_marked_changed() -> None:
    diff = compare_charts(BASE, BASE + '\n    click b href "#b-h001"')

    assert diff.layout_only is False and [(note.kind, note.part, note.text) for note in diff.new_marks or ()] == [("changed", "box", "칭량한다")]
    assert 'md-flow-box md-flow-changed" data-box-id="b" data-ref="b-h001"' in (diff.new_html or "") and "data-ref" not in (diff.old_html or "")


def test_an_arrow_whose_text_changed_marks_the_line_head_and_label() -> None:
    diff = compare_charts(BASE, BASE.replace('|"예"|', '|"적합"|'))

    assert [(note.kind, note.part, note.text) for note in diff.new_marks or ()] == [("changed", "arrow", "적합한가 → 끝: 적합")]
    assert read_classes(diff.new_html) == ["md-flow-line md-flow-changed", "md-flow-head md-flow-changed", "md-flow-label md-flow-changed"]
    assert read_classes(diff.old_html) == ["md-flow-line md-flow-changed", "md-flow-head md-flow-changed", "md-flow-label md-flow-changed"]


def test_a_reversed_arrow_is_removed_on_the_old_and_added_on_the_new_drawing() -> None:
    diff = compare_charts(BASE, BASE.replace("a --> b", "b --> a"))

    assert [(note.kind, note.part, note.text) for note in diff.old_marks or ()] == [("removed", "arrow", "시작 → 칭량한다")]
    assert [(note.kind, note.part, note.text) for note in diff.new_marks or ()] == [("added", "arrow", "칭량한다 → 시작")]
    assert diff.layout_only is False
    assert 'class="md-flow-box md-flow-' not in (diff.old_html or "")  # 상자는 그대로


def test_two_boxes_with_the_same_text_are_told_apart_by_id() -> None:
    old = 'flowchart TD\n    a["확인"]\n    b["확인"]\n    a --> b'

    diff = compare_charts(old, old.replace('b["확인"]', 'b["다시 확인"]'))

    assert [(note.kind, note.text) for note in diff.new_marks or ()] == [("changed", "다시 확인")]
    assert 'md-flow-box md-flow-changed" data-box-id="b"' in (diff.new_html or "")
    assert 'md-flow-box" data-box-id="a"' in (diff.new_html or "")


def test_only_the_place_or_the_direction_changing_is_layout_only() -> None:
    placed = compare_charts(BASE, BASE.replace("flowchart TD", "flowchart TD\n    %% grid a:1,1 b:2,1 c:3,1 d:3,2"))
    turned = compare_charts(BASE, BASE.replace("flowchart TD", "flowchart LR"))

    for diff in (placed, turned):
        assert diff.status == "changed"
        assert diff.layout_only is True
        assert (diff.old_marks, diff.new_marks) == (None, None)
        assert "md-flow-added" not in (diff.new_html or "") and "md-flow-changed" not in (diff.new_html or "")


def test_a_note_line_that_leaves_the_drawing_alone_is_not_layout_only() -> None:
    diff = compare_charts(BASE, BASE.replace("flowchart TD", "flowchart TD\n    %% 메모"))

    assert diff.status == "changed"
    assert diff.layout_only is False
    assert diff.words is not None


def test_a_drawing_without_marks_is_the_one_the_preview_draws() -> None:
    chart, _ = read_flowchart(BASE)
    assert chart is not None
    drawing = draw_flowchart(chart)

    assert render_svg(drawing, FlowMarks()) == render_svg(drawing) == render_svg(drawing, None)
    assert "md-flow-added" not in render_svg(drawing)
    same = compare_charts(BASE, BASE)
    assert same.status == "same" and same.old_html == same.new_html and same.old_marks is None


def test_a_flowchart_that_cannot_be_drawn_on_one_side_compares_as_text() -> None:
    broken = "flowchart TD"  # 상자가 없어 읽기부터 못 읽는다 — 그릴 수 있는 쪽이 하나뿐인 갈래
    assert read_flowchart_block(broken).svg is None and read_flowchart_block(BASE).svg is not None

    diff = compare_charts(BASE, broken)

    assert diff.status == "changed"
    assert (diff.layout_only, diff.old_marks, diff.new_marks) == (False, None, None)
    assert diff.words is not None and read_classes(diff.new_html) == read_classes(diff.old_html) == []


def test_a_flowchart_that_cannot_be_drawn_on_either_side_compares_as_text() -> None:
    old = "flowchart TD\n    subgraph s\n    end"

    diff = compare_charts(old, old + "\n    subgraph t\n    end")

    assert (diff.layout_only, diff.old_marks, diff.new_marks) == (False, None, None)
    assert diff.words is not None


def test_a_flowchart_inside_a_list_item_is_marked_too() -> None:
    def wrap(chart: str) -> str:
        body = "\n".join(f"  {line}" for line in f"```mermaid\n{chart}\n```".split("\n"))
        return f"- 항목 {{#b-i001}}\n\n  {{#b-f001}}\n{body}\n"

    diffs = compare_documents(parse_document(wrap(BASE)), parse_document(wrap(BASE.replace("칭량한다", "정확히 칭량한다"))), icons={}, old_steps="clause", new_steps="clause")

    flow = next(diff for diff in diffs if diff.block_id == "b-f001")
    assert "md-flow-changed" in (flow.new_html or "") and "<li" in (flow.new_html or "")


def test_the_compare_api_shapes_marks_and_layout_only() -> None:
    marked = read_out(build_source(BASE), build_source(BASE.replace("칭량한다", "정확히 칭량한다")))
    placed = read_out(build_source(BASE), build_source(BASE.replace("flowchart TD", "flowchart LR")))

    assert marked.model_dump()["new_marks"] == [{"kind": "changed", "part": "box", "text": "정확히 칭량한다", "box_kind": "process"}]
    assert (marked.layout_only, placed.layout_only, placed.old_marks) == (False, True, None)


def test_the_compare_api_sends_the_new_fields(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    created = get_source(client, ids, "qa.member")["source"]
    save_and_read(client, ids, created + "\n" + build_source(BASE).split("\n\n", 1)[1])
    [snapshot] = [s for s in list_snapshots(client, ids) if s["reason"] == "created"]

    r = client.get("/api/compare", params={"lang": "ko", "old": f"snap-{snapshot['id']}", "new": f"rev-{ids.revision_id}"}, headers=as_user("qa.member"))

    assert r.status_code == 200, r.text
    flow = next(block for block in r.json()["blocks"] if block["status"] == "added" and "flowchart" in block["new_source"])
    assert (flow["layout_only"], flow["old_marks"], flow["new_marks"]) == (False, None, None)


def test_a_changed_order_of_lines_is_not_layout_only() -> None:
    pinned = BASE.replace("flowchart TD", "flowchart TD\n    %% grid a:1,1 b:2,1 c:3,1 d:4,1")
    lines = pinned.split("\n")
    arrows = [line for line in lines if "-->" in line]
    rest = [line for line in lines if "-->" not in line]
    reordered = "\n".join([*rest, *arrows[1:], arrows[0]])

    diff = compare_charts(pinned, reordered)

    assert diff.status == "changed"
    assert (diff.layout_only, diff.old_marks, diff.new_marks) == (False, None, None)


def test_a_line_the_reader_skips_changing_is_not_called_layout_only() -> None:
    old = BASE.replace("flowchart TD", "flowchart TD\n    %% grid a:1,1 b:2,1 c:3,1 d:3,2")
    new = old.replace("a --> b", "a --> b\n    style a fill:#fff")

    assert read_flowchart_block(new).svg is not None
    diff = compare_charts(old.replace("%% grid a:1,1 b:2,1 c:3,1 d:3,2", ""), new)

    assert diff.layout_only is False


def test_a_box_whose_kind_only_changed_says_the_kind_on_each_side() -> None:
    diff = compare_charts(BASE, BASE.replace('b["칭량한다"]', 'b{"칭량한다"}'))

    assert [(note.text, note.box_kind) for note in diff.old_marks or ()] == [("칭량한다", "process")]
    assert [(note.text, note.box_kind) for note in diff.new_marks or ()] == [("칭량한다", "decision")]


def test_parallel_arrows_are_paired_by_equal_text_first() -> None:
    two = 'flowchart TD\n    a{"적합?"}\n    b["끝"]\n    a -->|"예"| b\n    a -->|"아니오"| b'
    swapped = 'flowchart TD\n    a{"적합?"}\n    b["끝"]\n    a -->|"아니오"| b\n    a -->|"예"| b'
    one = 'flowchart TD\n    a{"적합?"}\n    b["끝"]\n    a -->|"아니오"| b'

    assert [(note.kind, note.text) for note in compare_charts(two, swapped).old_marks or ()] == []
    removed = compare_charts(two, one)
    added = compare_charts(one, two)

    assert [(note.kind, note.text) for note in removed.old_marks or ()] == [("removed", "적합? → 끝: 예")]
    assert [(note.kind, note.text) for note in added.new_marks or ()] == [("added", "적합? → 끝: 예")]


def test_the_notes_stay_short_for_a_big_flowchart() -> None:
    long_a, long_b = "가" * 500, "나" * 500

    def chart(label: str) -> str:
        arrows = "\n".join(f'    a -->|"{label}{n}"| b' for n in range(120))
        return f'{{#b-f001}}\n```mermaid\nflowchart TD\n    a["{long_a}"]\n    b["{long_b}"]\n{arrows}\n```\n'

    diff = read_out(chart("x"), chart("y"))

    notes = [*(diff.old_marks or []), *(diff.new_marks or [])]
    assert len(notes) == 240  # 옛 120 지움 + 새 120 더함
    assert max(len(note.text) for note in notes) <= 70  # 양 끝 이름 둘 30자씩 + 화살표 글 30자까지, 상자 글 500자를 되풀이하지 않는다
    assert sum(len(note.text) for note in notes) < 20_000
