"""보기용 사본에 숨겨 보내는 것 — 아는 요소 · 속성 · 값만 새로 지어 넣는지(자동 보안 검토, 2026-12-23). 그리개는 이름공간을 보지 않고 요소의 이름만 보며 값을 CSS 글에 그대로 끼운다."""

import re
from collections.abc import Callable
from typing import Any
from xml.etree.ElementTree import Element
from xml.sax.saxutils import escape

import pytest

from app.word import ooxml as x
from app.word import view_copy
from app.word.numbering import Style
from app.word.package import parse_xml
from app.word.reader import RunFormat
from app.word.types import WordLimits, WordRejected
from app.word.view_copy import build_view_copy
from app.word.view_format import DOTS_STYLE, NUMBER, RULES, RUN_RULES, FormatWriter, Rule
from tests.word import docx_factory as f
from tests.word.random_docs import build_random_doc
from tests.word.shapes import build_shapes, cell, para
from tests.word.test_view_copy import add_relationships, build, list_marked, read_dressed, read_drawn, read_parts, read_root
from tests.word.view_samples import HOSTILE_VALUES, QUOTES, TRACKER, build_equations, build_everything, build_hostile, build_look, build_pages

BANNED_NAMES = {
    "altChunk", "subDoc", "object", "OLEObject", "pict", "control", "shape", "imagedata", "sdt", "AlternateContent", "fldSimple", "fldChar", "instrText", "numPr", "vanish", "framePr",
}
WRITTEN_NAMESPACES = {x.W_NS, x.M_NS, x.A_NS, x.PIC_NS, x.WP_NS, x.PKG_REL_NS, "http://schemas.openxmlformats.org/package/2006/content-types"}
SECRET = 'r:id="rIdSecret"'
HIDDEN = {
    "pict": f'<w:pict><v:shape id="SECRET"><v:imagedata {SECRET}/></v:shape></w:pict>', "object": f"<w:object><o:OLEObject {SECRET}/></w:object>", "control": f'<w:control w:name="SECRET" {SECRET}/>',
    "an altChunk of another namespace": f'<e:altChunk xmlns:e="urn:evil" {SECRET}/>', "an altChunk of the math namespace": f"<m:altChunk {SECRET}/>",
    "a pict of another namespace": f'<e:pict xmlns:e="urn:evil"><e:shape {SECRET}/></e:pict>', "a script": '<script xmlns="http://www.w3.org/1999/xhtml">SECRET</script>',
}
SEVEN = "<m:t>7</m:t>"


def make_table(hidden: str) -> str:
    border = f'<w:tcBorders><w:top w:val="single">{hidden}</w:top></w:tcBorders>'
    return (
        f'<w:tbl><w:tblPr>{hidden}<w:tblW w:w="1" w:type="dxa">{hidden}</w:tblW></w:tblPr><w:tblGrid>{hidden}<w:gridCol w:w="9"/></w:tblGrid>'
        f"<w:tr><w:tblPrEx>{hidden}</w:tblPrEx><w:trPr>{hidden}</w:trPr><w:tc><w:tcPr>{hidden}{border}</w:tcPr>{f.p('7')}</w:tc></w:tr></w:tbl>"
    )


PLACES: dict[str, Callable[[str], str]] = {
    "a math run": lambda hidden: para(f"<m:oMath><m:r>{hidden}{SEVEN}</m:r></m:oMath>"),
    "the format of a math run": lambda hidden: para(f"<m:oMath><m:r><m:rPr>{hidden}</m:rPr><w:rPr>{hidden}</w:rPr>{SEVEN}</m:r></m:oMath>"),
    "between math": lambda hidden: para(f"<m:oMath>{hidden}<m:r>{SEVEN}</m:r></m:oMath>"),
    "the settings of a fraction": lambda hidden: para(f"<m:oMath><m:f><m:fPr>{hidden}<m:ctrlPr>{hidden}</m:ctrlPr></m:fPr><m:num><m:r>{SEVEN}</m:r></m:num><m:den>{hidden}</m:den></m:f></m:oMath>"),
    "a run format": lambda hidden: para(f.run("7", f"<w:b>{hidden}</w:b>{hidden}")),
    "a paragraph format": lambda hidden: para("7", ppr=f'{hidden}<w:jc w:val="center">{hidden}</w:jc><w:rPr>{hidden}</w:rPr>'),
    "a table": make_table,
    "a section": lambda hidden: para("7", ppr=f'<w:sectPr>{hidden}<w:cols w:num="1">{hidden}</w:cols></w:sectPr>'),
}


