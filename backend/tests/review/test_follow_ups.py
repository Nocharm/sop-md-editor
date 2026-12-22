"""Follow-ups in the other language — what an accepted or applied change leaves behind, and what taking it back removes."""

from typing import Any

from fastapi.testclient import TestClient

from tests.documents import DocIds, as_user, get_source, put_source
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
    assert follow_up["origin"] == {"thread_id": thread["id"], "lang": "ko", "quote": "±0.5%", "suggestion_text": "±0.3%"}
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


def test_a_follow_up_someone_touched_stays_and_keeps_its_origin(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    answered, closed = suggest(client, ids, "±0.5%", "±0.3%"), suggest(client, ids, "5분", "10분")
    for thread in (answered, closed):
        write_source(client, ids, thread["id"], "accept")
    first, second = sorted(list_follow_ups(client, ids), key=lambda thread: thread["origin"]["thread_id"])
    call_thread(client, first["id"], "messages", OTHER, body="영어도 고칠게요")
    call_thread(client, second["id"], "resolve", OTHER, applied=True)

    for thread in (answered, closed):
        write_source(client, ids, thread["id"], "unaccept")

    left = {thread["id"]: thread for thread in list_follow_ups(client, ids)}
    assert set(left) == {first["id"], second["id"]}
    assert left[first["id"]]["origin"] == {"thread_id": answered["id"], "lang": "ko", "quote": "±0.5%", "suggestion_text": None}  # 지금은 받지 않은 제안이다
    opening = get_thread(client, ids, answered["id"], REVIEWER)["messages"][0]
    assert opening["actions"] == ["edit"]  # 따라 고칠 것이 가리키는 의견은 지우지 못한다
    assert read_refusal(client.delete(f"/api/review/messages/{opening['id']}", headers=as_user(REVIEWER))) == (409, {"code": "review_message_locked"})


def test_a_comment_closed_as_applied_asks_too_and_reopening_takes_it_back(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    asked, general, dropped = comment(client, ids, "단위를 적어 주세요", quote="5분"), comment(client, ids, "용어를 맞춰 주세요"), comment(client, ids, "그냥 질문")

    for thread, applied in ((asked, True), (general, True), (dropped, False)):
        assert call_thread(client, thread["id"], "resolve", applied=applied).status_code == 200

    follow_ups = {thread["origin"]["thread_id"]: thread for thread in list_follow_ups(client, ids)}
    assert {origin: (thread["origin"]["quote"], thread["origin"]["suggestion_text"], thread["anchor"]["state"]) for origin, thread in follow_ups.items()} == {
        asked["id"]: ("5분", None, "ok"), general["id"]: ("", None, "general")
    }
    call_thread(client, asked["id"], "reopen")
    call_thread(client, general["id"], "messages", REVIEWER, body="아직 두 군데 남았습니다")  # 답글도 다시 연다
    assert list_follow_ups(client, ids) == []


def test_one_language_has_nothing_to_follow(client: TestClient) -> None:
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")

    write_source(client, ids, thread["id"], "accept")

    assert [item["id"] for item in list_threads(client, ids)["threads"]] == [thread["id"]]
