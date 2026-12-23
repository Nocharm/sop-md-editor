"""Block compare tests — pairing by block marker, word diffs, moves, removed blocks after their old place, block previews and the compare API."""

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.dialect import IconView, parse_document
from app.documents.compare import compare_documents, render_block_html, render_blocks_html
from tests.documents import as_user, get_source, list_snapshots, post_doc, save_and_read


def get_compare(client: TestClient, old: str, new: str, lang: str = "ko") -> httpx2.Response:
    return client.get("/api/compare", params={"lang": lang, "old": old, "new": new}, headers=as_user("prod.member"))


def test_compare_blocks() -> None:
    old = parse_document("# 1 A {#b-a001}\n\n칭량한다. {#b-p001}\n\n지울 글 {#b-p002}\n")
    new = parse_document("# 1 A {#b-a001}\n\n정확히 칭량한다. {#b-p001}\n\n새 글 {#b-p003}\n")

    diffs = compare_documents(old, new, icons={})

    assert [(d.block_id, d.status) for d in diffs] == [
        ("front-matter", "same"),
        ("b-a001", "same"),
        ("b-p001", "changed"),
        ("b-p003", "added"),
        ("b-p002", "removed"),
    ]
    assert ("add", "정확히") in diffs[2].words
    assert diffs[2].words == [("add", "정확히"), ("add", " "), ("same", "칭량한다.")]
    assert (diffs[2].old_source, diffs[2].new_source) == ("칭량한다.", "정확히 칭량한다.")
    assert diffs[1].words is None and diffs[1].old_html == diffs[1].new_html == '<h1 data-line="0" data-block-id="b-a001">1 A</h1>'
    assert (diffs[3].old_source, diffs[3].old_html, diffs[3].new_source, diffs[3].words) == (None, None, "새 글", None)
    assert (diffs[4].old_source, diffs[4].new_source, diffs[4].new_html) == ("지울 글", None, None)
    assert diffs[4].old_html == '<p data-line="4" data-block-id="b-p002">지울 글</p>'


def test_compare_detects_move() -> None:
    old = "# 1 A {#b-a001}\n\n가 {#b-p001}\n\n나 {#b-p002}\n\n다 {#b-p003}\n\n라 {#b-p004}\n"
    new = "# 1 A {#b-a001}\n\n나 {#b-p002}\n\n다 {#b-p003}\n\n가 {#b-p001}\n\n라 바뀜 {#b-p004}\n"

    moved = compare_documents(parse_document(old), parse_document(new), icons={})
    moved_and_edited = compare_documents(parse_document(old), parse_document(new.replace("가 {", "가 고침 {")), icons={})

    assert [(d.block_id, d.status) for d in moved] == [
        ("front-matter", "same"),
        ("b-a001", "same"),
        ("b-p002", "same"),
        ("b-p003", "same"),
        ("b-p001", "moved"),
        ("b-p004", "changed"),
    ]
    assert (moved[4].old_source, moved[4].new_source, moved[4].words) == ("가", "가", None)
    assert (moved_and_edited[4].block_id, moved_and_edited[4].status) == ("b-p001", "changed")


def test_removed_blocks_follow_their_old_place() -> None:
    old = parse_document("지움 0 {#b-r000}\n\n가 {#b-p001}\n\n지움 1 {#b-r001}\n\n나 {#b-p002}\n")
    new = parse_document("새 글 {#b-n001}\n\n가 {#b-p001}\n\n나 {#b-p002}\n")

    diffs = compare_documents(old, new, icons={})

    assert [(d.block_id, d.status) for d in diffs] == [
        ("front-matter", "same"),
        ("b-n001", "added"),
        ("b-r000", "removed"),
        ("b-p001", "same"),
        ("b-r001", "removed"),
        ("b-p002", "same"),
    ]


def test_compare_unmarked_blocks_are_added_and_removed() -> None:
    diffs = compare_documents(parse_document("가\n"), parse_document("가\n"), icons={})

    assert [(d.block_id, d.status, d.old_source, d.new_source) for d in diffs] == [
        ("front-matter", "same", "", ""),
        (None, "added", None, "가"),
        (None, "removed", "가", None),
    ]


def test_compare_reads_block_sources_and_front_matter() -> None:
    head = '---\ndoc_no: "SOP-QA-001"\nrev: "{rev}"\n---\n\n'
    body = "{{#b-t001}}\n| 가 | 나 |\n|---|---|\n| 1 | {cell} |\n\n1. 칭량한다. {{#b-s001}}\n"
    old = parse_document(head.format(rev="3") + body.format(cell="2"))
    new = parse_document(head.format(rev="4") + body.format(cell="3"))

    front, table, step = compare_documents(old, new, icons={})

    assert (front.block_id, front.status, front.old_source) == ("front-matter", "changed", '---\ndoc_no: "SOP-QA-001"\nrev: "3"\n---')
    assert ("del", '"3"') in front.words and ("add", '"4"') in front.words
    assert front.new_html == '<table class="md-meta"><tbody><tr><th>doc_no</th><td>SOP-QA-001</td></tr><tr><th>rev</th><td>4</td></tr></tbody></table>'
    assert (table.block_id, table.status, table.old_source) == ("b-t001", "changed", "| 가 | 나 |\n|---|---|\n| 1 | 2 |")
    assert ("del", "2") in table.words and ("add", "3") in table.words
    assert table.new_html.startswith('<table class="md-table" data-line="6" data-block-id="b-t001">')
    assert (step.block_id, step.status, step.new_source) == ("b-s001", "same", "1. 칭량한다.")
    assert step.new_html.startswith("<ol") and 'data-block-id="b-s001"' in step.new_html and "{#" not in step.new_html


