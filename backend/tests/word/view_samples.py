"""보기용 사본 표본(view_samples.json) — 서버가 만든 사본과, 그 사본을 그렸을 때 문단마다 있어야 하는 글. 화면이 진짜 그리개(docx-preview)로 그려 빠진 글이 없는지 frontend 시험도 이 파일로
본다(src/lib/original-render.test.ts). 사본의 꼴을 바꾸면 다시 뽑는다(backend/에서): .venv/bin/python -m tests.word.view_samples"""

import base64
import itertools
import json
import pathlib
import zipfile
from collections.abc import Iterable, Mapping
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from app.word.reader import read_word
from app.word.text import iter_paragraphs, map_symbols, read_raw
from app.word.types import Break, ImageRef, Inline, NoteRef, Paragraph, Placeholder, Run, UnknownGraphic, WordTree
from app.word.view_copy import build_view_copy
from tests.word import docx_factory as f
from tests.word.helpers import rewrite_zip
from tests.word.shapes import BULLET, CLAUSE, EMF, MEDIA, PAREN, STYLES, build_shapes, cell, flow_shapes, lists, order_nums, para, png, row, shape, sub, sup, table

SAMPLES_PATH = pathlib.Path(__file__).with_suffix(".json")
QUOTES = {'"': "&quot;"}
REGENERATE = "if the change is meant, run .venv/bin/python -m tests.word.view_samples in backend/ and check the frontend test that reads the same file"
TRACKER = "http://tracker.example/pixel.png"  # 어디에도 불러와지면 안 되는 바깥 주소
# 색 · 글꼴 이름 · 스타일 id는 그리개가 CSS 글에 그대로 끼워 넣는다 — 규칙을 닫고 딴 규칙을 여는 값
HOSTILE_VALUES = (f"red;background:url({TRACKER})", f"f00}} @import url({TRACKER}); :host{{display:none", 'a"}@import url(x)', "f00} * {position:fixed;inset:0;z-index:9", "f00;behavior:url(x)")
HOSTILE_STYLES = "".join(
    f'<w:style w:type="paragraph" w:styleId="Bad{number}"><w:name w:val="Bad{number}"/><w:rPr><w:rFonts w:ascii="{escape(value, QUOTES)}"/><w:color w:val="{escape(value, QUOTES)}"/></w:rPr></w:style>'
    for number, value in enumerate(HOSTILE_VALUES)
) + '<w:style w:type="paragraph" w:styleId="Good"><w:name w:val="Good"/><w:rPr><w:color w:val="1f497d"/></w:rPr></w:style>'


