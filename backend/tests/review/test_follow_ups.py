"""Follow-ups in the other language — what an accepted or applied change leaves behind, and what taking it back removes or asks for."""

from typing import Any

from fastapi.testclient import TestClient

from tests.documents import DocIds, as_user, get_source, put_source, save_and_read
from tests.review import (
    AUTHOR,
    OTHER,
    REVIEWER,
    call_thread,
    comment,
    get_overview,
    get_thread,
    list_threads,
    make_review,
    read_refusal,
    suggest,
    write_source,
)


def list_follow_ups(client: TestClient, ids: DocIds, login_id: str = OTHER) -> list[dict[str, Any]]:
    return [thread for thread in list_threads(client, ids, login_id)["threads"] if thread["kind"] == "follow_up"]


def test_an_accepted_change_asks_the_other_language_to_follow(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "±0.5%", "±0.3%")

    write_source(client, ids, thread["id"], "accept")

    [follow_up] = list_follow_ups(client, ids)
    assert follow_up["origin"] == {"thread_id": thread["id"], "lang": "ko", "quote": "±0.5%", "suggestion_text": "±0.3%", "is_undone": False}
    assert (follow_up["lang"], follow_up["state"], follow_up["round_no"], follow_up["created_by"]["login_id"]) == ("en", "open", 1, AUTHOR)
    assert (follow_up["quote"], follow_up["suggestion_text"], follow_up["apply_blocked"], follow_up["messages"]) == ("", None, None, [])
    anchor = follow_up["anchor"]
    assert (anchor["state"], anchor["block_id"], anchor["block_line"], anchor["text_start"]) == ("ok", "b-p001", 11, None) and anchor["source_from"] is not None
    assert follow_up["actions"] == ["resolve", "reply"] and get_overview(client, ids.revision_id)["open_counts"] == {"en": 1, "ko": 0}
    assert "±0.5%" in get_source(client, ids, OTHER, "en")["source"]  # 영어 원문은 그 작성자가 고친다

    done = call_thread(client, follow_up["id"], "resolve", OTHER, applied=True)

    assert (done.json()["state"], done.json()["is_applied"]) == ("resolved", True)
    assert len(list_threads(client, ids)["threads"]) == 2  # 따라 고칠 것이 또 따라 고칠 것을 만들지 않는다


