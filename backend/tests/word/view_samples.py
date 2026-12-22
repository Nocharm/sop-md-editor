"""보기용 사본 표본(view_samples.json) — 서버가 만든 사본과, 그 사본을 그렸을 때 문단마다 있어야 하는 글. 화면이 진짜 그리개(docx-preview)로 그려 빠진 글이 없는지 frontend 시험도 이 파일로
본다(src/lib/original-render.test.ts). 사본의 꼴을 바꾸면 다시 뽑는다(backend/에서): .venv/bin/python -m tests.word.view_samples"""

import base64
import json
import pathlib
import zipfile
from dataclasses import replace
from io import BytesIO
from typing import Any

from app.word.reader import read_word
from app.word.text import iter_paragraphs, map_symbols, read_raw
from app.word.types import ImageRef, Paragraph, Run, UnknownGraphic
from app.word.view_copy import build_view_copy
from tests.word import docx_factory as f
from tests.word.shapes import CLAUSE, EMF, MEDIA, PAREN, STYLES, build_shapes, cell, flow_shapes, lists, order_nums, para, row, sub, sup, table

SAMPLES_PATH = pathlib.Path(__file__).with_suffix(".json")
REGENERATE = "if the change is meant, run .venv/bin/python -m tests.word.view_samples in backend/ and check the frontend test that reads the same file"
TRACKER = "http://tracker.example/pixel.png"  # 어디에도 불러와지면 안 되는 바깥 주소
# 색 · 글꼴 이름은 그리개가 CSS 글에 그대로 끼워 넣는다 — 규칙을 닫고 딴 규칙을 여는 값
HOSTILE_STYLES = (
    f'<w:style w:type="paragraph" w:styleId="Bad1"><w:name w:val="Bad1"/><w:rPr><w:color w:val="f00;background-image:url({TRACKER})"/></w:rPr></w:style>'
    f'<w:style w:type="paragraph" w:styleId="Bad2"><w:name w:val="Bad2"/><w:rPr><w:color w:val="f00}} @import url({TRACKER}); :host{{display:none"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Bad3"><w:name w:val="Bad3"/><w:rPr><w:color w:val="f00}} * {{position:fixed;inset:0;z-index:9"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Good"><w:name w:val="Good"/><w:rPr><w:color w:val="1f497d"/></w:rPr></w:style>'
)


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
        para("범위 5", "<w:r><w:noBreakHyphen/></w:r>", "10", reference, ", 쪽 ", page_field, ", 분수 ", fraction),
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
    return f.build_docx(body, styles=STYLES, numbering=order_nums(lists()), media=media, footnotes=[f.p("각주의 글")], headers=[f.p("머리말의 글")], footers=[f.p("꼬리말의 글")])


def build_hostile() -> bytes:
    """스타일의 값으로 화면의 CSS에 끼어들려는 문서."""
    return f.build_docx("".join(f.p(f"{style} 글", style) for style in ("Bad1", "Bad2", "Bad3", "Good")), styles=HOSTILE_STYLES)


def read_expected(paragraph: Paragraph) -> str:
    """그 문단에 그려져야 하는 글 — 읽기 층이 본 글 앞에 자동 번호, Symbol 글꼴의 글자는 유니코드로(뜻을 모르는 것은 그 글자 그대로). 빈칸은 뺀다."""

    def show(run: Run) -> str:
        pairs = [(char, map_symbols(char, run.font)) for char in run.text]
        return "".join(char if unknown else shown for char, (shown, unknown) in pairs)

    runs = tuple(replace(run, text=show(run)) if isinstance(run, Run) and run.font == "symbol" else run for run in paragraph.runs)
    label = paragraph.number.label if paragraph.number is not None else ""
    return "".join(f"{label}{read_raw(replace(paragraph, runs=runs))}".split())


def count_pictures(paragraph: Paragraph) -> int:
    return sum(isinstance(item, ImageRef) or item == UnknownGraphic("image_missing") for item in paragraph.runs)


def build_sample(name: str, data: bytes) -> dict[str, Any]:
    tree = read_word(data)
    paragraphs = sorted(iter_paragraphs(tree.body), key=lambda paragraph: paragraph.index)
    around = [node for nodes in (*tree.headers, *tree.footers, *(note.nodes for note in tree.notes)) for node in nodes]
    return {
        "name": name, "docx": base64.b64encode(build_view_copy(data)).decode("ascii"),
        "paragraphs": [{"mark": paragraph.index, "text": read_expected(paragraph), "pictures": count_pictures(paragraph)} for paragraph in paragraphs],
        "around": [text for paragraph in iter_paragraphs(around) if (text := read_expected(paragraph))],  # 머리말 · 꼬리말 · 각주
    }


def build_samples() -> list[dict[str, Any]]:
    documents = {"everything": build_everything(), "hostile": build_hostile(), **{name.removesuffix(".docx"): data for name, data in build_shapes().items()}}
    return [build_sample(name, data) for name, data in documents.items()]


def unpack_sample(sample: dict[str, Any]) -> dict[str, Any]:
    """견줄 꼴 — 압축한 바이트는 zlib 판마다 달라 푼 내용으로 견준다."""
    with zipfile.ZipFile(BytesIO(base64.b64decode(sample["docx"]))) as archive:
        return {**sample, "docx": {name: archive.read(name) for name in archive.namelist()}}


def main() -> None:
    lines = ",\n".join(json.dumps(sample, ensure_ascii=False) for sample in build_samples())  # 표본마다 한 줄
    SAMPLES_PATH.write_text(f"[\n{lines}\n]\n", encoding="utf-8")


if __name__ == "__main__":
    main()
