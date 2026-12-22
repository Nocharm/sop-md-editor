"""보기용 사본 — 문단마다 책갈피 하나, 읽기 층이 본 글 · 번호가 빠짐없이, 그리개(docx-preview)가 아는 요소만, 위험한 것은 하나도. 정말 그려지는지는 frontend의 original-render.test.ts가 같은 표본(view_samples.json)으로 본다."""

import json
import re
import time
import zipfile
from collections.abc import Iterator, Sequence
from io import BytesIO
from typing import Any
from xml.etree.ElementTree import Element

import pytest

from app.dialect import build_doc_tree, parse_document
from app.dialect.positions import read_visible_text
from app.word import ooxml as x
from app.word.package import parse_xml
from app.word.reader import read_word
from app.word.text import iter_paragraphs
from app.word.types import WordLimits, WordRejected
from app.word.view_copy import BOX_STYLE, HOST_STYLE, IMAGE_TYPES, NO_IMAGE, NOTE_STYLE, SHAPE_STYLE, build_view_copy
from tests.word import docx_factory as f
from tests.word.converting import convert
from tests.word.helpers import rewrite_zip
from tests.word.random_docs import build_random_doc
from tests.word.shapes import CLAUSE, EMF, MEDIA, PAREN, STYLES, build_shapes, cell, flow_shapes, lists, order_nums, para, row, shape, table
from tests.word.view_samples import REGENERATE, SAMPLES_PATH, build_everything, build_samples, count_pictures, list_expected, unpack_sample

HYPERLINK = f"{f.REL}/hyperlink"
RUN_TAGS = {x.W_RPR, x.W_T, x.W_TAB, x.W_BR, x.W_SYM, x.W_DRAWING}


def build(body: str, **options: Any) -> bytes:
    return f.build_docx(body, **{"styles": STYLES, "numbering": order_nums(lists()), "media": MEDIA, **options})


def read_parts(view: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(BytesIO(view)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def read_root(view: bytes, name: str = "word/document.xml") -> Element:
    return parse_xml(read_parts(view)[name], WordLimits())


def is_covered(run: Element) -> bool:
    """화면이 감추는 run — 그리개가 새로 센 각주 번호뿐이다."""
    style = run.find(f"{x.W_RPR}/{x.W_RSTYLE}")
    if style is None or style.get(x.W_VAL) != NOTE_STYLE:
        return False
    assert [item.tag for item in run][1:] in ([x.W_FOOTNOTE_REFERENCE], [x.W_ENDNOTE_REFERENCE])
    return True


def read_drawn(paragraph: Element) -> str:
    """그리개가 이 문단에 그릴 글 — 그리개가 그리지 않는 요소가 있으면 시험이 멈춘다."""
    out: list[str] = []
    for child in paragraph:
        if child.tag in (x.M_OMATH, x.M_OMATH_PARA):
            out.extend(text.text or "" for text in child.iter(x.M_T))
        elif child.tag in (x.W_R, x.W_HYPERLINK):
            runs = [run for run in ([child] if child.tag == x.W_R else child) if not is_covered(run)]
            assert {run.tag for run in runs} <= {x.W_R}
            for item in (item for run in runs for item in run):
                assert item.tag in RUN_TAGS, item.tag
                is_break = item.tag == x.W_BR and item.get(x.W_TYPE) != "page"
                out.append(chr(int(item.get(x.W_CHAR, ""), 16)) if item.tag == x.W_SYM else "\n" if is_break else "\t" if item.tag == x.W_TAB else item.text or "")
        else:
            assert child.tag in (x.W_PPR, x.W_BOOKMARK_START, x.W_BOOKMARK_END), child.tag
    return "".join(out)


def list_marked(view: bytes) -> list[tuple[int, Element]]:
    """(책갈피 번호, 문단) — 문서 차례."""
    return [(int(mark.get(x.W_NAME, "")[1:]), paragraph) for paragraph in read_root(view).iter(x.W_P) for mark in paragraph.findall(x.W_BOOKMARK_START)]


def read_view(body: str, **options: Any) -> dict[int, str]:
    """본문 XML → 책갈피 번호마다 그려질 글."""
    return {number: read_drawn(paragraph) for number, paragraph in list_marked(build_view_copy(build(body, **options)))}


def find_differences(data: bytes) -> list[str]:
    """사본과 읽기 층이 어긋난 문단 — 책갈피가 없거나 겹치거나, 글 · 번호 · 그림 수가 다른 것."""
    tree, marked = read_word(data), list_marked(build_view_copy(data))
    drawn = dict(marked)
    wanted = list_expected(tree)
    if len(marked) != len(drawn) or drawn.keys() != {paragraph.index for paragraph, _ in wanted}:
        return ["marks differ from the paragraphs"]
    out = []
    for paragraph, expected in wanted:
        element = drawn[paragraph.index]
        shown, pictures = "".join(read_drawn(element).split()), count_pictures(paragraph)
        if expected != shown or pictures != len(list(element.iter(x.W_DRAWING))):
            out.append(f"p{paragraph.index}: {expected!r} -> {shown!r} ({pictures} pictures)")
    return out


# --- 빠짐없이 ---


@pytest.mark.parametrize("group", range(4))
def test_every_paragraph_is_drawn_once_with_its_mark_number_and_text(group: int) -> None:
    for seed in range(group * 50, (group + 1) * 50):
        assert find_differences(build_random_doc(seed).data) == [], seed


def test_the_seven_shapes_and_one_of_everything_are_drawn_without_a_missing_paragraph() -> None:
    for name, data in {**build_shapes(), "everything": build_everything()}.items():
        assert find_differences(data) == [], name


def test_the_samples_the_screen_draws_are_what_the_server_makes_now() -> None:
    kept = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))

    assert [unpack_sample(sample) for sample in kept] == [unpack_sample(sample) for sample in build_samples()], REGENERATE


