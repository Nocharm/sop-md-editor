"""보기용 사본 표본(view_samples.json) — 서버가 만든 사본과, 그 사본을 그렸을 때 문단마다 있어야 하는 글. 화면이 진짜 그리개(docx-preview)로 그려 빠진 글이 없는지 frontend 시험도 이 파일로
본다(src/lib/original-render.test.ts). 사본의 꼴을 바꾸면 다시 뽑는다(backend/에서): .venv/bin/python -m tests.word.view_samples"""

import base64
import json
import pathlib
import zipfile
from dataclasses import replace
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from app.word.reader import read_word
from app.word.text import iter_paragraphs, map_symbols, read_raw
from app.word.types import ImageRef, Inline, NoteRef, Paragraph, Run, UnknownGraphic, WordTree
from app.word.view_copy import build_view_copy
from tests.word import docx_factory as f
from tests.word.shapes import CLAUSE, EMF, MEDIA, PAREN, STYLES, build_shapes, cell, flow_shapes, lists, order_nums, para, row, sub, sup, table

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


def list_expected(tree: WordTree) -> list[tuple[Paragraph, str]]:
    """문단마다 그려져야 하는 글(빈칸은 뺀다) — 읽기 층이 본 글 앞에 자동 번호, 각주 자리에 가리킨 차례의 번호, Symbol 글꼴의 글자는 유니코드로(뜻을 모르는 것은 그 글자 그대로)."""
    seen = {"footnote": 0, "endnote": 0}

    def show(item: Inline) -> Inline:
        if isinstance(item, NoteRef):
            seen[item.kind] += 1
            return Run(str(seen[item.kind]) if item.kind == "footnote" else "i" * seen[item.kind])  # 시험에 미주는 셋까지
        if isinstance(item, Run) and item.font == "symbol" and not item.hidden:
            pairs = [(char, map_symbols(char, item.font)) for char in item.text]
            return replace(item, text="".join(char if unknown else shown for char, (shown, unknown) in pairs))
        return item

    out = []
    for paragraph in sorted(iter_paragraphs(tree.body), key=lambda paragraph: paragraph.index):
        label = paragraph.number.label if paragraph.number is not None else ""
        shown = replace(paragraph, runs=tuple(show(item) for item in paragraph.runs))
        out.append((paragraph, "".join(f"{label}{read_raw(shown)}".split())))
    return out


def count_pictures(paragraph: Paragraph) -> int:
    return sum(isinstance(item, ImageRef) or item == UnknownGraphic("image_missing") for item in paragraph.runs)


def build_sample(name: str, data: bytes) -> dict[str, Any]:
    tree = read_word(data)
    around = [node for nodes in (*tree.headers, *tree.footers, *(note.nodes for note in tree.notes)) for node in nodes]
    return {
        "name": name, "docx": base64.b64encode(build_view_copy(data)).decode("ascii"),
        "paragraphs": [{"mark": paragraph.index, "text": text, "pictures": count_pictures(paragraph)} for paragraph, text in list_expected(tree)],
        "around": [text for paragraph in iter_paragraphs(around) if (text := "".join(read_raw(paragraph).split()))],  # 머리말 · 꼬리말 · 각주
    }


def build_samples() -> list[dict[str, Any]]:
    """마지막 하나는 사본이 아니라 받은 그대로다 — 서버의 거름이 없어도 화면이 혼자 막는지 본다."""
    documents = {"everything": build_everything(), "hostile": build_hostile(), **{name.removesuffix(".docx"): data for name, data in build_shapes().items()}}
    raw = {"name": "raw", "docx": base64.b64encode(build_hostile(has_chunk=True)).decode("ascii"), "paragraphs": [], "around": []}
    return [*(build_sample(name, data) for name, data in documents.items()), raw]


def unpack_sample(sample: dict[str, Any]) -> dict[str, Any]:
    """견줄 꼴 — 압축한 바이트는 zlib 판마다 달라 푼 내용으로 견준다."""
    with zipfile.ZipFile(BytesIO(base64.b64decode(sample["docx"]))) as archive:
        return {**sample, "docx": {name: archive.read(name) for name in archive.namelist()}}


def main() -> None:
    lines = ",\n".join(json.dumps(sample, ensure_ascii=False) for sample in build_samples())  # 표본마다 한 줄
    SAMPLES_PATH.write_text(f"[\n{lines}\n]\n", encoding="utf-8")


if __name__ == "__main__":
    main()
