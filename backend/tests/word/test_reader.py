"""구조 나무 읽기 — 추출기가 잃던 것(첨자 · 기호 글꼴 · 굵게 · 링크 · 목록 수준 · 각주 자리 · 숨긴 글 · 묶음 속 사진)과 표 · 그림 · 목차."""

import dataclasses
import struct
import zipfile
import zlib
from io import BytesIO

import pytest

from app.word.reader import read_word
from app.word.types import (
    ALT_CHUNK,
    INVALID_FORMAT,
    Break,
    DrawingRef,
    ImageRef,
    NoteRef,
    Paragraph,
    Run,
    TextBox,
    UnknownGraphic,
    WordLimits,
    WordRejected,
)
from tests.word import docx_factory as f
from tests.word.helpers import iter_paragraphs, iter_tables, read_body, rewrite_zip, text_of


def para(*runs: str, ppr: str = "") -> str:
    return f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{''.join(runs)}</w:p>"


def first(tree_body: tuple, index: int = 0) -> Paragraph:
    return list(iter_paragraphs(tree_body))[index]


def test_plain_paragraphs_keep_their_order_and_text() -> None:
    tree = read_body(f.p("첫째 문단") + f.p("") + f.p("Second paragraph"))

    assert [text_of(p) for p in iter_paragraphs(tree.body)] == ["첫째 문단", "", "Second paragraph"]


def test_superscript_and_subscript_survive_as_run_formats() -> None:
    body = para(f.run("10"), f.run("6", '<w:vertAlign w:val="superscript"/>'), f.run(" CFU, H"), f.run("2", '<w:vertAlign w:val="subscript"/>'), f.run("O"))

    runs = first(read_body(body).body).runs

    assert runs == (Run("10"), Run("6", vert="sup"), Run(" CFU, H"), Run("2", vert="sub"), Run("O"))


def test_symbol_font_characters_keep_font_and_code() -> None:
    sym = '<w:r><w:sym w:font="Symbol" w:char="F0B1"/></w:r>'
    wing = '<w:r><w:sym w:font="Wingdings" w:char="F0FE"/></w:r>'
    typed = f.run("m", '<w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/>')

    runs = first(read_body(para(f.run("± "), sym, wing, typed)).body).runs

    assert runs[0] == Run("± ")
    assert runs[1] == Run(chr(0xF0B1), font="symbol", is_symbol=True)
    assert runs[2] == Run(chr(0xF0FE), font="wingdings", is_symbol=True)
    assert runs[3] == Run("m", font="symbol")


def test_symbol_char_nobody_can_store_becomes_the_replacement_character() -> None:
    body = para('<w:r><w:sym w:font="Symbol" w:char="D800"/></w:r>', '<w:r><w:sym w:font="Symbol" w:char="0000"/></w:r>')

    assert text_of(first(read_body(body).body)) == chr(0xFFFD) * 2


@pytest.mark.parametrize("char", ["", "ZZZZ", "FFFFFFFF"])
def test_unreadable_symbol_code_is_rejected(char: str) -> None:
    with pytest.raises(WordRejected) as caught:
        read_body(para(f'<w:r><w:sym w:font="Symbol" w:char="{char}"/></w:r>'))

    assert caught.value.code == INVALID_FORMAT


def test_bold_italic_strike_and_merging_of_equal_neighbours() -> None:
    body = para(f.run("굵"), f.run("게", "<w:b/>"), f.run("굵", "<w:b/>"), f.run("기울임", "<w:i/>"), f.run("지움", "<w:strike/>"), f.run("끔", '<w:b w:val="0"/>'))

    runs = first(read_body(body).body).runs

    assert runs == (Run("굵"), Run("게굵", bold=True), Run("기울임", italic=True), Run("지움", strike=True), Run("끔"))


