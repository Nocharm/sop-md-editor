"""Links inside a document in the PDF (S13) — each one is clickable, stays inside its own language, reads like the text around it, and moves nothing on the page."""

import pytest
from fastapi.testclient import TestClient

from app.pdf.build import build_pdf, find_link_targets
from tests.documents import as_user, post_doc
from tests.documents.test_languages import post_source, save_text
from tests.pdf import FRONT, FRONT_EN, PdfLink, read_bookmarks, read_links, read_pdf_pages, read_pieces, tree_of

BODY = (
    "# 준비 {#b-c001}\n\n[9.9 세척](#b-c003) · [표 1](#b-t001) · [헹굼](#b-s002) · [그림](#b-w001) {#b-p001}\n\n%s"
    "# 절차 {#b-c002}\n\n## [9](#b-c001) 다음의 세척 {#b-c003}\n\n1. 켠다. {#b-s001}\n2. 헹군다. {#b-s002}\n\n"
    "표 1. 조건 {#b-t000}\n\n{#b-t001}\n| 항목 | 값 |\n|---|---|\n| [9.9](#b-c003) 참조 | 1 |\n\n{#b-w001}\n```mermaid\nflowchart TD\n    n1[\"가\"] --> n2[\"나\"]\n```\n"
)
FILLER = "글 한 줄\n\n" * 40


def print_pdf(*sources: str, kind: str = "SOP") -> bytes:
    return build_pdf([tree_of(source) for source in sources], kind=kind, draft=False, files={})


def find_place(data: bytes, text: str) -> tuple[int, float, float]:
    return next((number, x, y) for number, pieces in enumerate(read_pieces(data)) for piece, x, y in pieces if piece.strip() == text)


@pytest.mark.parametrize("kind", ["SOP", "WI"])
def test_every_link_goes_to_its_target_in_its_own_language(kind: str) -> None:
    """두 세트가 같은 표지를 쓴다 — 한국어 세트의 링크가 영어 세트로 가면 안 된다."""
    data = print_pdf(FRONT_EN + (BODY % FILLER).replace("세척", "Rinse").replace("준비", "Prepare"), FRONT + BODY % FILLER, kind=kind)

    assert read_links(data) == [
        PdfLink(0, "2.1 Rinse", 1, "1 다음의 Rinse"), PdfLink(0, "표 1", 1, "항목 값"), PdfLink(0, "헹굼", 1, "헹군다."), PdfLink(0, "그림", 1, "가"),
        PdfLink(1, "1", 0, "Prepare"), PdfLink(1, "2.1", 1, "1 다음의 Rinse"),
        PdfLink(2, "2.1 세척", 3, "1 다음의 세척"), PdfLink(2, "표 1", 3, "항목 값"), PdfLink(2, "헹굼", 3, "헹군다."), PdfLink(2, "그림", 3, "가"),
        PdfLink(3, "1", 2, "준비"), PdfLink(3, "2.1", 3, "1 다음의 세척"),
    ]  # fmt: skip
    assert read_bookmarks(data)[3:] == ["1 준비", "2 절차", "2.1 1 다음의 세척"]


def test_a_link_to_nothing_prints_its_words_and_does_not_stop_the_print() -> None:
    data = print_pdf(FRONT + "# 가 {#b-a001}\n\n[5.3 세척](#b-gone) 뒤의 글 [6](#b-a001) {#b-p001}\n")

    assert [link.text for link in read_links(data)] == ["1"] and "5.3 세척 뒤의 글 1" in read_pdf_pages(data)[0]


def test_a_heading_without_a_number_can_be_a_target() -> None:
    data = print_pdf(FRONT + "# 작업 지시 {#b-h001 .no-number}\n\n" + FILLER + "# 절차 {#b-h002}\n\n[작업 지시](#b-h001) · [9](#b-h002) {#b-p001}\n")

    assert [(link.text, link.target_page, link.target_text) for link in read_links(data)] == [("작업 지시", 0, "작업 지시"), ("1", 1, "절차")]


def test_only_blocks_that_are_linked_to_carry_a_name() -> None:
    twice = tree_of(FRONT + "# 가 {#b-a001}\n\n- 나 {#b-a002}\n\n다 {#b-a002}\n\n[1](#b-a002) {#b-p001}\n")

    assert find_link_targets(twice) == {"b-a002": 10}  # 저장 전의 겹친 표지 — 이름이 둘이면 조판이 멈춘다
    assert find_link_targets(tree_of(FRONT + "# 가 {#b-a001}\n")) == {} and read_links(print_pdf(FRONT + "# 가 {#b-a001}\n")) == []


