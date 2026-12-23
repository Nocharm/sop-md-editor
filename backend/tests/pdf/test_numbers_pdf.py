"""Clause numbers and indentation in the PDF (S9 · S10 · S12) — where each line starts, what the bookmarks say, and that depth never costs a wide table its width."""

import io

import pytest
from pypdf import PdfReader

from app.dialect import build_doc_tree, parse_document
from app.pdf.build import build_pdf
from tests.images import make_png
from tests.pdf import FRONT, read_bookmarks, read_line_starts, read_pdf_pages, read_pdf_text, tree_of

SIX = "# 가\n\n## 나\n\n### 다\n\n#### 라\n\n##### 마\n\n###### 바\n\n"
CELL_INSET_MM = 1.8  # 표 칸의 안 여백(5pt)


def print_pdf(source: str, kind: str = "SOP") -> bytes:
    return build_pdf([tree_of(FRONT + source)], kind=kind, draft=False, files={})


def find_starts(data: bytes, *texts: str) -> list[float]:
    starts = read_line_starts(data)
    return [next(x for piece, x in starts if piece.startswith(text)) for text in texts]


def read_fonts(data: bytes, text: str) -> set[str]:
    found: set[str] = set()

    def visit(piece: str, _cm: object, _tm: object, font: dict[str, str] | None, _size: float) -> None:
        if text in piece and font is not None:
            found.add(font["/BaseFont"].split("-")[1])

    for page in PdfReader(io.BytesIO(data)).pages:
        page.extract_text(visitor_text=visit)
    return found


@pytest.mark.parametrize("kind", ["SOP", "WI"])
def test_every_level_starts_one_step_further_in(kind: str) -> None:
    source = "맨 앞의 글\n\n" + "".join(f"{'#' * depth} 제목{depth}\n\n내용{depth}\n\n" for depth in range(1, 7))

    data = print_pdf(source, kind)

    assert find_starts(data, "맨 앞의 글", *(".".join("1" * depth) for depth in range(1, 7))) == pytest.approx([0, 0, 0, 5, 10, 15, 20], abs=0.2)
    assert find_starts(data, *(f"내용{depth}" for depth in range(1, 7))) == pytest.approx([5, 5, 10, 15, 20, 25], abs=0.2)
    assert read_bookmarks(data) == [f"{'.'.join('1' * depth)} 제목{depth}" for depth in range(1, 7)]


@pytest.mark.parametrize("kind", ["SOP", "WI"])
def test_a_heading_without_a_number_starts_where_its_level_starts(kind: str) -> None:
    source = (
        "# 작업 지시 {#b-h001 .no-number}\n\n읽는다\n\n1. 먼저\n\n# 준비\n\n## 장갑\n\n### 주의 사항 {#b-h002 .no-number}\n\n본다\n\n"
        "#### 아래 제목\n\n#### 문장으로 쓴다. {#b-h003 .no-number}\n\n# 기록\n"
    )

    data = print_pdf(source, kind)

    assert find_starts(data, "작업 지시", "읽는다", "1.", "주의 사항", "본다", "아래 제목", "문장으로") == pytest.approx([0, 5, 5, 5, 10, 10, 10], abs=0.2)
    assert read_bookmarks(data) == ["작업 지시", "1 준비", "1.1 장갑", "주의 사항", "아래 제목", "문장으로 쓴다.", "2 기록"]
    assert read_fonts(data, "작업 지시") == read_fonts(data, "주의 사항") == {"Bold"} and read_fonts(data, "문장으로") == {"Regular"}


def test_steps_hang_and_the_steps_inside_start_from_the_number_above() -> None:
    long = "글이 길어서 두 줄로 넘어간다 " * 8
    source = f"### 다\n\n앞 문단\n\n1. 첫째 {long}\n\n   ::: why\n   까닭\n   :::\n\n   1. 안쪽 {long}\n\n   뒤의 글\n2. 둘째\n\n중간 글\n\n1. 셋째\n"

    starts = read_line_starts(print_pdf(source))

    numbers = {piece: x for piece, x in starts if piece.startswith("1.1.1")}
    assert numbers == {"1.1.1": 5.0, "1.1.1.1": 10.0, "1.1.1.1.1": 15.0, "1.1.1.2": 10.0, "1.1.1.3": 10.0}  # 안쪽은 바깥 글(20 mm 안팎)이 아니라 바깥 번호에서 한 걸음
    names = [piece[:2] for piece, _ in starts]
    first, inner = ({x for _, x in starts[names.index(name) : names.index(after)]} for name, after in (("첫째", "Wh"), ("안쪽", "뒤의")))
    assert first == {starts[names.index(name)][1] for name in ("뒤의", "둘째")} and len(inner) == 1 and inner != first  # 넘친 줄은 번호가 아니라 글에 맞춘다