def test_character_style_formats_apply_and_direct_formats_win() -> None:
    styles = (
        '<w:style w:type="character" w:styleId="Strong"><w:name w:val="Strong"/><w:rPr><w:b/><w:i/></w:rPr></w:style>'
        '<w:style w:type="character" w:styleId="Child"><w:name w:val="Child"/><w:basedOn w:val="Strong"/><w:rPr><w:i w:val="0"/></w:rPr></w:style>'
    )
    body = para(
        '<w:r><w:rPr><w:rStyle w:val="Strong"/></w:rPr><w:t>a</w:t></w:r>',
        '<w:r><w:rPr><w:rStyle w:val="Child"/></w:rPr><w:t>b</w:t></w:r>',
        '<w:r><w:rPr><w:rStyle w:val="Strong"/><w:b w:val="0"/></w:rPr><w:t>c</w:t></w:r>',
    )

    runs = first(read_body(body, styles=styles).body).runs

    assert runs == (Run("a", bold=True, italic=True), Run("b", bold=True), Run("c", italic=True))


def test_hyperlinks_keep_the_outside_address_only_for_outside_links() -> None:
    data = f.build_docx(para('<w:hyperlink r:id="rIdLink"><w:r><w:t>site</w:t></w:r></w:hyperlink>', f.run(" 뒤"), '<w:hyperlink w:anchor="top"><w:r><w:t>안쪽</w:t></w:r></w:hyperlink>'))
    rels = (
        '<Relationship Id="rIdLink" Type="http://x/hyperlink" Target="https://example.test/page?a=1" TargetMode="External"/>'
    )
    old = zipfile.ZipFile(BytesIO(data)).read("word/_rels/document.xml.rels").decode()
    data = rewrite_zip(data, {"word/_rels/document.xml.rels": old.replace("</Relationships>", rels + "</Relationships>").encode()})

    runs = first(read_word(data).body).runs

    assert runs == (Run("site", href="https://example.test/page?a=1"), Run(" 뒤"), Run("안쪽", href="#top"))  # 안쪽 링크는 책갈피 이름으로 — 바깥 주소와 섞이지 않는다


def test_hidden_text_is_kept_with_a_mark_and_counted() -> None:
    body = para(f.run("보이는 "), f.run("숨김", "<w:vanish/>"), f.run(" 글"))

    tree = read_body(body)

    assert first(tree.body).runs == (Run("보이는 "), Run("숨김", hidden=True), Run(" 글"))
    assert tree.counts.hidden_chars == 2
    assert tree.raw_texts == ("보이는  글",)  # 누락 대조 글에는 숨긴 글이 없다


@pytest.mark.parametrize(
    ("rpr", "vert", "strike"),
    [
        ("<w:strike/>", "", True), ('<w:strike/><w:dstrike w:val="0"/>', "", True), ('<w:strike w:val="0"/><w:dstrike/>', "", True), ('<w:strike w:val="0"/><w:dstrike w:val="0"/>', "", False),
        ('<w:rStyle w:val="Struck"/><w:dstrike w:val="0"/>', "", True), ('<w:rStyle w:val="Struck"/><w:strike w:val="0"/>', "", False),
        ('<w:vertAlign w:val="superscript"/>', "sup", False), ('<w:position w:val="6"/>', "sup", False), ('<w:position w:val="-6"/>', "sub", False), ('<w:position w:val="2"/>', "", False),
        ('<w:position w:val="6"/><w:vertAlign w:val="baseline"/>', "sup", False), ('<w:position w:val="-6"/><w:vertAlign w:val="superscript"/>', "sup", False),
        ('<w:rStyle w:val="Raised"/>', "sup", False), ('<w:rStyle w:val="Raised"/><w:vertAlign w:val="baseline"/>', "", False),
    ],
)
def test_a_script_and_a_strike_are_seen_however_they_are_written(rpr: str, vert: str, strike: bool) -> None:
    """한 줄과 두 줄 취소선은 서로 끄지 않고, 올려 쓴 글자(position)도 첨자다 — 놓치면 지운 글이 산 글이 되고 10⁶이 106이 된다."""
    styles = "".join(
        f'<w:style w:type="character" w:styleId="{name}"><w:name w:val="{name}"/><w:rPr>{inside}</w:rPr></w:style>'
        for name, inside in (("Struck", "<w:strike/>"), ("Raised", '<w:vertAlign w:val="superscript"/>'))
    )

    assert first(read_body(para(f.run("글", rpr)), styles=styles).body).runs == (Run("글", vert=vert, strike=strike),)