def build_everything() -> bytes:
    """그리개가 빠뜨리거나 다르게 그리는 것을 한 문서에."""
    reference = '<w:r><w:footnoteReference w:id="1"/></w:r>'
    chart = '<w:r><w:drawing><wp:inline><wp:extent cx="1" cy="1"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"/></a:graphic></wp:inline></w:drawing></w:r>'
    page_field = '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText>PAGE</w:instrText><w:fldChar w:fldCharType="separate"/><w:t>3</w:t><w:fldChar w:fldCharType="end"/></w:r>'
    link = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>HYPERLINK "{}"</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>{}<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    fraction = "<m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>"
    wide = '<w:p><w:pPr><w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/></w:sectPr></w:pPr></w:p>'
    body = "".join([
        f.numbered("목적", CLAUSE), f.numbered("이 절차는 합성 표본을 정한다.", CLAUSE, 1), f.numbered("첫 항목", PAREN), f.numbered("둘째 항목", PAREN),
        para("10", sup("6"), " CFU/mL, H", sub("2"), 'O, 온도 ', '<w:r><w:sym w:font="Symbol" w:char="F0B1"/></w:r>', " 2 ", f.run("m", '<w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/>'), "m"),
        para("범위 5", "<w:r><w:noBreakHyphen/></w:r>", "10", reference, "가 맞다. 둘째", reference.replace('"1"', '"2"'), ", 쪽 ", page_field, ", 분수 ", fraction),
        para("링크 ", link.format("https://example.com/a", f.run("바깥 글")), ", ", link.format("mailto:qa@example.com", f.run("메일")), ", ", link.format("javascript:alert(1)", f.run("막힌 링크"))),
        para("둘레 글", f.make_textbox_run(f.p("글상자의 글"))), para(f.make_textbox_run(f.p("홀로 선 글상자"))),
        para("흐름", f.make_canvas_run(flow_shapes(True, glued=True))), para(chart),
        para("사진 ", f.make_drawing_run("photo1.png"), f.make_drawing_run("diagram.emf"), f.make_drawing_run("scan.tiff", cx=1_800_000, cy=900_000)),
        f.make_grid_table(2, "".join([
            row(cell("묶은 머리", span=2), header=True), row(cell("세로로 묶음", vm="r"), "오른쪽 1"), row(cell("", vm="c"), cell(f.p("오른쪽 2") + table(1, row("표 안의 표")))),
            "<w:sdt><w:sdtContent>" + row("감싼 행", "감싼 칸") + "</w:sdtContent></w:sdt>",
        ])),
        para('<w:r><w:br w:type="page"/></w:r>', "새 쪽의 글"), wide, f.numbered("마지막 장", CLAUSE),
    ])
    media = {**MEDIA, "diagram.emf": EMF, "scan.tiff": b"II*\x00" + b"0" * 32}
    return f.build_docx(body, styles=STYLES, numbering=order_nums(lists()), media=media, footnotes=[f.p("각주의 글"), f.p("둘째 각주의 글")], headers=[f.p("머리말의 글")], footers=[f.p("꼬리말의 글")])


def build_hostile(*, has_chunk: bool = False) -> bytes:
    """화면에 끼어들려는 문서 — 스타일의 값, 수식 안에 숨긴 그림 틀, 스크립트 링크. has_chunk면 HTML을 끼운 altChunk까지(서버는 그런 파일을 받지 않는다)."""
    hidden = f'<w:pict><v:shape style="background:url({TRACKER})"><v:imagedata r:href="{TRACKER}"/></v:shape></w:pict>'
    math = para("수식 ", f"<m:oMath><m:r>{hidden}<m:t>7</m:t></m:r></m:oMath>")
    link = para('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>HYPERLINK "javascript:alert(1)"</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>', "누르는 글", '<w:r><w:fldChar w:fldCharType="end"/></w:r>')
    chunk = '<w:altChunk r:id="rIdAltChunk1"/>' if has_chunk else ""
    styled = "".join(f.p(f"{style} 글", style) for style in (*(f"Bad{number}" for number in range(len(HOSTILE_VALUES))), "Good"))
    return f.build_docx(styled + math + link + chunk, styles=HOSTILE_STYLES, alt_chunks=[f"<script>alert(1)</script><img src='{TRACKER}'>"] if has_chunk else ())


# --- 다르게 보이면 맞는 원문을 틀리게 고치게 되는 모양들 ---


def style(kind: str, style_id: str, rpr: str = "", ppr: str = "", extra: str = "") -> str:
    return f'<w:style w:type="{kind}" w:styleId="{style_id}"><w:name w:val="{style_id}"/>{extra}<w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>'


SUPERSCRIPT, STRUCK, WHITE = '<w:vertAlign w:val="superscript"/>', "<w:strike/>", '<w:color w:val="FFFFFF"/>'
LOOK_STYLES = "".join([
    STYLES, style("character", "SupC", SUPERSCRIPT), style("character", "SupChild", extra='<w:basedOn w:val="SupC"/>'), style("character", "SubC", '<w:vertAlign w:val="subscript"/>'),
    style("character", "RaiseC", '<w:position w:val="8"/><w:sz w:val="14"/>'), style("character", "StrikeC", STRUCK), style("character", "RedC", '<w:color w:val="FF0000"/><w:b/>'),
    style("character", "LinkC", '<w:color w:val="0000FF"/><w:u w:val="single"/>'), style("paragraph", "StrikeP", STRUCK), style("paragraph", "BlackP", '<w:color w:val="000000"/><w:b w:val="0"/><w:u w:val="none"/>'),
    '<w:style w:type="table" w:styleId="Classic"><w:name w:val="Table Classic 3"/><w:tblStylePr w:type="firstRow"><w:rPr><w:color w:val="FFFFFF"/></w:rPr>'
    '<w:tcPr><w:shd w:val="solid" w:color="000080" w:fill="FFFFFF"/></w:tcPr></w:tblStylePr></w:style>',
])


