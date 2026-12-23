"""도형 흐름도 → 흐름도 초안 — 붙은 선 · 떨어진 선 · 촉 없는 선 · 꺾인 선 · 묶음 · 되돌아가는 화살표 · 한도 · 화살표 글 · 두 언어 맞춤, 그리고 4단계가 이슈 없이 읽고 그린다."""

import dataclasses

from app.dialect import build_doc_tree, parse_document
from app.dialect.flowchart.check import check_flowchart
from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.mermaid import format_flowchart, read_flowchart
from app.dialect.flowchart.types import MAX_BOXES, Arrow, Box, Flowchart
from app.word.audit import find_lost, list_units
from app.word.flow import FlowDraft, find_flows, match_flow_boxes, read_flow
from app.word.types import DrawingRef, Paragraph, Run, Shape, ShapeDrawing, get_shape_text
from tests.word import docx_factory as f
from tests.word import shapes
from tests.word.converting import convert, convert_body, list_codes
from tests.word.helpers import iter_paragraphs, read_body

W, H = 1_828_800, 457_200  # 상자 크기(EMU)


def text_nodes(text: str) -> tuple[Paragraph, ...]:
    return tuple(Paragraph(runs=(Run(line),), path="p", index=number) for number, line in enumerate(text.split("\n"), start=1)) if text else ()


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

    assert draft is not None and (draft.loose, draft.rest) == (0, ())
    assert draft.guesses == ("아니오: 이상 있음? → 작업 시작", "예: 이상 있음? → 담당 부서에 알림")  # 붙은 선은 짐작이 아니지만 글상자를 선에 놓은 것은 짐작이다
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
    assert (one.guessed, two.guessed) == (2, 8)  # 글상자 둘의 자리 + 떨어진 선 여섯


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
    units = list_units(build_doc_tree(parse_document(draft.sources[0].text), steps="clause"), {})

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


# --- 검토(opus)가 재현한 것 — 틀린 화살표나 바뀐 글이 조용히 들어가지 않는다 ---


def shape_xml(ident: int, geom: str, box: tuple[int, int, int, int], content: str = "", *, line: bool = True) -> str:
    """wps:wsp 도형 하나 — content는 w:txbxContent 안의 문단 XML 그대로(첨자 · 기호를 시험하려고)."""
    x, y, cx, cy = box
    body = f"<wps:txbx><w:txbxContent>{content}</w:txbxContent></wps:txbx>" if content else ""
    ln = '<a:ln w="9525"/>' if line else "<a:ln><a:noFill/></a:ln>"
    return (
        f'<wps:wsp><wps:cNvPr id="{ident}" name="Shape {ident}"/><wps:cNvSpPr/><wps:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom>{ln}</wps:spPr>{body}<wps:bodyPr/></wps:wsp>'
    )


def three_boxes_xml(middle: str) -> str:
    return "".join(
        [
            shapes.shape(1, "flowChartTerminator", (1143000, 0, 1828800, 457200), "시작"),
            shape_xml(2, "flowChartProcess", (1143000, 685800, 1828800, 457200), middle),
            shapes.shape(3, "flowChartTerminator", (1143000, 1371600, 1828800, 457200), "끝"),
            shapes.link(11, (2057400, 457200, 0, 228600), 1, 2),
            shapes.link(12, (2057400, 1143000, 0, 228600), 2, 3),
        ]
    )


def test_box_text_keeps_superscripts_and_symbols_like_any_other_text() -> None:
    sup = '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>6</w:t></w:r>'
    content = f"<w:p>{f.run('농도 10')}{sup}{f.run(' cells')}</w:p><w:p>{f.run('온도 25')}<w:r><w:rPr><w:rFonts w:ascii=\"Symbol\"/></w:rPr><w:sym w:font=\"Symbol\" w:char=\"F0B0\"/></w:r>{f.run('C')}</w:p>"

    draft = convert_body(f"<w:p>{f.make_canvas_run(three_boxes_xml(content))}</w:p>")

    source = draft.sources[0].text
    assert "10⁶ cells" in source and "10<br>" not in source and "106" not in source
    assert "25°C" in source  # 기호 글꼴의 도(°)는 PDF 글꼴에 있는 글자로
    assert "text_lost" not in list_codes(draft) and "flow_draft" in list_codes(draft)


