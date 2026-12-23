"""PDF build tests — Typst draws the shared doc tree: symbols print, text stays data, merged tables and missing files hold up,
and one file holds an English set then a Korean set, each numbered from page 1."""

import io
import time

import pytest
from pypdf import PdfReader

from app.dialect import build_doc_tree, parse_document
from app.pdf.build import build_pdf, has_print_form
from app.pdf.glyphs import check_glyphs
from app.pdf.service import build_pdf_filename
from tests.images import make_png
from tests.media import SVG
from tests.pdf import (
    FRONT,
    FRONT_EN,
    count_first_page_images,
    count_page_images,
    count_pages,
    read_image_widths,
    read_pdf_pages,
    read_pdf_text,
    tree_of,
)
from tests.synthetic import build_long_source

ALL_BLOCKS = FRONT + """# 1 목적

**굵게** *기울임* ~~지움~~ `코드 글` [링크 글](https://example.com) [나쁜 링크](javascript:x) 끝에 공백 둘  
다음 줄
이어진 줄

## 1.1 범위

- 점 하나
- 점 둘

3. 셋째
4. 넷째

> 인용 글

::: note
상자 안 글
:::

```mermaid
flowchart TD
  n1(["흐름도 시작"]) --> n2(["흐름도 끝"])
```

```text
코드 블록 가나다
```

---

<div>원시 블록</div>

| 구분 | 값 || 비고 |
|:---|---|---|---:|
| 가 | x || 다 |
| ^^ | y | z | 라 |
"""


def test_pdf_prints_gmp_symbols() -> None:
    text = read_pdf_text(build_pdf([tree_of(FRONT + "온도 25℃ ± 2℃, 10㎖, 5㎎, μ, ①, é\n")], kind="SOP", draft=False, files={}))

    assert all(c in text for c in "℃±㎖㎎μ①é") and "\x00" not in text


def _read_font_names(data: bytes) -> set[str]:
    names: set[str] = set()
    for page in PdfReader(io.BytesIO(data)).pages:
        fonts = page["/Resources"].get_object().get("/Font")
        if fonts is not None:
            names.update(str(font.get_object()["/BaseFont"]) for font in fonts.get_object().values())
    return names


def test_pdf_body_is_set_in_pretendard() -> None:
    data = build_pdf([tree_of(FRONT + "원료 칭량 English body ≒ ㎖ ℃ ①\n")], kind="SOP", draft=False, files={})

    assert any("Pretendard" in name for name in _read_font_names(data))
    assert all(c in read_pdf_text(data) for c in "원료칭량≒㎖℃①")


def test_pdf_code_prints_what_the_glyph_check_lets_through() -> None:
    # ₿는 Pretendard에만 있다 — 검사가 통과시킨 글자는 본문에서도 코드에서도 빈 네모 없이 찍혀야 한다
    source = FRONT + "본문 ₿ 끝 `코드 ₿ 끝`\n"

    assert check_glyphs(tree_of(source)) == []
    assert "\x00" not in read_pdf_text(build_pdf([tree_of(source)], kind="SOP", draft=False, files={}))


def _read_font_of_line(data: bytes, text: str) -> set[str]:
    """PDF에서 `text`가 든 글줄의 글꼴 이름."""
    found: set[str] = set()
    for page in PdfReader(io.BytesIO(data)).pages:

        def visit(piece: str, _cm: list[float], _tm: list[float], font: object, _size: float) -> None:
            if text in piece and isinstance(font, dict):
                found.add(str(font["/BaseFont"]))

        page.extract_text(visitor_text=visit)
    return found


def test_pdf_prints_a_sentence_title_at_normal_weight() -> None:
    source = FRONT + "# 1 Purpose\n\n## 1.1 Heading without a stop\n\n## 1.2 Weigh the sample carefully.\n"

    data = build_pdf([tree_of(source)], kind="SOP", draft=False, files={})

    plain, sentence = _read_font_of_line(data, "Heading without a stop"), _read_font_of_line(data, "Weigh the sample carefully")
    assert plain and sentence and all("Bold" in name for name in plain) and not any("Bold" in name for name in sentence)


