"""Block compare tests — pairing by block marker, word diffs, moves, removed blocks after their old place, block previews and the compare API."""

import httpx2
from fastapi.testclient import TestClient

from app.dialect import IconView, ParsedDocument, build_doc_tree, parse_document
from app.documents.compare import BlockDiff, compare_documents, render_blocks_html
from tests.documents import as_user, get_source, list_snapshots, post_doc, save_and_read


def get_compare(client: TestClient, old: str, new: str, lang: str = "ko") -> httpx2.Response:
    return client.get("/api/compare", params={"lang": lang, "old": old, "new": new}, headers=as_user("prod.member"))


def draw(parsed: ParsedDocument, block_id: str, icons: dict[str, IconView] | None = None) -> str:
    return render_blocks_html(parsed, build_doc_tree(parsed, steps="clause"), icons=icons or {})[block_id]


def test_compare_blocks() -> None:
    old = parse_document("# A {#b-a001}\n\n칭량한다. {#b-p001}\n\n지울 글 {#b-p002}\n")
    new = parse_document("# A {#b-a001}\n\n정확히 칭량한다. {#b-p001}\n\n새 글 {#b-p003}\n")

    diffs = compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause")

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
    assert diffs[1].words is None and diffs[1].old_html == diffs[1].new_html == '<div class="md-clause"><span class="md-number">1</span><h1 data-line="0" data-block-id="b-a001">A</h1></div>'
    assert (diffs[3].old_source, diffs[3].old_html, diffs[3].new_source, diffs[3].words) == (None, None, "새 글", None)
    assert (diffs[4].old_source, diffs[4].new_source, diffs[4].new_html) == ("지울 글", None, None)
    assert diffs[4].old_html == '<p data-line="4" data-block-id="b-p002">지울 글</p>'


def test_compare_detects_move() -> None:
    old = "# A {#b-a001}\n\n가 {#b-p001}\n\n나 {#b-p002}\n\n다 {#b-p003}\n\n라 {#b-p004}\n"
    new = "# A {#b-a001}\n\n나 {#b-p002}\n\n다 {#b-p003}\n\n가 {#b-p001}\n\n라 바뀜 {#b-p004}\n"

    moved = compare_documents(parse_document(old), parse_document(new), icons={}, old_steps="clause", new_steps="clause")
    moved_and_edited = compare_documents(parse_document(old), parse_document(new.replace("가 {", "가 고침 {")), icons={}, old_steps="clause", new_steps="clause")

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

    diffs = compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause")

    assert [(d.block_id, d.status) for d in diffs] == [
        ("front-matter", "same"),
        ("b-n001", "added"),
        ("b-r000", "removed"),
        ("b-p001", "same"),
        ("b-r001", "removed"),
        ("b-p002", "same"),
    ]


def test_compare_unmarked_blocks_are_added_and_removed() -> None:
    diffs = compare_documents(parse_document("가\n"), parse_document("가\n"), icons={}, old_steps="clause", new_steps="clause")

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

    front, table, step = compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause")

    assert (front.block_id, front.status, front.old_source) == ("front-matter", "changed", '---\ndoc_no: "SOP-QA-001"\nrev: "3"\n---')
    assert ("del", '"3"') in front.words and ("add", '"4"') in front.words
    assert front.new_html == '<table class="md-meta"><tbody><tr><th>doc_no</th><td>SOP-QA-001</td></tr><tr><th>rev</th><td>4</td></tr></tbody></table>'
    assert (table.block_id, table.status, table.old_source) == ("b-t001", "changed", "| 가 | 나 |\n|---|---|\n| 1 | 2 |")
    assert ("del", "2") in table.words and ("add", "3") in table.words
    assert table.new_html.startswith('<table class="md-table" data-line="6" data-block-id="b-t001">')
    assert (step.block_id, step.status, step.new_source) == ("b-s001", "same", "1. 칭량한다.")
    assert step.new_html.startswith("<ol") and 'data-block-id="b-s001"' in step.new_html and "{#" not in step.new_html


def test_the_widths_and_alignment_of_a_table_are_not_a_change() -> None:
    """The delimiter row is how the table looks (S28) — dragging a column border must not send a reviewer looking for what changed."""
    head = "{#b-t001}\n| 가 | 나 |\n"
    old = head + "|---|---|\n| 1 | 2 |\n\n1. 단계 {#b-s001}\n\n   {#b-t002}\n   | 다 | 라 |\n   |---|---|\n   | 3 | 4 |\n"
    new = old.replace("|---|---|\n| 1", "| ---- | ----------------: |\n| 1").replace("   |---|---|", "   |--|--------|")

    def compare(before: str, after: str) -> dict[str | None, BlockDiff]:
        return {diff.block_id: diff for diff in compare_documents(parse_document(before), parse_document(after), icons={}, old_steps="clause", new_steps="clause")}

    same, edited = compare(old, new), compare(old, new.replace("| 2 |", "| 5 |").replace("| 4 |", "| 6 |"))

    assert {diff.status for diff in same.values()} == {"same"}
    assert 'style="width:20%"' in same["b-t001"].new_html and 'style="width:50%"' in same["b-t001"].old_html  # each side is drawn as it was
    for block_id, numbers in (("b-t001", ("2", "5")), ("b-t002", ("4", "6"))):
        assert [word for word in edited[block_id].words if word[0] != "same"] == [("del", numbers[0]), ("add", numbers[1])]  # not the dashes
    assert edited["b-t001"].new_source.split("\n")[1] == "| ---- | ----------------: |"  # the source is shown as it is written
    assert compare("| 가 | 나 |\n| 1 | 2 | {#b-t001}\n", head + "|---|---|\n| 1 | 2 |\n")["b-t001"].status == "changed"  # the same lines read as text until they became a table


