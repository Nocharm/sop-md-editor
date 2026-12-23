"""글이나 수가 조용히 사라지거나 바뀌지 않는다 — 도형 글 · 수식 · 필드 · 목차 · 그림 · 서식(검토 지적 아홉 + 작은 것)."""

import dataclasses
import struct
import zipfile
from io import BytesIO

import pytest

from app.word.reader import read_word
from app.word.types import (
    ALT_CHUNK,
    DrawingRef,
    ImageRef,
    Paragraph,
    Placeholder,
    Run,
    TextBox,
    UnknownGraphic,
    WordLimits,
    WordRejected,
    get_shape_text,
)
from tests.word import docx_factory as f
from tests.word import shapes as sh
from tests.word.helpers import iter_paragraphs, iter_tables, read_body, rewrite_zip, text_of

SUP = '<w:vertAlign w:val="superscript"/>'


def sup(text: str) -> str:
    return f.run(text, SUP)


def sym(char: str, font: str = "Symbol") -> str:
    return f'<w:r><w:sym w:font="{font}" w:char="{char}"/></w:r>'


def fc(kind: str) -> str:
    return f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'


def instr(text: str) -> str:
    return f'<w:r><w:instrText xml:space="preserve">{text}</w:instrText></w:r>'


def para(*parts: str) -> str:
    return f"<w:p>{''.join(parts)}</w:p>"


def inline_runs(tree) -> list:  # type: ignore[no-untyped-def]
    return [r for p in iter_paragraphs(tree.body) for r in p.runs]


def shape_with_text(ident: int, inner: str) -> str:
    return (
        f'<wps:wsp><wps:cNvPr id="{ident}" name="S{ident}"/><wps:cNvSpPr/><wps:spPr><a:xfrm><a:off x="0" y="{ident * 600000}"/><a:ext cx="1000000" cy="500000"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:ln w="9525"/></wps:spPr><wps:txbx><w:txbxContent>{inner}</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp>'
    )


def lone(inner: str) -> str:
    return (
        '<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:anchor><wp:extent cx="100" cy="100"/><a:graphic>'
        f'<a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">{inner}</a:graphicData></a:graphic></wp:anchor></w:drawing></mc:Choice></mc:AlternateContent></w:r>'
    )


def drawing_shapes(tree) -> list:  # type: ignore[no-untyped-def]
    return [s for r in inline_runs(tree) if isinstance(r, DrawingRef) for s in r.drawing.shapes]


# --- 1. 도형 글 · 수식 ---


def test_shape_text_keeps_superscripts_symbols_hyphens_and_runs() -> None:
    first = "<w:p>" + f.run("CFU ") + sym("F0B3") + f.run(" 10") + sup("6") + "</w:p>"
    second = "<w:p>" + f.run("보관 ") + "<w:r><w:noBreakHyphen/></w:r>" + f.run("20 °C") + "</w:p>"
    tree = read_body(f"<w:p>{f.make_canvas_run(shape_with_text(1, first) + shape_with_text(2, second))}</w:p>")

    one, two = drawing_shapes(tree)

    runs = [r for p in iter_paragraphs(one.nodes) for r in p.runs]
    assert runs == [Run("CFU "), Run(chr(0xF0B3), font="symbol", is_symbol=True), Run(" 10"), Run("6", vert="sup")]
    assert get_shape_text(two) == "보관 -20 °C"  # 줄 안 바꿈 하이픈이 사라지지 않는다
    assert tree.raw_texts == ("CFU " + chr(0xF0B3) + " 106", "보관 -20 °C")  # 누락 대조 글에도 기호 · 하이픈이 있다


def test_shape_text_is_not_cut_and_keeps_auto_numbers() -> None:
    long = "가" * 400 + " 기준은 0.5 bar 이하이다"
    lists = f.make_list(1, [("decimal", "%1.")], [1])
    xml = shape_with_text(1, f.p(long)) + shape_with_text(2, f.numbered("전원 끔", 1) + f.numbered("밸브 닫음", 1))

    tree = read_body(f"<w:p>{f.make_canvas_run(xml)}</w:p>" + f.numbered("본문 목록", 1), numbering=lists)

    one, two = drawing_shapes(tree)
    assert get_shape_text(one) == long
    assert [p.number.label for p in iter_paragraphs(two.nodes)] == ["1.", "2."]  # type: ignore[union-attr]
    assert [p.number.label for p in iter_paragraphs(tree.body) if p.number] == ["3."]  # 도형 속 번호도 문서 순서로 센다


