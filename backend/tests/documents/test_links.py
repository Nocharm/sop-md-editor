"""Links inside a document through the API — the save step writes the new numbers, the next revision keeps the links, and a comparison does not call a moved number a change."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import SessionLocal
from app.dialect import parse_document
from app.documents.compare import compare_documents
from tests.documents import FRONT, DocIds, apply_utf16_edits, as_user, get_source, list_snapshots, post_doc, put_source, run_async, save_and_read, source_url
from tests.documents.test_languages import post_source
from tests.documents.test_lifecycle import build_clean_source, freeze_and_publish, make_doc_no, post_next_revision

BODY = "# 준비 {#b-c001}\n\n# 절차 {#b-c002}\n\n## 세척 {#b-c003}\n\n1. 헹군다. {#b-s001}\n\n😀 건조는 [2.1.1](#b-s001)과 [2.1 세척](#b-c003)에 따른다. {#b-p001}\n"
MOVED = BODY.replace("# 준비 {#b-c001}\n", "# 준비 {#b-c001}\n\n# 자재 {#b-c004}\n")  # 앞에 장이 하나 는다


def preview(client: TestClient, revision_id: int, source: str) -> str:
    response = client.post(f"/api/revisions/{revision_id}/preview", headers=as_user("qa.member"), json={"lang": "ko", "source": source})
    assert response.status_code == 200, response.text
    return response.json()["html"]


def test_a_save_writes_the_new_numbers_as_part_of_its_edits(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    assert save_and_read(client, ids, FRONT + BODY) == FRONT + BODY  # the numbers are right already
    version = get_source(client, ids, "qa.member")["version"]
    typed = FRONT + MOVED + "\n새 문단\n"

    answer = put_source(client, ids, "qa.member", typed, base=version).json()

    stored = get_source(client, ids, "qa.member")["source"]
    assert apply_utf16_edits(typed, answer["id_edits"]) == stored
    assert "😀 건조는 [3.1.1](#b-s001)과 [3.1 세척](#b-c003)에 따른다. {#b-p001}" in stored
    assert [edit["text"] for edit in answer["id_edits"]][:2] == ["3.1.1", "3.1"] and answer["id_edits"][2]["text"].startswith(" {#b-")
    assert put_source(client, ids, "qa.member", stored, base=version + 1).json()["id_edits"] == []


def test_the_preview_shows_the_new_number_before_it_is_saved(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    html = preview(client, ids.revision_id, FRONT + MOVED)

    assert '<a class="md-ref" href="#b-s001" data-ref="b-s001">3.1.1</a>과 <a class="md-ref" href="#b-c003" data-ref="b-c003">3.1 세척</a>' in html


def test_a_restored_text_comes_back_with_its_own_numbers(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + BODY)
    run_async(client, lambda: close_autosaves(ids))
    assert "[3.1.1](#b-s001)" in save_and_read(client, ids, FRONT + MOVED)
    [first] = [snapshot for snapshot in list_snapshots(client, ids) if snapshot["version"] == 2]

    restored = client.post(source_url(ids) + "/restore", headers=as_user("qa.member"), json={"snapshot_id": first["id"], "base_version": 3})

    assert restored.status_code == 200 and restored.json()["id_edits"] == []
    assert get_source(client, ids, "qa.member")["source"] == FRONT + BODY


async def close_autosaves(ids: DocIds) -> None:
    """열린 자동 저장의 창을 닫는다 — 다음 저장이 그 기록을 덮지 않게."""
    async with SessionLocal() as session:
        await session.execute(text("UPDATE source_snapshots SET window_started_at = NULL WHERE source_id IN (SELECT id FROM revision_sources WHERE revision_id = :rid)"), {"rid": ids.revision_id})
        await session.commit()


def test_the_second_language_keeps_the_links(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + BODY)

    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201

    copied = get_source(client, ids, "qa.member", "en")["source"]
    assert copied.endswith(BODY)
    codes = [issue["code"] for issue in client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user("qa.member"), json={"lang": "en", "source": copied}).json()["checks"]]
    assert "link_target_missing" not in codes


def test_the_next_revision_keeps_its_links_working(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    body = "## 세척 {#b-c003}\n\n1. 헹군다. {#b-s001}\n\n건조는 [4.1.1](#b-s001)에 따른다. {#b-p001}\n"
    save_and_read(client, ids, build_clean_source(make_doc_no(), body=body))
    freeze_and_publish(client, ids)

    opened = post_next_revision(client, ids.document_id, "qa.member")

    assert opened.status_code == 201, opened.text
    revision_id = opened.json()["id"]
    source = client.get(f"/api/revisions/{revision_id}/sources/ko", headers=as_user("qa.member")).json()["source"]
    assert source.endswith(body) and 'data-ref="b-s001">4.1.1</a>' in preview(client, revision_id, source)
    moved = source.replace("1. 헹군다.", "1. 새 단계\n2. 헹군다.")
    assert 'data-ref="b-s001">4.1.2</a>' in preview(client, revision_id, moved)
    saved = client.put(f"/api/revisions/{revision_id}/sources/ko", headers=as_user("qa.member"), json={"source": moved, "base_version": 1})
    assert "4.1.2" in [edit["text"] for edit in saved.json()["id_edits"]]


def test_a_moved_number_in_a_label_is_not_a_change() -> None:
    old, new = parse_document(BODY), parse_document(MOVED.replace("[2.1.1]", "[3.1.1]").replace("[2.1 세척]", "[3.1 세척]"))

    diffs = {diff.block_id: diff for diff in compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause")}

    assert {block_id: diff.status for block_id, diff in diffs.items() if diff.status != "same"} == {"b-c004": "added"}
    paragraph = diffs["b-p001"]
    assert ">2.1.1</a>" in (paragraph.old_html or "") and ">3.1.1</a>" in (paragraph.new_html or "")
    assert "[2.1.1]" in (paragraph.old_source or "") and "[3.1.1]" in (paragraph.new_source or "")


def test_a_real_change_next_to_a_moved_number_shows_only_itself() -> None:
    old, new = parse_document(BODY), parse_document(MOVED.replace("[2.1.1]", "[3.1.1]").replace("[2.1 세척]", "[3.1 세척]").replace("건조는", "냉각은"))

    [changed] = [diff for diff in compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause") if diff.status == "changed"]

    assert changed.block_id == "b-p001" and [word for word in changed.words or () if word[0] != "same"] == [("del", "건조는"), ("add", "냉각은")]


def test_a_heading_without_a_number_is_compared_with_its_link_followed() -> None:
    """제목의 링크 번호만 밀린 것은 같고, 번호를 끈 것만 바뀜이다 — 두 고침이 한 줄에 얹힌다."""
    linked = BODY.replace("## 세척 {#b-c003}", "## [1](#b-c001) 다음의 세척 {#b-c003%s}")
    moved = "# 앞 {#b-c000}\n\n" + linked.replace("[1]", "[2]")

    def compare(old: str, new: str) -> list[tuple[str | None, list[tuple[str, str]]]]:
        diffs = compare_documents(parse_document(old), parse_document(new), icons={}, old_steps="clause", new_steps="clause")
        return [(diff.block_id, [word for word in diff.words or [] if word[0] != "same"]) for diff in diffs if diff.status == "changed"]

    assert compare(linked % " .no-number", moved % " .no-number") == []
    assert compare(linked % "", moved % " .no-number") == [("b-c003", [("add", " "), ("add", "{.no-number}")])]


def test_another_target_or_other_words_are_a_change() -> None:
    def compare(text: str) -> list[str]:
        diffs = compare_documents(parse_document(BODY), parse_document(BODY.replace("[2.1.1](#b-s001)", text)), icons={}, old_steps="clause", new_steps="clause")
        return [diff.block_id or "" for diff in diffs if diff.status == "changed"]

    assert compare("[2.1](#b-c003)") == compare("[헹굼 단계](#b-s001)") == compare("2.1.1") == ["b-p001"]
    assert compare("[2.1.1](#b-s001)") == []
