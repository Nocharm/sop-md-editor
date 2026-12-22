"""블록 → Word 문단(DraftSource.marks) — 블록마다 하나씩 있고, 그 문단의 글이 정말 그 블록의 글인지. 원래 Word를 옆에 볼 때 이 번호로 따라간다."""

import dataclasses
import re
import unicodedata
from collections.abc import Iterator, Sequence
from typing import Any

import pytest

from app.dialect import build_doc_tree, parse_document
from app.dialect.positions import read_visible_text
from app.word.draft import DraftSource, ImportDraft
from app.word.languages import LAYOUTS
from app.word.reader import read_word
from app.word.text import EMPTY_TITLE, iter_paragraphs, read_node_text, read_number_label
from app.word.types import ImageRef, NoteRef, Paragraph
from tests.word import docx_factory as f
from tests.word.converting import convert, convert_body
from tests.word.random_docs import build_random_doc
from tests.word.shapes import CLAUSE, MEDIA, STYLES, build_shapes, cell, flow_shapes, lists, order_nums, para, row, table

PLACE_MARKS = ("〔그림을 넣으세요〕", "〔Insert the picture here〕", EMPTY_TITLE)  # 글이 없는 자리 — 문단의 글과 견줄 것이 없다


def list_paragraphs(data: bytes) -> dict[int, Paragraph]:
    """읽기 층의 번호 → 문단(글상자 · 도형 안까지)."""
    return {paragraph.index: paragraph for paragraph in iter_paragraphs(read_word(data).body)}


def iter_blocks(source: str) -> Iterator[tuple[str, str, list[str], str]]:
    """원문의 블록 — (표지, 종류, 보이는 글줄들, 그림 id)."""

    def walk(blocks: Sequence[dict[str, Any]]) -> Iterator[tuple[str, str, list[str], str]]:
        for block in blocks:
            if block["t"] == "list":
                for item in block["items"]:
                    yield from walk(item["blocks"])
            elif "blocks" in block:
                yield from walk(block["blocks"])
            elif block["t"] == "table":
                yield block["id"], "table", [read_visible_text({"t": "para", "c": found["c"]}) for line in block["rows"] for found in line["cells"]], ""
            else:
                yield block["id"], block["t"], read_visible_text(block).split("\n"), block.get("asset", "")

    yield from walk(build_doc_tree(parse_document(source))["blocks"])


def list_words(text: str) -> set[str]:
    """낱말들 — 옮기며 부호와 번호의 꼴이 바뀌므로("1." → "1") 글자와 수만 본다."""
    return {word for word in re.split(r"[\W_]+", unicodedata.normalize("NFKC", text)) if word}


def find_wrong_marks(data: bytes, draft: ImportDraft) -> list[str]:
    """표지가 빠졌거나 딴 문단을 가리키는 블록 — 문단의 낱말 절반이 블록에 있거나(번호 칸 + 제목 칸 · 표), 블록의 낱말 절반이 문단에 있어야 한다(한 문단의 여러 줄 · 두 언어)."""
    paragraphs, tree = list_paragraphs(data), read_word(data)
    hashes = {image.part: image.sha256 for image in tree.images}
    notes = {(note.kind, note.note_id): " ".join(map(read_node_text, note.nodes)) for note in tree.notes}  # 각주의 글은 가리킨 자리에 끼워 넣는다
    wrong: list[str] = []
    for source in draft.sources:
        marks = dict(source.marks)
        blocks = list(iter_blocks(source.text))
        if [block_id for block_id, *_ in blocks] != [block_id for block_id, _ in source.marks]:
            wrong.append(f"{source.lang}: marks do not follow the blocks")
            continue
        for block_id, kind, lines, asset in blocks:
            paragraph = paragraphs[marks[block_id]]
            if kind == "figure":
                shown = {f"a-{hashes[item.part][:8]}" for item in paragraph.runs if isinstance(item, ImageRef) and item.part}
                is_right = asset in shown or not shown  # 도형 묶음 속 사진은 도형의 글을 가리킨다
            else:
                noted = [notes.get((item.kind, item.note_id), "") for item in paragraph.runs if isinstance(item, NoteRef)]
                own, shown_words = list_words(" ".join([read_node_text(paragraph), *noted])), list_words(" ".join(lines))
                is_right = not own or 2 * len(own & shown_words) >= min(len(own), len(shown_words)) or any(place in lines for place in PLACE_MARKS)
            if not is_right:
                wrong.append(f"{source.lang} {block_id} {kind} {lines[:3]} <- {read_node_text(paragraph)!r}")
    return wrong


@pytest.mark.parametrize("group", range(4))
def test_every_block_points_at_the_paragraph_its_text_came_from(group: int) -> None:
    for seed in range(group * 50, (group + 1) * 50):
        data = build_random_doc(seed).data

        assert find_wrong_marks(data, convert(data)) == [], seed


@pytest.mark.parametrize("layout", [None, *LAYOUTS])
def test_the_seven_shapes_point_back_in_every_layout(layout: str | None) -> None:
    for name, data in build_shapes().items():
        assert find_wrong_marks(data, convert(data, layout=layout)) == [], name


def test_the_check_above_sees_a_mark_that_moved_by_one() -> None:
    data = build_shapes()["SHAPE_2_auto_number_interleaved.docx"]
    draft = convert(data)
    moved = [dataclasses.replace(source, marks=tuple((block_id, number + 1) for block_id, number in source.marks[:-1]) + source.marks[-1:]) for source in draft.sources]

    assert len(find_wrong_marks(data, dataclasses.replace(draft, sources=tuple(moved)))) > 20