def test_equation_super_and_subscripts_become_vert_runs() -> None:
    def m(text: str) -> str:
        return f"<m:r><m:t>{text}</m:t></m:r>"

    power = f"<m:oMath><m:sSup><m:e>{m('10')}</m:e><m:sup>{m('6')}</m:sup></m:sSup></m:oMath>"
    water = f"<m:oMath><m:sSub><m:e>{m('H')}</m:e><m:sub>{m('2')}</m:sub></m:sSub>{m('O')}</m:oMath>"
    both = f"<m:oMath><m:sSubSup><m:e>{m('x')}</m:e><m:sub>{m('i')}</m:sub><m:sup>{m('2')}</m:sup></m:sSubSup></m:oMath>"

    tree = read_body(para(f.run("기준 "), power, f.run(" · "), water, f.run(" · "), both))

    runs = inline_runs(tree)
    assert [(r.text, r.vert) for r in runs] == [  # type: ignore[union-attr]
        ("기준 10", ""), ("6", "sup"), (" · H", ""), ("2", "sub"), ("O · x", ""), ("i", "sub"), ("2", "sup"),
    ]
    assert tree.counts.equations == 3


def test_equation_parts_that_cannot_be_text_stay_as_placeholders() -> None:
    def m(text: str) -> str:
        return f"<m:r><m:t>{text}</m:t></m:r>"

    fraction = f"<m:oMath><m:f><m:num>{m('1')}</m:num><m:den>{m('2')}</m:den></m:f></m:oMath>"
    root = f"<m:oMath><m:rad><m:deg/><m:e>{m('x')}</m:e></m:rad></m:oMath>"

    tree = read_body(para(f.run("약 "), fraction, f.run(" 와 "), root))

    placeholders = [r for r in inline_runs(tree) if isinstance(r, Placeholder)]
    assert placeholders == [Placeholder("math", "f", "1/2"), Placeholder("math", "rad", "x")]
    assert tree.counts.math_parts == 2


def test_raw_texts_carry_symbols_hyphens_and_modern_symbols() -> None:
    symex = (
        '<w:r><mc:AlternateContent><mc:Choice Requires="w16se"><w16se:symEx xmlns:w16se="http://schemas.microsoft.com/office/word/2015/wordml/symex" '
        'w16se:font="Segoe UI Emoji" w16se:char="26A0"/></mc:Choice><mc:Fallback><w:t>?</w:t></mc:Fallback></mc:AlternateContent></w:r>'
    )

    tree = read_body(para(sym("F0B1"), "<w:r><w:noBreakHyphen/></w:r>", symex, f.run(" 주의")))

    assert text_of(next(iter_paragraphs(tree.body))) == chr(0xF0B1) + "-⚠ 주의"
    assert tree.raw_texts == (chr(0xF0B1) + "-⚠ 주의",)


# --- 2. 필드 ---


def test_field_code_text_and_nested_field_results_in_the_code_area_are_skipped() -> None:
    nested = fc("begin") + instr(" IF ") + fc("begin") + instr(" DOCPROPERTY Rev ") + fc("separate") + f.run("3") + fc("end")
    nested += instr(' = "3" "Rev. 3" "" ') + fc("separate") + f.run("Rev. 3") + fc("end")

    tree = read_body(para(f.run("판: "), nested))

    assert inline_runs(tree) == [Run("판: Rev. 3")]
    assert tree.raw_texts == ("판: Rev. 3",)
    assert tree.counts.unknown_fields == 0


def test_legacy_form_fields_keep_their_values() -> None:
    def checkbox(on: int) -> str:
        return (
            f'<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:checkBox><w:sizeAuto/><w:default w:val="{on}"/></w:checkBox></w:ffData></w:fldChar></w:r>'
            + instr(" FORMCHECKBOX ") + fc("separate") + fc("end")
        )

    dropdown = (
        '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:ddList><w:result w:val="1"/><w:listEntry w:val="2 ~ 8 °C"/><w:listEntry w:val="-20 °C 이하"/></w:ddList></w:ffData></w:fldChar></w:r>'
        + instr(" FORMDROPDOWN ") + fc("separate") + fc("end")
    )
    text_input = (
        '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:textInput><w:default w:val="기본값"/></w:textInput></w:ffData></w:fldChar></w:r>'
        + instr(" FORMTEXT ") + fc("separate") + fc("end")
    )

    tree = read_body(para(checkbox(1), f.run(" 적합 "), checkbox(0), f.run(" 부적합 "), dropdown, f.run(" "), text_input))

    assert text_of(next(iter_paragraphs(tree.body))) == "☑ 적합 ☐ 부적합 -20 °C 이하 기본값"
    assert tree.raw_texts == ("☑ 적합 ☐ 부적합 -20 °C 이하 기본값",)