def test_the_indent_stops_at_the_sixth_level() -> None:
    source = SIX + "1. 일곱째\n   1. 여덟째\n      1. 아홉째\n"

    assert find_starts(print_pdf(source), *(".".join("1" * depth) + end for depth, end in ((7, ""), (8, ""), (9, "")))) == pytest.approx([25, 25, 25], abs=0.2)


def read_baselines(data: bytes) -> dict[str, float]:
    """글줄 조각 → 첫 쪽에서의 밑줄 높이(pt)."""
    found: dict[str, float] = {}

    def visit(piece: str, cm: list[float], tm: list[float], _font: object, _size: float) -> None:
        if piece.strip():
            found[piece.strip()] = round(tm[4] * cm[1] + tm[5] * cm[3] + cm[5], 2)

    PdfReader(io.BytesIO(data)).pages[0].extract_text(visitor_text=visit)
    return found


def test_an_icon_does_not_push_the_text_below_its_number() -> None:
    source = FRONT + "# 절차\n\n1. :icon[mark] 표지를 건다\n2. 밸브를 연다\n3. 압력을 본다\n"

    lines = read_baselines(build_pdf([tree_of(source)], kind="SOP", draft=False, files={"icon:mark": ("png", make_png())}))

    assert lines["1.1"] == lines["표지를 건다"] and lines["1.2"] == lines["밸브를 연다"]
    assert lines["1.1"] - lines["1.2"] == pytest.approx(lines["1.2"] - lines["1.3"], abs=0.05)  # 아이콘이 든 줄도 다른 줄과 같은 간격


def test_plain_steps_print_as_one_two_three() -> None:
    tree = build_doc_tree(parse_document(FRONT + "# 절차\n\n1. 켠다\n2. 끈다\n"), steps="plain")

    text = read_pdf_text(build_pdf([tree], kind="WI", draft=False, files={}))

    assert "1. 켠다" in text and "2. 끈다" in text and "1.1" not in text


def test_a_sentence_heading_is_regular_down_to_its_number() -> None:
    data = print_pdf("# 절차\n\n## 시료를 칭량한다.\n\n## 기록\n")

    assert read_fonts(data, "1.1") == read_fonts(data, "시료를") == {"Regular"}
    assert read_fonts(data, "1.2") == read_fonts(data, "기록") == {"Bold"}


def test_a_wide_table_under_a_deep_heading_keeps_the_width_of_the_page() -> None:
    wide = "| 첫칸 | 할 일 |\n|---|---|\n| 세척 | " + "세척액을 데운 뒤 펌프를 켠다. " * 8 + "|\n"
    narrow = "| 항목 | 값 |\n|---|---|\n| 온도 | 60 ℃ |\n"
    data = print_pdf(SIX + "표 1. 넓은 표\n\n" + wide + "\n표 2. 좁은 표\n\n" + narrow)

    assert find_starts(data, "표 1.", "첫칸") == pytest.approx([0, CELL_INSET_MM], abs=0.2)  # 제목도 표와 같은 자리에서
    assert find_starts(data, "표 2.", "항목") == pytest.approx([25, 25 + CELL_INSET_MM], abs=0.2)
    lines = [piece for piece, _ in read_line_starts(data) if "펌프를" in piece]
    top = [piece for piece, _ in read_line_starts(print_pdf("# 가\n\n" + wide)) if "펌프를" in piece]
    assert lines == top  # 여섯째 단계 아래에서도 1단계 아래와 같은 곳에서 줄이 넘어간다


@pytest.mark.parametrize("deep", ["## 끝에 걸린 제목\n\n", "### 끝에 걸린 제목\n\n1. ", "## 끝에 걸린 제목 {#b-h001 .no-number}\n\n"])
def test_a_heading_never_stays_alone_at_the_end_of_a_page(deep: str) -> None:
    split = []
    for lines in range(28, 48):
        pages = read_pdf_pages(print_pdf("# 장\n\n" + "글 한 줄\n\n" * lines + deep + "뒤따르는글\n"))
        [title_page] = [n for n, page in enumerate(pages) if "끝에 걸린" in page]
        [text_page] = [n for n, page in enumerate(pages) if "뒤따르는글" in page]
        split.append((title_page, text_page))

    assert {title for title, _ in split} == {0, 1} and all(title == text for title, text in split)


def test_a_long_run_of_steps_crosses_pages_without_losing_any() -> None:
    source = "# 절차\n\n" + "".join(f"1. 단계{n} {'글이 이어진다. ' * 12}\n\n   둘째문단{n}\n" for n in range(60))

    text = read_pdf_text(print_pdf(source, "WI"))

    assert [n for n in range(60) if f"단계{n} " not in text or f"둘째문단{n}" not in text or f"1.{n + 1}" not in text] == [] and len(read_pdf_pages(print_pdf(source))) > 3
