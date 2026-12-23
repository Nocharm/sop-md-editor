"""합성 SOP의 출력물 PDF — 합성 Word를 읽어 그 글 · 표 · 쪽 차례 그대로 Typst로 조판한다. Word가 없는 자리의 대역이다: 진짜 출력물은 작성자가 Word에서 PDF로 저장한다.

글을 두 벌 두지 않는다 — Word 표본(make_import_samples.py)을 고치면 종이도 따라간다. 쪽은 Word가 나눴다고 적은 자리(w:lastRenderedPageBreak)와 구역의 끝에서만 넘긴다. 모르는 모양은
없는 것으로 치니, 표본에 새 모양을 더하면 여기도 본다.
"""

import json
import shutil
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import Element

from app.child_process import open_work_folder
from app.pdf.typst_process import compile_pdf
from app.word import ooxml as x
from app.word.numbering import read_list_layout
from app.word.reader import Leaf, ParagraphTrace, WordSources, read_sources
from app.word.types import ImageFile, ImageRef, WordLimits

FORM = Path(__file__).with_suffix(".typ")
HEAD_FILL = "D9D9D9"  # 표 스타일이 첫 행에 주는 회색(make_import_samples.LOOK_STYLES) — 여기서는 스타일을 풀지 않고 tblLook의 firstRow만 본다
BODY_SIZE = 10.0  # pt — 문서 기본값
_TWIP = 1 / 20  # pt
_EMU_MM = 1 / 36_000

Block = dict[str, Any]  # 조판이 읽는 자료 한 덩이 — {"t": "para" | "table", …}, 꼴은 import_sample_print.typ가 안다