def test_the_check_above_sees_a_lost_letter_a_lost_mark_and_a_changed_number(monkeypatch: pytest.MonkeyPatch) -> None:
    data = build(f.p("하나") + f.p("둘") + f.numbered("셋", CLAUSE))
    view = build_view_copy(data)
    document = read_parts(view)["word/document.xml"].decode()

    for old, new in ((">둘<", "><"), ('w:name="p2"', 'w:name="p3"'), (">1. <", ">2. <")):
        assert document.count(old) == 1
        broken = rewrite_zip(view, {"word/document.xml": document.replace(old, new).encode()})
        monkeypatch.setattr("tests.word.test_view_copy.build_view_copy", lambda _data, broken=broken: broken)
        assert find_differences(data) != [], old


NUMBER_RE = re.compile(r"\d+(?:\.\d+)*")


def iter_numbers(source: str) -> Iterator[tuple[str, str]]:
    """원문이 적은 번호 — (표지, 번호): 번호 제목의 앞머리와 번호 목록의 차례."""

    def walk(blocks: Sequence[dict[str, Any]], marker: str) -> Iterator[tuple[str, str]]:
        for index, block in enumerate(blocks):
            if block["t"] == "list":
                for offset, item in enumerate(block["items"]):
                    yield from walk(item["blocks"], str(block["start"] + offset) if block["ordered"] else "")
            elif "blocks" in block:
                yield from walk(block["blocks"], "")
            elif block["t"] == "heading" and (found := NUMBER_RE.match(read_visible_text(block))):
                yield block["id"], found.group()
            elif index == 0 and marker and "id" in block:
                yield block["id"], marker

    yield from walk(build_doc_tree(parse_document(source))["blocks"], "")


def test_the_numbers_are_the_ones_the_source_was_given() -> None:
    """원문의 제목 · 목록 번호와 사본의 번호 — 한쪽을 다시 세면 여기서 어긋난다."""
    compared = 0
    for name, data in [*build_shapes().items(), *((str(seed), build_random_doc(seed).data) for seed in range(100))]:
        drawn = {number: read_drawn(paragraph) for number, paragraph in list_marked(build_view_copy(data))}
        counted = {paragraph.index for paragraph in iter_paragraphs(read_word(data).body) if paragraph.number is not None and paragraph.number.fmt == "decimal" and paragraph.number.label}
        for source in convert(data).sources:
            marks = dict(source.marks)
            for block_id, number in iter_numbers(source.text):
                if marks[block_id] in counted:
                    shown = NUMBER_RE.search(drawn[marks[block_id]])
                    assert shown is not None and shown.group() == number, (name, block_id, number)
                    compared += 1
    assert compared > 50


def note(number: int, kind: str = "footnote", extra: str = "") -> str:
    return f'<w:r><w:{kind}Reference w:id="{number}"{extra}/></w:r>'


def read_texts(view: bytes, name: str) -> list[str]:
    return [read_drawn(paragraph) for paragraph in read_root(view, f"word/{name}.xml").iter(x.W_P)]


def test_notes_headers_and_footers_are_kept_and_have_no_mark() -> None:
    view = build_view_copy(build(para("본문", note(1), note(1, "endnote")), footnotes=[f.p("각주 글")], endnotes=[f.p("미주 글")], headers=[f.p("머리말")], footers=[f.p("꼬리말")]))

    assert (read_texts(view, "footnotes"), read_texts(view, "endnotes")) == (["1 각주 글"], ["i 미주 글"])
    assert (read_texts(view, "header1"), read_texts(view, "footer2")) == (["머리말"], ["꼬리말"])
    assert [number for number, _ in list_marked(view)] == [1]
    around = [name for name in read_parts(view) if re.fullmatch(r"word/(?:footnotes|endnotes|header1|footer2)\.xml", name)]
    assert len(around) == 4 and not any(list(read_root(view, name).iter(x.W_BOOKMARK_START)) for name in around)


def test_notes_are_numbered_in_the_order_they_are_pointed_at() -> None:
    """그리개는 쪽마다 1부터 다시 센다 — 번호는 글로 적고 그리개의 것은 감춘다. 사람이 표시를 친 각주(*)는 세지 않는다."""
    own = note(2, extra=' w:customMarkFollows="1"')
    body = para("가", note(3)) + table(1, row(cell(para("나", own, "*")))) + para('<w:r><w:br w:type="page"/></w:r>', "다", note(1)) + para("라", note(9))
    view = build_view_copy(build(body, footnotes=[f.p("하나"), f.p("* 둘"), f.p("셋"), f.p("가리킨 곳이 없는 각주")]))

    assert [read_drawn(paragraph) for _, paragraph in list_marked(view)] == ["가1", "나*", "다2", "라"]
    assert read_texts(view, "footnotes") == ["1 셋", "* 둘", "2 하나"]
    references = [item.get(x.W_ID) for item in read_root(view).iter(x.W_FOOTNOTE_REFERENCE)]
    assert references == [item.get(x.W_ID) for item in read_root(view, "word/footnotes.xml")]


def test_tracked_changes_are_shown_accepted_and_hidden_text_is_not_shown() -> None:
    body = (
        f.tracked_paragraph(f.run("노즐을 ") + f.inserted("매일") + f.deleted("매주") + f.run(" 점검한다."))
        + f.moved_paragraph("moveFrom", "옮기기 전") + f.moved_paragraph("moveTo", "옮긴 뒤") + para("보이는 글", f.run("숨긴 글", "<w:vanish/>"))
    )

    assert list(read_view(body).values()) == ["노즐을 매일 점검한다.", "옮긴 뒤", "보이는 글"]