def _read_top_of(data: bytes, text: str) -> float:
    """PDF 첫 쪽에서 `text`가 든 글줄의 높이(쪽 아래에서 pt) — 클수록 위."""
    found: list[float] = []

    def visit(piece: str, cm: list[float], tm: list[float], _font: object, _size: float) -> None:
        if text in piece:
            found.append(cm[1] * tm[4] + cm[3] * tm[5] + cm[5])

    PdfReader(io.BytesIO(data)).pages[0].extract_text(visitor_text=visit)
    return max(found)


def test_pdf_prints_a_table_without_a_head() -> None:
    """빈 머리 줄이 찍히면 첫 몸 줄이 머리 있는 표와 같은 자리에 온다 — 머리가 없으면 그 줄이 한 칸 위다."""
    body = "|---|---|\n| 온도 | 25 |\n| 시간 | 30 |\n"
    headless = build_pdf([tree_of(FRONT + "| | |\n" + body)], kind="SOP", draft=False, files={})
    headed = build_pdf([tree_of(FRONT + "| 항목 | 기준 |\n" + body)], kind="SOP", draft=False, files={})

    assert all(word in read_pdf_text(headless) for word in ("온도", "25", "시간", "30"))
    assert _read_top_of(headless, "온도") - _read_top_of(headed, "온도") > 5


def test_pdf_page_frame_and_draft_mark() -> None:
    draft = read_pdf_text(build_pdf([tree_of(FRONT + "원료 칭량\n")], kind="SOP", draft=True, files={}))
    final = read_pdf_text(build_pdf([tree_of(FRONT + "원료 칭량\n")], kind="WI", draft=False, files={}))

    assert all(s in draft for s in ["SOP-QA-001", "칭량 SOP", "Rev. 4", "DRAFT", "원료 칭량", "1 / 1"])
    assert "DRAFT" not in final and "Rev. 4" in final and "1 / 1" in final


@pytest.mark.parametrize("kind", ["SOP", "WI"])
def test_pdf_two_sets_english_first(kind: str) -> None:
    # 두 세트 모두 여러 쪽 — 쪽 번호가 세트마다 1부터이고 바닥글의 쪽 수가 그 세트의 쪽 수인지 본다(문서 전체 쪽 수가 아니라)
    en = tree_of(FRONT_EN + "Weigh the material.\n\n" * 80)
    ko = tree_of(FRONT + "원료 칭량\n\n" * 60)
    n_en = count_pages(build_pdf([en], kind=kind, draft=True, files={}))
    n_ko = count_pages(build_pdf([ko], kind=kind, draft=True, files={}))

    data = build_pdf([en, ko], kind=kind, draft=True, files={})

    pages = read_pdf_pages(data)
    assert n_en >= 2 and n_ko >= 2 and count_pages(data) == n_en + n_ko
    assert "Weighing SOP" in pages[0] and "1 / " + str(n_en) in pages[0]
    assert "칭량 SOP" in pages[n_en] and "1 / " + str(n_ko) in pages[n_en]
    en_pages, ko_pages = pages[:n_en], pages[n_en:]
    assert [f"{n} / {n_en}" in page for n, page in enumerate(en_pages, 1)] == [True] * n_en
    assert [f"{n} / {n_ko}" in page for n, page in enumerate(ko_pages, 1)] == [True] * n_ko
    assert all("Weighing SOP" in page and "칭량 SOP" not in page for page in en_pages)  # 세트마다 그 언어 머리말
    assert all("칭량 SOP" in page and "Weighing SOP" not in page for page in ko_pages)
    assert all("DRAFT" in page for page in pages)  # 물자국은 두 세트의 모든 쪽에
    assert PdfReader(io.BytesIO(data)).metadata.title == "Weighing SOP"  # 문서 제목은 첫 세트


def test_pdf_two_sets_keep_a_page_for_an_empty_set() -> None:
    # 아직 글이 없는 세트(머리만)도 그 언어 머리말 쪽이 남는다 — 보이는 글이 없으면 Typst가 쪽을 만들지 않아 세트가 조용히 빠졌다
    en = tree_of(FRONT_EN)
    ko = tree_of(FRONT + "원료 칭량\n")

    pages = read_pdf_pages(build_pdf([en, ko], kind="SOP", draft=False, files={}))
    reversed_pages = read_pdf_pages(build_pdf([ko, en], kind="WI", draft=False, files={}))

    assert len(pages) == 2 and "Weighing SOP" in pages[0] and "1 / 1" in pages[0] and "칭량 SOP" in pages[1] and "1 / 1" in pages[1]
    assert len(reversed_pages) == 2 and "칭량 SOP" in reversed_pages[0] and "Weighing SOP" in reversed_pages[1] and "1 / 1" in reversed_pages[1]


