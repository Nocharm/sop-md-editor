"""보기용 사본에 숨겨 보내는 것 — 아는 요소 · 속성 · 값만 새로 지어 넣는지(자동 보안 검토, 2026-12-23). 그리개는 이름공간을 보지 않고 요소의 이름만 보며 값을 CSS 글에 그대로 끼운다."""

import re
from collections.abc import Callable
from typing import Any
from xml.etree.ElementTree import Element
from xml.sax.saxutils import escape

import pytest

from app.word import ooxml as x
from app.word import view_copy
from app.word.package import parse_xml
from app.word.types import WordLimits, WordRejected
from app.word.view_copy import build_view_copy
from app.word.view_format import NUMBER, RULES, FormatWriter, Rule
from tests.word import docx_factory as f
from tests.word.random_docs import build_random_doc
from tests.word.shapes import STYLES, build_shapes, cell, para
from tests.word.test_view_copy import add_relationships, build, list_marked, read_drawn, read_parts, read_root
from tests.word.view_samples import HOSTILE_VALUES, QUOTES, TRACKER, build_everything, build_hostile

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
    for data in (*build_shapes().values(), themed, build_hostile(), *(build_random_doc(seed).data for seed in range(20))):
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
    assert read_root(view, "word/styles.xml").find(f".//{x.W_B}") is not None
    assert b"112233" in read_parts(view)["word/theme.xml"]


# --- 값 ---


def fill_rule(tag: str, rule: Rule, value: str) -> Element:
    """규칙이 아는 모든 속성에 그 값을 적은 요소."""
    element = Element(tag, dict.fromkeys(rule.attributes, value))
    element.extend(fill_rule(name, inner, value) for name, inner in rule.children.items())
    return element


@pytest.mark.parametrize("value", [*HOSTILE_VALUES, "", " ", "auto;", "12;", "12pt;x", "url(x)", "</style>", "'", chr(92) + "66", "a" + chr(10) + "}b{", "calc(1)", "var(--x)", "center;"])
def test_no_format_takes_a_value_that_could_open_a_css_rule(value: str) -> None:
    for tag, rule in RULES.items():
        made = FormatWriter(["Normal"]).copy(fill_rule(tag, rule, value))

        assert made is None or not [element.tag for element in made.iter() if element.attrib], tag


def test_a_number_is_written_with_plain_digits() -> None:
    assert [NUMBER.fullmatch(value) is not None for value in ("12", "-3.5", "50%", "12pt", chr(0xFF11), "1e9", "12px", "1 2")] == [True, True, True, True, False, False, False, False]


def test_ordinary_values_pass() -> None:
    """위 시험이 모두 버려서 통과한 것이 아님을 — 흔한 서식은 그대로 남는다."""
    run = '<w:rFonts w:ascii="Times New Roman" w:eastAsia="맑은 고딕"/><w:b/><w:i w:val="0"/><w:color w:val="1F497D"/><w:sz w:val="21"/><w:shd w:val="clear" w:fill="FFFF00"/><w:u w:val="single" w:color="auto"/>'
    borders = '<w:tcBorders><w:top w:val="double" w:sz="4" w:space="0" w:color="auto"/><w:left w:val="nil"/></w:tcBorders>'
    source = f'<w:x {f.NAMESPACES}><w:rPr>{run}</w:rPr><w:tcPr><w:tcW w:w="2500" w:type="pct"/><w:vMerge/>{borders}<w:vAlign w:val="center"/></w:tcPr><w:rPr><w:dstrike/></w:rPr></w:x>'
    made = [FormatWriter([]).copy(element) for element in parse_xml(source.encode(), WordLimits())]

    shown = [[(child.tag.partition("}")[2], *sorted(child.attrib.values())) for child in element.iter()][1:] for element in made if element is not None]
    assert shown[0] == [
        ("rFonts", "Times New Roman", "맑은 고딕"), ("b",), ("i", "0"), ("color", "1F497D"), ("sz", "21"), ("shd", "FFFF00"), ("u", "auto", "single"),
    ]
    assert shown[1] == [("tcW", "2500", "pct"), ("vMerge",), ("tcBorders",), ("top", "4", "auto", "double"), ("left", "nil"), ("vAlign", "center")]
    assert shown[2] == [("strike",)]  # 그리개는 두 줄 취소선을 모른다 — 지운 글이 살아 있는 글로 보이지 않게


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
    documents = {**build_shapes(), "everything": build_everything(), "hostile": build_hostile(), **{str(seed): build_random_doc(seed).data for seed in range(40)}}
    for name, data in documents.items():
        view = build_view_copy(data)
        values = {value for part, element in list_elements(view) if part.startswith("word/") and not part.endswith(".rels") for key, value in element.attrib.items() if not key.startswith(f"{{{x.M_NS}}}")}
        values.discard(x.PIC_NS)  # 그림이라는 표시(a:graphicData uri)

        assert [value for value in values if re.fullmatch(r"[\w .,+&%-]*", value) is None] == [], name
        assert not any(TRACKER.encode() in content for content in read_parts(view).values()), name
        assert find_hidden(view) == [], name


def test_the_styles_of_the_shapes_are_all_found_under_their_new_names() -> None:
    view = build_view_copy(build(f.p("제목", "Heading1") + f.p("없는 스타일", "Nowhere"), styles=STYLES))

    named = [paragraph.find(f"{x.W_PPR}/{x.W_PSTYLE}") for _, paragraph in list_marked(view)]
    assert named[0] is not None and named[0].get(x.W_VAL) in {style.get(x.W_STYLE_ID) for style in read_root(view, "word/styles.xml").iter(x.W_STYLE)}
    assert named[1] is None