def test_text_inside_any_wrapper_is_drawn() -> None:
    """그리개는 아래를 모두 말없이 빠뜨린다 — 칸 · 행을 감싼 내용 컨트롤, 글을 감싼 요소, 간단한 필드, 고른 갈래."""
    wrapped_cell = "<w:sdt><w:sdtContent>" + cell("감싼 칸") + "</w:sdtContent></w:sdt>"
    wrapped_row = "<w:sdt><w:sdtContent>" + row("감싼 행", "둘째 칸") + "</w:sdtContent></w:sdt>"
    body = (
        f.make_grid_table(2, f"<w:tr>{cell('칸')}{wrapped_cell}</w:tr>{wrapped_row}")
        + f"<w:sdt><w:sdtContent>{f.p('감싼 문단')}</w:sdtContent></w:sdt>"
        + para("<w:customXml>" + f.run("가") + "</w:customXml>", "<w:smartTag>" + f.run("나") + "</w:smartTag>", '<w:fldSimple w:instr="DATE">' + f.run("2026-12-22") + "</w:fldSimple>")
        + para('<w:r><mc:AlternateContent><mc:Choice Requires="w16se"><w:t>고른 글</w:t></mc:Choice><mc:Fallback><w:t>버린 글</w:t></mc:Fallback></mc:AlternateContent></w:r>')
    )

    texts = list(read_view(body).values())
    assert texts[:5] == ["칸", "감싼 칸", "감싼 행", "둘째 칸", "감싼 문단"]
    assert texts[5] == "가나2026-12-22"
    assert texts[6] in ("고른 글", "버린 글")


def test_a_field_packed_in_one_run_keeps_its_result_and_an_empty_one_its_value() -> None:
    def field(code: str, result: str = "") -> str:
        shown = f'<w:fldChar w:fldCharType="separate"/><w:t>{result}</w:t>' if result else ""
        return f'<w:r><w:fldChar w:fldCharType="begin"/><w:instrText>{code}</w:instrText>{shown}<w:fldChar w:fldCharType="end"/></w:r>'

    texts = read_view(para("쪽 ", field("PAGE", "3")) + para("온도 ", field(r"SYMBOL 177 \f Symbol"), " 2") + para("값 ", field("FORMTEXT")))

    assert list(texts.values()) == ["쪽 3", "온도 ± 2", "값 〔formtext〕"]


@pytest.mark.parametrize(
    ("inside", "expected"),
    [
        ("<w:t>5</w:t><w:noBreakHyphen/><w:t>10</w:t>", "5-10"),
        ("<w:t>가</w:t><w:cr/><w:t>나</w:t>", "가\n나"),
        ('<w:t>가</w:t><w:br w:type="column"/><w:t>나</w:t>', "가\n나"),
        ("<w:t>가</w:t><w:ptab/><w:t>나</w:t>", "가\t나"),
        ("<w:t>가</w:t><w:softHyphen/><w:t>나</w:t>", "가나"),
        ('<w:sym w:font="Symbol" w:char="F0B1"/><w:t>2</w:t>', "±2"),
        ('<w:sym w:font="Arial" w:char="00B1"/>', "±"),
        ('<w:sym w:font="Arial" w:char="1F600"/>', chr(0x1F600)),
        ('<w:sym w:font="x;background:url(y)" w:char="00B1"/>', "±"),
        ('<w:sym w:font="x;y" w:char="0001"/><w:t>가</w:t>', chr(0xFFFD) + "가"),  # XML에 못 쓰는 글자 — 문서 전체가 깨지지 않게
        ('<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr><w:t>5 mm</w:t>', "5 μμ"),  # Symbol의 m은 μ다 — 글꼴이 없으면 5 mm로 읽힌다
        ('<w:rPr><w:rFonts w:ascii="Wingdings" w:hAnsi="Wingdings"/></w:rPr><w:t>J 가</w:t>', chr(0xF04A) + " 가"),
        ('<w:sym w:font="Wingdings" w:char="F0FE"/>', chr(0xF0FE)),
        ('<w:sym w:font="Wingdings" w:char="0"/>', chr(0xFFFD)),
    ],
)
def test_characters_the_painter_does_not_know_become_ones_it_does(inside: str, expected: str) -> None:
    assert read_view(f"<w:p><w:r>{inside}</w:r></w:p>") == {1: expected}


# --- 모양은 그대로 ---


def test_the_look_of_text_tables_and_pictures_is_carried_over() -> None:
    body = (
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/><w:jc w:val="center"/></w:pPr>' + f.run("제목", '<w:b/><w:color w:val="FF0000"/>') + "</w:p>"
        + '<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/></w:tblPr><w:tblGrid><w:gridCol w:w="100"/><w:gridCol w:w="200"/></w:tblGrid>'
        + '<w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:shd w:fill="EEEEEE"/></w:tcPr>' + f.p("칸") + "</w:tc></w:tr></w:tbl>"
        + para(f.make_drawing_run("photo1.png", cx=1_800_000, cy=900_000))
    )
    view = build_view_copy(build(body))
    root = read_root(view)

    title = root.find(f"{x.W_BODY}/{x.W_P}")
    assert title is not None
    assert [child.tag for child in title.find(x.W_PPR)] == [x.W_PSTYLE, x.w("jc")]  # type: ignore[union-attr]
    assert [child.tag for child in title.find(f"{x.W_R}/{x.W_RPR}")] == [x.W_B, x.W_COLOR]  # type: ignore[union-attr]
    grid = root.find(f"{x.W_BODY}/{x.W_TBL}")
    assert grid is not None
    assert [column.get(x.W_W) for column in grid.iter(x.W_GRID_COL)] == ["100", "200"]
    assert grid.find(f".//{x.W_TBL_HEADER}") is not None and grid.find(f".//{x.w('shd')}") is not None
    extent = root.find(f".//{x.WP_INLINE}/{x.WP_EXTENT}")
    assert extent is not None and (extent.get("cx"), extent.get("cy")) == ("1800000", "900000")