def test_pdf_two_sets_embed_media_of_either_set() -> None:
    en = tree_of(FRONT_EN + "Weigh the material.\n")
    ko = tree_of(FRONT + "원료 칭량\n\n![그림 설명](asset:a-abcd1234)\n")

    data = build_pdf([en, ko], kind="SOP", draft=False, files={"asset:a-abcd1234": ("png", make_png(3, 2))})

    assert count_pages(data) == 2
    assert (count_page_images(data, 0), count_page_images(data, 1)) == (0, 1)  # 한국어 세트에만 있는 그림도 박힌다


def test_pdf_draws_every_block_kind() -> None:
    text = read_pdf_text(build_pdf([tree_of(ALL_BLOCKS)], kind="SOP", draft=False, files={}))

    expected = ["굵게", "기울임", "지움", "코드 글", "링크 글", "나쁜 링크", "끝에 공백 둘", "다음 줄", "이어진 줄", "1.1 범위", "점 둘", "넷째",
                "인용 글", "참고", "상자 안 글", "흐름도 시작", "흐름도 끝", "코드 블록 가나다", "<div>원시 블록</div>",
                "구분", "비고", "다", "라", "z"]
    assert [s for s in expected if s not in text] == []
    assert "\x00" not in text


def test_pdf_text_is_data_not_markup() -> None:
    risky = '#set page(width: 1pt) $x^2$ @ref <lbl> #"str" \\[a\\] // 주석'

    text = read_pdf_text(build_pdf([tree_of(FRONT + risky + "\n")], kind="SOP", draft=False, files={}))

    assert '#set page(width: 1pt) $x^2$ @ref <lbl> #"str" [a] // 주석' in text


def test_pdf_invalid_merge_table() -> None:
    table = "| h1 | h2 | h3 |\n|---|---|---|\n| x1 || y1 |\n| ^^ | z1 | w1 |\n\n| ^^ | 머리 |\n|---|---|\n| 몸 | 칸 |\n"

    text = read_pdf_text(build_pdf([tree_of(FRONT + table)], kind="SOP", draft=False, files={}))

    assert all(s in text for s in ["h1", "h2", "h3", "x1", "y1", "z1", "w1", "^^", "머리", "몸", "칸"])


def test_pdf_embeds_given_files_and_prints_keys_for_missing_ones() -> None:
    src = FRONT + ":icon[mark] :icon[vector] :icon[gone] 착용\n\n![그림 설명](asset:a-abcd1234)\n\n![없는 그림](asset:a-zzzzzzzz)\n\n칸 그림 ![작은 그림](asset:a-abcd1234)\n"
    files = {"icon:mark": ("png", make_png()), "icon:vector": ("svg", SVG), "asset:a-abcd1234": ("png", make_png(3, 2))}

    data = build_pdf([tree_of(src)], kind="SOP", draft=False, files=files)

    text = read_pdf_text(data)
    assert count_first_page_images(data) >= 2
    assert all(s in text for s in ["[gone]", "그림 설명", "없는 그림"]) and "[mark]" not in text


def test_a_picture_from_word_keeps_its_width_unless_the_page_is_narrower() -> None:
    """폭을 아는 그림은 그 폭으로, 칸보다 넓으면 칸 폭으로, 모르면 지금처럼 칸의 80% — 글 사이의 그림과 표 칸 안도 같다."""
    source = FRONT + "![그림 1](asset:a-word0001)\n\n앞 ![](asset:a-small001) 뒤\n\n![](asset:a-huge0001)\n\n![](asset:a-unknown1)\n\n| 표시 | 뜻 |\n| --- | --- |\n| ![](asset:a-small001) | 주의 |\n"
    files = {f"asset:a-{name}": ("png", make_png(4, 2)) for name in ("word0001", "small001", "huge0001", "unknown1")}
    widths = {"asset:a-word0001": 52.5, "asset:a-small001": 10.0, "asset:a-huge0001": 900.0}

    printed = read_image_widths(build_pdf([tree_of(source)], kind="SOP", draft=False, files=files, widths=widths))

    text_width = 210 - 2 * 20  # A4에서 좌우 여백을 뺀 폭(sop.typ)
    assert printed == pytest.approx([52.5, 10.0, text_width, text_width * 0.8, 10.0], abs=0.1)