def test_symbol_and_eq_fields_without_a_stored_result() -> None:
    eq = fc("begin") + instr("eq \\o\\ac(○,") + instr("21") + instr(")") + fc("end")
    symbol = fc("begin") + instr(' SYMBOL 177 \\f "Symbol" ') + fc("end")

    tree = read_body(para(eq, f.run(" 단계 "), symbol, f.run(" 2")))

    runs = inline_runs(tree)
    assert runs == [Placeholder("field", "eq", "○21"), Run(" 단계 "), Run(chr(0xF0B1), font="symbol", is_symbol=True), Run(" 2")]
    assert tree.counts.unknown_fields == 1


def test_unknown_field_without_a_result_leaves_a_placeholder_but_index_marks_do_not() -> None:
    unknown = fc("begin") + instr(" MERGEFIELD Lot ") + fc("end")
    index = fc("begin") + instr(' XE "pressure" ') + fc("end")

    tree = read_body(para(f.run("로트 "), unknown, index))

    assert inline_runs(tree) == [Run("로트 "), Placeholder("field", "mergefield")]
    assert tree.counts.unknown_fields == 1


def test_hyperlink_field_keeps_its_address_for_the_result_runs() -> None:
    link = fc("begin") + instr(' HYPERLINK "https://intra.example/sop" ') + fc("separate") + f.run("규정 보기") + fc("end")
    inner = fc("begin") + instr(' HYPERLINK \\l "_Toc1" ') + fc("separate") + f.run("안쪽 이동") + fc("end")
    simple = '<w:fldSimple w:instr=" HYPERLINK &quot;https://intra.example/two&quot; "><w:r><w:t>둘째</w:t></w:r></w:fldSimple>'

    tree = read_body(para(link, f.run(" · "), inner, f.run(" · "), simple))

    assert [(r.text, r.href) for r in inline_runs(tree)] == [  # type: ignore[union-attr]
        ("규정 보기", "https://intra.example/sop"), (" · ", None), ("안쪽 이동", "#_Toc1"), (" · ", None), ("둘째", "https://intra.example/two"),  # 문서 안 이동(\\l)은 책갈피 이름
    ]


def test_a_field_that_never_closes_loses_only_its_code_not_the_text_after_the_paragraph() -> None:
    body = para(f.run("앞 "), fc("begin"), instr(" PAGE "), f.run("코드 구간의 글")) + f.p("다음 문단은 그대로 읽힌다")

    tree = read_body(body)

    assert [text_of(p) for p in iter_paragraphs(tree.body)] == ["앞 ", "다음 문단은 그대로 읽힌다"]
    assert tree.counts.unclosed_fields == 1


def test_toc_reason_is_confirmed_only_when_the_field_ends() -> None:
    open_toc = para(fc("begin"), instr(' TOC \\o "1-3" '), fc("separate"), f.run("1. 목적 1"))
    body = open_toc + f.p("1. 목적") + f.p("이 절차는 …") + f.p("2. 범위")

    tree = read_body(body)

    assert [p.toc_reasons for p in iter_paragraphs(tree.body)] == [(), (), (), ()]  # 닫는 표지를 잃은 목차가 본문 전체를 목차로 만들지 않는다


def test_toc_survives_a_deleted_blank_paragraph_that_held_the_field_end() -> None:
    toc = para(fc("begin"), instr(' TOC \\o "1-3" '), fc("separate"), f.run("1. 목적 1")) + f.p("2. 절차 2")
    end_deleted = f"<w:p><w:pPr><w:rPr>{f.mark('del')}</w:rPr></w:pPr>{fc('end')}</w:p>"

    tree = read_body(toc + end_deleted + f.p("1. 목적") + f.p("본문"))

    assert [(text_of(p), p.toc_reasons) for p in iter_paragraphs(tree.body)] == [
        ("1. 목적 1", ("field",)), ("2. 절차 2", ("field",)), ("1. 목적", ()), ("본문", ()),  # 필드 끝 표지는 다음 문단으로 넘어가 목차는 거기서 닫힌다
    ]


