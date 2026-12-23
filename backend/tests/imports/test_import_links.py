"""Links that came over from Word (S13) on their way into a document and through another reading of the same file — they keep leading to the same clause, and a
paragraph whose link only got another number keeps its marker (and the comments on it)."""

from fastapi.testclient import TestClient

from app.dialect import apply_edits, parse_document
from app.dialect.links import list_links, retarget_links
from tests.documents import DocIds, as_user, get_source
from tests.imports import apply, build_docx, create_document, get_preview, read_import, read_reimport
from tests.imports.test_import_flow import list_preview_checks
from tests.imports.test_inherit import inherit, list_ids, write
from tests.pdf import read_links
from tests.word import docx_factory as f
from tests.word.shapes import para
from tests.word.test_links import make_field, mark


def list_targets(text: str) -> list[tuple[str, str]]:
    """(이름표, 가리킨 블록의 첫 줄 글)."""
    parsed = parse_document(text)
    lines = {block.id: parsed.lines[block.line_start] for block in parsed.blocks}
    return [(link.label, lines[link.target].lstrip("# ").split(" {#")[0]) for link in list_links(parsed) if link.target is not None]


def test_a_paragraph_whose_link_got_another_number_keeps_its_marker() -> None:
    """위에 장이 하나 늘어 번호가 밀렸다 — 새로 뽑힌 표지를 가리켜도 같은 조항을 가리킨 문단은 같은 문단이다. 링크도 물려받은 표지로 간다."""
    old = write([("# 준비", "b-aaaa"), ("# 세척", "b-bbbb"), ("상세는 [2](#b-bbbb)를 본다.", "b-cccc"), ("상세는 [1](#b-aaaa)를 본다.", "b-dddd")])
    new = write([("# 목적", "b-n000"), ("# 준비", "b-n001"), ("# 세척", "b-n002"), ("상세는 [3](#b-n002)를 본다.", "b-n003"), ("상세는 [2](#b-n001)를 본다.", "b-n004")])

    _, renamed = inherit({"ko": new}, {"ko": old})

    assert list_ids(renamed["ko"]) == ["b-n000", "b-aaaa", "b-bbbb", "b-cccc", "b-dddd"]  # 새 "2"는 준비라, 보이는 글만 견주면 앞의 "2"(세척)로 뒤바뀐다
    assert list_targets(renamed["ko"]) == [("3", "세척"), ("2", "준비")]


def test_a_typed_number_that_became_a_link_is_still_the_same_text() -> None:
    old = write([("# 준비", "b-aaaa"), ("상세는 1항 참조", "b-bbbb")])
    new = write([("# 준비", "b-n001"), ("상세는 [1](#b-n001)항 참조", "b-n002")])

    _, renamed = inherit({"ko": new}, {"ko": old})

    assert list_ids(renamed["ko"]) == ["b-aaaa", "b-bbbb"] and list_targets(renamed["ko"]) == [("1", "준비")]


def test_every_form_of_a_link_is_pointed_at_the_new_marker() -> None:
    source = (
        "# 가 {#b-aaaa}\n\n[1 가](#b-aaaa)와 [1](<#b-aaaa>), [남](#b-cccc), \\[1](#b-aaaa) {#b-bbbb}\n\n{#b-t001}\n| [1](#b-aaaa) | b-aaaa |\n|---|---|\n| x \\| [가](#b-aaaa) | 2 |\n\n"
        '> ```mermaid\n> flowchart TD\n>     n1["#b-aaaa"] --> n2["나"]\n>     click n1 href "#b-aaaa"\n> ```\n'
    )
    parsed = parse_document(source)

    changed = apply_edits(parsed.source, retarget_links(parsed, {"b-aaaa": "b-zzzzzz", "b-none": "b-yyyy"}))

    assert changed.count("#b-zzzzzz") == 5 and '    click n1 href "#b-zzzzzz"' in changed and 'n1["#b-aaaa"]' in changed
    assert "\\[1](#b-aaaa)" in changed and "# 가 {#b-aaaa}" in changed and "[남](#b-cccc)" in changed  # 링크가 아닌 글과 블록의 표지는 부르는 쪽의 것


def build_linked_docx(*, has_scope: bool = False) -> bytes:
    """세척 조항을 상호 참조와 손 번호로 가리키는 국문 문서 — has_scope면 고친 Word: 앞에 조항이 하나 늘었다."""
    wash = 3 if has_scope else 2
    lines = [f.make_band_table("1", "절차"), para("1.1 준비"), *([para("1.2 점검")] if has_scope else []), para(mark("_Wash", f.run(f"1.{wash} 세척"))), para("물로 씻는다.")]
    return build_docx("".join([*lines, para("더러우면 ", make_field(r"REF _Wash \r \h", f"1.{wash}"), "을 되풀이한다."), para(f"기록은 1.{wash}항에 따라 한다.")]))


def list_blocking(client: TestClient, ids: DocIds) -> list[str]:
    return [code for code, severity in list_preview_checks(client, ids, "ko") if severity == "block" and code.startswith("link_")]


def test_links_come_with_the_document_into_the_preview_and_the_pdf(client: TestClient) -> None:
    view = read_import(client, build_linked_docx())

    assert get_preview(client, view["id"])["html"].count('class="md-ref"') == 2
    assert [(item["level"], item["count"], item["text"]) for item in view["report"] if item["code"] == "reference_linked"] == [("note", 1, "1.2항에 따라")]
    ids = create_document(client, view)
    assert list_blocking(client, ids) == [] and list_targets(get_source(client, ids, "qa.member")["source"]) == [("1.2", "세척"), ("1.2", "세척")]
    pdf = client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user("qa.member")).content
    assert [(link.text, link.target_text) for link in read_links(pdf)] == [("1.2", "세척"), ("1.2", "세척")]


def test_another_reading_of_the_word_keeps_the_paragraphs_and_their_links(client: TestClient) -> None:
    ids = create_document(client, read_import(client, build_linked_docx()))
    before = get_source(client, ids, "qa.member")["source"]

    apply(client, read_reimport(client, ids, build_linked_docx(has_scope=True)))

    after = get_source(client, ids, "qa.member")["source"]
    assert list_targets(after) == [("1.3", "세척"), ("1.3", "세척")] and list_blocking(client, ids) == []
    assert [block_id for block_id in list_ids(after) if block_id in list_ids(before)] == list_ids(before) and len(list_ids(after)) == len(list_ids(before)) + 1