def test_a_list_keeps_the_indent_and_the_look_its_level_gave_the_number() -> None:
    """번호를 글로 적으면 목록 정의가 주던 들여쓰기 · 글씨도 사라진다 — 문단과 번호 글에 옮겨 적는다."""
    level = '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1)"/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr><w:rPr><w:b/></w:rPr></w:lvl>'
    numbering = f'<w:abstractNum w:abstractNumId="1">{level}</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
    [(_, paragraph)] = list_marked(build_view_copy(build(f.numbered("항목", 1), numbering=numbering)))

    indent = paragraph.find(f"{x.W_PPR}/{x.W_IND}")
    assert indent is not None and (indent.get(x.w("left")), indent.get(x.w("hanging"))) == ("720", "360")
    assert paragraph.find(f"{x.W_PPR}/{x.W_NUM_PR}") is None
    label, text = paragraph.findall(x.W_R)
    assert (label.findtext(x.W_T), label.find(f"{x.W_RPR}/{x.W_B}") is not None) == ("1) ", True)
    assert (text.findtext(x.W_T), text.find(x.W_RPR)) == ("항목", None)


def test_floating_things_come_into_the_flow() -> None:
    """떠 있는 표 · 틀 · 그림을 그리개는 다른 글 위에 겹치거나 잘라 그린다."""
    body = (
        '<w:p><w:pPr><w:framePr w:w="2000"/></w:pPr>' + f.run("틀") + "</w:p>"
        + '<w:tbl><w:tblPr><w:tblpPr w:tblpX="100"/><w:tblW w:w="1"/></w:tblPr><w:tblGrid/><w:tr>' + cell("표") + "</w:tr></w:tbl>"
        + para("글", f.make_drawing_run("photo1.png", anchor=True))
    )
    root = read_root(build_view_copy(build(body)))

    assert not [element for tag in (x.W_FRAME_PR, x.W_TBLP_PR, x.WP_ANCHOR) for element in root.iter(tag)]
    assert len(list(root.iter(x.WP_INLINE))) == 1


# --- 상자와 그림 ---


def read_boxes(body: str, **options: Any) -> list[tuple[str, list[str]]]:
    """(표 스타일, 안의 문단 글) — 상자로 바꾼 것만."""
    root = read_root(build_view_copy(build(body, **options)))
    found = [(style.get(x.W_VAL, ""), grid) for grid in root.iter(x.W_TBL) for style in grid.findall(f"{x.W_TBL_PR}/{x.W_TBL_STYLE}")]
    return [(style, [read_drawn(paragraph) for paragraph in grid.iter(x.W_P)]) for style, grid in found]


def test_a_text_box_follows_the_paragraph_that_holds_it() -> None:
    body = para("바깥 글", f.make_textbox_run(f.p("상자 글") + table(1, row("상자 안 표")))) + f.p("다음 글")

    assert read_boxes(body) == [(BOX_STYLE, ["상자 글", "상자 안 표"])]
    assert list(read_view(body).values()) == ["바깥 글", "상자 글", "상자 안 표", "다음 글"]


def test_a_paragraph_with_only_a_box_keeps_its_mark_inside_the_box() -> None:
    """빈 줄이 하나 더 보이지 않게 — 그 문단은 상자 안 맨 앞에 두고 화면이 감춘다."""
    view = build_view_copy(build(para(f.make_textbox_run(f.p("상자 글")))))

    marked = list_marked(view)
    styles = [paragraph.find(f"{x.W_PPR}/{x.W_PSTYLE}") for _, paragraph in marked]
    assert [number for number, _ in marked] == [1, 2]
    assert [style.get(x.W_VAL) if style is not None else None for style in styles] == [HOST_STYLE, None]
    assert [child.tag for child in read_root(view).find(x.W_BODY)] == [x.W_TBL, x.W_SECT_PR]  # type: ignore[union-attr]


def test_a_flowchart_becomes_one_box_with_its_text_from_top_to_bottom() -> None:
    shapes = shape(1, "rect", (0, 900_000, 100, 100), "아래") + shape(2, "rect", (0, 0, 100, 100), "위") + shape(3, "rect", (500_000, 0, 100, 100), "위의 오른쪽")

    assert read_boxes(para("흐름", f.make_canvas_run(shapes))) == [(SHAPE_STYLE, ["위", "위의 오른쪽", "아래"])]


def test_shapes_floated_one_by_one_are_one_box() -> None:
    lone = [f.make_canvas_run(shape(number, "rect", (0, 0, 100, 100), f"도형 {number}")) for number in (1, 2, 3)]

    assert read_boxes(para(*lone)) == [(SHAPE_STYLE, ["", "도형 1", "도형 2", "도형 3"])]


def test_a_chart_is_an_empty_shape_box_in_the_body_and_nothing_in_the_header() -> None:
    uri = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    chart = f'<w:r><w:drawing><wp:inline><wp:extent cx="1" cy="1"/><a:graphic><a:graphicData uri="{uri}"/></a:graphic></wp:inline></w:drawing></w:r>'
    view = build_view_copy(build(para("앞", chart), headers=[para("머리말", chart)]))

    assert read_boxes(para("앞", chart)) == [(SHAPE_STYLE, [""])]
    assert [child.tag for child in read_root(view, "word/header1.xml")] == [x.W_P]


