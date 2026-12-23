"""보기용 사본의 모양(S14) — Word가 서식을 겹치는 차례대로 문단 · 칸마다 제 값이 적히는지. 스타일의 테두리와 회색 머리 행, 쪽을 넘는 표, 줄 높이, 탭 자리.

그리개는 여기 적힌 값만 그린다 — 정말 그렇게 보이는지는 브라우저 스모크와 사람이 본다.
"""

import time
from typing import Any
from xml.etree.ElementTree import Element

import pytest

from app.word import ooxml as x
from app.word.package import parse_xml
from app.word.types import WordLimits
from app.word.view_copy import HOST_STYLE, build_view_copy
from app.word.view_lines import find_factor, measure_factor, write_line
from app.word.view_paragraph import TAB_STYLE
from tests.word import docx_factory as f
from tests.word.shapes import cell, para, row, table
from tests.word.test_view_copy import add_relationships, build, list_marked, read_dressed, read_drawn, read_root

SEEN = "<w:r><w:lastRenderedPageBreak/></w:r>"
DEFAULTS = (
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:eastAsia="바탕"/><w:sz w:val="20"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="259" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
)
LINES = '<w:top w:val="double" w:sz="12"/><w:left w:val="thick" w:sz="8"/><w:bottom w:val="double" w:sz="12"/><w:right w:val="thick" w:sz="8"/><w:insideH w:val="single" w:sz="4"/><w:insideV w:val="dotted" w:sz="4"/>'


def style(kind: str, style_id: str, inside: str, *, based_on: str = "", is_default: bool = False) -> str:
    base, default = f'<w:basedOn w:val="{based_on}"/>' if based_on else "", ' w:default="1"' if is_default else ""
    return f'<w:style w:type="{kind}" w:styleId="{style_id}"{default}><w:name w:val="{style_id}"/>{base}{inside}</w:style>'


def grid(props: str, *rows: str, widths: tuple[int, ...] = (2000, 2000)) -> str:
    columns = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    return f"<w:tbl><w:tblPr>{props}</w:tblPr><w:tblGrid>{columns}</w:tblGrid>{''.join(rows)}</w:tbl>"


def view_root(body: str, *, settings: str = "", **options: Any) -> Element:
    data = build(body, **options)
    if settings:
        data = add_relationships(data, [("rIdSet", f"{f.REL}/settings", "settings.xml", False)], {"word/settings.xml": f"<w:settings {f.NAMESPACES}>{settings}</w:settings>".encode()})
    return read_dressed(build_view_copy(data))


def read_values(parent: Element | None, path: str = "") -> dict[str, dict[str, str]]:
    """서식 요소들 — 이름 → 속성(이름공간 없이)."""
    found = parent.findall(f"{path}/*" if path else "*") if parent is not None else []
    return {item.tag.partition("}")[2]: {name.partition("}")[2]: value for name, value in item.attrib.items()} for item in found}


def read_lines(root: Element) -> list[list[str]]:
    """행마다 칸마다의 네 변(위 왼쪽 아래 오른쪽) — 선이 없으면 "-"."""
    names = {"single": "s", "double": "d", "thick": "T", "dotted": ".", "nil": "n"}
    return [
        ["".join(names[lines[side]["val"]] if side in lines else "-" for side in ("top", "left", "bottom", "right")) for each in line.findall(x.W_TC) for lines in [read_values(each, f"{x.W_TC_PR}/{x.w('tcBorders')}")]]
        for line in root.iter(x.W_TR)
    ]


def read_fills(root: Element) -> list[list[str]]:
    return [[read_values(each, x.W_TC_PR).get("shd", {}).get("fill", "") for each in line.findall(x.W_TC)] for line in root.iter(x.W_TR)]


def read_props(root: Element, text: str) -> dict[str, dict[str, str]]:
    """그 글의 문단이 직접 적은 서식."""
    return next(read_values(paragraph, x.W_PPR) for paragraph in root.iter(x.W_P) if read_drawn(paragraph).strip() == text)


# --- 문단 ---