# --- 3. 번호 · 변경 추적 ---


def lvl(index: int, fmt: str, text: str, extra: str = "") -> str:
    return f'<w:lvl w:ilvl="{index}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/>{extra}<w:lvlText w:val="{text}"/></w:lvl>'


def one_list(*levels: str) -> str:
    return '<w:abstractNum w:abstractNumId="1">' + "".join(levels) + '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'


def labels(tree) -> list[str | None]:  # type: ignore[no-untyped-def]
    return [p.number.label if p.number else None for p in iter_paragraphs(tree.body)]


def test_lvl_restart_zero_never_restarts_and_one_restarts_only_after_level_one() -> None:
    never = one_list(lvl(0, "decimal", "%1."), lvl(1, "decimal", "Step %2.", '<w:lvlRestart w:val="0"/>'))
    body = f.numbered("a", 1, 0) + f.numbered("b", 1, 1) + f.numbered("c", 1, 1) + f.numbered("d", 1, 0) + f.numbered("e", 1, 1)
    assert labels(read_body(body, numbering=never)) == ["1.", "Step 1.", "Step 2.", "2.", "Step 3."]

    after_one = one_list(lvl(0, "decimal", "%1."), lvl(1, "decimal", "%1.%2"), lvl(2, "decimal", "%3)", '<w:lvlRestart w:val="1"/>'))
    body = f.numbered("a", 1, 0) + f.numbered("b", 1, 1) + f.numbered("c", 1, 2) + f.numbered("d", 1, 1) + f.numbered("e", 1, 2) + f.numbered("f", 1, 0) + f.numbered("g", 1, 2)
    assert labels(read_body(body, numbering=after_one)) == ["1.", "1.1", "1)", "1.2", "2)", "2.", "1)"]


def test_is_legal_shows_higher_levels_as_numbers_and_counts_as_a_clause() -> None:
    legal = one_list(lvl(0, "upperRoman", "%1."), lvl(1, "decimal", "%1.%2", "<w:isLgl/>"))

    tree = read_body(f.numbered("장", 1, 0) + f.numbered("장2", 1, 0) + f.numbered("절", 1, 1), numbering=legal)

    assert labels(tree) == ["I.", "II.", "2.1"]
    assert [p.number.is_clause_text for p in iter_paragraphs(tree.body)] == [False, False, True]  # type: ignore[union-attr]


def test_a_level_override_that_only_changes_the_look_does_not_restart() -> None:
    absn = (
        '<w:abstractNum w:abstractNumId="1">' + lvl(0, "decimal", "%1)") + "</w:abstractNum>"
        '<w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
        '<w:num w:numId="2"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0">' + lvl(0, "decimal", "(%1)") + "</w:lvlOverride></w:num>"
    )

    assert labels(read_body(f.numbered("a", 1) + f.numbered("b", 1) + f.numbered("c", 2), numbering=absn)) == ["1)", "2)", "(3)"]


def test_a_deleted_paragraph_mark_joins_the_paragraph_into_the_next_one() -> None:
    lists = f.make_list(1, [("decimal", "%1.")], [1])
    joined = f.tracked_paragraph(f.run("밸브를 닫고 "), mark_kind="del", num_id=1)
    body = f.numbered("첫째", 1) + joined + f.numbered("압력을 뺀다.", 1) + f.numbered("셋째", 1)

    tree = read_body(body, numbering=lists)

    assert [(text_of(p), p.number.label) for p in iter_paragraphs(tree.body)] == [("첫째", "1."), ("밸브를 닫고 압력을 뺀다.", "2."), ("셋째", "3.")]  # type: ignore[union-attr]


def test_a_deleted_mark_before_a_table_keeps_its_text() -> None:
    kept = f.tracked_paragraph(f.run("표 앞 글"), mark_kind="del")

    tree = read_body(kept + f.tbl([["가", "나"]]))

    assert [text_of(p) for p in iter_paragraphs(tree.body)] == ["표 앞 글", "가", "나"]


def test_a_tracked_change_inside_a_text_box_is_counted_once() -> None:
    tree = read_body("<w:p>" + f.make_textbox_run("<w:p>" + f.inserted("새 글") + "</w:p>") + "</w:p>")

    assert tree.revisions.insertions == 1