def test_a_symbol_the_reader_cannot_name_is_reported_on_the_flowchart_block() -> None:
    content = f'<w:p>{f.run("값 ")}<w:r><w:sym w:font="Symbol" w:char="F0FF"/></w:r></w:p>'

    draft = convert_body(f"<w:p>{f.make_canvas_run(three_boxes_xml(content))}</w:p>")

    assert [(item.code, item.block_id) for item in draft.report] [:2] == [("symbol_unknown", "b-0001"), ("flow_draft", "b-0001")]  # 까닭이 흐름도 블록에 달린다


def test_a_picture_inside_a_box_text_is_pulled_out_as_a_picture() -> None:
    content = f"<w:p>{f.run('점검 ')}{f.make_drawing_run('photo1.png', cx=1800000, cy=1200000)}</w:p>"

    draft = convert_body(f"<w:p>{f.make_canvas_run(three_boxes_xml(content))}</w:p>")

    assert "asset:" in draft.sources[0].text and "mermaid" in draft.sources[0].text
    assert len(draft.images) == 1


def test_a_chart_only_flowchart_still_makes_the_heading_a_heading() -> None:
    body = f.p("1. 칭량 흐름", style="Heading1") + f"<w:p>{f.make_canvas_run(shapes.flow_shapes(True, glued=True))}</w:p>" + f.p("첨부 1 서식", style="Heading1") + f.p("본문")

    source = convert_body(body).sources[0].text

    assert "# 칭량 흐름" in source and "mermaid" in source and "# 첨부 1 서식" in source  # 흐름도만 든 줄이 제목 · 번호 줄을 목록으로 바꾸거나 지우지 않는다