def test_compare_words_on_a_long_table() -> None:
    """낱말 비교는 바뀐 줄 안에서만 — 1,000줄 표의 칸 하나가 바뀌면 그 칸만 지움 · 더함, 이어 붙이면 양쪽 원문 그대로."""
    rows = "\n".join(f"| 행 {row} | 값 {row} | mg |" for row in range(1000))
    old = parse_document("{#b-t001}\n| 구분 | 값 | 단위 |\n|---|---|---|\n" + rows + "\n")
    new = parse_document("{#b-t001}\n| 구분 | 값 | 단위 |\n|---|---|---|\n" + rows.replace("| 값 50 |", "| 값 5000 |") + "\n")
    rewritten = parse_document("{#b-t001}\n| 구분 | 값 | 단위 |\n|---|---|---|\n" + rows.replace("행", "줄") + "\n")

    [_, table] = compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause")
    [_, whole] = compare_documents(old, rewritten, icons={}, old_steps="clause", new_steps="clause")

    assert [word for word in table.words if word[0] != "same"] == [("del", "50"), ("add", "5000")]
    for diff in (table, whole):
        assert "".join(text for side, text in diff.words if side != "add") == diff.old_source
        assert "".join(text for side, text in diff.words if side != "del") == diff.new_source


def test_compare_words_skip_line_matching_on_a_huge_block() -> None:
    """줄 수의 곱이 한도를 넘는 블록은 줄 비교도 건너뛴다 — 같은 줄이 많으면 줄 비교도 제곱으로 느려져 한 요청이 단일 워커를 붙든다."""
    lines = ["가"] * 5000
    old = parse_document("\n".join(lines) + " {#b-p001}\n")
    new = parse_document("\n".join([*lines[:2500], "나", *lines[2501:]]) + " {#b-p001}\n")

    [_, block] = compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause")

    assert block.status == "changed"
    assert block.words == [("del", block.old_source), ("add", block.new_source)]


def test_a_drawn_block_keeps_the_list_around_it_and_its_own_number() -> None:
    parsed = parse_document("1. 가 {#b-s001}\n2. 나 :icon[goggles] {#b-s002}\n")
    icons = {"goggles": IconView("goggles", "goggles", "official", "보안경")}

    html = draw(parsed, "b-s002", icons)
    plain = render_blocks_html(parsed, build_doc_tree(parsed, steps="plain"), icons=icons)["b-s002"]

    assert html.startswith('<ol class="md-steps" data-line="0"><li data-line="1"><span class="md-number">2</span><div class="md-step"><p data-line="1" data-block-id="b-s002">나 ')
    assert plain.startswith('<ol data-line="0" start="2"><li data-line="1"><p data-line="1" data-block-id="b-s002">나 ')
    assert 'data-icon-key="goggles"' in html and "가" not in html and "data-depth" not in html + plain


def test_only_the_first_block_of_a_step_carries_its_number() -> None:
    """The pair view cuts a step into rows — the row of a Why box used to repeat the number of its step."""
    source = "# A\n\n1. 가 {#b-s001}\n2. 나 {#b-s002}\n\n   ::: why\n   까닭 {#b-s003}\n   :::\n\n   1. 속 {#b-s004}\n\n      뒤 {#b-s005}\n\n- 점 {#b-s006}\n\n  1. 점 속 {#b-s007}\n\n     뒤 {#b-s008}\n"
    parsed = parse_document(source)
    empty = '<span class="md-number"></span>'

    assert draw(parsed, "b-s003") == (
        f'<ol class="md-steps" data-line="2"><li data-line="3">{empty}<div class="md-step"><div class="md-box md-box-why" data-line="5"><div class="md-box-label">Why</div>'
        '<p data-line="6" data-block-id="b-s003">까닭</p></div></div></li></ol>'
    )
    assert [draw(parsed, block_id).count(empty) for block_id in ("b-s001", "b-s002", "b-s004", "b-s005")] == [0, 0, 1, 2]
    assert ">1.2.1</span>" in draw(parsed, "b-s004")
    assert [draw(parsed, block_id).count('<li class="md-continued"') for block_id in ("b-s006", "b-s007", "b-s008")] == [0, 1, 2]


