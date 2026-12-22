"""도형 흐름도 → 흐름도 초안 — 붙은 선 · 떨어진 선 · 촉 없는 선 · 꺾인 선 · 묶음 · 되돌아가는 화살표 · 한도 · 화살표 글 · 두 언어 맞춤, 그리고 4단계가 이슈 없이 읽고 그린다."""

import dataclasses

from app.dialect import build_doc_tree, parse_document
from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.mermaid import format_flowchart, read_flowchart
from app.dialect.flowchart.types import MAX_BOXES, Arrow, Box, Flowchart
from app.word.audit import find_lost, list_units
from app.word.flow import FlowDraft, find_flows, match_flow_boxes, read_flow
from app.word.types import DrawingRef, Paragraph, Run, Shape, ShapeDrawing
from tests.word import docx_factory as f
from tests.word import shapes
from tests.word.converting import convert, convert_body, list_codes
from tests.word.helpers import iter_paragraphs, read_body

W, H = 1_828_800, 457_200  # 상자 크기(EMU)


def text_nodes(text: str) -> tuple[Paragraph, ...]:
    return tuple(Paragraph(runs=(Run(line),), path="p") for line in text.split("\n")) if text else ()


def box(ident: int, geom: str, x: int, y: int, text: str, *, w: int = W, h: int = H, line: bool = True) -> Shape:
    return Shape(str(ident), geom, x, y, w, h, has_line=line, nodes=text_nodes(text))


def link(x: int, y: int, w: int, h: int, *, start: int | None = None, end: int | None = None, tail: str = "triangle", head: str = "", **kwargs: object) -> Shape:
    return Shape("", "straightConnector1", x, y, w, h, is_connector=True, tail_end=tail, head_end=head, start_id=None if start is None else str(start), end_id=None if end is None else str(end), **kwargs)  # type: ignore[arg-type]


def canvas(*items: Shape, size: tuple[int, int] = (6_000_000, 6_000_000)) -> ShapeDrawing:
    return ShapeDrawing(size[0], size[1], tuple(items))