def test_things_in_hidden_text_are_left_out_and_counted() -> None:
    """숨긴 글에 든 그림 · 도형 · 각주는 Word에 보이지 않는다 — 보이는 것으로 들여오면 원래 없던 그림이 생긴다."""
    hide = "<w:r><w:rPr><w:vanish/></w:rPr>"
    things = [f.make_drawing_run("photo1.png"), f.make_textbox_run(f.p("숨긴 상자")), '<w:r><w:footnoteReference w:id="1"/></w:r>', "<w:r><w:br/></w:r>", '<w:r><w:br w:type="page"/></w:r>']
    hidden = "".join(thing.replace("<w:r>", hide, 1) for thing in things)
    field = f'{hide}<w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>FORMTEXT</w:instrText></w:r>{hide}<w:fldChar w:fldCharType="end"/></w:r>'

    tree = read_body(para(f.run("앞"), hidden, field, f.run(" 뒤")), media={"photo1.png": f.TINY_PNG}, footnotes=[f.p("각주")])

    assert (first(tree.body).runs, tree.images) == ((Run("앞 뒤"),), ())
    assert (tree.counts.hidden_objects, tree.counts.page_breaks) == (4, 0)
    assert tree.raw_texts == ("앞 뒤",)


def test_a_struck_or_hidden_part_of_an_equation_is_seen() -> None:
    def term(text: str, rpr: str = "") -> str:
        return f"<m:r><w:rPr>{rpr}<w:i/></w:rPr><m:t>{text}</m:t></m:r>"

    tree = read_body(para("<m:oMath>" + term("5", "<w:strike/>") + term("+1") + term("숨김", "<w:vanish/>") + "</m:oMath>"))

    assert first(tree.body).runs == (Run("5", strike=True), Run("+1"), Run("숨김", hidden=True))
    assert (tree.counts.hidden_chars, tree.raw_texts) == (2, ("5+1",))


@pytest.mark.parametrize(("turn", "is_turned"), [("", False), ('rot="0"', False), ('rot="21600000"', False), ('rot="5400000"', True), ('rot="-60000"', True), ('flipH="1"', True), ('flipV="true"', True), ('flipH="0"', False)])
def test_a_turned_picture_is_told_apart(turn: str, is_turned: bool) -> None:
    [picture] = first(read_body(para(f.make_drawing_run("photo1.png").replace("<a:xfrm>", f"<a:xfrm {turn}>")), media={"photo1.png": f.TINY_PNG}).body).runs

    assert isinstance(picture, ImageRef) and picture.is_turned == is_turned


def test_underline_and_color_are_marked_and_counted() -> None:
    body = para(f.run("밑줄", '<w:u w:val="single"/>'), f.run("없음", '<w:u w:val="none"/>'), f.run("빨강", '<w:color w:val="FF0000"/>'), f.run("검정", '<w:color w:val="000000"/>'), f.run("형광", '<w:highlight w:val="yellow"/>'))

    tree = read_body(body)

    assert first(tree.body).runs == (Run("밑줄", underline=True), Run("없음"), Run("빨강", colored=True), Run("검정"), Run("형광", colored=True))
    assert (tree.counts.underline_runs, tree.counts.color_runs) == (1, 2)


def test_tabs_line_breaks_and_page_breaks() -> None:
    body = para("<w:r><w:t>가</w:t><w:tab/><w:t>나</w:t><w:br/><w:t>다</w:t><w:br w:type=\"page\"/><w:t>라</w:t></w:r>")

    tree = read_body(body)

    assert first(tree.body).runs == (Run("가\t나"), Break("line"), Run("다"), Break("page"), Run("라"))
    assert tree.counts.page_breaks == 1


def test_footnotes_endnotes_and_their_places() -> None:
    ref = '<w:r><w:footnoteReference w:id="1"/></w:r>'
    end = '<w:r><w:endnoteReference w:id="1"/></w:r>'
    tree = read_body(para(f.run("본문"), ref, end), footnotes=[f.p("각주 글")], endnotes=[f.p("미주 글")])

    assert first(tree.body).runs == (Run("본문"), NoteRef("footnote", "1"), NoteRef("endnote", "1"))
    assert [(n.kind, n.note_id, text_of(first(n.nodes))) for n in tree.notes] == [("footnote", "1", "각주 글"), ("endnote", "1", "미주 글")]