def test_a_photo_under_shapes_is_shown_in_their_box() -> None:
    root = read_root(build_view_copy(build_shapes()["SHAPE_4_flowcharts.docx"]))

    boxes = [grid for grid in root.iter(x.W_TBL) if (style := grid.find(f"{x.W_TBL_PR}/{x.W_TBL_STYLE}")) is not None and style.get(x.W_VAL) == SHAPE_STYLE]
    [with_photo] = [grid for grid in boxes if list(grid.iter(x.W_DRAWING))]
    assert "밸브 A" in "".join(with_photo.itertext())


def list_pictures(view: bytes) -> list[tuple[str, str]]:
    """그림 자리마다 (파일 이름, 그리개가 붙일 형식)."""
    parts = read_parts(view)
    targets = {item.get("Id"): item.get("Target", "") for item in read_root(view, "word/_rels/document.xml.rels")}
    types = {item.get("Extension"): item.get("ContentType", "") for item in read_root(view, "[Content_Types].xml") if item.get("Extension")}
    names = [targets[blip.get(x.R_EMBED)] for blip in read_root(view).iter(x.A_BLIP)]
    assert all(f"word/{name}" in parts for name in names)
    return [(name, types[name.rsplit(".", 1)[-1]]) for name in names]


def test_pictures_keep_their_bytes_and_get_the_type_of_their_content() -> None:
    media = {"a.png": MEDIA["photo1.png"], "same.png": MEDIA["photo1.png"], "wrong.png": b"\xff\xd8\xff\xe0" + b"0" * 30, "b.emf": EMF, "c.tiff": b"II*\x00" + b"0" * 30}
    view = build_view_copy(build("".join(para(f.make_drawing_run(name)) for name in media), media=media))

    pictures = list_pictures(view)
    assert [kind for _, kind in pictures] == ["image/png", "image/png", "image/jpeg", "image/x-emf", "application/octet-stream"]
    assert pictures[0] == pictures[1] and pictures[4][0] == f"media/{NO_IMAGE}"
    assert read_parts(view)[f"word/{pictures[0][0]}"] == MEDIA["photo1.png"]


def test_a_linked_or_missing_picture_leaves_a_place_and_no_address() -> None:
    picture = '<pic:pic><pic:blipFill><a:blip r:link="rIdOut"/></pic:blipFill></pic:pic>'
    linked = f'<w:r><w:drawing><wp:inline><wp:extent cx="900" cy="800"/><a:graphic><a:graphicData uri="{x.PIC_NS}">{picture}</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
    data = add_relationships(build(para(linked) + para(f.make_drawing_run("gone.png"))), [("rIdOut", f"{f.REL}/image", "http://tracker.example/pixel.png", True)])
    view = build_view_copy(data)

    assert [name for name, _ in list_pictures(view)] == [f"media/{NO_IMAGE}"] * 2
    assert not any(b"tracker.example" in content for content in read_parts(view).values())


def test_cropping_and_turning_a_picture_are_kept() -> None:
    run = f.make_drawing_run("photo1.png").replace("<a:stretch>", '<a:srcRect l="10000" b="25000"/><a:stretch>').replace("<a:xfrm>", '<a:xfrm rot="5400000">')
    root = read_root(build_view_copy(build(para(run))))

    crop, turn = root.find(f".//{x.A_SRC_RECT}"), root.find(f".//{{{x.A_NS}}}xfrm")
    assert crop is not None and turn is not None
    assert (dict(crop.attrib), turn.get("rot")) == ({"l": "10000", "b": "25000"}, "5400000")


# --- 쪽 ---

PAGE = '<w:r><w:br w:type="page"/></w:r>'
SEEN = "<w:r><w:lastRenderedPageBreak/></w:r>"  # Word가 마지막에 그렸을 때 쪽이 바뀐 자리


def describe_pages(body: str) -> list[str]:
    """본문 바로 아래의 문단 — ">"는 이 문단에서 새 쪽을 시작하고, "|"는 그 자리에서 쪽이 끝난다."""
    out = []
    for paragraph in read_root(build_view_copy(build(body))).findall(f"{x.W_BODY}/{x.W_P}"):
        marks = ["|" if item.get(x.W_TYPE) == "page" else item.text or "" for item in paragraph.iter() if item.tag in (x.W_BR, x.W_T)]
        out.append((">" if paragraph.find(f"{x.W_PPR}/{x.W_PAGE_BREAK_BEFORE}") is not None else "") + "".join(marks))
    return out


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (f.p("앞") + para(PAGE, "뒤"), ["앞", ">뒤"]),  # 책갈피만 앞 쪽에 남기지 않는다
        (f.p("앞") + para(PAGE) + f.p("뒤"), ["앞", "|", "뒤"]),
        (f.p("앞") + para(PAGE) + para(SEEN, "뒤"), ["앞", "|", "뒤"]),  # 한 번 넘긴 쪽을 또 넘기지 않는다
        (f.p("앞") + para(SEEN, "뒤"), ["앞", ">뒤"]),
        (f.p("앞") + para("가", SEEN, "나", SEEN, "다"), ["앞", "가|나다"]),
        (para(SEEN, "첫 문단") + f.p("뒤"), ["첫 문단", "뒤"]),  # 빈 쪽으로 시작하지 않는다
        (f.p("앞") + para("글", PAGE) + f.p("뒤"), ["앞", "글|", "뒤"]),
        (f.p("앞") + para(SEEN) + f.p("뒤"), ["앞", ">", "뒤"]),
        (table(1, row(cell(para(PAGE, "칸")))) + f.p("뒤"), ["뒤"]),
    ],
)
def test_pages_break_where_word_broke_them(body: str, expected: list[str]) -> None:
    assert describe_pages(body) == expected