def test_links_and_their_targets_move_nothing_on_the_page() -> None:
    linked = BODY.replace("[9.9", "[2.1").replace("[9]", "[1]") % ""
    plain = linked
    for label, target in (("2.1 세척", "c003"), ("표 1", "t001"), ("헹굼", "s002"), ("그림", "w001"), ("1", "c001"), ("2.1", "c003")):
        plain = plain.replace(f"[{label}](#b-{target})", label)

    first, second = print_pdf(FRONT + linked), print_pdf(FRONT + plain)

    assert "](#" not in plain and read_pdf_pages(first) == read_pdf_pages(second)
    kept = ("켠다.", "헹군다.", "표 1. 조건", "항목", "가", "나", "절차")
    assert [find_place(first, text) for text in kept] == [find_place(second, text) for text in kept]


@pytest.mark.parametrize("below", ["뒤따르는글 {#b-x002}\n", "{#b-x002}\n| 뒤따르는글 |\n|---|\n| 1 |\n", "1. 뒤따르는글 {#b-x002}\n", "표 1. 제목\n\n{#b-x002}\n| 뒤따르는글 |\n|---|\n| 1 |\n"])
def test_a_heading_or_a_table_title_never_parts_from_a_linked_block(below: str) -> None:
    """이어진 자리에 다는 이름이 제목과 다음 블록 사이에 끼어 둘을 떼어 놓지 않는다."""
    split = []
    for lines in range(28, 48):
        pages = read_pdf_pages(print_pdf(FRONT + "# 장\n\n" + "글 한 줄\n\n" * lines + "## 끝에 걸린 제목 {#b-x001}\n\n" + below + "\n[1.1](#b-x001) [표](#b-x002)\n"))
        [title_page] = [n for n, page in enumerate(pages) if "끝에 걸린" in page]
        [text_page] = [n for n, page in enumerate(pages) if "뒤따르는글" in page]
        split.append((title_page, text_page))

    assert {title for title, _ in split} == {0, 1} and all(title == text for title, text in split)


def test_the_pdf_of_a_revision_is_clickable_in_both_languages(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_text(client, ids, FRONT + "# 가 {#b-a001}\n\n[9](#b-a001) 참조 {#b-p001}\n")
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201

    data = client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user("qa.member")).content

    assert [(link.page, link.text, link.target_page) for link in read_links(data)] == [(0, "1", 0), (1, "1", 1)]

LINKED_CHART = '{#b-w001}\n```mermaid\nflowchart TD\n    n1(["시작"]) --> n2{"끝?"}\n    n2 -->|"예"| n3["격리"]\n    n2 -->|"아니오"| n1\n    click n1 href "#b-c001"\n    click n3 href "#b-p001"\n```\n'


def test_a_linked_box_of_a_flowchart_can_be_clicked() -> None:
    data = print_pdf(FRONT_EN + "# Prepare {#b-c001}\n\nText {#b-p001}\n\n" + FILLER + LINKED_CHART, FRONT + "# 준비 {#b-c001}\n\n글 {#b-p001}\n\n" + FILLER + LINKED_CHART)

    assert read_links(data) == [
        PdfLink(1, "시작", 0, "Prepare"), PdfLink(1, "격리", 0, "Text"),
        PdfLink(3, "시작", 2, "준비"), PdfLink(3, "격리", 2, "글"),
    ]  # fmt: skip


def test_boxes_of_a_flowchart_shrunk_to_the_page_stay_under_the_pointer() -> None:
    """긴 흐름도는 통째로 줄어 찍힌다 — 눌리는 칸도 같은 배율로 따라간다."""
    boxes = "\n".join(f'    n{k}["상자{k}"] --> n{k + 1}["상자{k + 1}"]' for k in range(1, 40))
    data = print_pdf(FRONT + "# 준비 {#b-c001}\n\n```mermaid\nflowchart TD\n" + boxes + '\n    click n2 href "#b-c001"\n    click n39 href "#b-c001"\n```\n')

    assert [(link.text, link.target_text) for link in read_links(data)] == [("상자2", "준비"), ("상자39", "준비")]


def test_a_box_that_leads_nowhere_does_not_stop_the_print() -> None:
    data = print_pdf(FRONT + "# 준비 {#b-c001}\n\n" + LINKED_CHART)  # b-p001이 없다

    assert [link.text for link in read_links(data)] == ["시작"]