def test_note_whose_only_reference_was_deleted_is_dropped() -> None:
    kept = '<w:r><w:footnoteReference w:id="1"/></w:r>'
    gone = '<w:del w:id="9" w:author="S" w:date="2026-12-01T00:00:00Z"><w:r><w:footnoteReference w:id="2"/></w:r></w:del>'

    tree = read_body(para(f.run("본문"), kept, gone), footnotes=[f.p("남는 각주"), f.p("사라진 각주")])

    assert [n.note_id for n in tree.notes] == ["1"]


def test_headers_footers_and_core_title() -> None:
    data = f.build_docx(f.p("본문"), headers=[f.p("머리말")], footers=[f.p("꼬리말")])
    core = (
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>합성 제목</dc:title></cp:coreProperties>'
    ).encode()

    tree = read_word(rewrite_zip(data, {"docProps/core.xml": core}))

    assert [text_of(first(h)) for h in tree.headers] == ["머리말"]
    assert [text_of(first(h)) for h in tree.footers] == ["꼬리말"]
    assert tree.core_title == "합성 제목"
    assert tree.raw_texts == ("본문",)  # 누락 대조는 본문만


def test_bookmarks_belong_to_their_paragraph() -> None:
    body = para('<w:bookmarkStart w:id="1" w:name="_Ref001"/>', f.run("가"), '<w:bookmarkEnd w:id="1"/>') + f.p("나")

    tree = read_body(body)

    assert [p.bookmarks for p in iter_paragraphs(tree.body)] == [("_Ref001",), ()]


def test_language_halves_from_bookmarks_and_from_styles() -> None:
    marks = para('<w:bookmarkStart w:id="1" w:name="KorChap1"/>', f.run("가")) + para('<w:bookmarkStart w:id="2" w:name="engchap1"/>', f.run("a"))
    one = para('<w:bookmarkStart w:id="1" w:name="KorChap1"/>', f.run("가"))
    styles = f.make_style("K", "Body [Kor]") + f.make_style("E", "Body [Eng]")
    styled = f.p("가", style="K") + f.p("a", style="E")

    assert read_body(marks).has_language_halves is True
    assert read_body(one).has_language_halves is False
    assert read_body(styled, styles=styles).has_language_halves is True
    assert read_body(f.p("가")).has_language_halves is False


def test_table_cells_spans_merges_header_rows_and_widths() -> None:
    cell = lambda text, span=1, vm="": (  # noqa: E731
        "<w:tc><w:tcPr>"
        + (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "")
        + ('<w:vMerge w:val="restart"/>' if vm == "r" else "<w:vMerge/>" if vm == "c" else "")
        + f"</w:tcPr>{f.p(text)}</w:tc>"
    )
    rows = (
        f.make_row(["머리 가", "머리 나", "머리 다"], header=True)
        + f"<w:tr>{cell('합침', 2)}{cell('위', vm='r')}</w:tr>"
        + f"<w:tr><w:trPr><w:gridBefore w:val=\"1\"/></w:trPr>{cell('둘째 열')}{cell('', vm='c')}</w:tr>"
    )

    (table,) = iter_tables(read_body(f.make_grid_table(3, rows, [1000, 2000, 3000])).body)

    assert table.widths == (1000, 2000, 3000)
    assert [row.is_header for row in table.rows] == [True, False, False]
    assert [(c.col, c.span, c.v_merge) for c in table.rows[1].cells] == [(0, 2, None), (2, 1, "restart")]
    assert [(c.col, c.span, c.v_merge) for c in table.rows[2].cells] == [(1, 1, None), (2, 1, "continue")]
    assert text_of(first(table.rows[1].cells[0].nodes)) == "합침"


def test_nested_tables_stay_inside_their_cell() -> None:
    inner = f.tbl([["안 가", "안 나"]])
    outer = f.make_grid_table(1, f"<w:tr><w:tc>{f.p('바깥 글')}{inner}<w:p/></w:tc></w:tr>")

    tables = list(iter_tables(read_body(outer).body))

    assert len(tables) == 2
    assert [type(n).__name__ for n in tables[0].rows[0].cells[0].nodes] == ["Paragraph", "Table", "Paragraph"]


def test_deeply_nested_tables_read_without_blowing_the_stack() -> None:
    xml = f.p("가장 안")
    for _ in range(40):
        xml = f.make_grid_table(1, f"<w:tr><w:tc>{xml}<w:p/></w:tc></w:tr>")

    tree = read_body(xml)

    assert len(list(iter_tables(tree.body))) == 40
    assert "가장 안" in [text_of(p) for p in iter_paragraphs(tree.body)]