def list_elements(view: bytes) -> list[tuple[str, Element]]:
    """사본의 모든 XML 요소 — (부분 이름, 요소)."""
    names = [name for name in read_parts(view) if name.endswith((".xml", ".rels"))]
    return [(name, element) for name in names for element in read_root(view, name).iter()]


def find_hidden(view: bytes) -> list[str]:
    """사본에 있으면 안 되는 것 — 막은 이름, 모르는 이름공간, 숨긴 글과 관계."""
    found = []
    for name, element in list_elements(view):
        space, _, local = element.tag[1:].partition("}")
        if local in BANNED_NAMES or space not in WRITTEN_NAMESPACES:
            found.append(f"{name}: {element.tag}")
    return [*found, *(name for name, content in read_parts(view).items() if re.search(rb"SECRET|rIdSecret|urn:evil", content))]


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("hidden", HIDDEN)
def test_nothing_hidden_beside_the_text_goes_along(hidden: str, place: str) -> None:
    view = build_view_copy(build(PLACES[place](HIDDEN[hidden])))

    assert find_hidden(view) == []
    assert "7" in "".join(read_drawn(paragraph) for _, paragraph in list_marked(view))


def test_no_element_we_were_given_is_in_the_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    """베끼지 않고 새로 짓는다 — 받은 요소가 하나라도 사본의 나무에 들면 그 안에 숨긴 것이 함께 간다."""
    given: list[Element] = []
    written: list[Element] = []
    read_sources, read_part, write_part = view_copy.read_sources, view_copy.parse_xml, view_copy.format_xml

    def watch_sources(*args: Any) -> Any:
        sources = read_sources(*args)
        given.extend(element for root in (sources.document.root, *(part.root for part in sources.margins), *(note for _, note in sources.notes)) for element in root.iter())
        return sources

    def watch_part(*args: Any) -> Element:
        root = read_part(*args)
        given.extend(root.iter())
        return root

    def watch_copy(root: Element) -> bytes:
        written.extend(root.iter())
        return write_part(root)

    monkeypatch.setattr(view_copy, "read_sources", watch_sources)
    monkeypatch.setattr(view_copy, "parse_xml", watch_part)
    monkeypatch.setattr(view_copy, "format_xml", watch_copy)
    theme = f"<a:theme {f.NAMESPACES}><a:themeElements/></a:theme>".encode()
    themed = add_relationships(build_everything(), [("rIdTheme", f"{f.REL}/theme", "theme/theme1.xml", False)], {"word/theme/theme1.xml": theme})
    for data in (*build_shapes().values(), themed, build_hostile(), build_look(), build_pages(), build_equations(), *(build_random_doc(seed).data for seed in range(20))):
        build_view_copy(data)

    assert len(given) > 5000 and len(written) > 5000
    assert {id(element) for element in given}.isdisjoint(id(element) for element in written)


@pytest.mark.parametrize("name", ["altChunk", "subDoc"])
def test_another_document_pinned_inside_a_math_run_is_refused(name: str) -> None:
    with pytest.raises(WordRejected) as caught:
        build_view_copy(build(PLACES["a math run"](f"<w:{name} {SECRET}/>")))

    assert caught.value.code == "alt_chunk"


@pytest.mark.parametrize("hidden", HIDDEN)
def test_nothing_hidden_in_the_styles_or_the_theme_goes_along(hidden: str) -> None:
    inside = HIDDEN[hidden]
    style = f'<w:style w:type="paragraph" w:styleId="Odd">{inside}<w:rPr>{inside}<w:b/></w:rPr><w:tblStylePr w:type="firstRow">{inside}</w:tblStylePr></w:style>'
    color = f'<a:dk1>{inside}<a:srgbClr val="112233">{inside}</a:srgbClr></a:dk1>'
    theme = f"<a:theme {f.NAMESPACES}>{inside}<a:themeElements>{inside}<a:clrScheme>{color}</a:clrScheme></a:themeElements></a:theme>"
    data = add_relationships(build(f.p("7", "Odd"), styles=style), [("rIdTheme", f"{f.REL}/theme", "theme/theme1.xml", False)], {"word/theme/theme1.xml": theme.encode()})
    view = build_view_copy(data)

    assert find_hidden(view) == []
    assert read_dressed(view).find(f".//{x.W_PPR}/{x.W_B}") is not None  # 스타일이 준 굵기는 남는다
    assert b"112233" in read_parts(view)["word/theme.xml"]