def test_a_style_that_starts_a_page_makes_no_empty_one() -> None:
    """제목 1을 늘 새 쪽에서 시작하는 양식 — 문서의 첫 줄이거나 이미 넘긴 쪽의 첫 줄이면 Word는 또 넘기지 않는다."""
    chapter = '<w:style w:type="paragraph" w:styleId="Chapter"><w:name w:val="Chapter"/><w:pPr><w:pageBreakBefore/></w:pPr></w:style>'
    child = '<w:style w:type="paragraph" w:styleId="Child"><w:name w:val="Child"/><w:basedOn w:val="Chapter"/></w:style>'
    off = '<w:p><w:pPr><w:pStyle w:val="Chapter"/><w:pageBreakBefore w:val="0"/></w:pPr>' + f.run("넘기지 않는 장") + "</w:p>"
    body = f.p("첫 장", "Chapter") + f.p("글") + f.p("둘째 장", "Child") + para("글", PAGE) + f.p("셋째 장", "Chapter") + off + para("직접", ppr="<w:pageBreakBefore/>")
    view = build_view_copy(build(body, styles=chapter + child))

    starts = [paragraph.find(f"{x.W_PPR}/{x.W_PAGE_BREAK_BEFORE}") is not None for _, paragraph in list_marked(view)]
    assert starts == [False, False, True, False, False, False, True]
    assert not list(read_root(view, "word/styles.xml").iter(x.W_PAGE_BREAK_BEFORE))


def test_a_document_without_a_page_size_is_drawn_on_a4_and_a_wide_section_stays_wide() -> None:
    margins = '<w:pgMar w:top="1" w:right="1" w:bottom="1" w:left="1"/>'
    wide = f'<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>{margins}<w:cols w:num="2"/><w:pgBorders/></w:sectPr>'
    root = read_root(build_view_copy(build(f"<w:p><w:pPr>{wide}</w:pPr>{f.run('넓은 구역')}</w:p>" + f.p("다음"))))

    first, last = root.iter(x.W_SECT_PR)
    assert [child.tag for child in first] == [x.W_PG_SZ, x.W_PG_MAR, x.W_COLS]
    assert first.find(x.W_PG_SZ).get(x.W_W) == "16838"  # type: ignore[union-attr]
    assert (last.find(x.W_PG_SZ).get(x.W_W), last.find(x.W_PG_MAR).get(x.w("top"))) == ("11906", "1440")  # type: ignore[union-attr]


def make_section(inside: str = "", text: str = "끝") -> str:
    """구역의 마지막 문단."""
    return f"<w:p><w:pPr><w:sectPr>{inside}</w:sectPr></w:pPr>{f.run(text)}</w:p>"


@pytest.mark.parametrize(
    ("last_type", "first_paper", "expected"),
    [
        ("", "", ["가", "끝|", "나"]),  # 적지 않으면 다음 쪽부터다
        ('<w:type w:val="nextPage"/>', "", ["가", "끝|", "나"]),
        ('<w:type w:val="continuous"/>', "", ["가", "끝", "나"]),
        ('<w:type w:val="continuous"/>', '<w:pgSz w:w="16838" w:h="11906"/>', ["가", "끝|", "나"]),  # 종이가 바뀌면 이어 그릴 수 없다
    ],
)
def test_a_new_section_starts_a_page_the_way_word_does(last_type: str, first_paper: str, expected: list[str]) -> None:
    data = build(f.p("가") + make_section(first_paper) + f.p("나"))
    document = read_parts(data)["word/document.xml"].decode()
    front, _, back = document.rpartition("<w:sectPr>")
    view = build_view_copy(rewrite_zip(data, {"word/document.xml": f"{front}<w:sectPr>{last_type}{back}".encode()}))

    shown = ["".join("|" if item.get(x.W_TYPE) == "page" else item.text or "" for item in paragraph.iter() if item.tag in (x.W_BR, x.W_T)) for _, paragraph in list_marked(view)]
    assert shown == expected


def test_a_section_without_its_own_header_keeps_the_one_before() -> None:
    first = '<w:headerReference w:type="default" r:id="rIdHeader1"/><w:footerReference r:id="rIdFooter1"/>'
    body = make_section() + make_section(first) + make_section('<w:titlePg/><w:headerReference w:type="first" r:id="rIdHeader2"/>') + f.p("마지막 구역")
    data = build(body, headers=[f.p("머리말 하나"), f.p("첫 쪽 머리말")], footers=[f.p("꼬리말")])
    bare = re.sub(rb"<w:sectPr><w:headerReference(?:(?!</w:sectPr>).)*</w:sectPr></w:body>", b"<w:sectPr/></w:body>", read_parts(data)["word/document.xml"])
    view = build_view_copy(rewrite_zip(data, {"word/document.xml": bare}))

    sections = list(read_root(view).iter(x.W_SECT_PR))
    shown = [[(item.tag.partition("}")[2][:6], item.get(x.W_TYPE)) for item in section if item.tag in (x.W_HEADER_REF, x.W_FOOTER_REF)] for section in sections]
    assert shown == [[], [("header", "default"), ("footer", "default")], *[[("header", "default"), ("footer", "default"), ("header", "first")]] * 2]
    assert [section.find(x.W_TITLE_PG) is not None for section in sections] == [False, False, True, False]
    assert sum(name.startswith("word/header") for name in read_parts(view)) == 2