def test_images_carry_size_hash_pixels_and_flags() -> None:
    pic = f.make_drawing_run("a.png", cx=360000, cy=720000)
    anchored = f.make_drawing_run("a.png", cx=100, cy=200, anchor=True)
    cropped = f.make_drawing_run("a.png").replace("<a:stretch>", '<a:srcRect l="1000"/><a:stretch>')
    tree = read_body(para(pic, anchored, cropped), media={"a.png": f.TINY_PNG})

    refs = [r for r in first(tree.body).runs if isinstance(r, ImageRef)]

    assert [(r.part, r.cx, r.cy, r.is_anchor, r.is_cropped) for r in refs] == [
        ("word/media/a.png", 360000, 720000, False, False),
        ("word/media/a.png", 100, 200, True, False),
        ("word/media/a.png", 914400, 914400, False, True),
    ]
    (image,) = tree.images
    assert (image.part, image.kind, image.px, image.size, image.data) == ("word/media/a.png", "png", (1, 1), len(f.TINY_PNG), f.TINY_PNG)
    assert len(image.sha256) == 64


def test_image_in_a_table_cell_and_a_missing_image_file() -> None:
    cell_pic = f"<w:tr><w:tc>{para(f.make_drawing_run('a.png'))}</w:tc></w:tr>"
    tree = read_body(f.make_grid_table(1, cell_pic) + para(f.make_drawing_run("gone.png")), media={"a.png": f.TINY_PNG})
    # gone.png는 관계만 만들어 주지 않은 상태 — 문서에 관계 id가 없다. 버리지 않고 "그림이 있었다"는 표시를 남긴다
    runs = [r for p in iter_paragraphs(tree.body) for r in p.runs]

    assert [getattr(r, "part", r) for r in runs] == ["word/media/a.png", UnknownGraphic("image_missing")]
    assert tree.counts.unknown_graphics == 1
    assert [i.part for i in tree.images] == ["word/media/a.png"]


def test_image_kinds_and_pixel_sizes_come_from_the_header_bytes() -> None:
    def png(width: int, height: int) -> bytes:
        def chunk(kind: bytes, body: bytes) -> bytes:
            return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IEND", b"")

    jpeg = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x0b\x08\x00\x20\x00\x40\x01\x01\x11\x00"
    gif = b"GIF89a" + struct.pack("<HH", 7, 9) + b"\x00" * 4
    bmp = b"BM" + b"\x00" * 16 + struct.pack("<ii", 12, -8) + b"\x00" * 4
    emf = b"\x01\x00\x00\x00" + b"\x6c\x00\x00\x00" + b"\x00" * 32 + b" EMF" + b"\x00" * 8
    media = {"a.png": png(30, 20), "b.jpg": jpeg, "c.gif": gif, "d.bmp": bmp, "e.emf": emf, "f.dat": b"?"}
    body = para(*(f.make_drawing_run(name) for name in media))

    tree = read_body(body, media=media)

    assert {i.part.rsplit("/", 1)[1]: (i.kind, i.px) for i in tree.images} == {
        "a.png": ("png", (30, 20)), "b.jpg": ("jpeg", (64, 32)), "c.gif": ("gif", (7, 9)),
        "d.bmp": ("bmp", (12, 8)), "e.emf": ("emf", None), "f.dat": ("dat", None),
    }


def test_image_bytes_over_the_limit_are_rejected() -> None:
    body = para(f.make_drawing_run("a.png"))

    with pytest.raises(WordRejected) as caught:
        read_word(f.build_docx(body, media={"a.png": f.TINY_PNG}), WordLimits(max_image_bytes=10))

    assert (caught.value.code, caught.value.what) == ("too_large", "images")