def test_a_number_that_only_moved_is_not_a_change() -> None:
    old = "# A {#b-a001}\n\n1. 가 {#b-s001}\n2. 나 {#b-s002}\n\n   까닭 {#b-s003}\n3. 다 {#b-s004}\n\n# B {#b-a002}\n"
    new = "# 새 장 {#b-n001}\n\n# A {#b-a001}\n\n1. 새 단계 {#b-n002}\n2. 가 {#b-s001}\n10. 나 {#b-s002}\n\n    까닭 {#b-s003}\n11. 다 바뀜 {#b-s004}\n\n# B {#b-a002}\n"

    diffs = {diff.block_id: diff for diff in compare_documents(parse_document(old), parse_document(new), icons={}, old_steps="clause", new_steps="clause")}

    assert {block_id: diff.status for block_id, diff in diffs.items()} == {
        "front-matter": "same", "b-n001": "added", "b-a001": "same", "b-n002": "added", "b-s001": "same", "b-s002": "same", "b-s003": "same", "b-s004": "changed", "b-a002": "same",
    }  # fmt: skip
    assert ">1</span>" in diffs["b-a001"].old_html and ">2</span>" in diffs["b-a001"].new_html  # each side shows the number of its own revision
    assert [word for word in diffs["b-s004"].words if word[0] != "same"] == [("add", " "), ("add", "바뀜")]  # not "3." and "11."


def test_switching_the_number_of_a_heading_off_or_on_is_a_change() -> None:
    """The words are the same, but a reader sees another title — the heading is a change in the preview and in the source, and the chapters that only got another number are not."""
    numbered = "# 작업 지시 {#b-h001}\n\n# 준비 {#b-h002}\n\n1. 켠다. {#b-p001}\n"
    plain = numbered.replace("{#b-h001}", "{#b-h001 .ai-draft .no-number}")

    def compare(old: str, new: str) -> list[BlockDiff]:
        return compare_documents(parse_document(old), parse_document(new), icons={}, old_steps="clause", new_steps="clause")

    off, on = compare(numbered, plain), compare(plain, numbered)

    assert [(diff.block_id, diff.status) for diff in off] == [("front-matter", "same"), ("b-h001", "changed"), ("b-h002", "same"), ("b-p001", "same")]
    assert (off[1].old_source, off[1].new_source) == ("# 작업 지시", "# 작업 지시 {.no-number}")
    assert [word for word in off[1].words or [] if word[0] != "same"] == [("add", " "), ("add", "{.no-number}")]
    assert [word for word in on[1].words or [] if word[0] != "same"] == [("del", " "), ("del", "{.no-number}")]
    assert '<span class="md-number">1</span>' in (off[1].old_html or "") and "md-number" not in (off[1].new_html or "")
    assert compare(plain, plain.replace(" .ai-draft", ""))[1].status == "same"  # confirming a draft changes nothing a reader sees


def test_a_step_that_moved_into_another_list_is_a_change() -> None:
    def compare(old: str, new: str) -> str:
        return compare_documents(parse_document(old), parse_document(new), icons={}, old_steps="clause", new_steps="clause")[-1].status

    assert compare("1. 가\n2. 나 {#b-s001}\n", "1. 가\n   1. 나 {#b-s001}\n") == "changed"
    assert compare("- 나 {#b-s001}\n", "1. 나 {#b-s001}\n") == "changed"
    assert compare("- 나 {#b-s001}\n", "* 나 {#b-s001}\n") == "same"


def test_compare_api_snapshot_vs_revision(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    created = get_source(client, ids, "qa.member")["source"]
    save_and_read(client, ids, created.replace("# 목적", "# 목적과 원칙") + "\n새 문단\n")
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
    assert (blocks[1]["old_source"], blocks[1]["new_source"]) == ("# 목적", "# 목적과 원칙")
    assert ["add", "원칙"] in blocks[1]["words"] and blocks[1]["new_html"].startswith('<div class="md-clause"><span class="md-number">1</span><h1')
    assert blocks[-1]["new_source"] == "새 문단" and blocks[-1]["block_id"].startswith("b-")
    assert (cross.status_code, cross.json()["detail"]["code"]) == (422, "compare_other_document")
    assert (wrong_lang.status_code, wrong_lang.json()["detail"]["code"]) == (404, "snapshot_not_found")
    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "revision_not_found")
    assert (no_snapshot.status_code, no_snapshot.json()["detail"]["code"]) == (404, "snapshot_not_found")
    assert bad_ref.status_code == 422


def test_only_the_asked_blocks_are_drawn_the_same_as_in_the_whole() -> None:
    parsed = parse_document("# A {#b-a001}\n\n1. 가 {#b-p001}\n2. 나 {#b-p002}\n")

    tree = build_doc_tree(parsed, steps="clause")

    whole = render_blocks_html(parsed, tree, icons={})

    assert render_blocks_html(parsed, tree, icons={}, only={"b-p002", "b-nope"}) == {"b-p002": whole["b-p002"]} and list(whole) == ["b-a001", "b-p001", "b-p002"]