# --- 값 ---


def make_style(style_id: str, rpr: Element | None = None, based_on: str | None = None) -> Style:
    return Style(style_id, "character", style_id, based_on, None, None, rpr, None, None)


def fill_rule(tag: str, rule: Rule, value: str) -> Element:
    """규칙이 아는 모든 속성에 그 값을 적은 요소."""
    element = Element(tag, dict.fromkeys(rule.attributes, value))
    element.extend(fill_rule(name, inner, value) for name, inner in rule.children.items())
    return element


def read_format_xml(inside: str, tag: str = "w:rPr") -> Element:
    return parse_xml(f"<{tag} {f.NAMESPACES}>{inside}</{tag}>".encode(), WordLimits())


def list_written(inside: str, fmt: RunFormat | None = None, styles: dict[str, Style] | None = None, **options: Any) -> list[tuple[str, ...]]:
    """그 서식의 run에 적히는 것 — (이름, 값들) 차례대로."""
    made = FormatWriter(styles or {}).write_run(read_format_xml(inside), fmt or RunFormat(), **options)
    return [(child.tag.partition("}")[2], *sorted(child.attrib.values())) for child in made] if made is not None else []


@pytest.mark.parametrize("value", [*HOSTILE_VALUES, "", " ", "auto;", "12;", "12pt;x", "url(x)", "</style>", "'", chr(92) + "66", "a" + chr(10) + "}b{", "calc(1)", "var(--x)", "center;"])
def test_no_format_takes_a_value_that_could_open_a_css_rule(value: str) -> None:
    writer = FormatWriter({"Normal": make_style("Normal")})
    for tag, rule in RULES.items():
        made = writer.copy(fill_rule(tag, rule, value))

        assert made is None or not [element.tag for element in made.iter() if element.attrib], tag
    names = [*(name.partition("}")[2] for name in RUN_RULES), "highlight", "em", "position", "vertAlign", "rStyle"]
    direct = Element(x.W_RPR)
    direct.extend(Element(x.w(name), {x.w(key): value for key in ("val", "color", "fill", "ascii", "eastAsia", "asciiTheme", "sz", "themeColor")}) for name in names)
    written = writer.write_run(direct, RunFormat())
    assert written is None or {value for element in written.iter() for value in element.attrib.values()} <= {DOTS_STYLE, "0"}


def test_a_number_is_written_with_plain_digits() -> None:
    assert [NUMBER.fullmatch(value) is not None for value in ("12", "-3.5", "50%", "12pt", chr(0xFF11), "1e9", "12px", "1 2")] == [True, True, True, True, False, False, False, False]


def test_ordinary_values_pass() -> None:
    """위 시험이 모두 버려서 통과한 것이 아님을 — 흔한 서식은 그대로 남는다."""
    run = '<w:rFonts w:ascii="Times New Roman" w:eastAsia="맑은 고딕"/><w:b/><w:i w:val="0"/><w:color w:val="1F497D"/><w:sz w:val="21"/><w:shd w:val="clear" w:fill="FFFF00"/><w:u w:val="single" w:color="auto"/>'
    borders = '<w:tcBorders><w:top w:val="double" w:sz="4" w:space="0" w:color="auto"/><w:left w:val="nil"/></w:tcBorders>'
    paragraph = '<w:sz w:val="21"/><w:color w:val="1F497D"/><w:jc w:val="both"/><w:spacing w:before="120" w:line="360" w:lineRule="exact"/><w:ind w:left="720" w:hanging="360"/>'
    source = f'<w:x {f.NAMESPACES}><w:tcPr><w:tcW w:w="2500" w:type="pct"/><w:vMerge/>{borders}<w:vAlign w:val="center"/></w:tcPr><w:pPr>{paragraph}</w:pPr></w:x>'
    made = [FormatWriter({}).copy(element) for element in parse_xml(source.encode(), WordLimits())]

    shown = [[(child.tag.partition("}")[2], *sorted(child.attrib.values())) for child in element.iter()][1:] for element in made if element is not None]
    assert list_written(run) == [
        ("rFonts", "Times New Roman", "맑은 고딕"), ("b",), ("i", "0"), ("color", "1F497D"), ("sz", "21"), ("u", "auto", "single"), ("shd", "FFFF00"),
    ]
    assert shown[0] == [("tcW", "2500", "pct"), ("vMerge",), ("tcBorders",), ("top", "4", "auto", "double"), ("left", "nil"), ("vAlign", "center")]
    assert shown[1] == [("sz", "21"), ("color", "1F497D"), ("jc", "both"), ("spacing", "120", "360", "exact"), ("ind", "360", "720")]