def test_vml_picture_ole_object_and_unknown_graphic() -> None:
    vml = f.make_vml_picture_run("a.png", "width:28.35pt;height:14.175pt")
    ole = f'<w:r><w:object><v:shape style="width:2cm;height:1cm"><v:imagedata r:id="{f.get_media_rel_id("a.png")}"/></v:shape></w:object></w:r>'
    odd = "<w:r><w:pict><v:line/></w:pict></w:r>"
    chart = (
        '<w:r><w:drawing><wp:inline><wp:extent cx="1" cy="1"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"/>'
        "</a:graphic></wp:inline></w:drawing></w:r>"
    )
    tree = read_body(para(vml, ole, odd, chart), media={"a.png": f.TINY_PNG})

    runs = first(tree.body).runs

    assert runs[0] == ImageRef("word/media/a.png", cx=360045, cy=180022)
    assert runs[1] == ImageRef("word/media/a.png", cx=720000, cy=360000, is_ole=True)
    assert runs[2:] == (UnknownGraphic("vml"), UnknownGraphic("chart"))
    assert tree.counts.unknown_graphics == 2


def test_text_box_reads_the_choice_once_and_nested_boxes_once() -> None:
    inner = f.make_textbox_run(f.p("안쪽 상자"))
    outer = f.make_textbox_run(f.p("바깥 상자") + f"<w:p>{inner}</w:p>")

    tree = read_body(f"<w:p>{f.make_textbox_run(f.p('떠 있는 글'))}</w:p><w:p>{outer}</w:p>")

    boxes = [run for p in iter_paragraphs(tree.body) for run in p.runs if isinstance(run, TextBox)]
    assert [[text_of(p) for p in iter_paragraphs(b.nodes)] for b in boxes] == [["떠 있는 글"], ["바깥 상자", ""]]
    nested = [r for p in iter_paragraphs(boxes[1].nodes) for r in p.runs if isinstance(r, TextBox)]
    assert [[text_of(p) for p in iter_paragraphs(b.nodes)] for b in nested] == [["안쪽 상자"]]
    assert tree.counts.textboxes == 3


def test_toc_reasons_from_style_field_content_control_and_leader() -> None:
    styles = f.make_style("TOC1", "toc 1")
    field_p = (
        '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> TOC \\o "1-3" </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>목차 줄</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
    )
    sdt = (
        '<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr>'
        f"<w:sdtContent>{f.p('감싼 목차')}</w:sdtContent></w:sdt>"
    )
    leader = f.p("1. 목적 ........ 3")
    body = f.p("스타일", style="TOC1") + field_p + sdt + leader + f.p("본문")

    tree = read_body(body, styles=styles)

    assert [p.toc_reasons for p in iter_paragraphs(tree.body)] == [("style",), ("field",), ("sdt",), ("leader",), ()]
    assert tree.counts.fields == 1


def test_heading_style_outline_level_caption_and_style_name() -> None:
    styles = f.make_style("H", "heading 2") + f.make_style("O", "Custom Outline", outline=2) + f.make_style("C", "caption")
    body = f.p("제목", style="H") + f.p("개요", style="O") + f.p("캡션", style="C") + f.p("본문") + f.p("모르는", style="Unknown")

    paragraphs = list(iter_paragraphs(read_body(body, styles=styles).body))

    assert [(p.style_name, p.heading_level, p.is_caption) for p in paragraphs] == [
        ("heading 2", 2, False), ("Custom Outline", 3, False), ("caption", None, True), ("", None, False), ("Unknown", None, False),
    ]


def test_math_text_is_counted_and_kept() -> None:
    body = para(f.run("a "), '<m:oMath><m:r><m:t>x2</m:t></m:r></m:oMath>')

    tree = read_body(body)

    assert text_of(first(tree.body)) == "a x2"
    assert tree.counts.equations == 1


def test_drawing_ref_and_text_box_inside_a_paragraph_keep_document_order() -> None:
    body = para(f.run("앞"), f.make_canvas_run(), f.run("뒤"))

    runs = first(read_body(body).body).runs

    assert [type(r).__name__ for r in runs] == ["Run", "DrawingRef", "Run"]
    assert isinstance(runs[1], DrawingRef)


def test_alt_chunk_constant_is_what_package_tests_expect() -> None:
    assert ALT_CHUNK == "alt_chunk"


def test_reading_is_deterministic() -> None:
    body = f.p("가") + para(f.make_drawing_run("a.png"))
    data = f.build_docx(body, media={"a.png": f.TINY_PNG})

    assert read_word(data) == read_word(data)


def test_limits_object_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        WordLimits().max_file_bytes = 1  # type: ignore[misc]
