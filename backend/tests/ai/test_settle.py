"""Confirming and discarding drafts (D74) — by the text the person saw, without a model, and only by the author of that language."""

from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.ai import drafts
from app.dialect import DRAFT_MARK, parse_document
from app.settings import settings
from tests.ai import FakeModel
from tests.ai.test_drafts import KO, get_pair_rows, get_state, list_failed, list_reasons, make_revision, model, post_draft, read_body, save_as, set_state
from tests.documents import DocIds, as_user, get_source, post_doc, run_async
from tests.documents.test_languages import save_text
from tests.documents.test_lifecycle import read_code

__all__ = ["model"]  # 고정물을 들인다

DRAFTED = "Turn on the scale. {#b-p001 .ai-draft}\n\nWeigh for 30 minutes. {#b-p002 .ai-draft}\n\nWrite the result. {#b-p003}\n"


def post_settle(client: TestClient, ids: DocIds, action: str, blocks: dict[str, str], *, lang: str = "en", login_id: str = "qa.member") -> httpx2.Response:
    body = {"action": action, "blocks": [{"block_id": block_id, "hash": text_hash} for block_id, text_hash in blocks.items()]}
    return client.post(f"/api/revisions/{ids.revision_id}/sources/{lang}/drafts", headers=as_user(login_id), json=body)


def read_hashes(client: TestClient, ids: DocIds, *block_ids: str, lang: str = "en") -> dict[str, str]:
    rows = get_pair_rows(client, ids)
    return {block_id: rows[block_id][lang]["hash"] for block_id in block_ids}