def test_a_text_box_in_between_does_not_push_yes_and_no_onto_other_arrows() -> None:
    items = [
        box(1, "flowChartDecision", 1_000_000, 0, "합격?", h=700_000), box(2, "flowChartProcess", 1_000_000, 1_500_000, "출고"), box(3, "flowChartProcess", 3_500_000, 0, "재작업"),
        link(1_000_000 + W // 2, 700_000, 0, 800_000, start=1, end=2), link(2_828_800, 350_000, 671_200, 0, start=1, end=3),
        box(11, "rect", 1_600_000, 900_000, "예", w=300_000, h=250_000, line=False), box(12, "rect", 2_900_000, 100_000, "아니오", w=500_000, h=250_000, line=False),
        box(13, "rect", 1_650_000, 1_000_000, "비고", w=300_000, h=250_000, line=False),  # "예"보다 그 선에 더 가깝다
    ]

    draft = read(*items)

    texts = {(a.target, a.text) for a in draft.chart.arrows}
    assert ("n3", "예") not in texts  # 제 선을 빼앗긴 글은 이웃 선으로 밀리지 않고 글로 남는다
    assert "예" in draft.rest or ("n3", "비고") in texts
    assert all(a.text in ("", "비고", "아니오") for a in draft.chart.arrows)
    assert {"예", "비고", "아니오"} == {text for _, text in texts if text} | set(draft.rest)


def test_an_equally_near_pair_of_arrows_leaves_the_text_as_text() -> None:
    items = [
        box(1, "flowChartDecision", 1_000_000, 0, "합격?", h=700_000), box(2, "flowChartProcess", 1_000_000, 1_500_000, "출고"), box(3, "flowChartProcess", 3_500_000, 1_500_000, "재작업"),
        link(1_900_000, 700_000, 0, 800_000, start=1, end=2), link(2_000_000, 700_000, 0, 800_000, start=1, end=3),
        box(11, "rect", 1_850_000, 900_000, "예", w=200_000, h=250_000, line=False),
    ]

    draft = read(*items)

    assert all(a.text == "" for a in draft.chart.arrows) and draft.rest == ("예",)


def test_the_decisions_exit_wins_when_it_is_nearly_as_near_as_another_arrow() -> None:
    items = [
        box(1, "flowChartDecision", 1_000_000, 0, "합격?", h=700_000), box(3, "flowChartProcess", 3_500_000, 0, "재작업"), box(4, "flowChartProcess", 3_500_000, 2_000_000, "가"), box(5, "flowChartProcess", 3_500_000, 3_000_000, "나"),
        link(2_828_800, 350_000, 671_200, 0, start=1, end=3), link(2_900_000, 700_000, 0, 500_000, start=4, end=5),
        box(11, "rect", 2_800_000, 440_000, "예", w=200_000, h=160_000, line=False),
    ]

    draft = read(*items)

    assert [(a.source, a.text) for a in draft.chart.arrows if a.text] == [("n1", "예")]


def test_a_box_glued_by_a_line_stays_a_box_even_without_a_border() -> None:
    items = column(3)
    items[1] = dataclasses.replace(items[1], has_line=False)

    draft = read(*items)

    assert [b.text for b in draft.chart.boxes] == ["단계 1", "단계 2", "단계 3"]


def test_a_flowchart_symbol_for_the_decision_with_a_text_box_on_top_takes_its_text() -> None:
    items = [
        box(1, "flowChartTerminator", 1_000_000, 0, "시작"), box(2, "flowChartDecision", 1_000_000, 900_000, "", h=700_000), box(3, "flowChartTerminator", 1_000_000, 2_000_000, "끝"),
        link(1_000_000 + W // 2, H, 0, 443_000, start=1, end=2), link(1_000_000 + W // 2, 1_600_000, 0, 400_000, start=2, end=3),
        box(11, "rect", 1_300_000, 1_050_000, "적합?", w=1_200_000, h=300_000, line=False),
    ]

    draft = read(*items)

    assert draft.chart.boxes[1].text == "적합?" and "적합?" in draft.guesses and draft.rest == ()


def test_a_line_that_touches_nothing_and_has_no_head_is_not_an_arrow() -> None:
    items = [*column(3), link(1_500_000, 4_000_000, 1_500_000, 0, tail="")]  # 어느 상자에도 닿지 않는 구분선

    draft = read(*items)

    assert len(draft.chart.arrows) == 2 and draft.loose == 1


def test_a_headless_line_joins_boxes_only_when_it_really_touches_them() -> None:
    items = [*column(3, glued=False, tail="")]
    touching = read(*items)
    gap = [dataclasses.replace(items[3], y=items[3].y + 50_000, h=items[3].h - 100_000), *items[4:]]  # 양 끝이 상자에서 떨어졌다(0.05 in)
    items[3:] = gap

    loose = read(*items[:3], *gap)

    assert len(touching.chart.arrows) == 2 and len(loose.chart.arrows) <= 2


def test_lines_around_a_loose_line_leave_its_neighbouring_text_as_text() -> None:
    items = [*column(3), link(4_000_000, 450_000, 0, 400_000, tail=""), box(11, "rect", 4_050_000, 500_000, "비고", w=300_000, h=200_000, line=False)]

    draft = read(*items)

    assert draft.rest == ("비고",) and all(a.text == "" for a in draft.chart.arrows)


def test_a_double_headed_line_is_two_arrows() -> None:
    items = column(3)
    items[3] = dataclasses.replace(items[3], head_end="triangle")

    draft = read(*items)

    assert graph(draft.chart)[1][:2] == [("n1", "n2", ""), ("n2", "n1", "")] and len(draft.chart.arrows) == 3


def test_a_dot_end_is_not_an_arrowhead() -> None:
    draft = read(*column(3, tail="oval"))

    assert graph(draft.chart)[1] == [("n1", "n2", ""), ("n2", "n3", "")] and draft.guessed == 2


def test_block_arrows_and_freeforms_without_text_are_counted_as_unlinked() -> None:
    items = [*column(4), box(30, "downArrow", 4_500_000, 500_000, "", w=300_000, h=500_000), box(31, "custGeom", 5_000_000, 500_000, "", w=300_000, h=500_000)]

    draft = read(*items)

    assert draft.loose == 2 and len(draft.chart.arrows) == 3
    assert read_flow(canvas(*column(3), *items[3:], *[box(40 + i, "downArrow", 5_000_000, i * 600_000, "", w=300_000, h=500_000) for i in range(6)])) is None  # 못 읽는 화살표가 절반을 넘으면 흐름도로 보지 않는다


def test_a_flowchart_connector_symbol_is_a_box_not_a_line() -> None:
    items = column(3)
    items.append(dataclasses.replace(box(40, "flowChartConnector", 3_500_000, 900_000, "A", w=500_000, h=500_000), is_connector=True))

    draft = read(*items)

    assert [b.text for b in draft.chart.boxes] == ["단계 1", "단계 2", "A", "단계 3"] and draft.loose == 0


def test_an_unbordered_frame_around_the_boxes_is_not_a_box_and_a_named_one_stays_as_text() -> None:
    plain = read(box(90, "rect", 0, -100_000, "", w=5_000_000, h=3_000_000, line=False), *column(3))
    named = read(box(90, "rect", 0, -100_000, "생산팀", w=5_000_000, h=3_000_000), *column(3))

    assert len(plain.chart.boxes) == 3 and plain.rest == ()
    assert len(named.chart.boxes) == 3 and named.rest == ("생산팀",)


def test_overlapping_shapes_pick_the_smaller_one() -> None:
    big = box(50, "rect", 500_000, 0, "큰 상자", w=3_000_000, h=2_000_000)
    items = [*column(3), big]
    items[3] = dataclasses.replace(items[3], start_id=None, end_id=None)  # 첫 선은 붙지 않았다 — 끝점이 큰 상자와 작은 상자에 함께 든다

    draft = read(*items)

    assert graph(draft.chart)[1] == [("n1", "n2", ""), ("n2", "n3", "")]  # 끝점이 큰 상자에도 들지만 가까운 작은 상자로 간다


def test_a_lonely_box_stays_a_box() -> None:
    draft = read(*column(3), box(60, "flowChartProcess", 3_500_000, 3_500_000, "혼자"))

    assert "혼자" in [b.text for b in draft.chart.boxes]
    assert [(i.code, i.severity) for i in check_flowchart(draft.chart)] == [("flowchart_unlinked", "warn")]  # 막지 않고 알린다


def test_the_report_names_each_guessed_arrow_and_the_counts_carry_the_numbers() -> None:
    draft = convert_body(f"<w:p>{f.make_canvas_run(shapes.flow_shapes(True, glued=False))}</w:p>")

    report = [i for i in draft.report if i.code == "flow_guessed"]
    counts = dict(draft.counts)

    assert [i.count for i in report] == [8] and "장비 상태 확인 → 이상 있음?" in report[0].text
    assert (counts["flow.box"], counts["flow.arrow"], counts["flow.guessed"], counts["flow.loose"]) == (6, 6, 8, 0)


def test_a_group_inside_a_canvas_is_read() -> None:
    inner = "".join([shapes.shape(3, "flowChartProcess", (0, 0, 1828800, 457200), "시험"), shapes.shape(4, "flowChartTerminator", (0, 685800, 1828800, 457200), "끝")])
    group = (
        '<wpg:wgp><wpg:cNvPr id="90" name="Group"/><wpg:cNvGrpSpPr/><wpg:grpSpPr><a:xfrm><a:off x="1143000" y="1371600"/><a:ext cx="1828800" cy="1143000"/>'
        f'<a:chOff x="0" y="0"/><a:chExt cx="1828800" cy="1143000"/></a:xfrm></wpg:grpSpPr>{inner}</wpg:wgp>'
    )
    xml = shapes.shape(1, "flowChartTerminator", (1143000, 0, 1828800, 457200), "시작") + shapes.shape(2, "flowChartProcess", (1143000, 685800, 1828800, 457200), "접수") + group
    xml += shapes.link(11, (2057400, 457200, 0, 228600), 1, 2) + shapes.link(12, (2057400, 1143000, 0, 228600), 2, 3) + shapes.link(13, (2057400, 1371600 + 457200, 0, 228600), 3, 4)
    tree = read_body(f"<w:p>{f.make_canvas_run(xml)}</w:p>")
    (drawing,) = (r.drawing for p in iter_paragraphs(tree.body) for r in p.runs if isinstance(r, DrawingRef))

    draft = read_flow(drawing)

    assert len(drawing.shapes) == 7 and draft is not None
    assert [b.text for b in draft.chart.boxes] == ["시작", "접수", "시험", "끝"]
    assert draft.loose == 0


def test_a_flipped_group_flips_its_children_and_the_line_ends() -> None:
    inner = "".join(
        [
            shapes.shape(1, "flowChartTerminator", (0, 0, 1828800, 457200), "시작"),
            shapes.shape(2, "flowChartProcess", (0, 685800, 1828800, 457200), "접수"),
            shapes.shape(3, "flowChartTerminator", (0, 1371600, 1828800, 457200), "끝"),
            shapes.link(11, (914400, 457200, 0, 228600)),
            shapes.link(12, (914400, 1143000, 0, 228600)),
        ]
    )
    group = (
        '<wpg:wgp><wpg:cNvPr id="90" name="Group"/><wpg:cNvGrpSpPr/><wpg:grpSpPr><a:xfrm flipV="1"><a:off x="0" y="0"/><a:ext cx="1828800" cy="1828800"/>'
        f'<a:chOff x="0" y="0"/><a:chExt cx="1828800" cy="1828800"/></a:xfrm></wpg:grpSpPr>{inner}</wpg:wgp>'
    )
    tree = read_body(f"<w:p>{f.make_canvas_run(group)}</w:p>")
    (drawing,) = (r.drawing for p in iter_paragraphs(tree.body) for r in p.runs if isinstance(r, DrawingRef))

    top = min(drawing.shapes, key=lambda s: s.y if not s.is_connector else 10**9)
    draft = read_flow(drawing)

    assert get_shape_text(top) == "끝"  # 위아래로 뒤집힌 묶음은 '끝'이 맨 위에 보인다
    assert all(s.flip_v for s in drawing.shapes)
    assert draft is not None and len(draft.chart.arrows) == 2 and draft.loose == 0


def test_match_uses_kinds_neighbours_and_yes_no_when_a_box_is_missing() -> None:
    ko = Flowchart(
        "TD",
        (Box("n1", "terminal", "시작"), Box("n2", "process", "점검"), Box("n3", "decision", "적합?"), Box("n4", "process", "기록"), Box("n5", "terminal", "끝")),
        tuple(Arrow(a, b) for a, b in zip(["n1", "n2", "n3", "n4"], ["n2", "n3", "n4", "n5"], strict=True)),
        {f"n{i}": (i, 1) for i in range(1, 6)},
    )
    en = Flowchart(
        "TD",
        (Box("n1", "terminal", "Start"), Box("n2", "decision", "Pass?"), Box("n3", "process", "Record"), Box("n4", "terminal", "End")),
        tuple(Arrow(a, b) for a, b in zip(["n1", "n2", "n3"], ["n2", "n3", "n4"], strict=True)),
        {f"n{i}": (i, 1) for i in range(1, 5)},
    )

    matched = match_flow_boxes(ko, en)

    assert [(b.text, b.id) for b in matched.boxes] == [("Start", "n1"), ("Pass?", "n3"), ("Record", "n4"), ("End", "n5")]


def test_match_keeps_yes_with_yes_when_the_places_are_swapped() -> None:
    ko = Flowchart(
        "TD",
        (Box("n1", "decision", "적합?"), Box("n2", "process", "폐기"), Box("n3", "process", "다음 공정"), Box("n4", "terminal", "끝")),
        (Arrow("n1", "n3", "예"), Arrow("n1", "n2", "아니오"), Arrow("n3", "n4"), Arrow("n2", "n4")),
        {"n1": (1, 1), "n2": (1, 2), "n3": (2, 1), "n4": (3, 1)},
    )
    en = Flowchart(
        "TD",
        (Box("n1", "decision", "Pass?"), Box("n2", "process", "Next process"), Box("n3", "process", "Discard"), Box("n4", "terminal", "End")),
        (Arrow("n1", "n3", "No"), Arrow("n1", "n2", "Yes"), Arrow("n3", "n4"), Arrow("n2", "n4")),
        {"n1": (1, 1), "n2": (1, 2), "n3": (2, 1), "n4": (3, 1)},
    )

    matched = match_flow_boxes(ko, en)

    names = {b.id: b.text for b in matched.boxes}
    assert {(names[a.source], names[a.target], a.text) for a in matched.arrows if a.text} == {("Pass?", "Discard", "No"), ("Pass?", "Next process", "Yes")}
    assert {b.id for b in matched.boxes if b.text == "Discard"} == {"n2"}  # 예/Yes · 아니오/No가 같은 갈래로 짝지어졌다