# --- 수식 ---


def term(text: str) -> str:
    return f"<m:r><m:t>{text}</m:t></m:r>"


HALF = f"<m:f><m:num>{term('1')}</m:num><m:den>{term('2')}</m:den></m:f>"


@pytest.mark.parametrize(
    ("inside", "is_kept", "text"),
    [
        (HALF, True, "값 12"),
        (f"<m:sSup><m:e>{term('10')}</m:e><m:sup>{term('6')}</m:sup></m:sSup>", True, "값 106"),
        (f"<m:sSubSup><m:e>{term('x')}</m:e><m:sub>{term('1')}</m:sub><m:sup>{term('2')}</m:sup></m:sSubSup>", False, "값 x_(1)^(2)"),
        (f"<m:acc><m:e>{HALF}</m:e></m:acc>", False, "값 (1)/(2)"),
        (f"<m:rad><m:e>{term('2')}</m:e></m:rad>", False, "값 √(2)"),  # 그리개는 차수(m:deg)가 없으면 멈춘다
        (f"<m:d><m:e>{term('a')}</m:e></m:d>", False, "값 (a)"),
    ],
)
def test_math_is_kept_when_the_painter_can_draw_it_and_written_out_when_not(inside: str, is_kept: bool, text: str) -> None:
    [(_, paragraph)] = list_marked(build_view_copy(build(para("값 ", f"<m:oMath>{inside}</m:oMath>"))))

    assert (paragraph.find(x.M_OMATH) is not None) == is_kept
    assert read_drawn(paragraph) == text


# --- 넣지 않는 것 ---


def add_relationships(data: bytes, relations: list[tuple[str, str, str, bool]], files: dict[str, bytes] | None = None) -> bytes:
    """본문의 관계(id · 종류 · 대상 · 바깥인가)와 부분을 더한 docx."""
    part = "word/_rels/document.xml.rels"
    modes = {True: ' TargetMode="External"', False: ""}
    xml = "".join(f'<Relationship Id="{rel_id}" Type="{kind}" Target="{target}"{modes[outside]}/>' for rel_id, kind, target, outside in relations)
    rels = read_parts(data)[part].decode().replace("</Relationships>", f"{xml}</Relationships>")
    return rewrite_zip(data, {part: rels.encode(), **(files or {})})


def test_nothing_but_what_we_wrote_is_in_the_copy() -> None:
    """매크로 · 붙은 개체 · 설정(바깥 틀 문서) · 메모 · 글꼴이 든 문서 — 사본에는 이름을 아는 부분만 있다."""
    ole = '<w:r><w:object><v:shape style="width:20pt;height:20pt"><v:imagedata r:id="rIdMedia_photo1_png"/></v:shape><o:OLEObject r:id="rIdOle"/></w:object></w:r>'
    comment = '<w:commentRangeStart w:id="0"/>' + f.run("메모 단 글") + '<w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r>'
    body = para("글", ole) + f"<w:p>{comment}</w:p>" + '<w:p><w:bookmarkStart w:id="7" w:name="p1"/>' + f.run("책갈피 있던 글") + '<w:bookmarkEnd w:id="7"/></w:p>'
    kinds = {
        "vbaProject.bin": "http://schemas.microsoft.com/office/2006/relationships/vbaProject", "embeddings/ole.bin": f"{f.REL}/oleObject", "settings.xml": f"{f.REL}/settings",
        "comments.xml": f"{f.REL}/comments", "fontTable.xml": f"{f.REL}/fontTable", "webSettings.xml": f"{f.REL}/webSettings",
    }
    relations = [("rIdOle" if "ole" in name else f"rIdX{number}", kind, name, False) for number, (name, kind) in enumerate(kinds.items())]
    view = build_view_copy(add_relationships(build(body), relations, {f"word/{name}": b"SECRET PART" for name in kinds}))

    parts = read_parts(view)
    media = rf"word/media/(?:[0-9a-f]{{16}}\.(?:{'|'.join(IMAGE_TYPES)})|none\.bin)"
    allowed = re.compile(rf"\[Content_Types\]\.xml|_rels/\.rels|word/(?:_rels/)?(?:document|styles|theme|footnotes|endnotes|header\d+|footer\d+)\.xml(?:\.rels)?|{media}")
    assert [name for name in parts if not allowed.fullmatch(name)] == []
    assert not any(b"SECRET PART" in content for content in parts.values())
    assert [mark.get(x.W_NAME) for mark in read_root(view).iter(x.W_BOOKMARK_START)] == ["p1", "p2", "p3"]
    banned = {x.W_OBJECT, x.W_PICT, x.MC_ALTERNATE_CONTENT, x.W_SDT, x.W_NUM_PR, x.W_FLD_CHAR, x.W_INSTR_TEXT, x.W_FLD_SIMPLE, x.W_COMMENT_REF, x.W_ALT_CHUNK}
    assert {element.tag for element in read_root(view).iter()} & banned == set()