def test_a_table_whose_rows_were_all_deleted_is_not_emitted_but_counted() -> None:
    gone = '<w:tr><w:trPr><w:del w:id="5" w:author="S" w:date="2026-12-01T00:00:00Z"/></w:trPr><w:tc>' + f.p("지운") + "</w:tc></w:tr>"

    tree = read_body(f.p("앞") + f.make_grid_table(1, gone) + f.p("뒤"))

    assert [text_of(p) for p in iter_paragraphs(tree.body)] == ["앞", "뒤"]
    assert tree.counts.empty_tables == 1


# --- 4. 그림 · 글상자 ---


def test_every_picture_of_a_drawing_is_kept_and_the_text_box_after_it_too() -> None:
    fill = (
        '<w:r><w:drawing><wp:inline><wp:extent cx="1828800" cy="457200"/><wp:docPr id="77" name="t"/><a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
        '<wps:wsp><wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1828800" cy="457200"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f'<a:blipFill><a:blip r:embed="{f.get_media_rel_id("a.png")}"/><a:srcRect l="500"/><a:stretch><a:fillRect/></a:stretch></a:blipFill></wps:spPr>'
        f"<wps:txbx><w:txbxContent>{f.p('경고: 압력 0.5 bar를 넘기지 않는다')}</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )

    tree = read_body(para(fill), media={"a.png": f.TINY_PNG})

    runs = inline_runs(tree)
    assert isinstance(runs[0], ImageRef) and runs[0].is_cropped is True
    assert isinstance(runs[1], TextBox) and text_of(next(iter_paragraphs(runs[1].nodes))) == "경고: 압력 0.5 bar를 넘기지 않는다"


def test_a_vml_group_with_two_pictures_keeps_both() -> None:
    group = (
        f'<w:r><w:pict><v:group style="width:200pt;height:100pt"><v:shape style="width:100pt;height:100pt"><v:imagedata r:id="{f.get_media_rel_id("a.png")}"/></v:shape>'
        f'<v:shape style="width:50pt;height:25pt"><v:imagedata r:id="{f.get_media_rel_id("b.png")}"/></v:shape></v:group></w:pict></w:r>'
    )

    tree = read_body(para(group), media={"a.png": sh.png(1), "b.png": sh.png(2)})

    refs = [r for r in inline_runs(tree) if isinstance(r, ImageRef)]
    assert [(r.part, r.cx, r.cy) for r in refs] == [("word/media/a.png", 1270000, 1270000), ("word/media/b.png", 635000, 317500)]
    assert [i.part for i in tree.images] == ["word/media/a.png", "word/media/b.png"]


def test_locked_canvas_text_and_pictures_are_kept() -> None:
    locked = (
        '<w:r><w:drawing><wp:inline><wp:extent cx="100" cy="100"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas">'
        '<lc:lockedCanvas xmlns:lc="http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas"><a:sp><a:txSp><a:txBody>'
        '<a:p><a:r><a:t>최대 0.5 bar</a:t></a:r></a:p><a:p><a:r><a:rPr baseline="30000"/><a:t>6</a:t></a:r></a:p></a:txBody></a:txSp></a:sp>'
        f'<a:pic><a:blipFill><a:blip r:embed="{f.get_media_rel_id("a.png")}"/></a:blipFill></a:pic></lc:lockedCanvas></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
    )

    tree = read_body(para(locked), media={"a.png": f.TINY_PNG})

    runs = inline_runs(tree)
    assert isinstance(runs[0], ImageRef)
    box = runs[1]
    assert isinstance(box, TextBox)
    assert [[(r.text, r.vert) for r in p.runs] for p in iter_paragraphs(box.nodes)] == [[("최대 0.5 bar", "")], [("6", "sup")]]  # type: ignore[union-attr]


def test_chart_and_unknown_graphics_leave_a_mark_and_a_count() -> None:
    chart = (
        '<w:r><w:drawing><wp:inline><wp:extent cx="1" cy="1"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"/></a:graphic></wp:inline></w:drawing></w:r>'
    )
    frame = '<wpg:graphicFrame xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"/></a:graphic></wpg:graphicFrame>'

    tree = read_body(para(chart, f.make_canvas_run(sh.shape(1, "rect", (0, 0, 10, 10), "상자") + frame)))

    runs = inline_runs(tree)
    assert runs[0] == UnknownGraphic("chart")
    assert [s.geom for s in runs[1].drawing.shapes] == ["rect", "unknown:chart"]  # type: ignore[union-attr]
    assert tree.counts.unknown_graphics == 2


def test_floating_shapes_outside_a_canvas_keep_text_and_connector_ends() -> None:
    flow = lone(sh.shape(1, "flowChartDecision", (0, 0, 100, 100), "이상 있음?")) + lone(sh.link(3, (0, 0, 10, 100), start=1, end=2)) + lone(sh.shape(2, "rect", (0, 0, 100, 100), "알림"))

    tree = read_body(para(flow))

    shapes = drawing_shapes(tree)
    assert [(s.shape_id, s.is_connector, get_shape_text(s), s.start_id, s.end_id) for s in shapes] == [
        ("1", False, "이상 있음?", None, None), ("3", True, "", "1", "2"), ("2", False, "알림", None, None),
    ]


def test_a_decorative_shape_with_no_text_is_counted_not_silently_lost() -> None:
    tree = read_body(para(f.run("앞"), lone(sh.shape(1, "rect", (0, 0, 100, 100))), f.run("뒤")))

    assert inline_runs(tree) == [Run("앞뒤")]
    assert tree.counts.decorative_shapes == 1


def test_a_picture_whose_file_is_missing_is_marked() -> None:
    data = f.build_docx(para(f.make_drawing_run("a.png")), media={"a.png": f.TINY_PNG})

    tree = read_word(rewrite_zip(data, {"word/media/a.png": None}))

    assert inline_runs(tree) == [UnknownGraphic("image_missing")]
    assert tree.counts.unknown_graphics == 1


def test_text_box_paragraph_paths_are_unique() -> None:
    def box(text: str) -> str:
        return f.make_textbox_run(f.p(text) + f.p(text + " 둘"))

    tree = read_body(f"<w:p>{box('상자 하나')}{box('상자 둘')}</w:p>")

    paths = [p.path for p in iter_paragraphs(tree.body)] + [
        q.path for p in iter_paragraphs(tree.body) for r in p.runs if isinstance(r, TextBox) for q in iter_paragraphs(r.nodes)
    ]
    assert len(paths) == len(set(paths)) == 5
    assert any(path.endswith("/txbx[2]/p[2]") for path in paths)


# --- 5. 서식 ---


def pstyle(style_id: str, name: str, rpr: str) -> str:
    return f'<w:style w:type="paragraph" w:styleId="{style_id}"><w:name w:val="{name}"/><w:rPr>{rpr}</w:rPr></w:style>'


def test_paragraph_style_run_formats_apply_to_every_run() -> None:
    styles = (
        pstyle("Hid", "Guide", "<w:vanish/>") + pstyle("Struck", "Struck", "<w:strike/>")
        + pstyle("Sym", "SymPara", '<w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/>') + pstyle("Bold", "BoldPara", "<w:b/>")
    )
    body = f.p("작성 안내", style="Hid") + f.p("폐기", style="Struck") + f.p("m", style="Sym") + f.p("굵게", style="Bold")

    tree = read_body(body, styles=styles)

    assert [inline_runs_of(p) for p in iter_paragraphs(tree.body)] == [
        [Run("작성 안내", hidden=True)], [Run("폐기", strike=True)], [Run("m", font="symbol")], [Run("굵게", bold=True)],
    ]
    assert tree.raw_texts == ("폐기", "m", "굵게")  # 숨긴 문단 스타일의 글은 누락 대조에서 빠진다


def inline_runs_of(paragraph: Paragraph) -> list:
    return list(paragraph.runs)


def test_a_direct_normal_font_beats_the_symbol_font_of_the_style() -> None:
    styles = '<w:style w:type="character" w:styleId="SymC"><w:name w:val="SymC"/><w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr></w:style>'
    runs = "".join(
        [f.run("m", '<w:rStyle w:val="SymC"/>'), f.run("m", '<w:rStyle w:val="SymC"/><w:rFonts w:ascii="Arial" w:hAnsi="Arial"/>'), f.run("m", '<w:rFonts w:eastAsia="Batang"/>')]
    )

    tree = read_body(para(runs), styles=styles)

    assert [(r.text, r.font) for r in inline_runs(tree)] == [("m", "symbol"), ("mm", "")]  # 뒤 둘은 같은 서식이라 합쳐진다  # type: ignore[union-attr]


def test_raised_or_lowered_text_is_a_superscript_or_subscript() -> None:
    tree = read_body(para(f.run("10"), f.run("6", '<w:position w:val="8"/><w:sz w:val="14"/>'), f.run(" H"), f.run("2", '<w:position w:val="-6"/>'), f.run(" ok", '<w:position w:val="1"/>')))

    assert [(r.text, r.vert) for r in inline_runs(tree)] == [("10", ""), ("6", "sup"), (" H", ""), ("2", "sub"), (" ok", "")]  # type: ignore[union-attr]


# --- 6. 날 예외 · 한도 ---

SQUARE = chr(0xB2)  # str.isdigit()은 참이지만 int()가 거절한다


@pytest.mark.parametrize("where", ["ilvl", "outline", "grid_span", "extent", "start", "ind"])
def test_unicode_digits_in_numeric_attributes_do_not_raise(where: str) -> None:
    lists = f.make_list(1, [("decimal", "%1.")], [1])
    cases = {
        "ilvl": (f'<w:p><w:pPr><w:numPr><w:ilvl w:val="{SQUARE}"/><w:numId w:val="1"/></w:numPr></w:pPr></w:p>', {"numbering": lists}),
        "outline": (f'<w:p><w:pPr><w:outlineLvl w:val="{SQUARE}"/></w:pPr></w:p>', {}),
        "grid_span": (f'<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="{SQUARE}"/></w:tcPr><w:p/></w:tc></w:tr></w:tbl>', {}),
        "extent": (para(f.make_drawing_run("a.png").replace('cx="914400"', f'cx="{SQUARE}"', 1)), {"media": {"a.png": f.TINY_PNG}}),
        "start": (f.numbered("x", 1), {"numbering": lists.replace('w:start w:val="1"', f'w:start w:val="{SQUARE}"')}),
        "ind": (f'<w:p><w:r><w:rPr><w:position w:val="{SQUARE}"/></w:rPr><w:t>x</w:t></w:r></w:p>', {}),
    }
    body, kwargs = cases[where]

    read_body(body, **kwargs)  # 날 ValueError가 아니다


def test_the_tree_node_limit_stops_a_document_with_too_many_paragraphs() -> None:
    data = f.build_docx("".join(f.p(str(n)) for n in range(60)))

    with pytest.raises(WordRejected) as caught:
        read_word(data, WordLimits(max_tree_nodes=100))

    assert (caught.value.code, caught.value.what, caught.value.limit) == ("too_large", "nodes", 100)


def test_sub_documents_are_refused_like_alt_chunks() -> None:
    with pytest.raises(WordRejected) as caught:
        read_body(f.p("앞") + '<w:p><w:subDoc r:id="rIdSub"/></w:p>' + f.p("뒤"))

    assert caught.value.code == ALT_CHUNK


def test_a_broken_core_properties_part_still_reads_the_document() -> None:
    data = rewrite_zip(f.build_docx(f.p("본문")), {"docProps/core.xml": b"<broken"})

    tree = read_word(data)

    assert (text_of(next(iter_paragraphs(tree.body))), tree.core_title) == ("본문", "")


def test_the_main_part_name_follows_the_package_relationship() -> None:
    data = f.build_docx(f.p("옮긴 이름"))
    with zipfile.ZipFile(BytesIO(data)) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts["word/document2.xml"] = parts.pop("word/document.xml")
    parts["word/_rels/document2.xml.rels"] = parts.pop("word/_rels/document.xml.rels")
    parts["_rels/.rels"] = parts["_rels/.rels"].replace(b"word/document.xml", b"word/document2.xml")
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name, content in parts.items():
            target.writestr(name, content)

    tree = read_word(out.getvalue())

    assert [text_of(p) for p in iter_paragraphs(tree.body)] == ["옮긴 이름"]


def test_only_stored_and_deflated_entries_are_accepted() -> None:
    for method in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
        out = BytesIO()
        with zipfile.ZipFile(out, "w", method) as target:
            target.writestr("word/document.xml", b"<a/>" * 100)
        with pytest.raises(WordRejected) as caught:
            read_word(out.getvalue())
        assert (caught.value.code, caught.value.what) == ("unsafe_zip", "compression")


@pytest.mark.parametrize("encoding", ["euc-kr", "utf-7", "no-such-charset"])
def test_a_declared_encoding_the_parser_cannot_use_is_a_reason_code(encoding: str) -> None:
    body = f'<?xml version="1.0" encoding="{encoding}"?><a>x</a>'.encode("ascii")
    data = rewrite_zip(f.build_docx(f.p("x")), {"word/document.xml": body})

    with pytest.raises(WordRejected) as caught:
        read_word(data)

    assert caught.value.code in ("invalid_xml", "invalid_format")


def test_a_zip_entry_with_an_unsupported_extract_version_is_a_reason_code() -> None:
    data = bytearray(f.build_docx(f.p("x")))
    index = data.find(b"PK\x01\x02")
    struct.pack_into("<H", data, index + 6, 100)

    with pytest.raises(WordRejected) as caught:
        read_word(bytes(data))

    assert (caught.value.code, caught.value.what) == ("invalid_format", "zip_version")


def test_every_loss_counter_has_a_default_of_zero() -> None:
    tree = read_body(f.p("가"))

    assert all(value == 0 for value in dataclasses.asdict(tree.counts).values())


def test_tables_inside_a_field_free_document_still_read() -> None:
    assert len(list(iter_tables(read_body(f.tbl([["a"]])).body))) == 1


def test_a_percent_encoded_media_target_finds_the_zip_entry() -> None:
    data = f.build_docx(para(f.make_drawing_run("a.png")), media={"a.png": f.TINY_PNG})
    with zipfile.ZipFile(BytesIO(data)) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts["word/media/그림 1.png"] = parts.pop("word/media/a.png")
    parts["word/_rels/document.xml.rels"] = parts["word/_rels/document.xml.rels"].replace(b"media/a.png", b"media/%EA%B7%B8%EB%A6%BC%201.png")
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name, content in parts.items():
            target.writestr(name, content)

    tree = read_word(out.getvalue())

    assert [r.part for r in inline_runs(tree)] == ["word/media/그림 1.png"]  # type: ignore[union-attr]
    assert [i.part for i in tree.images] == ["word/media/그림 1.png"]


@pytest.mark.slow
def test_pictures_over_the_old_32_mib_cap_are_read_when_the_file_itself_is_small_enough() -> None:
    import random

    rng = random.Random(7)
    table = bytes(97 + (i & 3) for i in range(256))  # 바이트마다 4가지 글자 — 압축률 약 4(비율 한도 200 안, 25 MiB 안)
    media = {f"s{n}.bmp": b"BM" + rng.randbytes(1024 * 1024).translate(table) * 11 for n in range(3)}  # 3 × 11 MiB
    body = para(*(f.make_drawing_run(name) for name in media))
    data = f.build_docx(body, media=media)
    assert len(data) < WordLimits().max_file_bytes and sum(len(m) for m in media.values()) > 32 * 1024 * 1024

    tree = read_word(data)

    assert [i.size for i in tree.images] == [len(m) for m in media.values()]


def test_a_field_code_is_cut_after_adding_so_one_huge_piece_cannot_exceed_the_cap() -> None:
    from app.word import reader as reader_module

    huge = " HYPERLINK \"https://intra.example/sop\" " + "x" * 100_000
    link = fc("begin") + instr(huge) + fc("separate") + f.run("규정") + fc("end")

    tree = read_body(para(link, f.run(" 뒤")))

    assert [(r.text, r.href) for r in inline_runs(tree)] == [("규정", "https://intra.example/sop"), (" 뒤", None)]  # type: ignore[union-attr]
    stack = reader_module._FieldStack()
    stack.begin(None)
    stack.add_code("y" * 100_000)
    stack.add_code("z" * 10)
    assert len(stack.items[0].code) == reader_module.MAX_FIELD_CODE_CHARS


def test_the_hyperlink_address_is_read_once_per_field_not_per_result_run(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.word import reader as reader_module

    calls = []
    real = reader_module._read_field_link
    monkeypatch.setattr(reader_module, "_read_field_link", lambda code: calls.append(code) or real(code))
    results = "".join(f.run(f"조각{n} ", "<w:b/>" if n % 2 else "") for n in range(200))

    tree = read_body(para(fc("begin"), instr(' HYPERLINK "https://intra.example/sop" '), fc("separate"), results, fc("end")))

    assert len(calls) == 2  # 나무 읽기 한 번 + 누락 대조용 글 모으기 한 번 — 결과 run(200개)마다 다시 읽지 않는다
    assert {r.href for r in inline_runs(tree)} == {"https://intra.example/sop"}  # type: ignore[union-attr]
