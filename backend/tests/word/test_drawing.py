"""도형 읽기 — 캔버스 · 묶음 · 연결선 양 끝(stCxn · endCxn) · 묶음 속 사진 · 한도."""

from app.word import drawing as dw
from app.word.types import DrawingRef, get_shape_text
from tests.word import docx_factory as f
from tests.word import shapes
from tests.word.helpers import iter_paragraphs, read_body


def drawings(tree) -> list:  # type: ignore[no-untyped-def]
    return [r.drawing for p in iter_paragraphs(tree.body) for r in p.runs if isinstance(r, DrawingRef)]


def canvas_paragraph(shapes_xml: str | None = None, **kwargs: bool) -> str:
    return f"<w:p>{f.make_canvas_run(shapes_xml, **kwargs)}</w:p>"


def test_canvas_shapes_keep_geometry_text_and_connectors() -> None:
    (drawing,) = drawings(read_body(canvas_paragraph()))

    assert (drawing.width, drawing.height) == f.FLOW_SIZE
    boxes = [s for s in drawing.shapes if not s.is_connector]
    lines = [s for s in drawing.shapes if s.is_connector]
    assert [(s.geom, get_shape_text(s)) for s in boxes][:3] == [("roundRect", "공정 시작"), ("flowChartProcess", "7.1.1 장비 상태 확인"), ("flowChartDecision", "이상 있음?")]
    assert (boxes[0].x, boxes[0].y, boxes[0].w, boxes[0].h) == (1143000, 0, 1828800, 457200)
    assert len(lines) == 4 and all(s.tail_end == "triangle" and s.head_end == "" for s in lines)


def test_wrapped_in_alternate_content_reads_the_choice_once() -> None:
    (plain,) = drawings(read_body(canvas_paragraph()))
    (wrapped,) = drawings(read_body(canvas_paragraph(wrapped=True)))

    assert wrapped == plain


def test_group_children_are_scaled_back_to_the_picture_frame() -> None:
    (plain,) = drawings(read_body(canvas_paragraph()))
    (grouped,) = drawings(read_body(canvas_paragraph(grouped=True)))

    assert [(s.x, s.y, s.w, s.h) for s in grouped.shapes] == [(s.x, s.y, s.w, s.h) for s in plain.shapes]


def test_glued_connectors_keep_both_end_ids_and_loose_ones_have_none() -> None:
    glued = shapes.flow_shapes(True, glued=True)
    loose = shapes.flow_shapes(True, glued=False)

    (a,) = drawings(read_body(canvas_paragraph(glued)))
    (b,) = drawings(read_body(canvas_paragraph(loose)))

    connectors = [s for s in a.shapes if s.is_connector]
    assert [(s.shape_id, s.start_id, s.end_id) for s in connectors] == [
        ("11", "1", "2"), ("12", "2", "3"), ("13", "3", "4"), ("14", "3", "5"), ("15", "4", "6"), ("16", "5", "6"),
    ]
    assert {s.shape_id for s in a.shapes if not s.is_connector} >= {"1", "2", "3", "4", "5", "6"}
    assert all(s.start_id is None and s.end_id is None for s in b.shapes if s.is_connector)
    assert [s for s in connectors if s.geom == "bentConnector2"][0].flip_h is True


def test_a_connector_with_only_one_end_glued() -> None:
    xml = shapes.shape(1, "rect", (0, 0, 500000, 300000), "상자") + shapes.link(2, (250000, 300000, 0, 400000), start=1)

    (drawing,) = drawings(read_body(canvas_paragraph(xml)))

    line = [s for s in drawing.shapes if s.is_connector][0]
    assert (line.start_id, line.end_id) == ("1", None)