def test_a_paragraph_carries_what_the_styles_add_up_to() -> None:
    """문서 기본 → 문단 스타일(조상부터) → 직접. 간격은 속성마다, 내어쓰기는 서로 대신하는 것끼리 이어받는다."""
    styles = DEFAULTS + style("paragraph", "Normal", '<w:pPr><w:spacing w:before="40"/></w:pPr>', is_default=True) + style("paragraph", "Item", '<w:pPr><w:ind w:left="400" w:hanging="200"/><w:jc w:val="both"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/></w:rPr>', based_on="Normal")
    root = view_root(para("직접", ppr='<w:pStyle w:val="Item"/><w:spacing w:after="80"/><w:ind w:firstLine="100"/>') + f.p("모르는 스타일", "Nowhere"), styles=styles)

    direct = read_props(root, "직접")
    assert {name: direct[name] for name in ("sz", "b", "jc", "ind")} == {"sz": {"val": "24"}, "b": {}, "jc": {"val": "both"}, "ind": {"left": "400", "firstLine": "100"}}
    assert (direct["spacing"]["before"], direct["spacing"]["after"]) == ("40", "80")
    assert direct["rFonts"] == {"ascii": "Arial", "eastAsia": "바탕"}
    unknown = read_props(root, "모르는 스타일")
    assert (unknown["spacing"]["before"], unknown["sz"], "b" in unknown) == ("120", {"val": "20"}, False)  # 없는 스타일은 기본 스타일로 — 앞 문단의 아래 80과 더한 간격


def test_a_document_that_names_no_font_is_drawn_the_way_word_does() -> None:
    props = read_props(view_root(f.p("글"), styles=""), "글")
    assert (props["rFonts"], props["sz"]) == ({"ascii": "Times New Roman"}, {"val": "20"})


def test_theme_fonts_are_written_by_name_and_a_name_above_wins() -> None:
    """문서는 "본문 글꼴"이라고만 적는다. 한글 자리가 비었으면 테마가 한글 글씨체로 정해 둔 것이다."""
    fonts = '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:font script="Hang" typeface="맑은 고딕"/></a:minorFont>'
    theme = f"<a:theme {f.NAMESPACES}><a:themeElements><a:fontScheme><a:majorFont><a:latin typeface=\"Cambria\"/></a:majorFont>{fonts}</a:fontScheme></a:themeElements></a:theme>"
    styles = '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:asciiTheme="minorHAnsi" w:eastAsiaTheme="minorEastAsia"/></w:rPr></w:rPrDefault></w:docDefaults>' + style("paragraph", "Own", '<w:rPr><w:rFonts w:ascii="Arial"/></w:rPr>')
    data = add_relationships(build(f.p("테마") + f.p("이름", "Own") + para(f.run("제목 글꼴", '<w:rFonts w:asciiTheme="majorHAnsi"/>')), styles=styles), [("rIdTheme", f"{f.REL}/theme", "theme/theme1.xml", False)], {"word/theme/theme1.xml": theme.encode()})
    root = read_dressed(build_view_copy(data))

    assert [read_props(root, text)["rFonts"] for text in ("테마", "이름")] == [{"ascii": "Calibri", "eastAsia": "맑은 고딕"}, {"ascii": "Arial", "eastAsia": "맑은 고딕"}]
    run = next(run for run in root.iter(x.W_R) if run.findtext(x.W_T) == "제목 글꼴")
    assert read_values(run, x.W_RPR)["rFonts"] == {"ascii": "Cambria"}


def test_space_between_paragraphs_adds_up_and_closes_between_items_of_one_list() -> None:
    """그리개의 CSS는 맞닿은 두 간격을 큰 것 하나로 접는다 — Word는 더한다. "같은 스타일끼리는 띄우지 않기"면 둘 다 없다."""
    styles = style("paragraph", "Item", '<w:pPr><w:contextualSpacing/><w:spacing w:before="60" w:after="100"/></w:pPr>')
    root = view_root(para("앞", ppr='<w:spacing w:after="200"/>') + f.p("하나", "Item") + f.p("둘", "Item") + para("뒤", ppr='<w:spacing w:before="0"/>'), styles=styles)

    gaps = {text: tuple(read_props(root, text)["spacing"][side] for side in ("before", "after")) for text in ("앞", "하나", "둘", "뒤")}
    assert gaps == {"앞": ("0", "200"), "하나": ("260", "0"), "둘": ("0", "100"), "뒤": ("0", "0")}


# --- 표 ---


