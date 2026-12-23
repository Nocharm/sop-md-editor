"""AI draft mark through the API (D73, D74) — the preview marks and offers the confirm fix, an unconfirmed draft blocks freezing even when an edit took its marker, a save
and a restore keep the mark, a second language copies the text without it, and a block that differs only in its mark compares as the same."""

from fastapi.testclient import TestClient

from app.dialect import DRAFT_MARK, parse_document
from app.documents.compare import compare_documents
from tests.checks import post_preview
from tests.documents import DocIds, apply_utf16_edits, as_user, get_source, post_doc, put_source, run_async, save_and_read, source_url
from tests.documents.test_snapshots import add_unmarked_snapshot
from tests.documents.test_languages import post_source
from tests.documents.test_lifecycle import build_clean_source, get_pdf, get_revision, make_doc_no, post_freeze, read_code
from tests.pdf import read_pdf_text

DRAFT_BODY = "칭량은 ±0.5% 이내로 한다. {#b-d001 .ai-draft}\n"


def create_draft_revision(client: TestClient, login_id: str = "qa.member") -> tuple[DocIds, str]:
    """A saved source whose only unconfirmed draft is the last paragraph — the save added the other markers."""
    ids = post_doc(client, login_id)
    saved = save_and_read(client, ids, build_clean_source(make_doc_no(), body=DRAFT_BODY), login_id)
    assert [block.id for block in parse_document(saved).blocks if block.is_draft] == ["b-d001"]
    return ids, saved


def test_preview_marks_the_draft_and_gives_the_confirm_fix_in_utf16(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    source = "😀 이 글은 AI가 썼다. {#b-d001 .ai-draft}\n"

    body = post_preview(client, ids, source).json()

    assert 'data-block-id="b-d001" data-ai-draft="true"' in body["html"]
    assert [(block["id"], block["kind"]) for block in body["blocks"]] == [("b-d001", "paragraph")]
    draft = next(check for check in body["checks"] if check["code"] == "ai_draft")
    assert (draft["severity"], draft["block_id"], draft["args"], draft["line"]) == ("block", "b-d001", {}, 0)
    assert apply_utf16_edits(source, draft["fix"]) == "😀 이 글은 AI가 썼다. {#b-d001}\n"


def test_an_unconfirmed_draft_blocks_freezing_until_it_is_confirmed(client: TestClient) -> None:
    ids, source = create_draft_revision(client)

    blocked = post_freeze(client, ids.revision_id, "qa.member")

    assert read_code(blocked) == (409, "checks_blocking")
    assert [(issue["code"], issue["lang"]) for issue in blocked.json()["detail"]["issues"]] == [("ai_draft", "ko")]
    assert get_revision(client, ids.revision_id)["state"] == "draft"
    fixed = save_and_read(client, ids, source.replace(DRAFT_MARK, ""))  # the confirm fix, saved like any edit
    assert ".ai-draft" not in fixed
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    assert ".ai-draft" not in read_pdf_text(get_pdf(client, ids.revision_id).content)


def test_a_draft_that_lost_its_marker_comes_back_marked_and_still_blocks_freezing(client: TestClient) -> None:
    ids, source = create_draft_revision(client)
    typed = source.replace(" {#b-d001 .ai-draft}", "") + "\n내가 쓴 문단. {#b-d001 .ai-draft}\n"  # Enter in front of the marker: it went on with the person's paragraph

    saved = put_source(client, ids, "qa.member", typed, base=get_source(client, ids, "qa.member")["version"])

    assert saved.status_code == 200, saved.text
    stored = get_source(client, ids, "qa.member")["source"]
    assert apply_utf16_edits(typed, saved.json()["id_edits"]) == stored  # the editor lays the mark on its own text
    [ai, person] = [block for block in parse_document(stored).blocks if block.is_draft]
    assert (ai.id not in ("b-d001", None), person.id) == (True, "b-d001") and "칭량은 ±0.5% 이내로 한다. {#" + str(ai.id) + " .ai-draft}" in stored
    blocked = post_freeze(client, ids.revision_id, "qa.member")
    assert read_code(blocked) == (409, "checks_blocking")
    assert [issue["code"] for issue in blocked.json()["detail"]["issues"]] == ["ai_draft", "ai_draft"]
    save_and_read(client, ids, stored.replace(DRAFT_MARK, ""))
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200


def test_the_draft_pdf_prints_the_same_text_with_or_without_the_mark(client: TestClient) -> None:
    ids, source = create_draft_revision(client)
    marked = read_pdf_text(get_pdf(client, ids.revision_id).content)

    save_and_read(client, ids, source.replace(DRAFT_MARK, ""))

    assert marked == read_pdf_text(get_pdf(client, ids.revision_id).content)


def test_a_save_keeps_the_mark_of_a_copied_block_and_a_restore_brings_it_back(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    source = build_clean_source(make_doc_no(), body=DRAFT_BODY + "\n" + DRAFT_BODY)

    saved = save_and_read(client, ids, source)

    blocks = [block for block in parse_document(saved).blocks if block.id and block.id.startswith("b-") and block.is_draft]
    assert len(blocks) == 2 and blocks[0].id == "b-d001" and blocks[1].id != "b-d001"  # the copy got a new id and kept the mark
    snapshot_id = run_async(client, lambda: add_unmarked_snapshot(ids, saved))  # an older save of the same text, kept in the history
    save_and_read(client, ids, saved.replace(DRAFT_MARK, ""))
    version = get_source(client, ids, "qa.member")["version"]

    restored = client.post(source_url(ids) + "/restore", headers=as_user("qa.member"), json={"snapshot_id": snapshot_id, "base_version": version})

    assert restored.status_code == 200 and restored.json()["id_edits"] == [], restored.text
    assert get_source(client, ids, "qa.member")["source"] == saved


def test_the_second_language_copies_the_text_without_the_mark(client: TestClient) -> None:
    ids, source = create_draft_revision(client)

    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201

    en = get_source(client, ids, "qa.member", "en")["source"]
    assert ".ai-draft" not in en and "{#b-d001}" in en
    assert get_source(client, ids, "qa.member")["source"] == source
    base = get_source(client, ids, "qa.member", "en")["version"]
    assert put_source(client, ids, "qa.member", en, base=base, lang="en").status_code == 200


def test_a_block_that_differs_only_in_its_mark_compares_as_the_same() -> None:
    plain = parse_document("# A {#b-a001}\n\n칭량한다. {#b-p001}\n\n{#b-t001}\n| a |\n|---|\n| 1 |\n")
    marked = parse_document("# A {#b-a001 .ai-draft}\n\n칭량한다. {#b-p001 .ai-draft}\n\n{#b-t001 .ai-draft}\n| a |\n|---|\n| 1 |\n")

    for old, new in ((plain, marked), (marked, plain)):
        diffs = compare_documents(old, new, icons={}, old_steps="clause", new_steps="clause")
        assert [(diff.block_id, diff.status) for diff in diffs] == [("front-matter", "same"), ("b-a001", "same"), ("b-p001", "same"), ("b-t001", "same")]
        assert all(diff.words is None for diff in diffs)
        assert (diffs[2].old_source, diffs[2].new_source) == ("칭량한다.", "칭량한다.")
    changed = compare_documents(plain, parse_document("# A {#b-a001}\n\n칭량한다 정확히. {#b-p001 .ai-draft}\n"), icons={}, old_steps="clause", new_steps="clause")
    assert [(diff.block_id, diff.status) for diff in changed if diff.block_id == "b-p001"] == [("b-p001", "changed")]