def build_print(data: bytes, *, title: str, drawings: Mapping[str, bytes]) -> bytes:
    """docx 바이트 → PDF 바이트. drawings는 Typst가 모르는 그림(EMF)의 이름 → 같은 그림의 SVG."""
    word = read_sources(data, WordLimits())
    with open_work_folder("sample-print-") as folder:
        root = Path(folder)
        layout = _Layout(word, {image.part: _write_picture(root, image, drawings) for image in word.tree.images})
        margins = {part.name.rpartition("/")[2].rstrip("0123456789.xml"): layout.list_blocks(part.root) for part in word.margins}
        body = word.document.root.find(x.W_BODY)
        assert body is not None  # noqa: S101 -- read_sources가 이미 봤다
        doc = {"title": title, "pages": _split_pages(layout.list_blocks(body)), "header": margins.get("header", []), "footer": margins.get("footer", [])}
        (root / "doc.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        shutil.copyfile(FORM, root / FORM.name)
        return compile_pdf(root, FORM.name)


def _write_picture(root: Path, image: ImageFile, drawings: Mapping[str, bytes]) -> str:
    name = image.part.rpartition("/")[2]
    if name in drawings:
        name, content = f"{name}.svg", drawings[name]
    else:
        content = image.data
    (root / name).write_bytes(content)
    return name


@dataclass(frozen=True)
class _Layout:
    word: WordSources
    pictures: Mapping[str, str]  # zip 안 경로 → 작업 폴더의 파일 이름

    def list_blocks(self, parent: Element) -> list[Block]:
        traces = {id(trace.element): trace for trace in self.word.paragraphs}
        return [
            self._read_paragraph(item, traces[id(item)]) if item.tag == x.W_P else self._read_table(item) for item, _path in x.iter_tagged(parent, "", x.BLOCK_TAGS)
        ]

    def _read_paragraph(self, element: Element, trace: ParagraphTrace) -> Block:
        number = trace.paragraph.number if trace.paragraph is not None else None
        indent = read_list_layout(element, self.word.styles, self.word.numbering).indent if number is not None else {}
        align = element.find(f"{x.W_PPR}/{x.w('jc')}")
        runs = [run for leaf in trace.leaves if (run := self._read_leaf(leaf)) is not None]
        return {
            "t": "para", "label": number.label if number is not None else "", "runs": runs, "align": align.get(x.W_VAL) if align is not None else "left",
            "left": x.parse_int(indent.get(x.w("left"))) * _TWIP, "hanging": x.parse_int(indent.get(x.w("hanging"))) * _TWIP,
            "starts_page": any(leaf.element.tag == x.W_LAST_PAGE_BREAK for leaf in trace.leaves), "ends_page": element.find(f"{x.W_PPR}/{x.W_SECT_PR}") is not None,
        }  # fmt: skip

    def _read_leaf(self, leaf: Leaf) -> Block | None:
        pictures = [item for item in leaf.items if isinstance(item, ImageRef) and item.part is not None]
        if pictures:
            return {"image": self.pictures[pictures[0].part or ""], "width": (pictures[0].cx or 0) * _EMU_MM}
        if leaf.element.tag != x.W_T:
            return None
        size = leaf.run.find(f"{x.W_RPR}/{x.w('sz')}") if leaf.run is not None else None
        return {"text": leaf.element.text or "", "bold": leaf.fmt.bold, "field": leaf.page_field, "size": x.read_int(size, round(BODY_SIZE * 2)) / 2}

    def _read_table(self, table: Element) -> Block:
        look = table.find(f"{x.W_TBL_PR}/{x.w('tblLook')}")
        has_head = look is not None and look.get(x.w("firstRow")) == "1"
        rows = [[self._read_cell(cell, is_head=has_head and index == 0) for cell in row.findall(x.W_TC)] for index, row in enumerate(table.findall(x.W_TR))]
        return {
            "t": "table", "columns": [x.parse_int(column.get(x.W_W)) * _TWIP for column in table.findall(f"{x.W_TBL_GRID}/{x.W_GRID_COL}")],
            "is_bordered": table.find(f"{x.W_TBL_PR}/{x.W_TBL_STYLE}") is not None, "rows": _open_merged(rows),
        }  # fmt: skip

    def _read_cell(self, cell: Element, *, is_head: bool) -> Block:
        props = cell.find(x.W_TC_PR)
        span, merge, shade = (props.find(tag) if props is not None else None for tag in (x.W_GRID_SPAN, x.W_V_MERGE, x.w("shd")))
        return {
            "span": x.read_int(span, 1), "goes_on": merge is not None and merge.get(x.W_VAL) != "restart", "goes_down": False,
            "fill": shade.get(x.w("fill")) if shade is not None else HEAD_FILL if is_head else None, "is_head": is_head, "blocks": self.list_blocks(cell),
        }  # fmt: skip


def _open_merged(rows: Sequence[list[Block]]) -> list[list[Block]]:
    """세로로 묶인 칸 — 이어지는 칸과의 사이에 선을 긋지 않는다. Typst의 rowspan으로 묶으면 그 글이 다음 칸들 뒤에 찍혀 Word와 글의 차례가 달라진다."""
    above: dict[int, Block] = {}  # 격자 열 → 바로 윗줄의 칸
    for row in rows:
        column, here = 0, {}
        for cell in row:
            if cell["goes_on"] and column in above:
                above[column]["goes_down"] = True
            here[column] = cell
            column += cell["span"]
        above = here
    return list(rows)


def _split_pages(blocks: Iterable[Block]) -> list[list[Block]]:
    """쪽마다의 덩이 — 새 쪽에서 시작하는 행이 있으면 표를 그 행 앞에서 가른다."""
    pages: list[list[Block]] = [[]]
    for block in blocks:
        parts: list[Block] = [block]
        if block["t"] == "table":
            cuts = [0, *(index for index, row in enumerate(block["rows"]) if _starts_page(row)), len(block["rows"])]
            parts = [{**block, "rows": block["rows"][start:end]} for start, end in zip(cuts, cuts[1:], strict=False)]
        for index, part in enumerate(parts):
            if index or part.get("starts_page"):
                pages.append([])
            if part["t"] != "table" or part["rows"]:
                pages[-1].append(part)
        if block.get("ends_page"):
            pages.append([])
    return pages


def _starts_page(row: Sequence[Block]) -> bool:
    return any(block.get("starts_page") for cell in row for block in cell["blocks"])