def test_the_lines_of_a_table_style_are_drawn_where_word_draws_them() -> None:
    """그리개는 안쪽 선을 모르고 바깥 선을 칸마다 두른다. 표에 직접 준 선이 스타일을, 칸에 준 선이 둘 다를 이긴다."""
    styles = style("table", "Grid", f"<w:tblPr><w:tblBorders>{LINES}</w:tblBorders></w:tblPr>")
    rows = [row("가", "나"), row("다", "라"), row("마", "바")]
    named = '<w:tblStyle w:val="Grid"/>'

    assert read_lines(view_root(grid(named, *rows), styles=styles)) == [["dTs.", "d.sT"], ["sTs.", "s.sT"], ["sTd.", "s.dT"]]
    direct = f'{named}<w:tblBorders><w:insideV w:val="nil"/><w:top w:val="single"/></w:tblBorders>'
    own = '<w:tc><w:tcPr><w:tcBorders><w:start w:val="double"/><w:bottom w:val="nil"/></w:tcBorders></w:tcPr>' + f.p("칸") + "</w:tc>"
    assert read_lines(view_root(grid(direct, f"<w:tr>{own}{cell('나')}</w:tr>", rows[1]), styles=styles)) == [["sdnn", "snsT"], ["sTdn", "sndT"]]
    assert read_lines(view_root(grid("", rows[0]), styles=styles)) == [["----", "----"]]


def test_a_cell_merged_down_ends_with_the_line_of_its_last_row() -> None:
    styles = style("table", "Grid", f"<w:tblPr><w:tblBorders>{LINES}</w:tblBorders></w:tblPr>")
    rows = [f"<w:tr>{cell('묶음', vm='r')}{cell('가')}</w:tr>", f"<w:tr>{cell('', vm='c')}{cell('나')}</w:tr>"]

    assert read_lines(view_root(grid('<w:tblStyle w:val="Grid"/>', *rows), styles=styles))[0][0] == "dTd."


def test_the_parts_of_a_table_style_need_no_mark_on_the_row() -> None:
    """회색 머리 행 · 띠 · 첫 열 — Word가 행마다 적어 두는 표시(cnfStyle)가 없어도 자리로 안다. 뒤에 겹치는 것이 이긴다: 띠 < 머리 행 < 첫 열 < 귀퉁이."""
    parts = {"firstRow": "D9D9D9", "band1Horz": "FFFFFF", "band2Horz": "F2F2F2", "firstCol": "DDEEFF", "nwCell": "000000"}
    shades = "".join(f'<w:tblStylePr w:type="{part}"><w:tcPr><w:shd w:val="clear" w:fill="{fill}"/></w:tcPr></w:tblStylePr>' for part, fill in parts.items())
    styles = style("table", "Look", shades)
    rows = [row("1", "2"), row("3", "4"), row("5", "6"), row("7", "8")]

    def read(look: str) -> list[list[str]]:
        return read_fills(view_root(grid(f'<w:tblStyle w:val="Look"/>{look}', *rows), styles=styles))

    full = [["000000", "D9D9D9"], ["DDEEFF", "FFFFFF"], ["DDEEFF", "F2F2F2"], ["DDEEFF", "FFFFFF"]]
    assert read('<w:tblLook w:val="04A0"/>') == full
    assert read('<w:tblLook w:val="0000" w:firstRow="1" w:firstColumn="1" w:noHBand="0" w:noVBand="1"/>') == full
    assert read('<w:tblLook w:val="0620"/>') == [["D9D9D9", "D9D9D9"], ["", ""], ["", ""], ["", ""]]  # 머리 행만


def test_the_text_of_a_cell_takes_the_look_of_its_part_under_its_own_style() -> None:
    """표 스타일의 글자 서식은 문서 기본을 이기고 문단 스타일에는 진다."""
    head = '<w:tblStylePr w:type="firstRow"><w:pPr><w:jc w:val="center"/></w:pPr><w:rPr><w:b/><w:color w:val="FFFFFF"/></w:rPr></w:tblStylePr>'
    styles = DEFAULTS + style("table", "Head", f'<w:pPr><w:spacing w:after="0"/></w:pPr><w:rPr><w:sz w:val="18"/></w:rPr>{head}') + style("paragraph", "Red", '<w:rPr><w:color w:val="FF0000"/></w:rPr>')
    rows = [f"<w:tr>{cell('머리')}<w:tc>{f.p('빨강', 'Red')}</w:tc></w:tr>", row("본문", "값")]
    root = view_root(grid('<w:tblStyle w:val="Head"/><w:tblLook w:val="0020"/>', *rows) + f.p("표 밖"), styles=styles)

    shown = {text: (props.get("sz", {}).get("val"), "b" in props, props.get("color", {}).get("val"), props.get("jc", {}).get("val"), props["spacing"]["after"]) for text in ("머리", "빨강", "본문", "표 밖") for props in [read_props(root, text)]}
    assert shown == {"머리": ("18", True, "FFFFFF", "center", "0"), "빨강": ("18", True, "FF0000", "center", "0"), "본문": ("18", False, None, None, "0"), "표 밖": ("20", False, None, None, "160")}