def test_line_without_arrow_head_and_borderless_label() -> None:
    xml = (
        shapes.shape(1, "rect", (0, 0, 500000, 300000), "상자")
        + shapes.link(2, (250000, 300000, 0, 400000), head="")
        + shapes.shape(3, "rect", (0, 700000, 400000, 250000), "예", line=False)
    )

    (drawing,) = drawings(read_body(canvas_paragraph(xml)))

    line = [s for s in drawing.shapes if s.is_connector][0]
    label = [s for s in drawing.shapes if get_shape_text(s) == "예"][0]
    assert (line.head_end, line.tail_end) == ("", "")
    assert label.has_line is False


def test_picture_inside_a_group_is_kept_and_listed_among_the_images() -> None:
    callout = f"<w:p>{shapes_group_with_photo()}</w:p>"

    tree = read_body(callout, media={"photo1.png": f.TINY_PNG})

    (drawing,) = drawings(tree)
    pics = [s for s in drawing.shapes if s.geom == "pic"]
    assert [(s.part, s.w, s.h) for s in pics] == [("word/media/photo1.png", 3600000, 2400000)]
    assert [get_shape_text(s) for s in drawing.shapes if s.geom != "pic"] == ["밸브 A", ""]
    assert [i.part for i in tree.images] == ["word/media/photo1.png"]


def shapes_group_with_photo() -> str:
    return (
        '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="3600000" cy="2400000"/><wp:docPr id="800" name="Group 800"/>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"><wpg:wgp><wpg:cNvGrpSpPr/><wpg:grpSpPr><a:xfrm>'
        '<a:off x="0" y="0"/><a:ext cx="3600000" cy="2400000"/><a:chOff x="0" y="0"/><a:chExt cx="3600000" cy="2400000"/></a:xfrm></wpg:grpSpPr>'
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="photo"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{f.get_media_rel_id("photo1.png")}"/></pic:blipFill>'
        '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="3600000" cy="2400000"/></a:xfrm></pic:spPr></pic:pic>'
        + shapes.shape(41, "rect", (200000, 200000, 900000, 300000), "밸브 A")
        + shapes.shape(42, "ellipse", (2000000, 900000, 500000, 500000))
        + "</wpg:wgp></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def test_shape_count_is_capped_and_text_is_not() -> None:
    many = "".join(shapes.shape(n, "rect", (n * 10, 0, 5, 5), "x" * 1000) for n in range(dw.MAX_ITEMS + 50))

    (drawing,) = drawings(read_body(canvas_paragraph(many)))

    assert len(drawing.shapes) == dw.MAX_ITEMS
    assert len(get_shape_text(drawing.shapes[0])) == 1000  # 글은 자르지 않는다 — 잘리면 글이 조용히 사라진다


def test_groups_nested_beyond_the_depth_limit_are_ignored() -> None:
    inner = shapes.shape(1, "rect", (0, 0, 10, 10), "깊은 상자")
    xfrm = '<wpg:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/><a:chOff x="0" y="0"/><a:chExt cx="100" cy="100"/></a:xfrm></wpg:grpSpPr>'
    xml = inner
    for _ in range(dw.MAX_GROUP_DEPTH + 2):
        xml = f"<wpg:grpSp>{xfrm}{xml}</wpg:grpSp>"
    top = shapes.shape(2, "rect", (0, 0, 10, 10), "바깥 상자")

    (drawing,) = drawings(read_body(canvas_paragraph(top + xml)))

    assert [get_shape_text(s) for s in drawing.shapes] == ["바깥 상자"]


def test_hostile_numbers_in_a_shape_do_not_raise() -> None:
    xml = (
        '<wps:wsp><wps:cNvPr id="1"/><wps:cNvSpPr/><wps:spPr><a:xfrm rot="notanumber"><a:off x="99999999999999999999" y="x"/><a:ext cx="-5" cy="1e9"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></wps:spPr><wps:bodyPr/></wps:wsp>'
    )

    (drawing,) = drawings(read_body(canvas_paragraph(xml + shapes.shape(2, "rect", (0, 0, 5, 5), "정상"))))

    assert [get_shape_text(s) for s in drawing.shapes if get_shape_text(s)] == ["정상"]