def test_a_run_takes_from_its_paragraph_only_what_css_does_not_hand_down() -> None:
    """글꼴 · 크기 · 색은 문단에 한 번 적으면 물려받는다. 밑줄 · 음영은 그렇지 않아(밑줄은 물려받은 글이 끌 수도 없다) run마다 적는다."""
    base = {item.tag: item for item in read_format_xml('<w:sz w:val="20"/><w:b/><w:color w:val="112233"/><w:u w:val="single"/><w:shd w:val="clear" w:fill="EEEEEE"/>')}

    assert list_written("", base=base) == [("u", "single"), ("shd", "EEEEEE")]
    assert list_written('<w:u w:val="none"/>', base=base) == [("u", "none"), ("shd", "EEEEEE")]
    assert list_written("", base=base, has_own_size=True) == [("sz", "20"), ("u", "single"), ("shd", "EEEEEE")]  # 문단이 딴 크기를 적었다


def test_a_run_carries_the_format_of_its_styles_itself() -> None:
    """그리개의 CSS에서는 글자 스타일이 문단 스타일에 진다 — 스타일이 준 것까지 run에 직접 적는다. 글꼴은 글자 갈래마다 따로다."""
    base = read_format_xml('<w:rFonts w:ascii="Arial" w:eastAsia="굴림"/><w:color w:val="00FF00"/><w:b/>')
    styles = {"Base": make_style("Base", base), "Red": make_style("Red", read_format_xml('<w:color w:val="FF0000"/>'), "Base")}

    assert list_written('<w:rStyle w:val="Red"/>', styles=styles) == [("rFonts", "Arial", "굴림"), ("b",), ("color", "FF0000")]
    assert list_written('<w:rStyle w:val="Red"/><w:rFonts w:hint="eastAsia"/><w:b w:val="0"/>', styles=styles) == [("rFonts", "Arial", "굴림"), ("b", "0"), ("color", "FF0000")]
    assert list_written('<w:rFonts w:ascii="Symbol"/><w:b/>', drops_font=True) == [("b",)]
    assert list_written("") == []


def test_the_reader_decides_scripts_and_strikes_and_a_strike_comes_last() -> None:
    """그리개는 밑줄과 취소선을 한 칸에 적어 뒤의 것이 이긴다. 올린 글자(position)와 스타일의 첨자는 읽기 층이 이미 첨자로 봤다."""
    under = '<w:u w:val="single"/>'
    assert list_written(f"<w:strike/>{under}", RunFormat(strike=True)) == [("u", "single"), ("strike",)]
    assert list_written(f'<w:strike w:val="0"/>{under}') == [("strike", "0"), ("u", "single")]  # 문단 스타일이 그은 줄만 끈다
    assert list_written('<w:position w:val="8"/><w:sz w:val="14"/>', RunFormat(vert="sup")) == [("vertAlign", "superscript")]  # 크기는 첨자가 줄인다
    assert list_written('<w:vertAlign w:val="superscript"/><w:sz w:val="28"/>', RunFormat(vert="sup")) == [("sz", "28"), ("vertAlign", "superscript")]
    assert list_written('<w:vertAlign w:val="subscript"/>', RunFormat(vert="sub", double_strike=True)) == [("vertAlign", "subscript"), ("strike",)]
    assert list_written('<w:position w:val="2"/><w:vertAlign w:val="baseline"/>') == []


@pytest.mark.parametrize(
    ("shade", "fill"),
    [
        ('w:val="clear" w:color="auto" w:fill="1F497D"', "1F497D"), ('w:fill="1F497D"', "1F497D"), ('w:val="solid" w:color="1F497D" w:fill="FFFFFF"', "1F497D"), ('w:val="solid" w:color="auto" w:fill="auto"', "000000"),
        ('w:val="pct25" w:color="auto" w:fill="FFFFFF"', "BFBFBF"), ('w:val="pct50" w:color="FF0000" w:fill="0000FF"', "800080"), ('w:val="thinDiagCross" w:color="auto" w:fill="auto"', "BFBFBF"),
        ('w:val="horzStripe" w:color="auto" w:fill="auto"', "808080"), ('w:val="clear" w:color="auto" w:fill="auto"', "auto"), ('w:val="nil"', "auto"),
    ],
)
def test_a_pattern_is_painted_as_the_colour_it_looks_like(shade: str, fill: str) -> None:
    assert list_written(f"<w:shd {shade}/>") == [("shd", fill)]
    made = FormatWriter({}).copy(read_format_xml(f"<w:shd {shade}/>", "w:tcPr"))
    assert made is not None and made[0].get(x.w("fill")) == fill