def test_a_cell_keeps_the_room_word_leaves_around_its_text() -> None:
    wide = '<w:tblCellMar><w:top w:w="57" w:type="dxa"/><w:left w:w="200" w:type="dxa"/></w:tblCellMar>'
    styles = style("table", "Plain", f"<w:tblPr>{wide}</w:tblPr>")
    own = '<w:tc><w:tcPr><w:tcMar><w:end w:w="30" w:type="dxa"/></w:tcMar><w:vAlign w:val="center"/></w:tcPr>' + f.p("칸") + "</w:tc>"
    root = view_root(grid('<w:tblStyle w:val="Plain"/>', f"<w:tr>{own}{cell('나')}</w:tr>") + table(1, row("그냥 표")), styles=styles)

    # 그리개는 칸이 적지 않은 것을 표의 것(tblCellMar)으로 채운다
    margins = [
        [value["w"] for value in (read_values(each, f"{x.W_TC_PR}/{x.w('tcMar')}") or read_values(part, f"{x.W_TBL_PR}/{x.w('tblCellMar')}")).values()] for part in root.iter(x.W_TBL) for each in part.iter(x.W_TC)
    ]
    assert margins == [["57", "200", "0", "30"], ["57", "200", "0", "108"], ["0", "108", "0", "108"]]  # 위 · 왼쪽 · 아래 · 오른쪽
    assert [read_values(each, x.W_TC_PR).get("vAlign") for each in root.iter(x.W_TC)] == [{"val": "center"}, None, None]