def test_compare_words_on_a_long_table() -> None:
    """낱말 비교는 바뀐 줄 안에서만 — 1,000줄 표의 칸 하나가 바뀌면 그 칸만 지움 · 더함, 이어 붙이면 양쪽 원문 그대로."""
    rows = "\n".join(f"| 행 {row} | 값 {row} | mg |" for row in range(1000))
    old = parse_document("{#b-t001}\n| 구분 | 값 | 단위 |\n|---|---|---|\n" + rows + "\n")
    new = parse_document("{#b-t001}\n| 구분 | 값 | 단위 |\n|---|---|---|\n" + rows.replace("| 값 50 |", "| 값 5000 |") + "\n")
    rewritten = parse_document("{#b-t001}\n| 구분 | 값 | 단위 |\n|---|---|---|\n" + rows.replace("행", "줄") + "\n")

    [_, table] = compare_documents(old, new, icons={})
    [_, whole] = compare_documents(old, rewritten, icons={})

    assert [word for word in table.words if word[0] != "same"] == [("del", "50"), ("add", "5000")]
    for diff in (table, whole):
        assert "".join(text for side, text in diff.words if side != "add") == diff.old_source
        assert "".join(text for side, text in diff.words if side != "del") == diff.new_source


def test_compare_words_skip_line_matching_on_a_huge_block() -> None:
    """줄 수의 곱이 한도를 넘는 블록은 줄 비교도 건너뛴다 — 같은 줄이 많으면 줄 비교도 제곱으로 느려져 한 요청이 단일 워커를 붙든다."""
    lines = ["가"] * 5000
    old = parse_document("\n".join(lines) + " {#b-p001}\n")
    new = parse_document("\n".join([*lines[:2500], "나", *lines[2501:]]) + " {#b-p001}\n")

    [_, block] = compare_documents(old, new, icons={})

    assert block.status == "changed"
    assert block.words == [("del", block.old_source), ("add", block.new_source)]


def test_render_block_html_keeps_the_list_around_a_step() -> None:
    parsed = parse_document("1. 가 {#b-s001}\n2. 나 :icon[goggles] {#b-s002}\n")
    icons = {"goggles": IconView("goggles", "goggles", "official", "보안경")}

    html = render_block_html(parsed, "b-s002", icons=icons)

    assert html.startswith('<ol data-line="0" start="2"><li data-line="1"><p data-line="1" data-block-id="b-s002">나 ')
    assert 'data-icon-key="goggles"' in html and "가" not in html
    with pytest.raises(ValueError, match="b-none"):
        render_block_html(parsed, "b-none", icons={})


def test_compare_api_snapshot_vs_revision(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    created = get_source(client, ids, "qa.member")["source"]
    save_and_read(client, ids, created.replace("# 1 목적", "# 1 목적과 원칙") + "\n새 문단\n")
    [snapshot] = [s for s in list_snapshots(client, ids) if s["reason"] == "created"]
    other = post_doc(client, "qa.member")

    r = get_compare(client, f"snap-{snapshot['id']}", f"rev-{ids.revision_id}")
    cross = get_compare(client, f"rev-{other.revision_id}", f"rev-{ids.revision_id}")
    wrong_lang = get_compare(client, f"snap-{snapshot['id']}", f"rev-{ids.revision_id}", lang="en")
    missing = get_compare(client, "rev-999999", f"rev-{ids.revision_id}")
    no_snapshot = get_compare(client, f"rev-{ids.revision_id}", "snap-999999")
    bad_ref = get_compare(client, "draft-1", f"rev-{ids.revision_id}")

    assert r.status_code == 200, r.text
    body = r.json()
    assert [(side["label"], side["revision_id"]) for side in (body["old"], body["new"])] == [("Rev. — (#1) · v1", ids.revision_id), ("Rev. — (#1)", ids.revision_id)]
    assert (body["old"]["snapshot"]["version"], body["old"]["snapshot"]["reason"], body["new"]["snapshot"]) == (1, "created", None)
    assert body["document"]["id"] == ids.document_id
    blocks = body["blocks"]
    assert all(set(block) == {"status", "block_id", "old_source", "new_source", "old_html", "new_html", "words", "layout_only", "old_marks", "new_marks"} for block in blocks)
    assert [block["status"] for block in blocks] == ["same", "changed", "same", "same", "same", "added"]
    assert (blocks[1]["old_source"], blocks[1]["new_source"]) == ("# 1 목적", "# 1 목적과 원칙")
    assert ["add", "원칙"] in blocks[1]["words"] and blocks[1]["new_html"].startswith("<h1")
    assert blocks[-1]["new_source"] == "새 문단" and blocks[-1]["block_id"].startswith("b-")
    assert (cross.status_code, cross.json()["detail"]["code"]) == (422, "compare_other_document")
    assert (wrong_lang.status_code, wrong_lang.json()["detail"]["code"]) == (404, "snapshot_not_found")
    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "revision_not_found")
    assert (no_snapshot.status_code, no_snapshot.json()["detail"]["code"]) == (404, "snapshot_not_found")
    assert bad_ref.status_code == 422


def test_only_the_asked_blocks_are_drawn_the_same_as_in_the_whole() -> None:
    parsed = parse_document("# 1 A {#b-a001}\n\n1. 가 {#b-p001}\n2. 나 {#b-p002}\n")

    whole = render_blocks_html(parsed, icons={})

    assert render_blocks_html(parsed, icons={}, only={"b-p002", "b-nope"}) == {"b-p002": whole["b-p002"]} and list(whole) == ["b-a001", "b-p001", "b-p002"]
