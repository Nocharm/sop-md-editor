"""Table widths in the PDF (S28) — a table fills the place it stands in, from its own indentation to the right edge, in the shares the preview draws; a word that is
longer than its cell is broken there and still reads as one word."""

import pytest

from app.dialect import iter_nodes
from app.pdf.build import build_pdf
from tests.images import make_png
from tests.pdf import FRONT, MM_PER_POINT, PAGE_MARGIN_MM, read_image_widths, read_line_starts, read_pdf_pages, read_pdf_text, read_pieces, tree_of

SIX = "# 가\n\n## 나\n\n### 다\n\n#### 라\n\n##### 마\n\n###### 바\n\n"
INSET_MM = 5 * MM_PER_POINT  # 표 칸의 안 여백
TEXT_WIDTH_MM = 210 - 2 * PAGE_MARGIN_MM


def print_pdf(source: str, kind: str = "SOP") -> bytes:
    return build_pdf([tree_of(FRONT + source)], kind=kind, draft=False, files={})


def find_starts(data: bytes, *texts: str) -> list[float]:
    starts = read_line_starts(data)
    return [next(x for piece, x in starts if piece.startswith(text)) for text in texts]


@pytest.mark.parametrize("kind", ["SOP", "WI"])
@pytest.mark.parametrize(("above", "indent"), [("", 0), ("# 가\n\n", 5), (SIX, 25)], ids=["top", "chapter", "sixth level"])
def test_a_table_reaches_from_its_indentation_to_the_right_edge(kind: str, above: str, indent: float) -> None:
    table = "| 첫칸 | 가운데칸 | 끝칸 |\n| ---- | --------- | ------- |\n| 1 | " + "세척액을 데운 뒤 펌프를 켠다. " * 12 + "| 3 |\n"

    data = print_pdf(f"{above}표 1. 조건\n\n{table}", kind)

    room = TEXT_WIDTH_MM - indent
    assert find_starts(data, "표 1.", "첫칸", "가운데칸", "끝칸") == pytest.approx([indent, *(indent + room * at + INSET_MM for at in (0, 0.2, 0.65))], abs=0.2)


def test_the_shares_of_the_pdf_are_those_of_the_preview() -> None:
    source = "| 구분 | 적용 범위 | 구역 | 제품 |\n|---|---|---|---|\n| 내용 | 합성 조제 탱크 | USP2 | 공통 |\n"
    [table] = iter_nodes(tree_of(source), "table")

    starts = find_starts(print_pdf(source), "구분", "적용 범위", "구역", "제품")

    assert table["is_auto"] and starts == pytest.approx([TEXT_WIDTH_MM * sum(table["shares"][:column]) / 100 + INSET_MM for column in range(4)], abs=0.2)


@pytest.mark.parametrize(
    ("wrap", "lost"),
    [("- 글\n\n  {}", 0), ("1. 글\n\n   {}", 0), ("> {}", 0), ("::: note\n{}\n:::", 6 * MM_PER_POINT)],  # 상자는 오른쪽에도 안 여백이 있다
    ids=["bullet", "step", "quote", "box"],
)
def test_a_table_inside_another_block_fills_that_block(wrap: str, lost: float) -> None:
    lead = {"-": "  ", "1": "   ", ">": "> "}.get(wrap[0], "")
    source = "### 다\n\n" + wrap.format(f"\n{lead}".join(["| 첫칸 | 둘째칸 |", "| ---- | ---- |", "| 1 | 2 |"])) + "\n"

    first, second = find_starts(print_pdf(source), "첫칸", "둘째칸")

    assert first > 10 and first - INSET_MM + 2 * (second - first) == pytest.approx(TEXT_WIDTH_MM - lost, abs=0.3)


def test_a_word_longer_than_its_cell_is_broken_inside_it() -> None:
    word, code = "DESOXYRIBONUCLEASE-ABCDEFGHIJKLMNOPQRSTUVWXYZ", "LONG_CODE_NAME_OF_THE_TANK"
    source = f"| 좁은칸 | 넓은칸 |\n| ---- | ---------------- |\n| 앞 **{word}** {code}끝 `{code}` | {word} |\n"

    data = print_pdf(source)

    edge = TEXT_WIDTH_MM * 0.2  # the border between the two columns
    pieces = [(text, (x * MM_PER_POINT) - PAGE_MARGIN_MM) for text, x, _ in read_pieces(data)[0]]
    [whole] = [x for text, x in pieces if text == word]
    letters = [(text, x) for text, x in pieces if len(text) == 1 and text.isascii() and x < edge]
    assert whole == pytest.approx(edge + INSET_MM, abs=0.2)  # it fits the other cell, so it stays in one piece there
    assert len(letters) > len(word + code) and max(x for _, x in letters) < edge - INSET_MM  # nothing is printed over the next cell
    text = read_pdf_text(data).replace("\n", "")
    assert text.count(word) == 2 and text.count(code) == 2 and "​" not in text  # broken lines still search and copy as the word


def test_a_picture_shrinks_to_its_cell() -> None:
    source = FRONT + "| 그림 | 뜻 |\n| ---- | ---------------- |\n| ![](asset:a-word0001) | 주의 |\n"

    data = build_pdf([tree_of(source)], kind="SOP", draft=False, files={"asset:a-word0001": ("png", make_png(4, 2))}, widths={"asset:a-word0001": 120.0})

    assert read_image_widths(data) == pytest.approx([TEXT_WIDTH_MM * 0.2 - 2 * INSET_MM], abs=0.1)


def test_a_row_longer_than_a_page_goes_on_with_the_head_repeated() -> None:
    source = "| 단계 | 할 일 |\n|---|---|\n| 1 | " + "세척액을 데운 뒤 펌프를 켠다. " * 300 + "<br>끝줄 |\n| 2 | 다음 줄 |\n"

    pages = read_pdf_pages(print_pdf(source))

    assert len(pages) > 1 and all("할 일" in page for page in pages) and "끝줄" in pages[-1] and "다음 줄" in pages[-1]
