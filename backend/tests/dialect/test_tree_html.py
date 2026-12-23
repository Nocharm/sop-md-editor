"""Doc tree and preview HTML tests — tree shape (D6), escaping, icons, assets, tables."""

from app.dialect import IconView, build_doc_tree, iter_text_nodes, parse_document, render_html

SRC = (
    "## 원료 칭량 {#b-x7k2}\n"
    "\n"
    "칭량은 <script>alert(1)</script> a < b & c :icon[glove] :icon[mask] :icon[goggle] :icon[helmet] 착용 {#b-q81m}\n"
    "\n"
    "{#b-tab1}\n"
    "| 구분 | 값 || 비고 |\n"
    "|:---|---|---|---:|\n"
    "| a | x<br>y || c |\n"
    "| ^^ | y | z | d |\n"
    "\n"
    "![칭량 *사진*](asset:a-abcd1234) {#b-fig1}\n"
    "\n"
    "![없음](asset:a-zzzzzzzz) {#b-fig2}\n"
    "\n"
    "줄 끝<br>표 밖 {#b-p002}\n"
)

ICONS = {
    "glove": IconView("glove", "glove", "official", "장갑"),
    "mask": IconView("mask", "mask", "provisional", "마스크"),
    "goggle": IconView("goggle", "goggles", "merged", "보안경"),
}


def tree_of(src: str) -> dict:
    return build_doc_tree(parse_document(src), steps="clause")


def test_render_html() -> None:
    html = render_html(build_doc_tree(parse_document(SRC), steps="clause"), icons=ICONS, asset_ids={"a-abcd1234"})

    assert html.startswith('<div class="md-clause" data-depth="2"><span class="md-number">1.1</span><h2 data-line="0" data-block-id="b-x7k2">원료 칭량</h2></div><p data-depth="2" data-line="2"')
    assert 'data-line="2" data-block-id="b-q81m"' in html and "{#b-" not in html and "&lt;script&gt;" in html
    assert "<script>" not in html and "a &lt; b &amp; c" in html
    assert 'data-icon-key="goggles" data-icon-status="merged"' in html and 'class="md-icon-missing"' in html
    assert '<img class="md-icon" data-icon-key="glove" data-icon-status="official" alt="장갑">' in html
    assert 'data-icon-key="mask" data-icon-status="provisional"' in html
    assert '<span class="md-icon-missing" data-icon-key="helmet">:icon[helmet]</span>' in html
    assert 'colspan="2"' in html and 'rowspan="2"' in html and 'data-asset-id="a-abcd1234"' in html
    assert '<figure class="md-figure" data-depth="2" data-line="10" data-block-id="b-fig1"><img class="md-img" data-asset-id="a-abcd1234" alt="칭량 사진">' in html
    assert '<figcaption>칭량 <em>사진</em></figcaption>' in html
    assert '<span class="md-missing" data-asset-id="a-zzzzzzzz">없음</span>' in html
    assert '<table class="md-table" data-depth="2" data-line="5" data-block-id="b-tab1">' in html and '<tr data-line="7">' in html
    assert '<td rowspan="2" style="text-align:left">a</td><td colspan="2">x<br>y</td><td style="text-align:right">c</td>' in html
    assert '줄 끝<span class="md-raw">&lt;br&gt;</span>표 밖' in html


def test_render_html_lists_quotes_boxes_and_blocks() -> None:
    src = (
        "---\nlang: ko\n---\n"
        "3. 첫 단계\n\n   ::: why\n   까닭\n   :::\n"
        "\n> 인용 [링크](https://x.example/a?b=1&c=2) [상대](foo.html)\n"
        "\n***\n\n<div>날 HTML</div>\n\n```mermaid\nA-->B\n```\n\n```py\nx < 1\n```\n"
    )

    html = render_html(tree_of(src), icons={})

    assert html.startswith('<ol class="md-steps" data-depth="0" data-line="3"><li data-line="3"><span class="md-number">1</span><div class="md-step"><p data-line="3">첫 단계</p>')
    plain = render_html(build_doc_tree(parse_document(src), steps="plain"), icons={})
    assert plain.startswith('<ol data-depth="0" data-line="3" start="3"><li data-line="3"><p data-line="3">첫 단계</p>')
    assert '<div class="md-box md-box-why" data-line="5"><div class="md-box-label">Why</div><p data-line="6">까닭</p></div>' in html
    assert '<a href="https://x.example/a?b=1&amp;c=2" rel="noopener noreferrer" target="_blank">링크</a> 상대' in html
    assert '<blockquote data-depth="0" data-line="9">' in html and '<hr data-depth="0" data-line="11">' in html
    assert '<div class="md-raw" data-depth="0" data-line="13">&lt;div&gt;날 HTML&lt;/div&gt;</div>' in html
    assert '<pre class="md-flowchart" data-depth="0" data-line="15">A--&gt;B</pre>' in html
    assert '<pre class="md-code" data-depth="0" data-line="19">x &lt; 1</pre>' in html


def test_render_html_without_asset_ids_shows_every_asset() -> None:
    html = render_html(tree_of("![a](asset:a-abcd1234) 와 ![b](http://x/y.png)\n"), icons={})

    assert '<img class="md-img" data-asset-id="a-abcd1234" alt="a">' in html and '<span class="md-missing">b</span>' in html


