"""Accepting suggestions — into the source through the save path, taking them back, the neighbours that follow, and what freezing records."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import SessionLocal
from app.dialect import parse_document
from app.review import threads
from app.review.models import ReviewThread
from tests.documents import FRONT, DocIds, apply_utf16_edits, as_user, get_source, list_snapshots, put_source, run_async, save_and_read, source_url
from tests.documents.test_lifecycle import create_clean_revision, post_freeze, post_unfreeze
from tests.pdf import freeze_revision
from tests.review import (
    AUTHOR,
    OTHER,
    REVIEW_SOURCE,
    REVIEWER,
    call_thread,
    comment,
    cut_utf16,
    get_overview,
    get_thread,
    list_event_payloads,
    list_threads,
    make_review,
    open_round,
    post_accept,
    post_thread,
    read_refusal,
    select_text,
    suggest,
    write_source,
)


def read_text(client: TestClient, ids: DocIds, lang: str = "ko") -> str:
    return get_source(client, ids, AUTHOR, lang)["source"]


def test_accepting_puts_the_text_in_and_undoing_takes_it_out(client: TestClient) -> None:
    ids = make_review(client)
    before = get_source(client, ids, AUTHOR)
    thread = suggest(client, ids, "3회", "5회", "b-p002")

    accepted = write_source(client, ids, thread["id"], "accept")
    after = get_source(client, ids, AUTHOR)

    assert after["source"] == before["source"].replace("3회", "5회")
    assert apply_utf16_edits(before["source"], accepted["edits"]) == after["source"]  # 앞의 이모지 때문에 Python 자리와 다르다
    assert accepted["version"] == after["version"] == before["version"] + 1 and accepted["saved_at"].endswith("+09:00")
    shown = accepted["thread"]
    assert (shown["state"], shown["quote"], shown["suggestion_text"], shown["closed_by"]["login_id"]) == ("accepted", "3회", "5회", AUTHOR)
    assert shown["actions"] == ["unaccept", "reply"] and shown["anchor"]["state"] == "ok"
    assert cut_utf16(after["source"], shown["anchor"]["source_from"], shown["anchor"]["source_to"]) == "5회"  # 받은 뒤에는 넣은 글을 가리킨다
    record = next(snapshot for snapshot in list_snapshots(client, ids) if snapshot["reason"] == "review")
    detail = client.get(f"/api/snapshots/{record['id']}", headers=as_user(OTHER)).json()
    assert (detail["source"], detail["version"], detail["saved_by"]) == (before["source"], before["version"], AUTHOR)
    assert list_event_payloads(client, ids.revision_id, "review_accept") == [{"thread_id": thread["id"], "lang": "ko", "version": after["version"]}]

    undone = write_source(client, ids, thread["id"], "unaccept")
    back = get_source(client, ids, AUTHOR)

    assert back["source"] == before["source"] == apply_utf16_edits(after["source"], undone["edits"])
    assert undone["version"] == back["version"] == before["version"] + 2
    assert (undone["thread"]["state"], undone["thread"]["closed_by"], undone["thread"]["actions"]) == ("open", None, ["accept", "reject", "resolve", "reply"])
    assert undone["thread"]["anchor"] == thread["anchor"]
    assert [snapshot["reason"] for snapshot in list_snapshots(client, ids)].count("review") == 2
    assert list_event_payloads(client, ids.revision_id, "review_unaccept") == [{"thread_id": thread["id"], "lang": "ko", "version": back["version"]}]


def test_only_the_author_of_that_text_can_accept(client: TestClient, sysadmin: None) -> None:
    ids = make_review(client, two_langs=True)
    korean, plain = suggest(client, ids, "±0.5%", "±0.3%"), comment(client, ids, "질문")
    version = get_source(client, ids, AUTHOR)["version"]

    others = [post_accept(client, korean, version, login_id) for login_id in (REVIEWER, OTHER, "dev.admin")]
    a_comment = post_accept(client, plain, version)
    stale_screen = post_accept(client, korean, version - 1)
    incomplete = [call_thread(client, korean["id"], "accept", **body) for body in ({"version": version}, {"suggestion_text": "±0.3%"})]

    assert [read_refusal(response) for response in others] == [(403, {"code": "not_author"})] * 3  # OTHER는 영어 원문의 작성자다
    assert get_thread(client, ids, korean["id"], OTHER)["actions"] == ["reject", "resolve", "reply"]
    assert read_refusal(a_comment) == (403, {"code": "not_allowed"})
    assert read_refusal(stale_screen) == (409, {"code": "version_conflict", "current_version": version})
    assert [response.status_code for response in incomplete] == [422, 422]
    assert get_source(client, ids, AUTHOR)["version"] == version and get_thread(client, ids, korean["id"])["state"] == "open"


def test_accept_and_undo_only_in_their_own_state(client: TestClient) -> None:
    ids = make_review(client)
    first, second = suggest(client, ids, "±0.5%", "±0.3%"), suggest(client, ids, "5분", "10분")
    version = get_source(client, ids, AUTHOR)["version"]
    early = call_thread(client, first["id"], "unaccept", version=version)
    call_thread(client, second["id"], "reject")
    rejected = post_accept(client, second, version)
    write_source(client, ids, first["id"], "accept")
    twice = post_accept(client, first, version + 1)
    others = [call_thread(client, first["id"], "reject"), call_thread(client, first["id"], "resolve", applied=True), call_thread(client, first["id"], "reopen")]

    assert [read_refusal(response) for response in (early, rejected, twice, *others)] == [(409, {"code": "review_thread_closed"})] * 6
    replied = call_thread(client, first["id"], "messages", REVIEWER, body="고맙습니다")
    assert replied.json()["state"] == "accepted" and replied.json()["messages"][0]["actions"] == []
    freeze_revision(ids.revision_id)
    assert read_refusal(call_thread(client, first["id"], "unaccept", version=version + 1)) == (409, {"code": "revision_not_draft"})


def test_a_suggestion_changed_while_the_author_looked_is_not_taken(client: TestClient) -> None:
    """검토자는 답을 받기 전까지 제안을 고칠 수 있고 그때 원문의 version은 그대로다 — 작성자가 읽지 않은 글이 원문에 들어가면 안 된다."""
    ids = make_review(client)
    seen = suggest(client, ids, "±0.5%", "±0.3%")
    edited = client.patch(f"/api/review/messages/{seen['messages'][0]['id']}", headers=as_user(REVIEWER), json={"body": "", "suggestion_text": "±5%"})
    before = get_source(client, ids, AUTHOR)

    refused = post_accept(client, seen, before["version"])
    untouched = get_source(client, ids, AUTHOR)
    taken = post_accept(client, edited.json(), before["version"])

    assert read_refusal(refused) == (409, {"code": "review_suggestion_changed"}) and untouched == before
    assert taken.status_code == 200 and "**±5%**" in read_text(client, ids)


def test_a_suggestion_that_cannot_go_in_says_why(client: TestClient) -> None:
    source = REVIEW_SOURCE.replace("칭량은", "**칭량**은")
    ids = make_review(client, source)
    around_bold, across_bold = suggest(client, ids, "칭량은 ±0.5%", "칭량은 꼭 ±0.5%"), suggest(client, ids, "칭량은", "무게를")
    gone = suggest(client, ids, "3회", "5회", "b-p002")
    save_and_read(client, ids, source.replace("3회", "4회"))
    before = get_source(client, ids, AUTHOR)

    shown = {thread["id"]: (thread["apply_blocked"], "accept" in thread["actions"]) for thread in list_threads(client, ids)["threads"]}
    refused = [read_refusal(post_accept(client, thread, before["version"])) for thread in (across_bold, gone)]

    assert shown == {around_bold["id"]: (None, True), across_bold["id"]: ("markup", False), gone["id"]: ("stale", False)}  # 굵은 글을 두고 사이에 넣는 것은 된다
    assert refused == [(409, {"code": "review_cannot_apply", "reason": reason}) for reason in ("markup", "stale")]
    assert get_source(client, ids, AUTHOR) == before
    assert "review" not in {snapshot["reason"] for snapshot in list_snapshots(client, ids)}


def test_every_suggestion_of_a_paragraph_can_be_taken_one_by_one(client: TestClient) -> None:
    """하나를 받으면 옆 글이 바뀐다 — 나머지 제안과, 이미 받은 것의 취소가 그 자리를 잃지 않아야 한다."""
    source = REVIEW_SOURCE + "\n주 3회 점검 {#b-p003}\n"
    ids = make_review(client, source)
    original = read_text(client, ids)
    picks = [("칭량은", "계량은", "b-p001"), ("±0.5%", "±0.3%", "b-p001"), ("하고 5분 동안", "한 뒤", "b-p001"), ("섞는다", "젓는다", "b-p001")]
    picks += [("주", "매주", "b-p003"), ("3회", "4회", "b-p003"), (" 점검", "", "b-p003")]
    ids_of = [suggest(client, ids, quote, suggestion, block_id)["id"] for quote, suggestion, block_id in picks]

    for thread_id in ids_of:
        write_source(client, ids, thread_id, "accept")
    taken = read_text(client, ids)
    for thread_id in ids_of:
        assert write_source(client, ids, thread_id, "unaccept")["thread"]["apply_blocked"] is None

    assert "계량은 **±0.3%** 이내로 한 뒤 젓는다. {#b-p001}" in taken and "매주 4회 {#b-p003}" in taken
    assert read_text(client, ids) == original
    assert [thread["anchor"]["state"] for thread in list_threads(client, ids)["threads"]] == ["ok"] * len(picks)


def test_an_edit_on_the_accepted_text_stops_the_undo(client: TestClient) -> None:
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")
    save_and_read(client, ids, read_text(client, ids).replace("±0.3%", "±0.2%"))
    before = get_source(client, ids, AUTHOR)

    refused = call_thread(client, thread["id"], "unaccept", version=before["version"])

    assert read_refusal(refused) == (409, {"code": "review_unaccept_changed"})
    assert get_source(client, ids, AUTHOR) == before
    assert (get_thread(client, ids, thread["id"])["state"], get_thread(client, ids, thread["id"])["anchor"]["state"]) == ("accepted", "stale")


def test_an_accept_lost_with_a_restored_text_is_reopened_and_taken_again(client: TestClient) -> None:
    """저장 기록으로 되돌리면 받은 글이 사라진다 — 취소할 것이 없으니 다시 열고, 제자리를 찾아 또 받을 수 있어야 한다."""
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "5", "15", nth=1)
    original = read_text(client, ids)
    accepted = write_source(client, ids, thread["id"], "accept")
    too_early = call_thread(client, thread["id"], "reopen")
    record = next(snapshot for snapshot in list_snapshots(client, ids) if snapshot["reason"] == "review")
    restored = client.post(source_url(ids) + "/restore", headers=as_user(AUTHOR), json={"snapshot_id": record["id"], "base_version": accepted["version"]})

    stuck = get_thread(client, ids, thread["id"])
    refused = [call_thread(client, thread["id"], "unaccept", version=restored.json()["version"]), call_thread(client, thread["id"], "reopen", REVIEWER)]
    reopened = call_thread(client, thread["id"], "reopen", OTHER)  # 다시 열기는 이 판의 작성자 누구나

    assert read_refusal(too_early) == (409, {"code": "review_thread_closed"})  # 받은 글이 그대로면 받기 취소로 연다
    assert restored.status_code == 200 and read_text(client, ids) == original
    assert (stuck["state"], stuck["anchor"]["state"], stuck["actions"]) == ("accepted", "stale", ["reopen", "reply"])
    assert [read_refusal(response) for response in refused] == [(409, {"code": "review_unaccept_changed"}), (403, {"code": "not_allowed"})]
    assert reopened.status_code == 200 and reopened.json()["anchor"] == thread["anchor"]
    assert get_thread(client, ids, thread["id"])["actions"] == ["accept", "reject", "resolve", "reply"]
    write_source(client, ids, thread["id"], "accept")
    assert read_text(client, ids) == original.replace("5분", "15분")


def test_two_suggestions_on_one_number_do_not_add_up(client: TestClient) -> None:
    """"5"에 "50"과 "45"를 제안했다 — 하나를 받은 뒤 나머지까지 받아 "450분"이 되면 안 된다. 취소하면 나머지도 다시 받을 수 있다 — 그 사이 같은 문단의
    다른 제안을 받았어도."""
    ids = make_review(client)
    original = read_text(client, ids)
    first, second, beside = suggest(client, ids, "5", "50", nth=1), suggest(client, ids, "5", "45", nth=1), suggest(client, ids, "섞는다", "젓는다")
    accepted = write_source(client, ids, first["id"], "accept")

    covered = get_thread(client, ids, second["id"])
    refused = post_accept(client, second, accepted["version"])
    write_source(client, ids, beside["id"], "accept")
    write_source(client, ids, first["id"], "unaccept")
    back = get_thread(client, ids, second["id"])
    write_source(client, ids, second["id"], "accept")

    assert (covered["anchor"]["state"], covered["apply_blocked"], covered["actions"]) == ("stale", "stale", ["reject", "resolve", "reply"])
    assert read_refusal(refused) == (409, {"code": "review_cannot_apply", "reason": "stale"})
    assert back["anchor"] == second["anchor"] and read_text(client, ids) == original.replace("5분", "45분").replace("섞는다", "젓는다")


def test_a_deletion_is_undone_after_the_number_beside_it_changed(client: TestClient) -> None:
    ids = make_review(client, REVIEW_SOURCE.replace("정제수로 3회", "정제수로 꼭 3회"))
    original = read_text(client, ids)
    deleted, changed = suggest(client, ids, "꼭 ", "", "b-p002"), suggest(client, ids, "3회", "5회", "b-p002")
    for thread in (deleted, changed):
        write_source(client, ids, thread["id"], "accept")

    write_source(client, ids, deleted["id"], "unaccept")

    assert read_text(client, ids) == original.replace("3회", "5회")


def test_undoing_in_any_order_never_mixes_two_numbers(client: TestClient) -> None:
    ids = make_review(client)
    original = read_text(client, ids)
    first = suggest(client, ids, "5", "15", nth=1)
    write_source(client, ids, first["id"], "accept")
    second = suggest(client, ids, "15", "150")
    version = write_source(client, ids, second["id"], "accept")["version"]

    refused = call_thread(client, first["id"], "unaccept", version=version)
    for thread in (second, first):
        write_source(client, ids, thread["id"], "unaccept")

    assert read_refusal(refused) == (409, {"code": "review_unaccept_changed"})  # "150"의 "15"만 빼면 "50분"이 된다
    assert read_text(client, ids) == original


def test_an_accept_never_makes_a_text_too_long_to_save(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """한도를 넘긴 원문은 그 뒤로 저장되지 않는다 — 넣기 전에 막고, 줄이는 제안은 받는다."""
    ids = make_review(client)
    longer, shorter = suggest(client, ids, "±0.5%", "±0.5% 또는 그보다 엄격하게"), suggest(client, ids, "5분 동안", "")
    before = get_source(client, ids, AUTHOR)
    monkeypatch.setattr(threads, "MAX_SOURCE_CHARS", len(before["source"]) + 3)

    shown = get_thread(client, ids, longer["id"])
    refused = post_accept(client, longer, before["version"])
    untouched = get_source(client, ids, AUTHOR)
    monkeypatch.setattr(threads, "MAX_SOURCE_CHARS", len(before["source"]) - 100)  # 이미 넘은 글이어도 줄이는 것은 된다
    write_source(client, ids, shorter["id"], "accept")
    undo = call_thread(client, shorter["id"], "unaccept", version=before["version"] + 1)

    assert (shown["apply_blocked"], shown["actions"], shown["anchor"]["state"]) == ("too_long", ["reject", "resolve", "reply"], "ok")
    assert read_refusal(refused) == (409, {"code": "review_cannot_apply", "reason": "too_long"}) == read_refusal(undo)
    assert untouched == before and [snapshot["reason"] for snapshot in list_snapshots(client, ids)].count("review") == 1


def test_a_save_that_lands_first_wins(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """sqlite에는 FOR UPDATE가 없다 — 읽은 뒤 끼어든 저장은 저장 길의 조건부 UPDATE가 잡고, 의견도 그대로 열려 있다."""
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    version = get_source(client, ids, AUTHOR)["version"]
    lock_source = threads.lock_source

    async def lock_then_race(session: Any, revision_id: int, lang: Any) -> Any:
        revision, source = await lock_source(session, revision_id, lang)
        await session.execute(text("UPDATE revision_sources SET version = version + 1 WHERE id = :id"), {"id": source.id})
        return revision, source

    monkeypatch.setattr(threads, "lock_source", lock_then_race)
    refused = post_accept(client, thread, version)

    assert read_refusal(refused) == (409, {"code": "version_conflict", "current_version": version + 1})
    assert get_thread(client, ids, thread["id"])["state"] == "open" and get_source(client, ids, AUTHOR)["version"] == version
    assert "review" not in {snapshot["reason"] for snapshot in list_snapshots(client, ids)}


def test_edits_cover_the_markers_the_save_adds(client: TestClient) -> None:
    """저장을 거치지 않은 원문(표지 없는 블록)에 받으면 저장이 표지를 단다 — 화면이 얹는 고침에 그것까지 들어 있어야 한다."""
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    unmarked = FRONT + "앞 문단 😀\n\n칭량은 **±0.5%** 이내로 하고 5분 동안 섞는다. {#b-p001}\n\n뒤 문단\n"

    async def write_directly() -> None:
        async with SessionLocal() as session:
            await session.execute(text("UPDATE revision_sources SET source = :source WHERE revision_id = :id"), {"source": unmarked, "id": ids.revision_id})
            await session.commit()

    run_async(client, write_directly)
    accepted = write_source(client, ids, thread["id"], "accept")
    stored = read_text(client, ids)

    assert apply_utf16_edits(unmarked, accepted["edits"]) == stored
    assert "**±0.3%**" in stored and all(block.id for block in parse_document(stored).blocks)
    assert cut_utf16(stored, accepted["thread"]["anchor"]["source_from"], accepted["thread"]["anchor"]["source_to"]) == "±0.3%"


def test_undoing_an_accept_after_the_confirm_asks_for_the_confirm_again(client: TestClient) -> None:
    """확인한 것은 제안이 든 글이다 — 받기를 취소하면 아무도 확인하지 않은 AI의 처음 글이 돌아오니 표시도 돌아온다."""
    source = REVIEW_SOURCE.replace("{#b-p001}", "{#b-p001 .ai-draft}")
    ids = make_review(client, source)
    thread = suggest(client, ids, "5분", "10분")
    write_source(client, ids, thread["id"], "accept")
    confirmed = save_and_read(client, ids, read_text(client, ids).replace(" .ai-draft", ""))

    undone = write_source(client, ids, thread["id"], "unaccept")

    assert "10분 동안 섞는다. {#b-p001}" in confirmed
    assert read_text(client, ids) == source == apply_utf16_edits(confirmed, undone["edits"])


def test_an_accept_recorded_before_the_draft_flag_can_still_be_undone(client: TestClient) -> None:
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")

    async def drop_flag() -> None:
        async with SessionLocal() as session:
            row = await session.get_one(ReviewThread, thread["id"])
            row.applied = {name: value for name, value in (row.applied or {}).items() if name != "is_draft"}
            await session.commit()

    run_async(client, drop_flag)

    assert get_thread(client, ids, thread["id"])["actions"] == ["unaccept", "reply"]
    write_source(client, ids, thread["id"], "unaccept")
    assert read_text(client, ids) == REVIEW_SOURCE


def test_the_source_moves_on_as_after_a_save(client: TestClient) -> None:
    """받은 원문도 저장한 것이다 — 목록 사본(제목 · Rev.) · 자동 저장 기록 · 고친 사람이 저장과 같다."""
    ids = make_review(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")

    accepted = write_source(client, ids, thread["id"], "accept")

    [latest] = [snapshot for snapshot in list_snapshots(client, ids) if snapshot["version"] == accepted["version"]]
    assert (latest["reason"], latest["saved_by"]) == ("autosave", AUTHOR)
    stale = put_source(client, ids, AUTHOR, REVIEW_SOURCE, base=accepted["version"] - 1)
    assert read_refusal(stale) == (409, {"code": "version_conflict", "current_version": accepted["version"]})
    assert client.get(source_url(ids), headers=as_user(AUTHOR)).json()["version"] == accepted["version"]


def test_freezing_records_what_was_still_open(client: TestClient) -> None:
    ids, _ = create_clean_revision(client)
    open_round(client, ids.revision_id)
    block_id = next(block.id for block in parse_document(read_text(client, ids)).blocks if block.kind == "paragraph")
    anchor = select_text(client, ids, "원료", str(block_id))
    left, closed, accepted = (post_thread(client, ids, anchor, suggestion=suggestion).json() for suggestion in ("재료", "자재", "원자재"))
    general = comment(client, ids, "전체 의견")
    call_thread(client, closed["id"], "reject")
    write_source(client, ids, accepted["id"], "accept")

    assert post_freeze(client, ids.revision_id, AUTHOR).status_code == 200

    [payload] = list_event_payloads(client, ids.revision_id, "freeze")
    assert payload["open_thread_ids"] == [left["id"], general["id"]]
    shown = list_threads(client, ids)["threads"]
    assert {thread["state"] for thread in shown if thread["id"] in payload["open_thread_ids"]} == {"open"}
    assert all(thread["actions"] == [] and all(message["actions"] == [] for message in thread["messages"]) for thread in shown)
    assert read_refusal(call_thread(client, general["id"], "resolve", applied=False)) == (409, {"code": "revision_not_draft"})

    assert post_unfreeze(client, ids.revision_id, AUTHOR, "반려").status_code == 200
    assert get_overview(client, ids.revision_id)["open_counts"] == {"ko": 2}
    assert call_thread(client, general["id"], "resolve", applied=False).status_code == 200  # 얼림을 풀면 의견을 이어서 처리한다