def test_a_block_the_other_language_lacks_becomes_a_general_follow_up(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    english = get_source(client, ids, OTHER, "en")
    without = "\n".join(line for line in english["source"].split("\n") if "{#b-p001}" not in line)
    assert put_source(client, ids, OTHER, without, base=english["version"], lang="en").status_code == 200

    write_source(client, ids, thread["id"], "accept")

    [follow_up] = list_follow_ups(client, ids)
    assert (follow_up["anchor"]["state"], follow_up["anchor"]["block_id"]) == ("general", None)


def test_undoing_an_accept_removes_an_untouched_follow_up(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")

    write_source(client, ids, thread["id"], "unaccept")

    assert list_follow_ups(client, ids) == [] and get_overview(client, ids.revision_id)["open_counts"] == {"en": 0, "ko": 1}
    assert get_thread(client, ids, thread["id"], REVIEWER)["messages"][0]["actions"] == ["edit", "delete"]


def test_undoing_what_the_other_side_already_followed_asks_to_undo_it_there_too(client: TestClient) -> None:
    """한 짝에는 답이 달렸고, 한 짝은 따라 고쳐 닫았고, 한 짝은 고칠 것이 없다고 닫았다 — 조용히 사라지지 않는다."""
    ids = make_review(client, two_langs=True)
    answered, followed, declined = suggest(client, ids, "±0.5%", "±0.3%"), suggest(client, ids, "5분", "10분"), suggest(client, ids, "섞는다", "젓는다")
    for thread in (answered, followed, declined):
        write_source(client, ids, thread["id"], "accept")
    pairs = {thread["origin"]["thread_id"]: thread["id"] for thread in list_follow_ups(client, ids)}
    call_thread(client, pairs[answered["id"]], "messages", OTHER, body="영어도 고칠게요")
    call_thread(client, pairs[followed["id"]], "resolve", OTHER, applied=True)
    call_thread(client, pairs[declined["id"]], "resolve", OTHER, applied=False)

    for thread in (answered, followed, declined):
        write_source(client, ids, thread["id"], "unaccept")
    opening = get_thread(client, ids, answered["id"], REVIEWER)["messages"][0]
    edited = client.patch(f"/api/review/messages/{opening['id']}", headers=as_user(REVIEWER), json={"body": "", "suggestion_text": "±0.1%"})

    left = list_follow_ups(client, ids)
    opened = {thread["origin"]["thread_id"]: thread for thread in left if thread["state"] == "open"}
    assert set(opened) == {answered["id"], followed["id"]} and len(left) == 4
    assert opened[answered["id"]]["id"] == pairs[answered["id"]] and opened[followed["id"]]["id"] != pairs[followed["id"]]
    assert edited.status_code == 200
    assert opened[answered["id"]]["origin"] == {
        "thread_id": answered["id"], "lang": "ko", "quote": "±0.5%", "suggestion_text": "±0.3%", "is_undone": True  # 취소한 글 — 그 뒤 고친 제안이 아니라
    }
    assert (opened[followed["id"]]["origin"]["suggestion_text"], opened[followed["id"]]["origin"]["is_undone"]) == ("10분", True)
    assert opened[followed["id"]]["suggestion_text"] is None and opened[followed["id"]]["actions"] == ["resolve", "reply"]
    assert opening["actions"] == ["edit"]  # 따라 고칠 것이 가리키는 의견은 지우지 못한다
    assert read_refusal(client.delete(f"/api/review/messages/{opening['id']}", headers=as_user(REVIEWER))) == (409, {"code": "review_message_locked"})


def test_accepting_again_turns_the_undo_back_into_a_follow_up(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")
    [followed] = list_follow_ups(client, ids)
    call_thread(client, followed["id"], "resolve", OTHER, applied=True)
    write_source(client, ids, thread["id"], "unaccept")
    [undone] = [pair for pair in list_follow_ups(client, ids) if pair["state"] == "open"]

    write_source(client, ids, thread["id"], "accept")
    again = {pair["id"]: pair for pair in list_follow_ups(client, ids)}
    write_source(client, ids, thread["id"], "unaccept")
    [last] = [pair for pair in list_follow_ups(client, ids) if pair["state"] == "open"]
    call_thread(client, last["id"], "resolve", OTHER, applied=True)  # 그쪽도 되돌렸다
    write_source(client, ids, thread["id"], "accept")
    [waiting] = [pair for pair in list_follow_ups(client, ids) if pair["state"] == "open"]
    write_source(client, ids, thread["id"], "unaccept")

    assert set(again) == {followed["id"], undone["id"]} and again[undone["id"]]["origin"]["is_undone"] is False  # 새로 만들지 않는다
    assert again[undone["id"]]["origin"]["suggestion_text"] == "±0.3%" and last["origin"]["is_undone"] is True
    assert waiting["origin"]["is_undone"] is False
    assert [pair["state"] for pair in list_follow_ups(client, ids)] == ["resolved", "resolved"]  # 그쪽은 이미 되돌아가 있으니 시킬 것이 없다


def test_an_accept_whose_text_is_gone_leaves_its_follow_up_when_reopened(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")
    [before] = list_follow_ups(client, ids)
    save_and_read(client, ids, get_source(client, ids, AUTHOR)["source"].replace("±0.3%", "±0.2%"))

    assert call_thread(client, thread["id"], "reopen").status_code == 200

    [after] = list_follow_ups(client, ids)
    assert (after["id"], after["state"], after["origin"]["suggestion_text"], after["origin"]["is_undone"]) == (before["id"], "open", "±0.3%", True)


def test_a_comment_closed_as_applied_asks_once_and_thanks_do_not_take_it_back(client: TestClient) -> None:
    """"고맙습니다" 한 줄도 의견을 다시 연다 — 손으로 고친 원문은 그대로이니 다른 언어의 할 일도 그대로다."""
    ids = make_review(client, two_langs=True)
    asked, general, dropped = comment(client, ids, "단위를 적어 주세요", quote="5분"), comment(client, ids, "용어를 맞춰 주세요"), comment(client, ids, "그냥 질문")

    for thread, applied in ((asked, True), (general, True), (dropped, False)):
        assert call_thread(client, thread["id"], "resolve", applied=applied).status_code == 200

    follow_ups = {thread["origin"]["thread_id"]: thread for thread in list_follow_ups(client, ids)}
    assert {origin: (thread["origin"]["quote"], thread["origin"]["suggestion_text"], thread["anchor"]["state"]) for origin, thread in follow_ups.items()} == {
        asked["id"]: ("5분", None, "ok"), general["id"]: ("", None, "general")
    }
    call_thread(client, asked["id"], "reopen")
    call_thread(client, general["id"], "messages", REVIEWER, body="고맙습니다")
    reopened = {pair["id"]: pair["origin"] for pair in list_follow_ups(client, ids)}
    for thread in (asked, general):
        assert get_thread(client, ids, thread["id"])["state"] == "open"
        assert call_thread(client, thread["id"], "resolve", applied=True).status_code == 200  # 또 "반영함"으로 닫는다

    assert reopened == {pair["id"]: pair["origin"] for pair in follow_ups.values()} == {pair["id"]: pair["origin"] for pair in list_follow_ups(client, ids)}

    call_thread(client, follow_ups[asked["id"]]["id"], "resolve", OTHER, applied=True)
    call_thread(client, asked["id"], "messages", REVIEWER, body="한 군데 더 있습니다")
    call_thread(client, asked["id"], "resolve", applied=True)
    waiting = [pair["origin"]["thread_id"] for pair in list_follow_ups(client, ids) if pair["state"] == "open"]
    assert sorted(waiting) == sorted([asked["id"], general["id"]])  # 끝낸 짝 뒤의 새 고침은 새 할 일이다


def test_one_language_has_nothing_to_follow(client: TestClient) -> None:
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")

    write_source(client, ids, thread["id"], "accept")

    assert [item["id"] for item in list_threads(client, ids)["threads"]] == [thread["id"]]