@pytest.mark.parametrize(
    ("cells", "expected"),
    [
        ((2000, 2000), {"tblW": {"w": "4000", "type": "dxa"}, "tblLayout": {"val": "fixed"}, "ind": {"left": "-108"}}),
        ((1990, 2010), {"tblW": {"w": "4000", "type": "dxa"}, "tblLayout": {"val": "fixed"}, "ind": {"left": "-108"}}),  # Word는 칸과 격자를 따로 반올림한다
        ((3000, 1000), {"tblW": {"w": "5000", "type": "pct"}, "ind": {"left": "-108"}}),  # 어긋난 격자(다른 프로그램이 지었다)는 믿지 않는다
    ],
)
def test_the_columns_keep_the_width_word_gave_them_last(cells: tuple[int, int], expected: dict[str, dict[str, str]]) -> None:
    line = "".join(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr>{f.p("칸")}</w:tc>' for width in cells)
    root = view_root(grid('<w:tblW w:w="5000" w:type="pct"/>', f"<w:tr>{line}</w:tr>"))

    found = read_values(root.find(f".//{x.W_TBL_PR}"))
    assert {name: value for name, value in found.items() if name != "tblCellMar"} == expected


def test_a_table_stands_where_word_puts_it() -> None:
    """Word 2013부터는 표의 왼쪽 변을, 그 앞은 칸 안의 글을 여백에 맞춘다."""
    new = '<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="x" w:val="15"/></w:compat>'
    moved, centred = '<w:tblInd w:w="300" w:type="dxa"/>', '<w:jc w:val="center"/><w:tblInd w:w="300" w:type="dxa"/>'

    def read(props: str, settings: str = "") -> dict[str, dict[str, str]]:
        found = read_values(view_root(grid(props, row("가", "나")), settings=settings).find(f".//{x.W_TBL_PR}"))
        return {name: found[name] for name in ("ind", "jc") if name in found}

    assert [read(""), read(moved), read("", new), read(moved, new), read(centred)] == [{"ind": {"left": "-108"}}, {"ind": {"left": "192"}}, {}, {"ind": {"left": "300"}}, {"jc": {"val": "center"}}]


# --- 쪽을 넘는 표 ---


def describe_parts(root: Element) -> list[Any]:
    """본문의 덩이 — 표는 행마다의 글, 쪽을 넘기는 감춘 문단은 "|"."""
    out: list[Any] = []
    for item in root.find(x.W_BODY) or ():
        if item.tag == x.W_TBL:
            out.append([" ".join(read_drawn(paragraph) for paragraph in line.iter(x.W_P)) for line in item.findall(x.W_TR)])
        elif item.tag == x.W_P:
            is_turn = read_values(item, x.W_PPR).get("pStyle", {}).get("val") == HOST_STYLE and item.find(f"{x.W_R}/{x.W_BR}") is not None
            out.append("|" if is_turn else read_drawn(item))
    return out


HEAD = '<w:tr><w:trPr><w:tblHeader/></w:trPr>' + cell("단계") + cell("내용") + "</w:tr>"


def test_a_table_is_cut_where_word_turned_the_page_and_its_head_is_written_again() -> None:
    """그리개는 표 안의 쪽 나눔을 모른다 — 표가 거의 다인 SOP가 종이 한 장으로 이어졌다. 행 가운데에서 나뉜 것은 그 행째 앞 쪽에 둔다."""
    rows = [HEAD, row("1", "연다"), row(cell(para(SEEN, "2")), "닫는다"), row("3", cell(f.p("앞") + para(SEEN, "뒤"))), row("", cell(para(SEEN, "5")))]
    root = view_root(f.p("글") + table(2, *rows) + f.p("끝"))

    assert describe_parts(root) == ["글", ["단계 내용", "1 연다"], "|", ["단계 내용", "2 닫는다", "3 앞 뒤"], "|", ["단계 내용", " 5"], "끝"]
    marks = [mark for mark, _ in list_marked(build_view_copy(build(f.p("글") + table(2, *rows) + f.p("끝"))))]
    assert len(marks) == len(set(marks)) == 13  # 다시 적은 머리 행에는 책갈피가 없다


def test_a_table_that_starts_a_page_leaves_no_empty_one() -> None:
    first = table(1, row(cell(para(SEEN, "가"))), row("나"))
    assert describe_parts(view_root(f.p("글") + first)) == ["글", "|", ["가", "나"]]
    assert describe_parts(view_root(first)) == [["가", "나"]]
    inner = table(1, row(cell(table(1, row(cell(para(SEEN, "안쪽"))), row("표")) + f.p(""))))
    assert describe_parts(view_root(inner)) == [["안쪽 표 "]]  # 표 안의 표는 나누지 않는다


def test_a_small_file_cannot_multiply_its_copy_by_turning_pages() -> None:
    """표를 나눌 자리는 파일이 정한다 — 큰 머리 행은 되풀이하지 않고, 작은 것도 문서 하나의 한도까지만 다시 적는다. 떨어지면 머리 없이 나누고, 끝내는 나누지 않고 잇는다."""
    turns = [row(cell(para(SEEN, str(number)))) for number in range(100)]

    def split(*heads: str, spare: int | None = None, **limits: int) -> tuple[list[bool], int]:
        """(나눈 표마다 머리로 시작하는가, 사본의 요소 수) — 행의 글은 하나도 빠지거나 두 번 나오지 않는다."""
        lines = [f"<w:tr><w:trPr><w:tblHeader/></w:trPr>{head}</w:tr>" for head in heads]
        data = build(table(1, *lines, row("첫"), *turns))
        if spare is not None:
            limits["max_xml_elements"] = sum(1 for _ in read_root(data).iter()) + spare
        root = read_root(build_view_copy(data, WordLimits(**limits)))
        parts = [part for part in describe_parts(root) if part != "|"]
        assert [line for part in parts for line in part if line.isdigit()] == [str(number) for number in range(100)]
        return [part[0].startswith("머리") for part in parts], sum(1 for _ in root.iter())

    assert split(cell("머리"))[0] == [True] * 101
    for large in ([cell("머리" + "가" * 2_000)], [cell("머리" + f.p("") * 200)], [cell(f"머리 {number}") for number in range(6)]):
        assert split(*large)[0] == [True, *[False] * 100]
    assert split(cell("머리"), max_source_chars=20)[0] == [*[True] * 11, *[False] * 90]  # 글자의 몫이 먼저 떨어졌다 — 머리 없이 나눈다
    (flags, size), (_, whole) = split(cell("머리"), spare=500), split(cell("머리"), spare=0)
    assert all(flags[:-1]) and 10 < len(flags) < 40 and size - whole <= 500  # 요소의 몫이 떨어졌다 — 그 뒤는 한 표로 잇는다


def test_a_cell_that_goes_on_after_the_page_turned_stays_one_cell() -> None:
    """세로로 묶인 칸이 쪽을 넘으면 다음 쪽의 첫 행에서 새 묶음을 연다 — 그대로 두면 그리개가 빈칸을 줄마다 따로 그린다."""
    rows = [row(cell("묶음", vm="r"), "가"), row(cell("", vm="c"), cell(para(SEEN, "나"))), row(cell("", vm="c"), "다")]
    root = view_root(table(2, *rows))

    assert describe_parts(root) == [["묶음 가"], "|", [" 나", " 다"]]
    assert [merge.get(x.W_VAL) for merge in root.iter(x.W_V_MERGE)] == ["restart", "restart", None]


def test_a_note_in_the_head_row_is_pointed_at_once() -> None:
    noted = '<w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc>' + para("머리", '<w:r><w:footnoteReference w:id="1"/></w:r>') + "</w:tc></w:tr>"
    root = view_root(table(1, noted, row("가"), row(cell(para(SEEN, "나")))), footnotes=[f.p("각주")])

    assert len(list(root.iter(x.W_FOOTNOTE_REFERENCE))) == 1 and describe_parts(root)[1] == "|"


# --- 줄 높이 ---


@pytest.mark.parametrize(
    ("spacing", "options", "expected"),
    [
        ("", {}, ("415", "auto")),  # 한 줄 = 글꼴의 높이(맑은 고딕 1.73배)
        ('w:line="259" w:lineRule="auto"', {}, ("448", "auto")),
        ('w:line="360" w:lineRule="exact"', {}, ("360", "exact")),
        ('w:line="600" w:lineRule="atLeast"', {}, ("600", "exact")),  # 30 pt — 글자보다 높다
        ('w:line="240" w:lineRule="atLeast"', {}, ("415", "auto")),  # 12 pt — 글자가 더 높다
        ("", {"pitch": 18.0}, ("360", "exact")),  # 문서 눈금 한 칸
        ("", {"pitch": 18.0, "size": 11.0}, ("720", "exact")),  # 한 칸을 넘으면 두 칸
    ],
)
def test_a_line_is_as_high_as_word_makes_it(spacing: str, options: dict[str, float], expected: tuple[str, str]) -> None:
    element = parse_xml(f"<w:spacing {f.NAMESPACES} {spacing}/>".encode(), WordLimits())
    made = write_line(element, **{"size": 10.0, "factor": find_factor("맑은 고딕"), "pitch": 0.0, **options})

    assert (made[x.w("line")], made[x.w("lineRule")]) == expected


def test_the_highest_font_of_the_text_sets_the_line() -> None:
    assert [find_factor(name) for name in ("Malgun Gothic", "바탕", "모르는 글꼴", "Unknown", "Arial")] == [1.73, 1.3, 1.3, 1.17, 1.15]
    assert [measure_factor([(text, "Arial", "맑은 고딕")]) for text in ("SOP", "절차", "SOP 절차", "")] == [1.15, 1.73, 1.73, 1.15]


def test_small_text_does_not_stand_in_lines_made_for_large_text() -> None:
    """문단에 적는 크기가 줄의 바닥이다 — 글이 모두 더 작으면 그 크기로, 물려받는 글이 하나라도 있으면 바탕 크기로. 빈 문단은 문단 기호의 크기다."""
    small = '<w:sz w:val="16"/>'
    empty = f"<w:p><w:pPr><w:rPr>{small}</w:rPr></w:pPr></w:p>"
    root = view_root(para(f.run("작은 글", small)) + para(f.run("작은", small), "과 바탕") + empty, styles=DEFAULTS)

    assert [read_values(paragraph, x.W_PPR)["sz"]["val"] for paragraph in root.iter(x.W_P)] == ["16", "20", "16"]


def test_a_document_grid_holds_the_lines_of_the_body_but_not_of_tables() -> None:
    body = f.p("본문") + para("끈 글", ppr='<w:snapToGrid w:val="0"/>') + table(1, row("칸")) + para("끝", ppr='<w:sectPr><w:docGrid w:type="lines" w:linePitch="360"/></w:sectPr>')
    root = view_root(body, styles=DEFAULTS.replace("바탕", "맑은 고딕").replace('w:line="259"', 'w:line="240"'))

    assert {text: read_props(root, text)["spacing"]["lineRule"] for text in ("본문", "끈 글", "칸", "끝")} == {"본문": "exact", "끈 글": "auto", "칸": "auto", "끝": "exact"}


# --- 탭 ---


def read_stops(body: str, **options: Any) -> list[str]:
    """탭마다의 글자 스타일."""
    root = view_root(body, **options)
    return [read_values(run, x.W_RPR)["rStyle"]["val"] for run in root.iter(x.W_R) if run.find(x.W_TAB) is not None]


def test_the_tab_stops_travel_in_the_name_of_the_character_style() -> None:
    """그리개는 탭을 빈칸 하나로 그린다 — 자리를 이름에 적어 보내면 화면이 벌린다."""
    tab = "<w:r><w:tab/></w:r>"
    stops = '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9000"/><w:tab w:val="left" w:pos="1200"/><w:tab w:val="bar" w:pos="50"/></w:tabs>'
    styles = style("paragraph", "Toc", f"<w:pPr>{stops}</w:pPr>")
    cleared = '<w:pStyle w:val="Toc"/><w:tabs><w:tab w:val="clear" w:pos="1200"/><w:tab w:val="center" w:pos="4500"/></w:tabs>'

    assert read_stops(para("목차", tab, "3", ppr='<w:pStyle w:val="Toc"/>') + para("바꾼 것", tab, ppr=cleared), styles=styles) == [f"{TAB_STYLE}-720-1200ln-9000rd", f"{TAB_STYLE}-720-4500cn-9000rd"]
    assert read_stops(para("1.", tab, "내어쓴 글", ppr='<w:ind w:left="800" w:hanging="400"/>'), settings='<w:defaultTabStop w:val="800"/>') == [f"{TAB_STYLE}-800-800ln"]


def test_a_tab_set_to_the_margins_finds_the_middle_and_the_end_of_the_line() -> None:
    positional = '<w:r><w:ptab w:relativeTo="margin" w:alignment="center" w:leader="none"/></w:r>'
    section = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:left="1440" w:right="1440"/></w:sectPr>'

    assert read_stops(para("가운데", positional, "글", ppr=section)) == [f"{TAB_STYLE}-720-4513cn-9026rn"]


def test_one_style_is_not_read_again_for_every_cell() -> None:
    """요소 수만 개짜리 표 스타일과 행 수만 개를 묶은 칸 — 칸마다 스타일이나 묶음을 다시 훑으면 몇 분이 걸린다."""
    junk = "".join(f'<w:x{number} w:val="{number}"/>' for number in range(30_000))
    styles = style("table", "Heavy", f"<w:pPr>{junk}</w:pPr><w:tblPr><w:tblBorders>{junk}{LINES}</w:tblBorders></w:tblPr>")
    rows = [row(cell("묶음" if number == 0 else "", vm="r" if number == 0 else "c"), f"{number * 7}") for number in range(12_000)]
    data = build(grid('<w:tblStyle w:val="Heavy"/>', *rows), styles=styles)
    started = time.perf_counter()

    build_view_copy(data)

    assert time.perf_counter() - started < 20


def test_two_hundred_pages_of_styled_tables_are_quick() -> None:
    parts = "".join(f'<w:tblStylePr w:type="{part}"><w:rPr><w:b/></w:rPr><w:tcPr><w:shd w:val="clear" w:fill="EEEEEE"/></w:tcPr></w:tblStylePr>' for part in ("firstRow", "band1Horz", "firstCol"))
    styles = DEFAULTS + style("table", "Grid", f"<w:tblPr><w:tblBorders>{LINES}</w:tblBorders></w:tblPr>{parts}")
    pages = [grid('<w:tblStyle w:val="Grid"/><w:tblLook w:val="04A0"/>', *(row(f"항목 {page * line}", f"{page + line}번째 값을 적는다.", f"{line * 7 % 13}") for line in range(40)), widths=(1000, 3000, 1000)) for page in range(200)]
    data = build(f.p("사이").join(pages), styles=styles)
    started = time.perf_counter()

    build_view_copy(data)

    assert time.perf_counter() - started < 20  # 기한은 60초다