def named(style_id: str) -> str:
    return f'<w:rStyle w:val="{style_id}"/>'


def fill(kind: str, color: str = "auto", paper: str = "auto") -> str:
    return f'<w:shd w:val="{kind}" w:color="{color}" w:fill="{paper}"/>'


def shaded(content: str, shade: str) -> str:
    """음영을 준 칸."""
    return f"<w:tc><w:tcPr>{shade}</w:tcPr>{para(content)}</w:tc>"


def paint(run: str, color: str) -> str:
    """도형 안을 칠한 것."""
    return run.replace("<a:avLst/></a:prstGeom>", f'<a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>')


def make_canvas_text(runs: str) -> str:
    """잠긴 캔버스 — 글이 다른 언어(DrawingML)로 적혀 있다."""
    uri = "http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas"
    return (
        f'<w:r><w:drawing><wp:inline><wp:extent cx="3000000" cy="1000000"/><a:graphic><a:graphicData uri="{uri}"><lc:lockedCanvas xmlns:lc="{uri}"><a:sp><a:txSp><a:txBody><a:p>{runs}</a:p></a:txBody></a:txSp></a:sp>'
        "</lc:lockedCanvas></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def make_picture(*, crop: str = "", turn: str = "") -> str:
    """photo1.png을 자르거나 돌린 것 — 놓인 크기는 10 × 6 cm."""
    run = f.make_drawing_run("photo1.png", cx=3_600_000, cy=2_160_000)
    return run.replace("<a:stretch>", f"<a:srcRect {crop}/><a:stretch>" if crop else "<a:stretch>").replace("<a:xfrm>", f"<a:xfrm {turn}>")


def make_bullet(ident: int, font: str, code: int) -> str:
    level = f'<w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="{chr(code)}"/><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}"/></w:rPr></w:lvl>'
    return f.make_abstract(ident, level, [ident])


def build_look() -> bytes:
    """첨자 · 취소선 · 글자 스타일 · 음영과 흰 글 · 자르거나 돌린 그림 · 기호 글머리표 · 숨긴 줄 — 그리개가 서식을 잃으면 뜻이 달라지는 것."""
    body = "".join([
        para("직접 10", sup("6"), ", 스타일 10", f.run("6", named("SupC")), ", 이어받은 10", f.run("6", named("SupChild")), ", 올려 쓴 10", f.run("6", named("RaiseC")), ", H", f.run("2", named("SubC")), "O"),
        para("지운 ", f.run("하나", STRUCK), " ", f.run("밑줄도 있는 둘", f'{STRUCK}<w:u w:val="single"/>'), " ", f.run("밑줄을 끈 셋", f'{STRUCK}<w:u w:val="none"/>'), " ", f.run("두 줄만 끈 넷", f'{STRUCK}<w:dstrike w:val="0"/>')),
        para("스타일로 지운 ", f.run("다섯", named("StrikeC") + '<w:u w:val="none"/>'), " ", f.run("링크 여섯", named("LinkC") + STRUCK), " 남은 글"),
        para("모두 지운 문단에서 ", f.run("살린 글", '<w:strike w:val="0"/><w:u w:val="single"/>'), ppr='<w:pStyle w:val="StrikeP"/>'),
        para("검은 문단 스타일에서 ", f.run("빨강 굵게", named("RedC")), ppr='<w:pStyle w:val="BlackP"/>'),
        para(f.run("형광펜", f'<w:highlight w:val="darkYellow"/>{fill("clear", paper="FFFFFF")}'), " ", f.run("강조점", '<w:em w:val="dot"/>')),
        table(2, f"<w:tr>{shaded(f.run('색으로 칠한 칸의 흰 글', WHITE), fill('solid', '1F497D'))}{shaded('짙은 칸의 자동색 글', fill('clear', paper='1F497D'))}</w:tr>"),
        table(2, f"<w:tr>{shaded('4분의 1 회색', fill('pct25'))}{shaded(f.run('바탕 없는 흰 글', WHITE), '')}</w:tr>"),
        f'<w:tbl><w:tblPr><w:tblStyle w:val="Classic"/><w:tblLook w:val="0020" w:firstRow="1"/></w:tblPr><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid><w:tr><w:trPr><w:cnfStyle w:val="100000000000"/></w:trPr>{cell("표 스타일의 머리")}</w:tr></w:tbl>',
        para("상자 ", paint(f.make_textbox_run(para(f.run("짙은 상자의 흰 글", WHITE))), "1F497D")), para("테마 상자 ", f.make_textbox_run(para(f.run("바탕을 모르는 흰 글", WHITE)))),
        para("도형 ", f.make_canvas_run(paint(shape(1, "rect", (0, 0, 1_000_000, 300_000), "짙은 도형"), "1F497D") + shape(2, "rect", (0, 500_000, 1_000_000, 300_000), "그냥 도형"))),
        para("캔버스 ", make_canvas_text('<a:r><a:t>10</a:t></a:r><a:r><a:rPr baseline="30000"/><a:t>6</a:t></a:r><a:br/><a:r><a:rPr strike="sngStrike"/><a:t>5</a:t></a:r><a:br/><a:r><a:t>10 mL</a:t></a:r>')),
        para("자른 그림 ", make_picture(crop='b="40000"')), para("돌린 그림 ", make_picture(turn='rot="5400000"')), para("그대로인 그림 ", make_picture()),
        f.numbered("고르는 칸", 91), f.numbered("맞음", 92), f.numbered("화살표", 93), f.numbered("보통", BULLET), f.numbered("하나", 94),
        f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{PAREN}"/></w:numPr><w:rPr><w:vanish/></w:rPr></w:pPr>{f.run("줄째 숨긴 글", "<w:vanish/>")}</w:p>', f.numbered("숨긴 줄 다음", PAREN),
        para("숨긴 그림", make_picture().replace("<w:r>", "<w:r><w:rPr><w:vanish/></w:rPr>", 1), " 뒤"),
        table(3, row("", "내용", "기준"), row("가", cell(f.p("값을 읽는다.") + table(2, row("탱크", "용량"), row("A", "300 L"))), "없음"), row("나", "값을 적는다.", "있음")), f.p("표 뒤의 글"),
    ])
    numbering = order_nums(lists() + make_bullet(91, "Wingdings", 0xF0A8) + make_bullet(92, "Wingdings", 0xF0FC) + make_bullet(93, "Wingdings", 0xF0D8) + f.make_list(94, [("koreanCounting", "%1.")], [94]))
    return f.build_docx(body, styles=LOOK_STYLES, numbering=numbering, media=MEDIA)


def build_pages() -> bytes:
    """쪽마다 달라지는 것 — 머리말의 쪽 번호, 짝수 쪽 머리말, 쪽마다 다시 세는 각주, 각주 안의 수식, 쪽마다 되풀이되는 머리말 그림."""
    page_break = '<w:r><w:br w:type="page"/></w:r>'

    def field(code: str, result: str) -> str:
        begin, middle, end = (f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>' for kind in ("begin", "separate", "end"))
        return f"{begin}<w:r><w:instrText> {code} </w:instrText></w:r>{middle}{f.run(result)}{end}"

    def note(number: int) -> str:
        return f'<w:r><w:footnoteReference w:id="{number}"/></w:r>'

    body = para("첫 쪽", note(1), " 그리고", note(2)) + para(page_break, "둘째 쪽", note(3)) + para(page_break, "셋째 쪽")
    logo = '<w:r><w:drawing><wp:inline><wp:extent cx="360000" cy="360000"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:blipFill><a:blip r:embed="rIdLogo"/></pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
    headers = [para("홀수 ", field("PAGE", "1"), " / ", field("NUMPAGES", "3"), logo), para("짝수 ", '<w:fldSimple w:instr=" PAGE ">' + f.run("2") + "</w:fldSimple>", logo)]
    data = f.build_docx(body, styles=STYLES, headers=headers, footnotes=[f.p("하나"), para("둘 ", power("10", "-3"), " M"), f.p("셋")], media={"photo1.png": MEDIA["photo1.png"], "logo.png": png(99)})
    with zipfile.ZipFile(BytesIO(data)) as archive:
        document = archive.read("word/document.xml").decode()
        rels = archive.read("word/_rels/document.xml.rels").decode()
    first, second = (f'<w:headerReference w:type="{kind}" r:id="rIdHeader2"/>' for kind in ("first", "even"))
    assert document.count(first) == 1
    settings = f'<w:settings {f.NAMESPACES}><w:footnotePr><w:numRestart w:val="eachPage"/></w:footnotePr><w:evenAndOddHeaders/></w:settings>'
    logo_rel = f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdLogo" Type="{f.REL}/image" Target="media/logo.png"/></Relationships>'.encode()
    return rewrite_zip(data, {
        "word/document.xml": document.replace(first, second).encode(),
        "word/_rels/document.xml.rels": rels.replace("</Relationships>", f'<Relationship Id="rIdSettings" Type="{f.REL}/settings" Target="settings.xml"/></Relationships>').encode(),
        "word/settings.xml": settings.encode(), "word/_rels/header1.xml.rels": logo_rel, "word/_rels/header2.xml.rels": logo_rel,
    })


# --- 수식 ---


def term(text: str, rpr: str = "") -> str:
    return f"<m:r>{f'<w:rPr>{rpr}</w:rPr>' if rpr else ''}<m:t>{text}</m:t></m:r>"


def tag(name: str, *children: str, **settings: str) -> str:
    """수식 요소 — settings는 m:<이름>Pr에 적는다."""
    props = "".join(f'<m:{key} m:val="{escape(value, QUOTES)}"/>' for key, value in settings.items())
    return f"<m:{name}>{f'<m:{name}Pr>{props}</m:{name}Pr>' if settings else ''}{''.join(children)}</m:{name}>"


def power(base: str, exponent: str) -> str:
    return f"<m:oMath>{tag('sSup', tag('e', term(base)), tag('sup', term(exponent)))}</m:oMath>"


HALF = tag("f", tag("num", term("1")), tag("den", term("2")))
ONE, FIVE, X = tag("e", term("1")), tag("e", term("5")), tag("e", term("x"))
OVER, UNDER, HAT, CROSS = chr(0x305), chr(0x332), chr(0x302), chr(0x338)
# (수식, 보여야 하는 꼴) — 꼴은 손으로 적었다: ^{위} · _{아래} · a/b · √{} · [차수]√{} · [칸,칸;줄]. 괄호로 적힌 것(^(…))은 그리개가 그리지 못해 글이 된 것이다
EQUATIONS: tuple[tuple[str, str], ...] = (
    (HALF, "1/2"), (tag("f", tag("num", term("5")), tag("den", term("2")), type="noBar"), "[5;2]"), (tag("sSup", tag("e", term("10")), tag("sup", term("-3"))), "10^{-3}"),
    (tag("sSubSup", X, tag("sub", term("1")), tag("sup", term("2"))), "x_{1}^{2}"), (tag("sPre", tag("sub", term("2")), tag("sup", term("3")), tag("e", term("H"))), "_{2}^{3}H"),
    (tag("d", ONE, FIVE, sepChr=","), "(1,5)"), (tag("d", ONE, FIVE), "(1|5)"), (tag("d", ONE, FIVE, sepChr=""), "(15)"), (tag("d", tag("e", term("a-b")), begChr="|", endChr="|"), "|a-b|"),
    (tag("d", tag("e", term("a")), begChr="{", endChr=""), "{a"), (tag("d", ONE), "(1)"),
    (tag("acc", X, chr=OVER) + term("=5"), f"x{OVER}=5"), (tag("acc", tag("e", term("ab")), chr=OVER), f"a{OVER}b{OVER}"), (tag("bar", X, pos="top"), f"x{OVER}"), (tag("bar", X), f"x{UNDER}"),
    (tag("acc", tag("e", term("y"))), f"y{HAT}"), (tag("acc", tag("e", term("ab"))), f"(ab){HAT}"), (tag("bar", tag("e", HALF), pos="top"), "".join(char + OVER for char in "(1)/(2)")),
    (tag("rad", tag("deg"), tag("e", term("16")), degHide="1"), "√{16}"), (tag("rad", tag("e", term("16"))), "√{16}"), (tag("rad", tag("deg", term("3")), tag("e", term("8"))), "[3]√{8}"),
    (tag("nary", tag("sub", term("i=1")), tag("sup", term("n")), X, chr="∑"), "∑_{i=1}^{n}x"), (tag("nary", tag("sup", term("n")), X), "∫_{}^{n}x"), (tag("nary", tag("sub", term("0"))), "∫_{0}^{}"),
    (tag("limLow", tag("e", term("lim")), tag("lim", term("n"))), "lim_{n}"), (tag("limUpp", tag("e", term("A")), tag("lim", term("25"))), "A^(25)"),
    (tag("m", tag("mr", ONE, FIVE), tag("mr", X, ONE)), "[1,5;x,1]"), (tag("eqArr", tag("e", term("a=1")), tag("e", term("b=2"))), "[a=1;b=2]"),
    (tag("borderBox", tag("e", term("7"))), "7"), (tag("borderBox", tag("e", term("7")), strikeBLTR="1"), f"7{CROSS}"), (tag("phant", tag("e", term("9")), show="0") + term("1"), "1"), (tag("phant", tag("e", term("9"))), "9"),
    (tag("groupChr", tag("e", term("ab")), pos="bot"), "ab_{⏟}"), (tag("func", tag("fName", term("sin")), X), "sinx"),
    (tag("limUpp", tag("e", tag("d", ONE, FIVE, sepChr=",")), tag("lim", tag("rad", tag("deg", term("3")), tag("e", term("8"))))), "(1,5)^([3]√(8))"),
    (tag("limUpp", tag("e", tag("m", tag("mr", ONE, FIVE), tag("mr", X, ONE))), tag("lim", HALF)), "[1,5;x,1]^((1)/(2))"),
    (tag("sSup", X, tag("sup", term("2")), tag("sup", term("3"))), "x^(23)"),  # 있어야 할 것보다 많다 — 그리개에 넘기면 뒤의 것이 말없이 사라진다
    (term("5") + term("보이지 않는 글", "<w:vanish/>") + term("+1"), "5+1"),
)


def build_equations() -> bytes:
    return f.build_docx("".join(para(f"<m:oMath>{equation}</m:oMath>") for equation, _ in EQUATIONS), styles=STYLES)


# --- 있어야 하는 글 ---


def write_marked(pieces: Iterable[tuple[str, str, bool]]) -> str:
    """(글, 첨자, 지운 글인가)들 → 빈칸 없는 한 줄 — 10^{6}의 6은 위 첨자, ~{…}는 지운 글이다. 글자만 견주면 10⁶이 106으로, 지운 글이 산 글로 보여도 모른다."""
    chars = ((char, vert, is_struck) for text, vert, is_struck in pieces for char in text if not char.isspace())
    out = []
    for (vert, is_struck), group in itertools.groupby(chars, key=lambda item: item[1:]):
        text = "".join(char for char, _, _ in group)
        out.append(f"{'~' if is_struck else ''}{ {'sup': '^', 'sub': '_'}.get(vert, '')}{{{text}}}" if vert or is_struck else text)
    return "".join(out)


def list_expected(tree: WordTree) -> list[tuple[Paragraph, str]]:
    """문단마다 그려져야 하는 글(write_marked의 꼴) — 읽기 층이 본 글 앞에 자동 번호, 각주 자리에 가리킨 차례의 번호, Symbol 글꼴의 글자는 유니코드로(뜻을 모르는 것은 그 글자 그대로)."""
    seen = {"footnote": 0, "endnote": 0}

    def show(item: Inline) -> tuple[str, str, bool]:
        if isinstance(item, NoteRef):
            seen[item.kind] += 1
            return str(seen[item.kind]) if item.kind == "footnote" else "i" * seen[item.kind], "sup", False  # 시험에 미주는 셋까지
        if isinstance(item, Placeholder):
            return item.text, "", False
        if not isinstance(item, Run) or item.hidden:
            return "", "", False
        pairs = [(char, map_symbols(char, item.font)) for char in item.text] if item.font == "symbol" else []
        return "".join(char if unknown else shown for char, (shown, unknown) in pairs) or item.text, item.vert, item.strike

    out = []
    for paragraph in sorted(iter_paragraphs(tree.body), key=lambda paragraph: paragraph.index):
        label = paragraph.number.label if paragraph.number is not None else ""
        out.append((paragraph, write_marked([(label, "", False), *(show(item) for item in paragraph.runs if not isinstance(item, Break))])))
    return out


def count_pictures(paragraph: Paragraph) -> int:
    return sum(isinstance(item, ImageRef) or item == UnknownGraphic("image_missing") for item in paragraph.runs)


def build_sample(name: str, data: bytes, shown: Mapping[int, str] | None = None) -> dict[str, Any]:
    """표본 하나 — 문단마다 있어야 하는 글은 읽기 층이 본 것이거나, 손으로 적은 것(shown — 문단 번호 → 꼴)."""
    tree = read_word(data)
    around = [node for nodes in (*tree.headers, *tree.footers, *(note.nodes for note in tree.notes)) for node in nodes]
    return {
        "name": name, "docx": base64.b64encode(build_view_copy(data)).decode("ascii"),
        "paragraphs": [{"mark": paragraph.index, "text": (shown or {}).get(paragraph.index, text), "pictures": count_pictures(paragraph)} for paragraph, text in list_expected(tree)],
        "around": [text for paragraph in iter_paragraphs(around) if (text := "".join(read_raw(paragraph).split()))],  # 머리말 · 꼬리말 · 각주
    }


def build_samples() -> list[dict[str, Any]]:
    """마지막 하나는 사본이 아니라 받은 그대로다 — 서버의 거름이 없어도 화면이 혼자 막는지 본다."""
    documents = {"everything": build_everything(), "look": build_look(), "hostile": build_hostile(), **{name.removesuffix(".docx"): data for name, data in build_shapes().items()}}
    equations = build_sample("equations", build_equations(), {number: shown for number, (_, shown) in enumerate(EQUATIONS, start=1)})
    pages = {**build_sample("pages", build_pages(), {2: "둘째쪽^{1}"}), "around": []}  # 각주는 쪽마다 다시 센다. 머리말은 쪽마다 달라 시험이 따로 본다
    raw = {"name": "raw", "docx": base64.b64encode(build_hostile(has_chunk=True)).decode("ascii"), "paragraphs": [], "around": []}
    return [*(build_sample(name, data) for name, data in documents.items()), equations, pages, raw]


def unpack_sample(sample: dict[str, Any]) -> dict[str, Any]:
    """견줄 꼴 — 압축한 바이트는 zlib 판마다 달라 푼 내용으로 견준다."""
    with zipfile.ZipFile(BytesIO(base64.b64decode(sample["docx"]))) as archive:
        return {**sample, "docx": {name: archive.read(name) for name in archive.namelist()}}


def main() -> None:
    lines = ",\n".join(json.dumps(sample, ensure_ascii=False) for sample in build_samples())  # 표본마다 한 줄
    SAMPLES_PATH.write_text(f"[\n{lines}\n]\n", encoding="utf-8")


if __name__ == "__main__":
    main()
