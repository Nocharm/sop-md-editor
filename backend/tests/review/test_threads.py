"""Review comment tests — leaving comments on picked text, replies, changing one's own words, closing and reopening, who may do it."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.review.models import ReviewMessage, ReviewThread
from tests.documents import DocIds, as_user, get_source, post_doc, put_source, run_async, save_and_read
from tests.pdf import freeze_revision
from tests.review import (
    AUTHOR,
    OTHER,
    REVIEW_SOURCE,
    REVIEWER,
    call_round,
    call_thread,
    comment,
    cut_utf16,
    get_overview,
    get_revision,
    get_thread,
    list_threads,
    make_review,
    patch_round,
    post_thread,
    read_refusal,
    select_text,
    suggest,
)

WHOLE_TABLE = {"block_id": "b-t001", "quote": "", "prefix": "", "suffix": "", "start": 0}


def patch_message(client: TestClient, message_id: int, login_id: str = REVIEWER, **body: Any) -> Any:
    return client.patch(f"/api/review/messages/{message_id}", headers=as_user(login_id), json=body)


def drop_message(client: TestClient, message_id: int, login_id: str = REVIEWER) -> Any:
    return client.delete(f"/api/review/messages/{message_id}", headers=as_user(login_id))


# ── 달기


def test_comments_come_back_in_document_order(client: TestClient) -> None:
    ids = make_review(client)
    whole = post_thread(client, ids, WHOLE_TABLE, body="단위를 통일해 주세요").json()
    washing = post_thread(client, ids, select_text(client, ids, "3회", "b-p002"), body="몇 L로 하나요?").json()
    mixing = comment(client, ids, "실온에서요?", quote="5분")
    weighing = suggest(client, ids, "±0.5%", "±0.3%")
    general = comment(client, ids, "전체적으로 좋습니다")

    listed = list_threads(client, ids)

    assert [thread["id"] for thread in listed["threads"]] == [thread["id"] for thread in (general, weighing, mixing, washing, whole)]
    source = get_source(client, ids, AUTHOR)
    assert listed["versions"] == {"ko": source["version"]}
    anchors = [thread["anchor"] for thread in listed["threads"]]
    assert [(anchor["state"], anchor["block_id"], anchor["block_line"]) for anchor in anchors] == [
        ("general", None, None), ("ok", "b-p001", 11), ("ok", "b-p001", 11), ("ok", "b-p002", 13), ("ok", "b-t001", 16)
    ]
    assert [(anchor["text_start"], anchor["text_end"]) for anchor in anchors] == [(None, None), (4, 9), (17, 19), (8, 10), (None, None)]  # 이모지는 둘로 센다
    ranges = [(anchor["source_from"], anchor["source_to"]) for anchor in anchors[1:]]
    assert [cut_utf16(source["source"], *found) for found in ranges[:3]] == ["±0.5%", "5분", "3회"]
    assert cut_utf16(source["source"], *ranges[3]).startswith("항목 | 기준 |") and cut_utf16(source["source"], *ranges[3]).endswith("60% 이하")
    assert get_overview(client, ids.revision_id)["open_counts"] == {"ko": 5} == get_revision(client, ids.revision_id, OTHER)["review"]["open_counts"]


def test_a_suggestion_as_the_reviewer_and_the_author_see_it(client: TestClient) -> None:
    ids = make_review(client)

    mine = post_thread(client, ids, select_text(client, ids, "±0.5%"), suggestion="±0.3%", body="  저울 눈금이 더 곱습니다 \n").json()
    theirs = get_thread(client, ids, mine["id"])

    message = mine["messages"][0]
    assert (message["body"], message["edited_at"], message["actions"]) == ("저울 눈금이 더 곱습니다", None, ["edit", "delete"])
    assert message["author"] == mine["created_by"] and mine["created_by"]["korean_name"] == "생산담당" and mine["created_at"].endswith("+09:00")
    expected = {
        "revision_id": ids.revision_id, "lang": "ko", "kind": "suggestion", "state": "open", "round_no": 1, "quote": "±0.5%", "suggestion_text": "±0.3%",
        "apply_blocked": None, "is_applied": False, "origin": None, "closed_by": None, "closed_at": None,
    }  # fmt: skip
    assert {name: mine[name] for name in expected} == expected
    assert mine["actions"] == ["reply"] and theirs["actions"] == ["accept", "reject", "resolve", "reply"]
    assert theirs["messages"][0]["actions"] == [] and {**theirs, "actions": [], "messages": []} == {**mine, "actions": [], "messages": []}


def test_a_suggestion_needs_no_reason_and_keeps_its_spaces(client: TestClient) -> None:
    ids = make_review(client)

    thread = post_thread(client, ids, select_text(client, ids, "5분"), suggestion="5분  정도\r\n").json()

    assert (thread["suggestion_text"], thread["messages"][0]["body"]) == ("5분  정도\n", "")


def test_authors_comment_too_but_do_not_suggest(client: TestClient) -> None:
    ids = make_review(client)

    asked = post_thread(client, ids, select_text(client, ids, "5분"), AUTHOR, body="이 시간이 맞나요?")
    suggested = post_thread(client, ids, select_text(client, ids, "5분"), AUTHOR, suggestion="10분")

    assert asked.status_code == 201 and asked.json()["actions"] == ["resolve", "reply"]
    assert read_refusal(suggested) == (403, {"code": "review_not_participant"})


def test_who_cannot_leave_a_comment(client: TestClient, sysadmin: None) -> None:
    ids = make_review(client)
    anchor = select_text(client, ids, "5분")

    outsider, admin = (post_thread(client, ids, anchor, login_id, body="x") for login_id in (OTHER, "dev.admin"))
    no_such_lang = post_thread(client, ids, None, body="x", lang="en")
    assert call_round(client, get_overview(client, ids.revision_id)["rounds"][0]["id"], "close").status_code == 200
    after_close = [post_thread(client, ids, anchor, login_id, body="x") for login_id in (REVIEWER, AUTHOR)]
    freeze_revision(ids.revision_id)
    on_frozen = post_thread(client, ids, anchor, body="x")

    assert read_refusal(outsider) == (403, {"code": "review_not_participant"}) == read_refusal(admin)
    assert read_refusal(no_such_lang) == (404, {"code": "source_not_found"})
    assert [read_refusal(response) for response in after_close] == [(409, {"code": "review_round_closed"})] * 2
    assert read_refusal(on_frozen) == (409, {"code": "revision_not_draft"})
    assert read_refusal(post_thread(client, DocIds(0, 999_999), None, body="x")) == (404, {"code": "revision_not_found"})


def test_text_that_is_gone_must_be_picked_again(client: TestClient) -> None:
    """검토자가 고르는 사이 작성자가 저장했다."""
    ids = make_review(client)
    washing, table, mixing = select_text(client, ids, "3회", "b-p002"), {**WHOLE_TABLE, "block_id": "b-gone"}, select_text(client, ids, "5분")
    save_and_read(client, ids, REVIEW_SOURCE.replace("3회", "4회").replace("# 1 목적", "앞에 넣은 문단\n\n# 1 목적"))

    refused = [post_thread(client, ids, anchor, body="x") for anchor in (washing, table, {**mixing, "start": 9_999})]
    kept = post_thread(client, ids, mixing, body="아직 있는 글")

    assert [read_refusal(response) for response in refused] == [(422, {"code": "review_anchor_not_found"})] * 3
    assert kept.status_code == 201 and (kept.json()["anchor"]["text_start"], kept.json()["anchor"]["block_line"]) == (mixing["start"], 13)
    assert get_overview(client, ids.revision_id)["open_counts"] == {"ko": 1}


BAD_BODIES: dict[str, dict[str, Any]] = {
    "a comment without words": {"body": " \n "},
    "a comment with a suggestion": {"body": "x", "suggestion_text": "y"},
    "a suggestion on the whole document": {"kind": "suggestion", "anchor": None, "suggestion_text": "y"},
    "a suggestion on a whole block": {"kind": "suggestion", "anchor": WHOLE_TABLE, "suggestion_text": "y"},
    "a suggestion without its text": {"kind": "suggestion"},
    "the same text again": {"kind": "suggestion", "suggestion_text": "온도\t2–8 ℃"},
    "the same text from a one-line box": {"kind": "suggestion", "suggestion_text": "온도 2–8 ℃"},
    "a long quote": {"body": "x", "anchor": {**WHOLE_TABLE, "quote": "가" * 2001}},
    "a long suggestion": {"kind": "suggestion", "suggestion_text": "가" * 4001},
    "a long body": {"body": "가" * 4001},
    "a NUL": {"body": "x" + chr(0)},
    "a place before the text": {"body": "x", "anchor": {**WHOLE_TABLE, "start": -1}},
    "another kind": {"kind": "follow_up", "body": "x"},
}


@pytest.mark.parametrize("name", BAD_BODIES)
def test_a_malformed_comment_is_refused_before_anything_is_read(client: TestClient, name: str) -> None:
    ids = make_review(client)
    anchor = select_text(client, ids, "온도\t2–8 ℃", "b-t001")
    body = {"lang": "ko", "kind": "comment", "anchor": anchor, "suggestion_text": None, "body": "", **BAD_BODIES[name]}

    response = client.post(f"/api/revisions/{ids.revision_id}/review/threads", headers=as_user(REVIEWER), json=body)

    assert response.status_code == 422 and isinstance(response.json()["detail"], list), response.text
    assert list_threads(client, ids)["threads"] == []


# ── 답글 · 내 글 고치기


def test_a_reply_reopens_what_was_closed(client: TestClient) -> None:
    ids = make_review(client)
    rejected, resolved = suggest(client, ids, "±0.5%", "±0.3%"), comment(client, ids, "왜 5분인가요?", quote="5분")
    call_thread(client, rejected["id"], "reject", body="저울 정밀도가 그만큼 안 됩니다")
    call_thread(client, resolved["id"], "resolve", applied=False)

    answers = [call_thread(client, thread["id"], "messages", REVIEWER, body="그래도 적어 주세요") for thread in (rejected, resolved)]

    assert [response.status_code for response in answers] == [201, 201]
    for thread in (response.json() for response in answers):
        assert (thread["state"], thread["closed_by"], thread["closed_at"]) == ("open", None, None)
        assert thread["messages"][-1]["body"] == "그래도 적어 주세요" and thread["messages"][-1]["actions"] == ["edit", "delete"]
    assert [message["author"]["login_id"] for message in answers[0].json()["messages"]] == [REVIEWER, AUTHOR, REVIEWER]


def test_who_can_reply(client: TestClient, sysadmin: None) -> None:
    ids = make_review(client)
    thread = comment(client, ids, "질문")
    call_round(client, get_overview(client, ids.revision_id)["rounds"][0]["id"], "close")

    answers = {login_id: call_thread(client, thread["id"], "messages", login_id, body="답") for login_id in (AUTHOR, REVIEWER, "dev.admin", OTHER)}

    assert [answers[login_id].status_code for login_id in (AUTHOR, REVIEWER, "dev.admin")] == [201] * 3  # 차수가 닫힌 뒤에도
    assert read_refusal(answers[OTHER]) == (403, {"code": "review_not_participant"})
    assert call_thread(client, thread["id"], "messages", AUTHOR, body="  ").status_code == 422
    freeze_revision(ids.revision_id)
    assert read_refusal(call_thread(client, thread["id"], "messages", AUTHOR, body="답")) == (409, {"code": "revision_not_draft"})


def test_i_can_change_my_words_until_someone_answers(client: TestClient) -> None:
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    opening = thread["messages"][0]["id"]

    same = patch_message(client, opening, body="").json()
    changed = patch_message(client, opening, body="더 엄격하게", suggestion_text="±0.1%").json()
    text_only = patch_message(client, opening, body="더 엄격하게", suggestion_text="").json()
    by_author = patch_message(client, opening, AUTHOR, body="x")
    call_thread(client, thread["id"], "messages", AUTHOR, body="어렵습니다")
    late = patch_message(client, opening, body="다시")

    assert same["messages"][0]["edited_at"] is None  # 바꾼 것이 없다
    assert (changed["suggestion_text"], changed["messages"][0]["body"]) == ("±0.1%", "더 엄격하게") and changed["messages"][0]["edited_at"] is not None
    assert (text_only["suggestion_text"], text_only["messages"][0]["body"]) == ("", "더 엄격하게")
    assert read_refusal(by_author) == (409, {"code": "review_message_locked"}) == read_refusal(late)


def test_a_reviewer_dropped_from_the_round_no_longer_changes_their_words(client: TestClient) -> None:
    """뺀 사람의 의견은 남는다 — 남긴 채로. 다시 넣으면 다시 고칠 수 있다."""
    ids = make_review(client, reviewers=(REVIEWER, OTHER))
    round_id = get_overview(client, ids.revision_id)["rounds"][0]["id"]
    thread = comment(client, ids, "질문", OTHER)
    opening = thread["messages"][0]["id"]
    assert patch_round(client, round_id, reviewers=[REVIEWER]).status_code == 200

    seen = get_thread(client, ids, thread["id"], OTHER)
    refused = [patch_message(client, opening, OTHER, body="바꾼 질문"), drop_message(client, opening, OTHER)]
    assert patch_round(client, round_id, reviewers=[REVIEWER, OTHER]).status_code == 200
    back = patch_message(client, opening, OTHER, body="바꾼 질문")

    assert (seen["state"], seen["actions"], seen["messages"][0]["body"], seen["messages"][0]["actions"]) == ("open", [], "질문", [])
    assert [read_refusal(response) for response in refused] == [(403, {"code": "review_not_participant"})] * 2
    assert back.status_code == 200 and back.json()["messages"][0]["body"] == "바꾼 질문"


def test_what_an_edit_cannot_say(client: TestClient) -> None:
    ids = make_review(client)
    suggestion, plain = suggest(client, ids, "±0.5%", "±0.3%"), comment(client, ids, "질문")
    reply = call_thread(client, suggestion["id"], "messages", REVIEWER, body="덧붙임").json()["messages"][-1]["id"]

    refused = [
        patch_message(client, plain["messages"][0]["id"], body=" "),
        patch_message(client, plain["messages"][0]["id"], body="x", suggestion_text="y"),
        patch_message(client, reply, body=""),
        patch_message(client, reply, body="x", suggestion_text="y"),
    ]
    assert drop_message(client, reply).status_code == 200
    refused.append(patch_message(client, suggestion["messages"][0]["id"], body="", suggestion_text="±0.5%"))

    assert [response.status_code for response in refused] == [422] * 5
    assert [response.json()["detail"][0]["loc"] for response in refused] == [
        ["body", "body"], ["body", "suggestion_text"], ["body", "body"], ["body", "suggestion_text"], ["body", "suggestion_text"]
    ]


def test_deleting_the_first_words_deletes_the_comment(client: TestClient) -> None:
    ids = make_review(client)
    thread = comment(client, ids, "잘못 달았습니다")
    reply = call_thread(client, thread["id"], "messages", REVIEWER, body="덧붙임").json()["messages"][-1]["id"]
    opening = thread["messages"][0]["id"]

    too_early = drop_message(client, opening)
    kept = drop_message(client, reply)
    gone = drop_message(client, opening)

    assert read_refusal(too_early) == (409, {"code": "review_message_locked"})
    assert [message["id"] for message in kept.json()["thread"]["messages"]] == [opening]
    assert (gone.status_code, gone.json()) == (200, {"thread": None}) and list_threads(client, ids)["threads"] == []
    after = [
        *(call_thread(client, thread["id"], action, **body) for action, body in (("messages", {"body": "x"}), ("reject", {}), ("resolve", {"applied": False}), ("reopen", {}))),
        *(call_thread(client, thread["id"], action, version=1, suggestion_text="x") for action in ("accept", "unaccept")),
    ]
    assert [read_refusal(response) for response in after] == [(404, {"code": "review_thread_closed"})] * 6
    assert [read_refusal(response) for response in (patch_message(client, opening, body="x"), drop_message(client, opening))] == [(404, {"code": "review_message_locked"})] * 2

    async def count_rows() -> tuple[int, int]:
        async with SessionLocal() as session:
            threads = select(func.count()).select_from(ReviewThread).where(ReviewThread.id == thread["id"])
            messages = select(func.count()).select_from(ReviewMessage).where(ReviewMessage.thread_id == thread["id"])
            return (await session.execute(threads)).scalar_one(), (await session.execute(messages)).scalar_one()

    assert run_async(client, count_rows) == (0, 0)


# ── 거절 · 닫기 · 다시 열기


def test_closing_says_who_and_leaves_the_reason(client: TestClient) -> None:
    ids = make_review(client)
    first, second, third = suggest(client, ids, "±0.5%", "±0.3%"), comment(client, ids, "질문"), comment(client, ids, "요청", quote="5분")

    rejected = call_thread(client, first["id"], "reject", body=" 정밀도가 모자랍니다 ").json()
    resolved = call_thread(client, second["id"], "resolve", applied=False).json()
    applied = call_thread(client, third["id"], "resolve", applied=True, body="고쳤습니다").json()

    assert [(thread["state"], thread["is_applied"], thread["actions"]) for thread in (rejected, resolved, applied)] == [
        ("rejected", False, ["reopen", "reply"]), ("resolved", False, ["reopen", "reply"]), ("resolved", True, ["reopen", "reply"])
    ]
    assert rejected["closed_by"]["login_id"] == AUTHOR and rejected["closed_at"] is not None
    assert [[message["body"] for message in thread["messages"]] for thread in (rejected, resolved, applied)] == [
        ["", "정밀도가 모자랍니다"], ["질문"], ["요청", "고쳤습니다"]
    ]
    assert rejected["messages"][-1]["actions"] == []  # 닫힌 의견의 글은 고치지 못한다
    assert get_overview(client, ids.revision_id)["open_counts"] == {"ko": 0}

    reopened = call_thread(client, third["id"], "reopen").json()
    assert (reopened["state"], reopened["is_applied"], reopened["closed_by"], reopened["actions"]) == ("open", False, None, ["resolve", "reply"])


def test_who_can_close_and_when(client: TestClient, sysadmin: None) -> None:
    ids = make_review(client)
    suggestion, plain = suggest(client, ids, "±0.5%", "±0.3%"), comment(client, ids, "질문")

    by_reviewer = [
        call_thread(client, suggestion["id"], "reject", REVIEWER),
        call_thread(client, suggestion["id"], "resolve", REVIEWER, applied=True),
        call_thread(client, suggestion["id"], "reopen", REVIEWER),
    ]
    reject_a_comment = call_thread(client, plain["id"], "reject")
    reopen_an_open_one = call_thread(client, plain["id"], "reopen")
    by_admin = call_thread(client, suggestion["id"], "reject", "dev.admin")
    again = [call_thread(client, suggestion["id"], "reject"), call_thread(client, suggestion["id"], "resolve", applied=False)]

    assert [read_refusal(response) for response in (*by_reviewer, reject_a_comment)] == [(403, {"code": "not_allowed"})] * 4
    assert read_refusal(reopen_an_open_one) == (409, {"code": "review_thread_closed"})
    assert by_admin.status_code == 200 and by_admin.json()["closed_by"]["login_id"] == "dev.admin"
    assert [read_refusal(response) for response in again] == [(409, {"code": "review_thread_closed"})] * 2


# ── 작성자가 고친 뒤 · 여러 언어 · 질의 수


def test_comments_follow_the_text_or_turn_stale(client: TestClient) -> None:
    ids = make_review(client)
    washing = post_thread(client, ids, select_text(client, ids, "3회", "b-p002"), suggestion="5회").json()
    mixing = suggest(client, ids, "5분", "10분")
    table = post_thread(client, ids, select_text(client, ids, "2–8 ℃", "b-t001"), body="냉장인가요?").json()
    moved = REVIEW_SOURCE.replace("칭량은", "먼저 원료를 준비하고, 칭량은").replace("3회", "4회").replace("{#b-t001}\n", "")
    put_source(client, ids, AUTHOR, moved, base=get_source(client, ids, AUTHOR)["version"])

    listed = {thread["id"]: thread for thread in list_threads(client, ids)["threads"]}

    assert list(listed) == [mixing["id"], washing["id"], table["id"]]  # 낡은 것은 뒤로, 블록이 사라진 것은 맨 끝
    following, changed, missing = listed[mixing["id"]], listed[washing["id"]], listed[table["id"]]
    assert following["anchor"]["text_start"] == mixing["anchor"]["text_start"] + len("먼저 원료를 준비하고, ") and following["apply_blocked"] is None
    assert (changed["anchor"]["state"], changed["anchor"]["reason"], changed["anchor"]["block_line"]) == ("stale", "text_changed", 13)
    assert {changed["anchor"][name] for name in ("text_start", "text_end", "source_from", "source_to")} == {None}
    assert (changed["apply_blocked"], changed["actions"]) == ("stale", ["reject", "resolve", "reply"])
    assert (missing["anchor"]["state"], missing["anchor"]["reason"], missing["anchor"]["block_id"], missing["anchor"]["block_line"]) == (
        "stale", "block_missing", "b-t001", None
    )
    assert missing["quote"] == "2–8 ℃" and missing["apply_blocked"] is None  # 받기 여부는 고침 제안에만


def test_each_language_has_its_own_comments(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    korean, english = comment(client, ids, "한국어 쪽"), comment(client, ids, "영어 쪽", lang="en")

    assert [thread["id"] for thread in list_threads(client, ids, lang="ko")["threads"]] == [korean["id"]]
    both = list_threads(client, ids)
    assert [thread["id"] for thread in both["threads"]] == [english["id"], korean["id"]]  # 영어 → 한국어
    assert set(both["versions"]) == {"en", "ko"} and set(list_threads(client, ids, lang="en")["versions"]) == {"en"}
    assert get_overview(client, ids.revision_id)["open_counts"] == {"en": 1, "ko": 1}
    assert client.get(f"/api/revisions/{ids.revision_id}/review/threads?lang=fr", headers=as_user(AUTHOR)).status_code == 422
    assert list_threads(client, post_doc(client, AUTHOR), lang="en") == {"versions": {}, "threads": []}


def test_more_comments_do_not_mean_more_queries(client: TestClient, count_queries: Any) -> None:
    ids = make_review(client, two_langs=True, reviewers=(REVIEWER, "dev.admin"))
    url = f"/api/revisions/{ids.revision_id}/review/threads"
    suggest(client, ids, "±0.5%", "±0.3%")
    few, before = count_queries(lambda: client.get(url, headers=as_user(AUTHOR)))
    for number in range(6):
        thread = post_thread(client, ids, None, "dev.admin", body=f"의견 {number}", lang="en").json()
        call_thread(client, thread["id"], "messages", AUTHOR, body="답")
        call_thread(client, thread["id"], "resolve", OTHER, applied=True)  # 한국어 쪽에 따라 고칠 것
    many, after = count_queries(lambda: client.get(url, headers=as_user(AUTHOR)))

    assert (len(few.json()["threads"]), len(many.json()["threads"])) == (1, 13)
    assert after <= before + 1  # 따라 고칠 것이 생기면 원래 의견을 읽는 질의 하나