@pytest.mark.parametrize(
    ("address", "is_kept"),
    [
        ("https://example.com/a?b=1&amp;c=2", True), ("HTTP://EXAMPLE.COM", True), ("mailto:a@example.com", True),
        ("javascript:alert(1)", False), (" javascript:alert(1)", False), ("file:///etc/passwd", False), ("data:text/html,x", False), ("vbscript:x", False), ("//example.com/x", False),
    ],
)
def test_only_web_links_stay_links(address: str, is_kept: bool) -> None:
    body = "<w:p><w:hyperlink r:id='rIdLink'>" + f.run("누르는 글") + "</w:hyperlink><w:hyperlink w:anchor='x'>" + f.run(" 안쪽 링크") + "</w:hyperlink></w:p>"
    view = build_view_copy(add_relationships(build(body), [("rIdLink", HYPERLINK, address, True)]))

    [(_, paragraph)] = list_marked(view)
    assert read_drawn(paragraph) == "누르는 글 안쪽 링크"
    assert len(paragraph.findall(x.W_HYPERLINK)) == is_kept
    outside = [item.get("Target", "") for item in read_root(view, "word/_rels/document.xml.rels") if item.get("TargetMode") == "External"]
    assert outside == ([address.replace("&amp;", "&")] if is_kept else [])


def test_a_style_goes_along_under_a_short_name_of_our_own() -> None:
    """스타일 id는 그리개가 CSS 선택자에 그대로 끼운다 — 이름을 바꿔도 가리키는 쪽과 이어받음이 함께 바뀐다."""
    odd = 'Strange} * {position:fixed'
    styles = (
        '<w:docDefaults><w:rPrDefault><w:rPr><w:sz w:val="20"/></w:rPr></w:rPrDefault></w:docDefaults>'
        f'<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:rPr><w:color w:val="112233"/></w:rPr></w:style>'
        f'<w:style w:type="paragraph" w:styleId="{odd}"><w:name w:val="x"/><w:basedOn w:val="Normal"/><w:pPr><w:jc w:val="right"/></w:pPr></w:style>'
    )
    view = build_view_copy(build(f.p("글", odd), styles=styles))

    root = read_root(view, "word/styles.xml")
    base, own = root.findall(x.W_STYLE)
    [(_, paragraph)] = list_marked(view)
    used = paragraph.find(f"{x.W_PPR}/{x.W_PSTYLE}")
    assert used is not None and used.get(x.W_VAL) == own.get(x.W_STYLE_ID)
    assert own.find(x.W_BASED_ON).get(x.W_VAL) == base.get(x.W_STYLE_ID)  # type: ignore[union-attr]
    assert re.fullmatch(r"s\d+", own.get(x.W_STYLE_ID, "")) and own.find(f"{x.W_PPR}/{x.w('jc')}") is not None
    assert base.get(x.w("default")) == "1" and root.find(f".//{x.w('sz')}") is not None
    assert odd not in read_parts(view)["word/styles.xml"].decode()


def test_hiding_written_in_a_style_does_not_hide_what_the_reader_saw() -> None:
    hidden = '<w:style w:type="character" w:styleId="Hid"><w:name w:val="Hid"/><w:rPr><w:vanish/><w:b/></w:rPr></w:style>'
    runs = f.run("숨긴 글", '<w:rStyle w:val="Hid"/>'), f.run("다시 보이는 글", '<w:rStyle w:val="Hid"/><w:vanish w:val="0"/>')
    view = build_view_copy(build(para(*runs), styles=STYLES + hidden))

    assert [read_drawn(paragraph) for _, paragraph in list_marked(view)] == ["다시 보이는 글"]
    styles = read_root(view, "word/styles.xml")
    assert not list(styles.iter(x.W_VANISH)) and list(styles.iter(x.W_B))


@pytest.mark.parametrize(("content", "is_kept"), [("<broken", False), (f"<a:theme xmlns:a='{x.A_NS}'/>", False), (f"<a:theme xmlns:a='{x.A_NS}'><a:themeElements/></a:theme>", True)])
def test_a_theme_the_painter_would_stop_at_is_left_out(content: str, is_kept: bool) -> None:
    data = add_relationships(build(f.p("글")), [("rIdTheme", f"{f.REL}/theme", "theme/theme1.xml", False)], {"word/theme/theme1.xml": content.encode()})

    assert ("word/theme.xml" in read_parts(build_view_copy(data))) == is_kept


# --- 받지 않는 것 · 같은 입력 · 큰 문서 ---


def test_a_file_the_reader_refuses_has_no_copy() -> None:
    for data, limits, code in ((b"%PDF-1.4", None, "pdf"), (build(f.p("가") * 40), WordLimits(max_tree_nodes=30), "too_large"), (build("<w:p><w:altChunk/></w:p>"), None, "alt_chunk")):
        with pytest.raises(WordRejected) as caught:
            build_view_copy(data, limits)
        assert caught.value.code == code


def test_the_same_file_gives_the_same_copy() -> None:
    for name, data in build_shapes().items():
        assert build_view_copy(data) == build_view_copy(data), name


def test_a_paragraph_is_numbered_the_same_whichever_way_it_is_read() -> None:
    """바꾸기는 자취 없이 읽고 사본은 자취를 남기며 읽는다 — 번호가 같아야 표지가 제 문단을 가리킨다."""
    body = para("앞", f.make_textbox_run(f.p("상자"))) + table(1, row(cell(f.p("칸") + para("도형", f.make_canvas_run(flow_shapes(True, glued=True)))))) + f.numbered("끝", PAREN)

    assert read_view(body)[1] == "앞" and read_view(body)[2] == "상자"
    assert find_differences(build(body)) == []


def test_a_document_of_two_hundred_pages_is_quick() -> None:
    page = "".join(f.numbered(f"{number}번째 줄을 확인하고 값을 기록지에 적는다.", CLAUSE, number % 3) for number in range(20)) + table(3, *(row("항목", "내용을 적는다.", "기준") for _ in range(8)))
    data = build(page * 200)
    started = time.perf_counter()

    view = build_view_copy(data)

    assert time.perf_counter() - started < 15  # 기한은 60초다
    assert len(list_marked(view)) == 200 * (20 + 24)