def read_answer(response: httpx2.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    return response.json()


def test_confirming_takes_the_mark_away_and_nothing_else_with_ai_off(client: TestClient) -> None:
    ids = make_revision(client, en=DRAFTED)
    assert not settings.ai_enabled

    answer = read_answer(post_settle(client, ids, "confirm", read_hashes(client, ids, "b-p001")))

    assert read_body(client, ids) == DRAFTED.replace("b-p001 .ai-draft", "b-p001")
    assert answer["changed"] == [] and answer["rows"] == [get_pair_rows(client, ids)["b-p001"]] and answer["rows"][0]["en"]["is_draft"] is False
    assert answer["state"] == get_state(client, ids) and answer["state"]["is_on"] is False


def test_a_chapter_is_confirmed_in_one_request_and_a_blocked_check_is_gone(client: TestClient) -> None:
    ko = "# 1 목적 {#b-h001}\n\n저울을 켠다. {#b-p001}\n\n# 2 절차 {#b-h002}\n\n저울을 끈다. {#b-p002}\n\n기록한다. {#b-p003}\n"
    en = "# 1 Purpose {#b-h001}\n\nTurn on. {#b-p001 .ai-draft}\n\n# 2 Procedures {#b-h002}\n\nTurn off. {#b-p002 .ai-draft}\n\nRecord. {#b-p003 .ai-draft}\n"
    ids = make_revision(client, ko, en)

    chapter = [row for row in get_pair_rows(client, ids).values() if row["chapter"] == "b-h002" and row["en"]["is_draft"]]
    answer = read_answer(post_settle(client, ids, "confirm", {row["block_id"]: row["en"]["hash"] for row in chapter}))

    assert [row["block_id"] for row in answer["rows"]] == ["b-p002", "b-p003"]
    assert [block.id for block in parse_document(read_body(client, ids)).blocks if block.is_draft] == ["b-p001"]


def test_the_chapter_of_a_row_is_the_first_level_title_above_it(client: TestClient) -> None:
    ko = "머리말 {#b-p000}\n\n# 1 목적 {#b-h001}\n\n## 1.1 안전 {#b-h011}\n\n글 {#b-p001}\n\n# 2 범위 {#b-h002}\n\n글 {#b-p002}\n"
    ids = make_revision(client, ko)

    chapters = {block_id: row["chapter"] for block_id, row in get_pair_rows(client, ids).items()}

    assert chapters == {
        "front-matter": None, "b-p000": None, "b-h001": "b-h001", "b-h011": "b-h001", "b-p001": "b-h001", "b-h002": "b-h002", "b-p002": "b-h002"
    }


def test_text_that_changed_after_it_was_read_is_not_confirmed(client: TestClient) -> None:
    ids = make_revision(client, en=DRAFTED)
    seen = read_hashes(client, ids, "b-p001", "b-p002")
    run_async(client, lambda: save_as(ids, "en", lambda source: source.replace("30 minutes", "30 hours")))

    answer = read_answer(post_settle(client, ids, "confirm", {**seen, "b-gone": "0" * 16}))

    assert answer["changed"] == ["b-p002", "b-gone"] and [row["block_id"] for row in answer["rows"]] == ["b-p001", "b-p002"]
    assert "30 hours" in answer["rows"][1]["en"]["html"] and answer["rows"][1]["en"]["is_draft"]  # the screen shows what is there now
    assert "Weigh for 30 hours. {#b-p002 .ai-draft}" in read_body(client, ids)


@pytest.mark.parametrize("change", [("Weigh for 30 minutes.", "Weigh  for 30 minutes."), ("Weigh for 30 minutes.", "**Weigh** for 30 minutes.")])
def test_the_hash_is_of_the_words(client: TestClient, change: tuple[str, str]) -> None:
    ids = make_revision(client, en=DRAFTED)
    before = read_hashes(client, ids, "b-p002")
    run_async(client, lambda: save_as(ids, "en", lambda source: source.replace(*change)))

    assert read_hashes(client, ids, "b-p002") == before


def test_the_hash_does_not_follow_the_clause_number(client: TestClient) -> None:
    body = "## %s 안전 {#b-h001}\n\n%s 일곱 마디 {#b-p001}\n\n%s 원료 {#b-p002}\n"
    first, second = (make_revision(client, body % numbers) for numbers in (("1.1", "1.1.1.1.1.1.1", "5.1"), ("2.3", "2.3.1.1.1.1.4", "5.2")))

    ours, theirs = (read_hashes(client, ids, "b-h001", "b-p001", "b-p002", lang="ko") for ids in (first, second))

    assert ours["b-h001"] == theirs["b-h001"] and ours["b-p001"] == theirs["b-p001"]
    assert ours["b-p002"] != theirs["b-p002"]  # "5.1" at the start of an ordinary paragraph is text


def test_discarding_puts_the_copy_back_and_it_can_be_drafted_again(client: TestClient, model: FakeModel) -> None:
    ids = make_revision(client)
    assert list_failed(post_draft(client, ids, ["b-p001", "b-p002"])) == {}

    answer = read_answer(post_settle(client, ids, "discard", read_hashes(client, ids, "b-p001")))

    assert read_body(client, ids).split("\n\n")[:2] == ["저울을 켠다. {#b-p001}", "word 30 minutes  word word. {#b-p002 .ai-draft}"]
    assert answer["changed"] == [] and answer["rows"][0]["en"]["can_draft"] and not answer["rows"][0]["en"]["is_draft"]
    assert answer["state"]["drafts"][0]["batches"] == [["b-p001", "b-p003"]]


def test_a_discarded_block_that_was_missing_stays_as_a_copy(client: TestClient, model: FakeModel) -> None:
    ids = make_revision(client, en="Turn on the scale. {#b-p001}\n\nWrite the result. {#b-p003}\n")
    assert list_failed(post_draft(client, ids, ["b-p002"])) == {}

    read_answer(post_settle(client, ids, "discard", read_hashes(client, ids, "b-p002")))

    assert read_body(client, ids) == "Turn on the scale. {#b-p001}\n\n원료를 30분 동안 칭량한다. {#b-p002}\n\nWrite the result. {#b-p003}\n"


def test_confirmed_text_is_not_thrown_away_and_confirming_twice_is_fine(client: TestClient) -> None:
    ids = make_revision(client, en=DRAFTED)
    seen = read_hashes(client, ids, "b-p001", "b-p003")
    version = get_source(client, ids, "qa.member", "en")["version"]

    assert read_answer(post_settle(client, ids, "discard", {"b-p003": seen["b-p003"]}))["changed"] == ["b-p003"]  # a person wrote or confirmed it
    assert read_answer(post_settle(client, ids, "confirm", seen))["changed"] == []
    assert read_answer(post_settle(client, ids, "confirm", seen))["changed"] == []

    assert get_source(client, ids, "qa.member", "en")["version"] == version + 1  # only the one that changed something was saved
    assert DRAFT_MARK not in read_body(client, ids).split("\n\n")[0]


def test_a_draft_whose_original_was_deleted_is_reported_as_changed(client: TestClient) -> None:
    ids = make_revision(client, en=DRAFTED)
    seen = read_hashes(client, ids, "b-p001")
    run_async(client, lambda: save_as(ids, "ko", lambda source: source.replace("저울을 켠다. {#b-p001}\n\n", "")))

    assert read_answer(post_settle(client, ids, "discard", seen))["changed"] == ["b-p001"] and read_body(client, ids) == DRAFTED


def test_a_save_in_between_is_kept_by_a_confirm(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_revision(client, en=DRAFTED)
    seen = read_hashes(client, ids, "b-p001")
    real, saved = drafts._plan_settle, []

    def save_while_planning(*args: Any) -> Any:
        if not saved:
            saved.append(True)
            client.portal.call(save_as, ids, "en", lambda source: source.replace("Write the result.", "Write down the result."))  # type: ignore[union-attr]
        return real(*args)

    monkeypatch.setattr(drafts, "_plan_settle", save_while_planning)

    assert read_answer(post_settle(client, ids, "confirm", seen))["changed"] == []
    assert read_body(client, ids) == DRAFTED.replace("b-p001 .ai-draft", "b-p001").replace("Write the result.", "Write down the result.")


def test_the_save_that_brings_lost_marks_back_does_not_undo_a_confirm_or_a_discard(client: TestClient) -> None:
    """The save marks a draft's text again when it turns up without its mark (D73) — a marker left without one is a person's answer."""
    twin = "Turn the scale on and wait until the display is steady before you weigh anything."
    ko = "저울을 켜고 표시가 멈출 때까지 기다린 뒤에 잰다. {#b-p001}\n\n저울을 켜고 표시가 멈출 때까지 기다린 뒤에 잰다. {#b-p002}\n\n결과를 적는다. {#b-p003}\n"
    ids = make_revision(client, ko, f"{twin} {{#b-p001 .ai-draft}}\n\n{twin} {{#b-p002 .ai-draft}}\n\n{twin} {{#b-p003 .ai-draft}}\n")
    seen = read_hashes(client, ids, "b-p001", "b-p002")

    assert read_answer(post_settle(client, ids, "confirm", {"b-p001": seen["b-p001"]}))["changed"] == []
    assert read_answer(post_settle(client, ids, "discard", {"b-p002": seen["b-p002"]}))["changed"] == []
    run_async(client, lambda: save_as(ids, "en", lambda source: source + "\nA new line. {#b-p004}\n"))  # and the next save looks again

    assert read_body(client, ids) == f"{twin} {{#b-p001}}\n\n저울을 켜고 표시가 멈출 때까지 기다린 뒤에 잰다. {{#b-p002}}\n\n{twin} {{#b-p003 .ai-draft}}\n\nA new line. {{#b-p004}}\n"


def test_confirming_leaves_no_ai_snapshot(client: TestClient) -> None:
    ids = make_revision(client, en=DRAFTED)

    read_answer(post_settle(client, ids, "confirm", read_hashes(client, ids, "b-p001")))

    assert "ai_draft" not in list_reasons(client, ids)


def test_only_the_author_of_that_language_on_a_draft_revision(client: TestClient, sysadmin: None) -> None:
    ids, single = make_revision(client, en=DRAFTED, second_author="qa.lead"), post_doc(client, "qa.member")
    seen = read_hashes(client, ids, "b-p001")
    save_text(client, single, "글 {#b-p001 .ai-draft}\n")

    for login_id in ("qa.member", "dev.admin", "prod.member"):
        assert read_code(post_settle(client, ids, "confirm", seen, login_id=login_id)) == (403, "not_author")
    assert read_code(post_settle(client, single, "confirm", seen, lang="ko")) == (409, "pairs_need_two_langs")
    assert read_code(post_settle(client, DocIds(0, 999999), "confirm", seen)) == (404, "revision_not_found")
    run_async(client, lambda: set_state(ids, "frozen"))
    assert read_code(post_settle(client, ids, "confirm", seen, login_id="qa.lead")) == (409, "revision_not_draft")
    for body in ({"action": "keep", "blocks": [{"block_id": "b-p001", "hash": "x"}]}, {"action": "confirm", "blocks": []}, {"action": "confirm", "blocks": [{"block_id": "b-p001"}]}):
        assert client.post(f"/api/revisions/{ids.revision_id}/sources/en/drafts", headers=as_user("qa.lead"), json=body).status_code == 422
    assert get_source(client, ids, "qa.member", "en")["source"].endswith(DRAFTED) and read_body(client, ids, "ko") == KO