def test_a_source_cannot_be_made_without_its_marks() -> None:
    with pytest.raises(TypeError):
        DraftSource("ko", "글\n")  # type: ignore[call-arg]


# --- 여러 문단이 한 블록이 되거나, 한 문단이 여러 블록이 되는 꼴 ---


def read_marks(body: str, lang: str = "ko", **options: Any) -> list[tuple[str, str]]:
    """(블록의 첫 글줄, 그 블록이 가리키는 문단의 글) — 자동 번호까지."""
    draft = convert_body(body, **options)
    (source,) = [source for source in draft.sources if source.lang == lang]
    paragraphs = list_paragraphs(f.build_docx(body, styles=STYLES, numbering=order_nums(lists()), media=MEDIA))
    marks = dict(source.marks)
    return [(lines[0], f"{read_number_label(paragraph)} {read_node_text(paragraph)}".strip()) for block_id, _, lines, _ in iter_blocks(source.text) for paragraph in [paragraphs[marks[block_id]]]]


def test_a_number_cell_and_its_title_cell_become_one_heading_at_the_title() -> None:
    body = f.make_band_table("1", "목적") + f.make_band_table("2", "절차") + table(2, row("2.1", "준비한다."), row("2.2", cell(f.p("닫는다.") + f.p("적는다."))))

    assert read_marks(body) == [("1 목적", "목적"), ("2 절차", "절차"), ("2.1 준비한다.", "준비한다."), ("2.2 닫는다.", "닫는다."), ("적는다.", "적는다.")]


def test_a_table_points_at_its_first_text_and_a_table_inside_it_at_its_own() -> None:
    inner = table(2, row("탱크", "용량"), row("A", "300 L"))
    body = table(3, row("", "내용", "기준"), row("가", cell(f.p("값을 읽는다.") + inner), "없음"))

    assert read_marks(body) == [("", "내용"), ("탱크", "탱크")]


def test_the_lines_of_one_paragraph_point_at_the_same_paragraph() -> None:
    body = para("첫 줄", "<w:r><w:br/></w:r>", "둘째 줄") + f.numbered("목적", CLAUSE)

    assert read_marks(body) == [("첫 줄", "첫 줄 둘째 줄"), ("둘째 줄", "첫 줄 둘째 줄"), ("1 목적", "1. 목적")]


def test_a_text_box_and_a_flowchart_point_inside_the_box_not_at_the_text_around_it() -> None:
    body = para("바깥 글", f.make_textbox_run(f.p("상자 글"))) + para("흐름은 아래와 같다.", f.make_canvas_run(flow_shapes(True, glued=True)))

    assert read_marks(body) == [("바깥 글", "바깥 글 상자 글"), ("상자 글", "상자 글"), ("흐름은 아래와 같다.", read_marks(body)[2][1]), ("시작", "시작")]


def test_a_picture_points_at_the_paragraph_that_holds_it_and_not_at_its_caption() -> None:
    body = f.p("앞 글") + para(f.make_drawing_run("photo1.png")) + f.p("그림 1. 밸브")

    assert read_marks(body) == [("앞 글", "앞 글"), ("그림 1. 밸브", "")]


def test_the_two_languages_of_a_pair_point_at_their_own_paragraphs_and_a_shared_block_at_one() -> None:
    lines = [("1 목적", "1 Purpose"), ("밸브를 닫는다.", "Close the valve."), ("압력을 기록한다.", "Record the pressure."), ("장갑을 낀다.", "Wear the gloves.")]
    body = "".join(f.p(ko) + f.p(en) for ko, en in lines) + para(f.make_drawing_run("photo1.png"))

    draft = convert_body(body)

    marks = {source.lang: dict(source.marks) for source in draft.sources}
    assert draft.layout == "interleaved"
    assert list(marks["ko"].values()) == [1, 3, 5, 7, 9]
    assert list(marks["en"].values()) == [2, 4, 6, 8, 9]
    assert marks["ko"].keys() == marks["en"].keys()


def test_both_halves_of_a_line_in_two_languages_point_at_that_line() -> None:
    body = "".join(f.p(text) for text in ("밸브를 닫는다. Close the valve.", "압력을 기록한다. Record the pressure.", "장갑을 낀다. Wear the gloves.", "창을 연다. Open the window."))

    draft = convert_body(body)

    assert [[number for _, number in source.marks] for source in draft.sources] == [[1, 2, 3, 4]] * 2


def test_the_rows_of_a_two_language_table_point_at_their_own_cells() -> None:
    draft = convert(build_shapes()["SHAPE_3_ko_en_two_columns.docx"])

    marks = {source.lang: [number for _, number in source.marks] for source in draft.sources}
    paired = [(ko, en) for ko, en in zip(marks["ko"], marks["en"], strict=True) if ko != en]
    assert len(paired) > 5 and all(en > ko for ko, en in paired)  # 영문 칸은 국문 칸 다음이다
    assert marks["ko"][-1] == marks["en"][-1]  # 끝의 용어 표는 두 언어가 함께 쓴다


def test_a_table_without_a_single_paragraph_has_no_mark_and_breaks_nothing() -> None:
    draft = convert_body("<w:tbl><w:tr><w:tc/><w:tc/></w:tr></w:tbl>" + f.p("뒤 글"))

    (source,) = draft.sources
    assert [number for _, number in source.marks] == [1]