def column(count: int, *, glued: bool = True, tail: str = "triangle", head: str = "") -> list[Shape]:
    """위에서 아래로 상자 count개(가운데 상자는 처리, 처음은 시작, 끝은 끝)와 사이의 세로선."""
    out: list[Shape] = []
    for i in range(count):
        geom = "flowChartTerminator" if i in (0, count - 1) else "flowChartProcess"
        out.append(box(i + 1, geom, 1_000_000, i * 900_000, f"단계 {i + 1}"))
    for i in range(count - 1):
        out.append(link(1_000_000 + W // 2, i * 900_000 + H, 0, 900_000 - H, start=i + 1 if glued else None, end=i + 2 if glued else None, tail=tail, head=head))
    return out


def read(*items: Shape, size: tuple[int, int] = (6_000_000, 6_000_000)) -> FlowDraft:
    draft = read_flow(canvas(*items, size=size))
    assert draft is not None
    return draft


def assert_reads_clean(draft: FlowDraft) -> None:
    """4단계가 이슈 없이 읽고, 다시 쓰면 같은 글이고, 그림이 실패하지 않는다."""
    written = format_flowchart(draft.chart)
    chart, issues = read_flowchart(written)
    assert chart is not None and [i for i in issues if i.severity == "block"] == []
    assert format_flowchart(chart) == written
    assert draw_flowchart(chart).w > 0


def graph(chart: Flowchart) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    return [(b.id, b.kind, b.text) for b in chart.boxes], [(a.source, a.target, a.text) for a in chart.arrows]


def test_glued_connectors_make_the_flowchart_with_labels_and_cells() -> None:
    (drawing,) = (r.drawing for p in iter_paragraphs(read_body(f"<w:p>{f.make_canvas_run(shapes.flow_shapes(True, glued=True))}</w:p>").body) for r in p.runs if isinstance(r, DrawingRef))

    draft = read_flow(drawing)

    assert draft is not None and (draft.guessed, draft.loose, draft.rest) == (0, 0, ())
    assert graph(draft.chart) == (
        [("n1", "terminal", "시작"), ("n2", "process", "장비 상태 확인"), ("n3", "decision", "이상 있음?"), ("n4", "process", "작업 시작"), ("n5", "process", "담당 부서에 알림"), ("n6", "terminal", "끝")],
        [("n1", "n2", ""), ("n2", "n3", ""), ("n3", "n5", "예"), ("n3", "n4", "아니오"), ("n5", "n6", ""), ("n4", "n6", "")],
    )
    assert draft.chart.direction == "TD"
    assert dict(draft.chart.cells) == {"n1": (1, 1), "n2": (2, 1), "n3": (3, 1), "n4": (3, 2), "n5": (4, 1), "n6": (5, 1)}
    assert_reads_clean(draft)


def test_loose_connectors_find_the_nearest_boxes_and_count_the_guess() -> None:
    glued = read_flow(canvas(*(box(0, "rect", 0, 0, "x"),)))
    assert glued is None  # 상자 하나는 흐름도가 아니다
    (a,) = (r.drawing for p in iter_paragraphs(read_body(f"<w:p>{f.make_canvas_run(shapes.flow_shapes(True, glued=True))}</w:p>").body) for r in p.runs if isinstance(r, DrawingRef))
    (b,) = (r.drawing for p in iter_paragraphs(read_body(f"<w:p>{f.make_canvas_run(shapes.flow_shapes(True, glued=False))}</w:p>").body) for r in p.runs if isinstance(r, DrawingRef))

    one, two = read_flow(a), read_flow(b)

    assert one is not None and two is not None
    assert graph(two.chart) == graph(one.chart)
    assert (one.guessed, two.guessed) == (0, 6)


def test_lines_without_arrowheads_run_top_to_bottom_and_are_counted_as_guesses() -> None:
    items = column(3, glued=False, tail="")
    items[3] = dataclasses.replace(items[3], flip_v=True)  # 아래에서 위로 그린 선도 위 → 아래로 본다

    draft = read(*items)

    assert graph(draft.chart)[1] == [("n1", "n2", ""), ("n2", "n3", "")]
    assert draft.guessed == 2


def test_a_line_with_only_a_head_points_backwards() -> None:
    draft = read(*column(3, tail="", head="triangle"))

    assert graph(draft.chart)[1] == [("n2", "n1", ""), ("n3", "n2", "")]


def test_a_bent_connector_turned_ninety_degrees_still_joins_the_right_boxes() -> None:
    # 시작 (500 000, 457 200) → 끝 (3 500 000, 2 000 000). Word는 이런 선을 폭 · 높이를 바꿔 쓰고 90도 돌려 놓는다 — 저장된 틀의 가운데는 (2 000 000, 1 228 600)
    items = [
        box(1, "flowChartTerminator", 0, 0, "시작", w=1_000_000), box(2, "flowChartProcess", 3_000_000, 2_000_000, "확인", w=1_000_000), box(3, "flowChartTerminator", 3_000_000, 3_000_000, "끝", w=1_000_000),
        link(3_500_000, 2_457_200, 0, 542_800),
        Shape("", "bentConnector3", 1_228_600, -271_400, 1_542_800, 3_000_000, is_connector=True, tail_end="triangle", rot=90.0, flip_v=True),
    ]

    draft = read(*items)

    assert graph(draft.chart)[1] == [("n2", "n3", ""), ("n1", "n2", "")]
    assert (draft.loose, draft.guessed) == (0, 2)


def test_shapes_inside_a_group_keep_their_places() -> None:
    plain = read_body(f"<w:p>{f.make_canvas_run(shapes.flow_shapes(True, glued=True))}</w:p>")
    grouped = read_body(f"<w:p>{f.make_canvas_run(shapes.flow_shapes(True, glued=True), grouped=True)}</w:p>")
    (one,) = (r.drawing for p in iter_paragraphs(plain.body) for r in p.runs if isinstance(r, DrawingRef))
    (two,) = (r.drawing for p in iter_paragraphs(grouped.body) for r in p.runs if isinstance(r, DrawingRef))

    first, second = read_flow(one), read_flow(two)

    assert first is not None and second is not None
    assert format_flowchart(first.chart) == format_flowchart(second.chart)


def test_a_retry_arrow_back_up_is_kept_and_the_drawing_succeeds() -> None:
    items = column(4)
    items.append(link(1_000_000 + W, 2_700_000, 700_000, 0, start=3, end=2, flip_v=True))  # 셋째 → 둘째로 되돌아간다

    draft = read(*items)

    assert ("n3", "n2", "") in graph(draft.chart)[1]
    assert_reads_clean(draft)
    assert [i.code for i in read_flowchart(format_flowchart(draft.chart))[1]] == []


def test_a_text_box_without_border_labels_the_nearest_arrow_and_decisions_come_first() -> None:
    items = [
        box(1, "flowChartDecision", 1_000_000, 0, "합격?", h=700_000), box(2, "flowChartProcess", 1_000_000, 1_500_000, "출고"), box(3, "flowChartProcess", 3_500_000, 0, "재작업"),
        link(1_000_000 + W // 2, 700_000, 0, 800_000, start=1, end=2), link(2_828_800, 350_000, 671_200, 0, start=1, end=3),
        box(11, "rect", 1_600_000, 900_000, "예", w=300_000, h=250_000, line=False), box(12, "rect", 2_900_000, 100_000, "아니오", w=500_000, h=250_000, line=False),
    ]

    draft = read(*items)

    assert graph(draft.chart)[1] == [("n1", "n3", "예"), ("n1", "n2", "아니오")]  # n2 = 재작업(위 줄 오른쪽), n3 = 출고
    assert draft.rest == ()


def test_a_text_that_cannot_find_an_arrow_stays_as_text_for_the_caller() -> None:
    items = [*column(3), box(20, "rect", 5_500_000, 5_500_000, "참고: 전원 확인", w=300_000, h=250_000, line=False)]

    draft = read(*items)

    assert draft.rest == ("참고: 전원 확인",)
    assert all(arrow.text == "" for arrow in draft.chart.arrows)


def test_a_box_with_several_paragraphs_keeps_its_lines() -> None:
    items = column(3)
    items[1] = dataclasses.replace(items[1], nodes=text_nodes("7.1.1 점검\n  온도   확인  "))

    draft = read(*items)

    assert draft.chart.boxes[1].text == "7.1.1 점검\n온도 확인"
    assert_reads_clean(draft)


def test_not_a_flowchart_stays_as_it_was() -> None:
    assert read_flow(canvas(*column(2))) is None  # 상자 둘
    assert read_flow(canvas(*[s for s in column(4) if not s.is_connector])) is None  # 선 없음
    mostly_loose = [s for s in column(4)]
    mostly_loose[4:] = [link(5_000_000, 0, 10, 10) for _ in range(2)] + [mostly_loose[4]]
    assert read_flow(canvas(*mostly_loose)) is None  # 선 셋 가운데 둘을 못 이음(절반 넘음)
    assert read_flow(canvas(*column(4), Shape("", "pic", 0, 0, 100, 100))) is None  # 사진이 든 그림
    assert read_flow(canvas(*column(4), Shape("", "unknown:chart", 0, 0, 100, 100))) is None


def test_over_the_box_limit_is_not_a_flowchart() -> None:
    assert read_flow(canvas(*column(MAX_BOXES), size=(20_000_000, 60_000_000))) is not None
    assert read_flow(canvas(*column(MAX_BOXES + 1), size=(20_000_000, 60_000_000))) is None


def test_floating_shapes_join_only_by_their_ids() -> None:
    drawings = [ShapeDrawing(W, H, (item,)) for item in [box(1, "flowChartTerminator", 0, 0, "시작"), box(2, "flowChartProcess", 0, 0, "확인"), box(3, "flowChartTerminator", 0, 0, "끝"), link(0, 0, 10, 10, start=1, end=2), link(0, 0, 10, 10, start=2, end=3)]]

    (found,) = find_flows(drawings)

    assert isinstance(found, FlowDraft)
    assert graph(found.chart) == ([("n1", "terminal", "시작"), ("n2", "process", "확인"), ("n3", "terminal", "끝")], [("n1", "n2", ""), ("n2", "n3", "")])
    assert dict(found.chart.cells) == {}  # 자리를 몰라 자리 줄이 없다
    loose = [dataclasses.replace(d, shapes=(dataclasses.replace(d.shapes[0], start_id=None, end_id=None),)) if d.shapes[0].is_connector else d for d in drawings]
    assert find_flows(loose) == [loose]  # 붙은 도형 없이는 잇지 못한다


def test_a_drawing_that_is_not_a_flowchart_stays_in_the_plain_list() -> None:
    chart = canvas(*column(3))
    photo = canvas(box(1, "rect", 0, 0, "밸브 A"), Shape("", "pic", 0, 0, 100, 100))

    found = find_flows([photo, chart])

    assert [type(item).__name__ for item in found] == ["list", "FlowDraft"]
    assert found[0] == [photo]


def test_the_converted_document_keeps_every_box_text_and_reports_the_draft() -> None:
    draft = convert(shapes.build_shapes()["SHAPE_4_flowcharts.docx"], file_name="s.docx")

    source = draft.sources[0].text
    assert "text_lost" not in list_codes(draft) and list_codes(draft).count("flow_draft") == 3
    for text in ("시작", "장비 상태 확인", "이상 있음?", "아니오", "작업 시작", "예", "담당 부서에 알림", "끝", "공정 결과"):
        assert text in source
    assert [(i.code, i.level) for i in draft.report if i.code == "flow_draft"] == [("flow_draft", "must")] * 3


def test_the_audit_counts_flowchart_box_texts_as_source_texts() -> None:
    draft = convert(shapes.build_shapes()["SHAPE_4_flowcharts.docx"], file_name="s.docx")
    units = list_units(build_doc_tree(parse_document(draft.sources[0].text)))

    assert find_lost(["장비 상태 확인", "아니오"], units) == []
    assert [text for text, _ in find_lost(["없는 상자"], units)] == ["없는 상자"]


def test_a_flowchart_in_a_table_cell_stays_a_line_of_text() -> None:
    canvas_xml = f.make_canvas_run(shapes.flow_shapes(True, glued=True))
    body = shapes.table(2, shapes.row("구분", "그림", header=True), shapes.row("흐름", shapes.cell(f"<w:p>{canvas_xml}</w:p>")))

    draft = convert_body(body)

    assert "mermaid" not in draft.sources[0].text and "flow_draft" not in list_codes(draft)
    assert "시작 / 장비 상태 확인" in draft.sources[0].text


def test_ids_of_two_languages_are_matched_by_place() -> None:
    ko = read(*column(4)).chart
    en_items = [dataclasses.replace(s, nodes=text_nodes(f"Step {s.shape_id}")) if not s.is_connector else s for s in column(4)]
    en = read(*reversed(en_items)).chart  # 그린 차례가 달라도 칸으로 맞춘다
    scrambled = dataclasses.replace(en, boxes=tuple(dataclasses.replace(b, id=f"q{i}") for i, b in enumerate(en.boxes)), arrows=tuple(Arrow(f"q{int(a.source[1:]) - 1}", f"q{int(a.target[1:]) - 1}") for a in en.arrows), cells={f"q{int(k[1:]) - 1}": v for k, v in en.cells.items()})

    matched = match_flow_boxes(ko, scrambled)

    assert [b.id for b in matched.boxes] == [b.id for b in ko.boxes]
    assert sorted((a.source, a.target) for a in matched.arrows) == sorted((a.source, a.target) for a in ko.arrows)
    assert dict(matched.cells) == dict(ko.cells)


def test_a_box_without_a_partner_gets_a_new_id_that_does_not_collide() -> None:
    ko = Flowchart("TD", (Box("n1", "process", "가"), Box("n2", "process", "나")), (Arrow("n1", "n2"),), {"n1": (1, 1), "n2": (2, 1)})
    en = Flowchart("TD", (Box("n1", "process", "A"), Box("n2", "process", "B"), Box("n3", "process", "C")), (Arrow("n1", "n3"),), {"n1": (1, 1), "n2": (3, 1), "n3": (2, 1)})

    matched = match_flow_boxes(ko, en)

    ids = [b.id for b in matched.boxes]
    assert ids[0] == "n1" and ids[2] == "n2" and ids[1] not in ("n1", "n2") and len(set(ids)) == 3
    assert (matched.arrows[0].source, matched.arrows[0].target) == ("n1", "n2")