def test_a_highlight_is_painted_over_the_shading_in_a_colour_css_knows() -> None:
    white = '<w:shd w:val="clear" w:color="auto" w:fill="FFFFFF"/>'
    assert list_written(f'<w:highlight w:val="yellow"/>{white}') == [("shd", "FFFF00")]
    assert list_written('<w:highlight w:val="darkYellow"/>') == [("shd", "808000")]  # CSS에 없는 이름
    assert list_written(f'<w:highlight w:val="none"/>{white}') == [("shd", "FFFFFF")]
    assert list_written(f'<w:highlight w:val="red;x"/>{white}') == [("shd", "FFFFFF")]


def test_emphasis_dots_get_a_style_the_screen_knows_unless_the_run_has_ours() -> None:
    assert list_written('<w:em w:val="dot"/><w:b/>') == [("rStyle", DOTS_STYLE), ("b",)]
    assert list_written('<w:em w:val="none"/>') == []
    assert list_written('<w:em w:val="dot"/>', mark="smde-altered") == [("rStyle", "smde-altered")]


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_a_hostile_value_anywhere_in_the_document_leaves_no_trace(value: str) -> None:
    quoted = escape(value, QUOTES)
    run = f'<w:color w:val="{quoted}"/><w:rFonts w:ascii="{quoted}" w:asciiTheme="{quoted}"/><w:u w:val="{quoted}" w:color="{quoted}"/><w:bdr w:val="{quoted}" w:color="{quoted}" w:sz="{quoted}"/>'
    style = f'<w:style w:type="paragraph" w:styleId="{quoted}"><w:basedOn w:val="{quoted}"/><w:rPr>{run}</w:rPr></w:style>'
    scheme = f'<a:clrScheme name="{quoted}"><a:dk1><a:srgbClr val="{quoted}"/></a:dk1><a:lt1><a:sysClr lastClr="{quoted}"/></a:lt1></a:clrScheme><a:fontScheme><a:majorFont><a:latin typeface="{quoted}"/></a:majorFont></a:fontScheme>'
    theme = f"<a:theme {f.NAMESPACES}><a:themeElements>{scheme}</a:themeElements></a:theme>"
    body = para(f.run("글", run), ppr=f'<w:pStyle w:val="{quoted}"/><w:jc w:val="{quoted}"/><w:ind w:left="{quoted}"/>') + f'<w:tbl><w:tblPr><w:tblStyle w:val="{quoted}"/></w:tblPr><w:tr>{cell("칸")}</w:tr></w:tbl>'
    data = add_relationships(build(body, styles=style), [("rIdTheme", f"{f.REL}/theme", "theme/theme1.xml", False)], {"word/theme/theme1.xml": theme.encode()})
    view = build_view_copy(data)

    assert [read_drawn(paragraph) for _, paragraph in list_marked(view)] == ["글", "칸"]
    assert not [name for name, content in read_parts(view).items() if re.search(r"url\(|@import|position:|behavior", content.decode("utf-8", "ignore"))]


def test_every_value_in_every_copy_is_plain() -> None:
    """어떤 문서로 만들어도 사본의 속성에는 CSS를 가르는 글자가 없다 — 수식의 괄호 글자만 다르다(글로 그려진다)."""
    documents = {**build_shapes(), "everything": build_everything(), "look": build_look(), "pages": build_pages(), "hostile": build_hostile(), **{str(seed): build_random_doc(seed).data for seed in range(40)}}
    for name, data in documents.items():
        view = build_view_copy(data)
        values = {value for part, element in list_elements(view) if part.startswith("word/") and not part.endswith(".rels") for key, value in element.attrib.items() if not key.startswith(f"{{{x.M_NS}}}")}
        values.discard(x.PIC_NS)  # 그림이라는 표시(a:graphicData uri)

        assert [value for value in values if re.fullmatch(r"[\w .,+&%-]*", value) is None] == [], name
        assert not any(TRACKER.encode() in content for content in read_parts(view).values()), name
        assert find_hidden(view) == [], name