def test_pdf_survives_deep_nesting() -> None:
    src = FRONT + ">" * 19 + " 깊은 인용\n\n" + "".join("  " * depth + "- 깊은 목록\n" for depth in range(8))  # 인용 19겹 — markdown-it이 글을 남기는 끝

    text = read_pdf_text(build_pdf([tree_of(src)], kind="SOP", draft=False, files={}))

    assert "깊은 인용" in text and text.count("깊은 목록") == 8
    assert "\x00" not in text  # 겹친 목록의 점도 글꼴이 덮는 글자로


def test_pdf_survives_odd_front_matter() -> None:
    for src in ["본문만 있다\n", '---\nlang: korean\ntitle: ""\n---\n\n본문\n', "---\n: [\n---\n\n본문\n"]:
        assert "본문" in read_pdf_text(build_pdf([tree_of(src)], kind="SOP", draft=True, files={}))


def test_print_forms_exist_for_seeded_kinds() -> None:
    assert has_print_form("SOP") and has_print_form("WI")
    assert not has_print_form("FORM") and not has_print_form("LIB")  # lib.typ는 나무 그리개 — 인쇄 꼴이 아니다


def test_build_pdf_filename() -> None:
    meta = {"doc_no": "SOP-QA-001", "rev": "4"}

    assert build_pdf_filename(meta, ["en", "ko"], draft=False) == "SOP-QA-001_Rev4_en-ko.pdf"
    assert build_pdf_filename(meta, ["en", "ko"], draft=True) == "SOP-QA-001_Rev4_en-ko_DRAFT.pdf"
    assert build_pdf_filename(meta, ["ko"], draft=False) == "SOP-QA-001_Rev4_ko.pdf"
    assert build_pdf_filename(meta, ["en"], draft=True) == "SOP-QA-001_Rev4_en_DRAFT.pdf"
    assert build_pdf_filename({"rev": "4"}, ["ko"], draft=False) == "document_Rev4_ko.pdf"
    assert build_pdf_filename({"doc_no": " ", "rev": ""}, ["ko"], draft=True) == "document_ko_DRAFT.pdf"
    assert build_pdf_filename({"doc_no": 'QA/01:"x" y', "rev": "1.0"}, ["ko"], draft=False) == "QA_01__x__y_Rev1.0_ko.pdf"


@pytest.mark.slow
def test_pdf_long_document() -> None:
    source = build_long_source(200_000)
    started = time.perf_counter()

    data = build_pdf([build_doc_tree(parse_document(source))], kind="SOP", draft=True, files={})

    assert time.perf_counter() - started < 10.0
    assert count_pages(data) > 50


@pytest.mark.parametrize("title", ["표 1. 설치 조건", "**Table 1.** Conditions"])
def test_a_table_title_stays_on_the_page_of_its_table(title: str) -> None:
    """쪽 끝 어디에 걸리든 — 제목이 쪽의 마지막 줄이 되는 길이가 반드시 들게 한 줄씩 늘려 본다."""
    table = f"{title}\n\n| 구분 | 값 |\n|---|---|\n| 압력 | 첫줄 |\n| 시간 | 20 min |\n"
    split = []
    for lines in range(28, 48):
        pages = read_pdf_pages(build_pdf([tree_of(FRONT + "글 한 줄\n\n" * lines + table)], kind="SOP", draft=False, files={}))
        [title_page] = [n for n, page in enumerate(pages) if "1." in page]
        [table_page] = [n for n, page in enumerate(pages) if "첫줄" in page]
        split.append(title_page != table_page)
    assert len({len(read_pdf_pages(build_pdf([tree_of(FRONT + "글 한 줄\n\n" * lines + table)], kind="SOP", draft=False, files={}))) for lines in (28, 47)}) == 2  # 이 사이에서 쪽이 넘어간다
    assert not any(split)