def test_tree_shapes() -> None:
    src = (
        "---\nlang: ko\ntitle: 칭량\n---\n"
        "# 목적 {#b-h001}\n\n"
        "- **굵게** _기울임_ ~~지움~~ `코드` [링크](mailto:a@b.c) [x](javascript:alert(1)) [y](ftp://x)  \n  다음\n\n"
        "::: note\n참고 글\n:::\n"
    )

    tree = tree_of(src)

    assert tree["meta"] == {"lang": "ko", "title": "칭량"} and tree["lang"] == "ko"
    assert tree["blocks"][0] == {"t": "heading", "level": 1, "line": 4, "id": "b-h001", "c": [{"t": "text", "v": "목적"}], "number": "1", "depth": 1}
    lst = tree["blocks"][1]
    assert (lst["t"], lst["line"], lst["ordered"], lst["start"]) == ("list", 6, False, None)
    assert lst["items"][0]["blocks"][0]["c"] == [
        {"t": "strong", "c": [{"t": "text", "v": "굵게"}]}, {"t": "text", "v": " "},
        {"t": "em", "c": [{"t": "text", "v": "기울임"}]}, {"t": "text", "v": " "},
        {"t": "strike", "c": [{"t": "text", "v": "지움"}]}, {"t": "text", "v": " "},
        {"t": "code", "v": "코드"}, {"t": "text", "v": " "},
        {"t": "link", "href": "mailto:a@b.c", "c": [{"t": "text", "v": "링크"}]},
        {"t": "text", "v": " [x](javascript:alert(1)) "},
        {"t": "link", "href": None, "c": [{"t": "text", "v": "y"}]},
        {"t": "br"}, {"t": "text", "v": "다음"}]
    assert tree["blocks"][2] == {"t": "box", "line": 9, "kind": "note", "label": "참고",
                                 "blocks": [{"t": "para", "line": 10, "id": None, "c": [{"t": "text", "v": "참고 글"}]}], "depth": 1}


def test_tree_figure_and_inline_image() -> None:
    blocks = tree_of("![캡션](asset:a-abcd1234) {#b-fig1}\n\n글 ![a](http://x/y.png)\n\n![b](asset:bad)\n")["blocks"]

    assert blocks[0] == {"t": "figure", "line": 0, "id": "b-fig1", "asset": "a-abcd1234", "c": [{"t": "text", "v": "캡션"}], "depth": 0}
    assert blocks[1]["c"][1] == {"t": "img", "asset": None, "alt": "a"}
    assert blocks[2]["asset"] is None


def test_tree_code_blocks_and_raw() -> None:
    blocks = tree_of("```py title\nx = 1\n```\n\n    들여쓴 코드\n\n<div>x</div>\n\n---\n")["blocks"]

    assert blocks == [
        {"t": "code", "line": 0, "id": None, "lang": "py", "v": "x = 1", "depth": 0},
        {"t": "code", "line": 4, "id": None, "lang": "", "v": "들여쓴 코드", "depth": 0},
        {"t": "raw", "line": 6, "v": "<div>x</div>", "depth": 0},
        {"t": "hr", "line": 8, "depth": 0},
    ]


def test_iter_text_nodes() -> None:
    src = "---\ntitle: 칭량\n---\n# 목적\n\n| a |\n|---|\n| 칸 `코드` |\n\n::: warning\n조심\n:::\n"

    assert list(iter_text_nodes(tree_of(src))) == [
        ("칭량", 0), ("목적", 3), ("a", 5), ("칸 ", 7), ("코드", 7), ("Warning", 9), ("조심", 10)]


def test_a_step_keeps_its_number_outside_the_text_and_nests_without_a_depth() -> None:
    """The comment anchors count characters inside data-block-id — a number in there would move every one of them."""
    src = "### 순환 {#b-h001}\n\n1. 밸브를 연다. {#b-p001}\n\n   ::: why\n   압력을 낮춘다. {#b-p002}\n   :::\n\n   1. 천천히. {#b-p003}\n\n- # 점 속 제목\n"

    html = render_html(tree_of(src), icons={})

    assert html == (
        '<div class="md-clause" data-depth="3"><span class="md-number">1.1.1</span><h3 data-line="0" data-block-id="b-h001">순환</h3></div>'
        '<ol class="md-steps" data-depth="3" data-line="2"><li data-line="2"><span class="md-number">1.1.1.1</span><div class="md-step">'
        '<p data-line="2" data-block-id="b-p001">밸브를 연다.</p>'
        '<div class="md-box md-box-why" data-line="4"><div class="md-box-label">Why</div><p data-line="5" data-block-id="b-p002">압력을 낮춘다.</p></div>'
        '<ol class="md-steps" data-line="8"><li data-line="8"><span class="md-number">1.1.1.1.1</span><div class="md-step"><p data-line="8" data-block-id="b-p003">천천히.</p></div></li></ol>'
        '</div></li></ol>'
        '<ul data-depth="3" data-line="10"><li data-line="10"><h1 data-line="10">점 속 제목</h1></li></ul>'
    )


def test_a_paragraph_that_names_the_table_below_is_marked() -> None:
    blocks = tree_of("표 2. 조건\n\n| 가 |\n|---|\n| 1 |\n\n**Table 3** Limits\n\n글\n\n| 가 |\n|---|\n| 1 |\n")["blocks"]

    assert [block.get("table_title") for block in blocks] == [True, None, None, None, None]
