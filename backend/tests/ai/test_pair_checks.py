"""번역 확인(A6) — 안 본 짝만 묶어 묻고, 결과는 두 글의 해시에 붙고, 사람이 "문제없음"으로 닫는다. 모델을 기다리는 동안 DB를 잡지 않고, 글이 바뀌면 저절로 "안 본 짝"이 된다."""

import logging
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select

from app.ai import llm, pair_checks
from app.ai.client import AiCallError
from app.ai.models import AiPairCheck
from app.ai.targets import MAX_CHECK_CHARS, MAX_CHECK_PAIRS
from app.db import SessionLocal, engine
from app.pairs.verdict_store import load_verdicts
from app.documents.models import Revision
from app.settings import settings
from tests.ai import FakeChecker, read_calls
from tests.ai.test_drafts import FRONT, get_pair_rows, get_state, list_failed, make_revision, save_as, set_state
from tests.documents import DocIds, as_user, get_source, post_doc, put_source, run_async
from tests.documents.test_languages import post_source, save_text
from tests.documents.test_lifecycle import freeze_and_publish, make_translated_pair, post_freeze, post_next_revision

KO = "# 목적 {#b-h001}\n\n원료를 30분 안에 칭량한다. {#b-p001}\n\n전원을 끈다. {#b-p002}\n"
EN = "# Purpose {#b-h001}\n\nWeigh the material within 30 hours. {#b-p001}\n\nTurn the power off. {#b-p002}\n"
HOURS = {"verdict": "meaning", "en": "30 hours", "ko": "30분", "note_en": "The time limit differs: 30 hours against 30 minutes.", "note_ko": "기한이 영어는 30시간, 한국어는 30분입니다."}


def judge_hours(pair: dict[str, Any]) -> dict[str, Any]:
    return HOURS if "30 hours" in pair["en"] else {"verdict": "ok"}


@pytest.fixture
def checker(monkeypatch: pytest.MonkeyPatch) -> FakeChecker:
    """켜진 AI와 시간 단위를 틀린 짝만 짚는 모델 — 시험이 judge · on_call을 바꾼다."""
    fake = FakeChecker(judge=judge_hours)
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "ai_base_url", "http://gw.example/v1")
    monkeypatch.setattr(settings, "ai_model", "m1")
    monkeypatch.setattr(llm, "RETRY_PAUSE_SECONDS", 0.01)
    monkeypatch.setattr(llm, "call_chat", fake)
    return fake


def make_pair_revision(client: TestClient, ko: str = KO, en: str = EN, **options: Any) -> DocIds:
    return make_revision(client, ko, en, **options)


def post_check(client: TestClient, ids: DocIds, block_ids: list[str], login_id: str = "qa.member") -> httpx2.Response:
    return client.post(f"/api/ai/revisions/{ids.revision_id}/check", headers=as_user(login_id), json={"block_ids": block_ids})


def patch_check(client: TestClient, check_id: int, dismissed: bool, login_id: str = "qa.member") -> httpx2.Response:
    return client.patch(f"/api/ai/pair-checks/{check_id}", headers=as_user(login_id), json={"dismissed": dismissed})


def check_all(client: TestClient, ids: DocIds, login_id: str = "qa.member") -> list[dict[str, str]]:
    """안 본 묶음을 모두 물어 못 한 것들을 모은다."""
    failed: list[dict[str, str]] = []
    for batch in get_state(client, ids, login_id)["check"]["batches"]:
        response = post_check(client, ids, batch, login_id)
        assert response.status_code == 200, response.text
        failed += response.json()["failed"]
    return failed


def read_rows(client: TestClient, ids: DocIds) -> list[dict[str, Any]]:
    return list(get_pair_rows(client, ids).values())


def count_checks(client: TestClient, ids: DocIds) -> int:
    async def count() -> int:
        async with SessionLocal() as session:
            return (await session.execute(select(func.count()).select_from(AiPairCheck).where(AiPairCheck.document_id == ids.document_id))).scalar_one()

    return run_async(client, count)


def read_unseen(client: TestClient, ids: DocIds) -> list[str]:
    return [block_id for batch in get_state(client, ids)["check"]["batches"] for block_id in batch]


# --- 묻고 담기 ----------------------------------------------------------------------------------------------------------------------


def test_the_unseen_pairs_are_asked_and_only_the_doubtful_one_is_marked(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    assert get_state(client, ids)["check"] == {"seen": 0, "suspects": 0, "unseen": 3, "skipped": {}, "batches": [["b-h001", "b-p001", "b-p002"]]}

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["failed"] == [] and body["state"]["check"] == {"seen": 3, "suspects": 1, "unseen": 0, "skipped": {}, "batches": []}
    rows = {row["block_id"]: row for row in body["rows"]}
    assert set(rows) == {"b-h001", "b-p001", "b-p002"}
    suspect = rows["b-p001"]["suspect"]
    assert (suspect["verdict"], suspect["en"], suspect["ko"], suspect["dismissed_by"], suspect["dismissed_at"]) == ("meaning", "30 hours", "30분", None, None)
    assert suspect["note_en"].startswith("The time limit") and suspect["note_ko"].startswith("기한이")
    assert rows["b-h001"]["suspect"] is None and rows["b-p002"]["suspect"] is None  # 의심이 없는 짝에는 아무 말도 하지 않는다
    assert {row["block_id"]: row["suspect"] for row in read_rows(client, ids) if row["suspect"]}.keys() == {"b-p001"}
    [call] = [call for call in run_async(client, read_calls) if call.feature == "check"]
    assert (call.code, call.pieces, call.login_id) == ("ok", 3, "qa.member")


def test_what_was_sent_is_keyed_at_random(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)

    post_check(client, ids, ["b-h001", "b-p001", "b-p002"])
    first = [pair["key"] for pair in checker.payloads[0]["pairs"]]
    assert checker.payloads[0]["task"] == "check" and checker.payloads[0]["doc_type"] == "SOP"
    assert [(pair["kind"], pair["en"], pair["ko"]) for pair in checker.payloads[0]["pairs"]] == [
        ("heading", "Purpose", "목적"), ("text", "Weigh the material within 30 hours.", "원료를 30분 안에 칭량한다."), ("text", "Turn the power off.", "전원을 끈다."),
    ]
    assert len(set(first)) == 3 and all(key[0].isalpha() and key[1:].isdigit() and len(key) == 3 for key in first)


def test_a_text_that_is_the_same_is_not_asked_again_not_even_in_the_next_revision(client: TestClient, checker: FakeChecker) -> None:
    ids, _ = make_translated_pair(client)
    assert check_all(client, ids) == []
    asked = sum(map(len, checker.asked))
    state = get_state(client, ids)["check"]
    assert state["seen"] == asked == 4 and state["batches"] == []

    freeze_and_publish(client, ids)
    assert post_next_revision(client, ids.document_id, "qa.member").status_code == 201
    new_id = max(row.id for row in run_async(client, lambda: _list_revisions(ids.document_id)))
    again = client.get(f"/api/ai/revisions/{new_id}", headers=as_user("qa.member")).json()["check"]

    assert again["seen"] == 4 and again["batches"] == [] and len(checker.payloads) == len(checker.asked)
    assert sum(map(len, checker.asked)) == asked  # 새 판의 글이 그대로라 모델을 다시 부르지 않았다


async def _list_revisions(document_id: int) -> list[Revision]:
    async with SessionLocal() as session:
        return list((await session.scalars(select(Revision).where(Revision.document_id == document_id))).all())


def test_changing_either_text_makes_the_pair_unseen_again_and_the_suspect_disappears(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    assert get_state(client, ids)["check"]["suspects"] == 1
    en = get_source(client, ids, "qa.member", "en")

    put_source(client, ids, "qa.member", en["source"].replace("30 hours", "30 minutes"), base=en["version"], lang="en")

    state = get_state(client, ids)["check"]
    assert state == {"seen": 2, "suspects": 0, "unseen": 1, "skipped": {}, "batches": [["b-p001"]]}
    assert get_pair_rows(client, ids)["b-p001"]["suspect"] is None
    ko = get_source(client, ids, "qa.member", "ko")  # 다른 쪽을 고쳐도 마찬가지다
    put_source(client, ids, "qa.member", ko["source"].replace("전원을 끈다", "전원을 끄고 기다린다"), base=ko["version"], lang="ko")
    assert read_unseen(client, ids) == ["b-p001", "b-p002"]


def test_changing_the_widths_of_a_table_keeps_what_was_found_about_it(client: TestClient, checker: FakeChecker) -> None:
    ko, en = "{#b-t001}\n| 시간 | 비고 |\n|---|---|\n| 30분 | 칭량 |\n", "{#b-t001}\n| Time | Note |\n|---|---|\n| 30 hours | Weighing |\n"
    ids = make_pair_revision(client, ko, en)
    check_all(client, ids)
    before = get_state(client, ids)["check"]
    source = get_source(client, ids, "qa.member", "ko")

    saved = put_source(client, ids, "qa.member", source["source"].replace("|---|---|", "|----|----------------|"), base=source["version"], lang="ko")

    assert saved.status_code == 200 and (before["seen"], before["suspects"]) == (1, 1) and get_state(client, ids)["check"] == before
    assert get_pair_rows(client, ids)["b-t001"]["suspect"]["en"] == "30 hours"


def test_a_pair_that_is_asked_once_is_not_asked_again(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    again = post_check(client, ids, ["b-h001", "b-p001"])

    assert again.status_code == 200 and again.json()["failed"] == [] and len(checker.payloads) == 1
    assert {row["block_id"] for row in again.json()["rows"]} == {"b-h001", "b-p001"}  # 행은 새로 받는다


# --- 묻지 않는 짝 다섯 ---------------------------------------------------------------------------------------------------------------


def test_five_kinds_of_pairs_are_left_out(client: TestClient, checker: FakeChecker) -> None:
    ko = (
        "# 목적 {#b-h001}\n\n원료를 칭량한다. {#b-p001}\n\n같은 글 {#b-p002}\n\n"
        "{#b-t001}\n| 원료 | 칭량 |\n|---|---|\n| 5 mg | 30분 안에 |\n\n"
        "# 둘째 {#b-p004}\n\n초안 번역이다. {#b-p005 .ai-draft}\n\n한국어에만 있다. {#b-p006}\n"
    )
    en = (
        "# Purpose {#b-h001}\n\nWeigh the material. {#b-p001}\n\n같은 글 {#b-p002}\n\n"
        "{#b-t001}\n| Material | Weigh | Note |\n|---|---|---|\n| 5 mg | in 30 minutes | x |\n\n"
        "A paragraph where a heading is. {#b-p004}\n\nA draft translation. {#b-p005}\n\nOnly in English. {#b-p007}\n"
    )
    ids = make_pair_revision(client, ko, en)

    state = get_state(client, ids)["check"]

    assert state["batches"] == [["b-h001", "b-p001"]]  # 짝 없음 · 글이 같음 · 표 모양이 다름 · 종류가 다름 · 확인 안 한 초안 — 다섯이 모두 빠졌다
    post_check(client, ids, ["b-h001", "b-p001", "b-p002", "b-t001", "b-p004", "b-p005", "b-p006", "b-p007"])
    assert sorted(text for pairs in checker.asked for text, _ in pairs) == ["Purpose", "Weigh the material."]
    failed = post_check(client, ids, ["b-p002", "b-t001"]).json()["failed"]
    assert {item["block_id"]: item["reason"] for item in failed} == {"b-p002": "changed", "b-t001": "changed"}  # 이제 물을 짝이 아니다


# --- 답을 믿는 정도 -----------------------------------------------------------------------------------------------------------------


def test_words_the_model_made_up_are_dropped_and_the_note_is_text_only(client: TestClient, checker: FakeChecker) -> None:
    long_note = "x" * 500
    checker.judge = lambda pair: (
        {"verdict": "meaning", "en": "made up", "ko": "30분", "note_en": '<b>Differs</b> see [here](http://evil.example/a) <a href="x', "note_ko": long_note}
        if "30 hours" in pair["en"] else {"verdict": "ok"}
    )
    ids = make_pair_revision(client)

    post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    suspect = get_pair_rows(client, ids)["b-p001"]["suspect"]
    assert (suspect["en"], suspect["ko"]) == ("", "30분")
    assert suspect["note_en"] == 'Differs see here <a href="x' and len(suspect["note_ko"]) == 300
    assert "evil.example" not in str(suspect) and "</" not in suspect["note_en"]


def test_a_pair_the_model_leaves_out_stays_unseen(client: TestClient, checker: FakeChecker) -> None:
    checker.judge = lambda pair: None if pair["en"] == "Purpose" else judge_hours(pair)
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert list_failed(response) == {"b-h001": "no_reply"}
    assert response.json()["state"]["check"] == {"seen": 2, "suspects": 1, "unseen": 1, "skipped": {}, "batches": [["b-h001"]]}
    checker.judge = judge_hours
    assert list_failed(post_check(client, ids, ["b-h001"])) == {} and get_state(client, ids)["check"]["batches"] == []


def test_a_verdict_that_is_not_one_of_the_three_stays_unseen(client: TestClient, checker: FakeChecker) -> None:
    checker.judge = lambda pair: {"verdict": "maybe"} if pair["en"] == "Purpose" else judge_hours(pair)
    ids = make_pair_revision(client)

    assert list_failed(post_check(client, ids, ["b-h001", "b-p001"])) == {"b-h001": "no_reply"}
    [call] = run_async(client, read_calls)
    assert call.failed == {"bad_verdict": 1}


def test_an_answer_with_an_unknown_or_repeated_key_is_not_used_at_all_and_everything_is_asked_again(client: TestClient, checker: FakeChecker) -> None:
    def mix_up(call: int, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if call == 1:  # 첫 답은 열쇠 하나가 겹친다 — 맞는 열쇠의 판정도 믿을 수 없다
            return [items[0], {**items[1], "key": items[0]["key"]}, items[2]]
        return items

    checker.mix_up = mix_up
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.status_code == 200 and response.json()["failed"] == []
    assert len(checker.payloads) == 2
    assert {pair["key"] for pair in checker.payloads[0]["pairs"]}.isdisjoint(pair["key"] for pair in checker.payloads[1]["pairs"])  # 새 열쇠로 다시
    assert response.json()["state"]["check"]["suspects"] == 1
    assert [call.failed for call in run_async(client, read_calls)] == [{"mixed": 3}, None]


def test_an_answer_that_stays_mixed_up_stores_nothing(client: TestClient, checker: FakeChecker) -> None:
    checker.mix_up = lambda call, items: [{**items[0], "key": "zz9"}]
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.status_code == 200
    assert {item["reason"] for item in response.json()["failed"]} == {"no_reply"} and len(response.json()["failed"]) == 3
    assert count_checks(client, ids) == 0 and len(checker.payloads) == 2


def test_a_second_question_that_fails_keeps_nothing_but_the_first_question_decides(client: TestClient, checker: FakeChecker, monkeypatch: pytest.MonkeyPatch) -> None:
    """첫 물음이 안 되면 까닭을 그대로 올리고 아무것도 쓰지 않는다."""
    monkeypatch.setattr(llm, "call_chat", _broken)
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001"])

    assert (response.status_code, response.json()["detail"]["code"]) == (503, "ai_unavailable")
    assert count_checks(client, ids) == 0


async def _broken(*_args: Any, **_kwargs: Any) -> Any:
    from app.ai.client import AiCallError

    raise AiCallError("server_error")


# --- 닫기와 되돌리기 ----------------------------------------------------------------------------------------------------------------


def find_suspect_id(client: TestClient, ids: DocIds) -> int:
    return next(row["suspect"]["id"] for row in read_rows(client, ids) if row["suspect"])


def test_a_suspect_is_closed_and_reopened_by_an_author_or_an_admin_and_remembers_who(client: TestClient, checker: FakeChecker, sysadmin: None) -> None:
    ids = make_pair_revision(client, second_author="qa.lead")
    check_all(client, ids)
    check_id = find_suspect_id(client, ids)

    closed = patch_check(client, check_id, True, "qa.lead")  # 영어 원문의 작성자 — 판 원문의 작성자 중 하나

    assert closed.status_code == 200, closed.text
    [row] = [row for row in closed.json()["rows"] if row["suspect"]]
    assert row["block_id"] == "b-p001" and row["suspect"]["dismissed_by"]["login_id"] == "qa.lead" and row["suspect"]["dismissed_at"] is not None
    assert closed.json()["state"]["check"]["suspects"] == 0 and closed.json()["state"]["check"]["seen"] == 3
    assert get_pair_rows(client, ids)["b-p001"]["suspect"]["dismissed_by"]["login_id"] == "qa.lead"  # 닫은 의심은 행에 남는다
    first_time = row["suspect"]["dismissed_at"]
    again = patch_check(client, check_id, True, "dev.admin")
    assert again.json()["rows"][0]["suspect"]["dismissed_by"]["login_id"] == "qa.lead" and again.json()["rows"][0]["suspect"]["dismissed_at"] == first_time

    reopened = patch_check(client, check_id, False, "dev.admin")

    assert reopened.status_code == 200
    assert [row["suspect"]["dismissed_by"] for row in reopened.json()["rows"] if row["suspect"]] == [None]
    assert reopened.json()["state"]["check"]["suspects"] == 1


def test_someone_who_is_not_an_author_cannot_check_or_close_but_can_read(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    check_id = find_suspect_id(client, ids)

    check = post_check(client, ids, ["b-h001"], "prod.member")
    closing = patch_check(client, check_id, True, "prod.member")
    state = get_state(client, ids, "prod.member")

    assert (check.status_code, check.json()["detail"]["code"]) == (403, "not_allowed")
    assert (closing.status_code, closing.json()["detail"]["code"]) == (403, "not_allowed")
    assert state["can_check"] is False and state["check"]["suspects"] == 1 and state["check"]["batches"] == []  # 읽기는 누구나 — 물을 묶음은 없다
    assert get_pair_rows(client, ids, "prod.member")["b-p001"]["suspect"]["verdict"] == "meaning"


def test_a_frozen_revision_cannot_be_closed_or_asked_but_can_be_read(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    check_id = find_suspect_id(client, ids)
    run_async(client, lambda: set_state(ids, "frozen"))

    closing, check = patch_check(client, check_id, True), post_check(client, ids, ["b-h001"])

    assert (closing.status_code, closing.json()["detail"]["code"]) == (409, "revision_not_draft")
    assert (check.status_code, check.json()["detail"]["code"]) == (409, "revision_not_draft")
    assert get_pair_rows(client, ids)["b-p001"]["suspect"]["dismissed_by"] is None and get_state(client, ids)["check"]["suspects"] == 1


def test_an_unknown_check_is_not_found_and_an_ok_line_is_not_a_suspect(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    ok_id = run_async(client, lambda: _find_check_id("ok"))

    assert patch_check(client, 999_999, True).json()["detail"]["code"] == "pair_check_not_found"
    assert patch_check(client, ok_id, True).status_code == 404


async def _find_check_id(verdict: str) -> int:
    async with SessionLocal() as session:
        return (await session.execute(select(AiPairCheck.id).where(AiPairCheck.verdict == verdict).limit(1))).scalar_one()


def test_with_the_ai_off_what_is_there_is_still_shown_and_can_be_closed(client: TestClient, checker: FakeChecker, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    check_id = find_suspect_id(client, ids)
    monkeypatch.setattr(settings, "ai_enabled", False)

    state = get_state(client, ids)
    closed = patch_check(client, check_id, True)
    asked = post_check(client, ids, ["b-h001"])

    assert state["is_on"] is False and state["check"]["suspects"] == 1
    assert closed.status_code == 200 and closed.json()["state"]["check"]["suspects"] == 0
    assert (asked.status_code, asked.json()["detail"]["code"]) == (409, "ai_off")


# --- 얼림 · 미리보기 -----------------------------------------------------------------------------------------------------------------


def test_a_suspect_does_not_block_freezing_and_a_closed_one_is_not_counted(client: TestClient, checker: FakeChecker) -> None:
    checker.judge = lambda pair: HOURS if pair["en"] == "Purpose" else {"verdict": "ok"}
    ids, _ = make_translated_pair(client)
    check_all(client, ids)
    state = get_state(client, ids)["check"]
    assert state["suspects"] >= 1

    frozen = post_freeze(client, ids.revision_id, "qa.member")

    assert frozen.status_code == 200, frozen.text
    assert get_state(client, ids)["check"]["suspects"] == state["suspects"]  # 얼려도 읽는다


def test_the_preview_shows_the_suspect_on_the_stored_text_only_and_it_vanishes_when_the_typed_text_changes(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    en = get_source(client, ids, "qa.member", "en")["source"]

    def preview(source: str) -> list[dict[str, Any]]:
        response = client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user("qa.member"), json={"lang": "en", "source": source})
        assert response.status_code == 200, response.text
        return [check for check in response.json()["checks"] if check["code"] == "ai_suspect"]

    [found] = preview(en)
    assert (found["severity"], found["block_id"], found["args"]) == ("suspect", "b-p001", {"mine": "30 hours", "other": "30분"})
    assert preview(en.replace("30 hours", "30 hour")) == []  # 친 글의 해시로 본다 — 고치면 사라진다
    ko = get_source(client, ids, "qa.member", "ko")["source"]
    [from_ko] = [check for check in client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user("qa.member"), json={"lang": "ko", "source": ko}).json()["checks"] if check["code"] == "ai_suspect"]
    assert from_ko["args"] == {"mine": "30분", "other": "30 hours"}  # 이쪽 · 다른 언어의 낱말
    patch_check(client, find_suspect_id(client, ids), True)
    assert preview(en) == []  # 닫은 의심은 내지 않는다


# --- 경합 · 잠금 · 크기 ---------------------------------------------------------------------------------------------------------------


def test_nothing_is_held_while_the_model_thinks_and_a_text_changed_meanwhile_stays_unseen(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)

    async def edit_meanwhile(_call: int) -> None:
        await save_as(ids, "en", lambda text: text.replace("30 hours", "3 hours"))

    checker.on_call = edit_meanwhile

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.status_code == 200 and response.json()["failed"] == []
    assert get_state(client, ids)["check"]["batches"] == [["b-p001"]]  # 물은 글은 옛 글이라 새 글은 안 본 짝이다
    assert get_pair_rows(client, ids)["b-p001"]["suspect"] is None


def test_two_people_asking_the_same_pairs_at_once_leave_one_row_and_do_not_undo_a_closing(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    blocks = ["b-h001", "b-p001", "b-p002"]

    async def never() -> bool:
        return False

    async def second_person_finishes_and_closes(call: int) -> None:
        if call == 1:  # 첫 사람의 모델이 생각하는 사이 둘째 사람이 같은 짝을 묻고 의심을 닫는다
            await pair_checks.create_checks(revision_id=ids.revision_id, block_ids=blocks, actor="qa.member", is_disconnected=never)
            async with SessionLocal() as session:
                check_id = (await session.execute(select(AiPairCheck.id).where(AiPairCheck.verdict == "meaning", AiPairCheck.document_id == ids.document_id))).scalar_one()
            await pair_checks.set_dismissed(check_id=check_id, is_dismissed=True, actor="qa.member")

    checker.on_call = second_person_finishes_and_closes

    run_async(client, lambda: pair_checks.create_checks(revision_id=ids.revision_id, block_ids=blocks, actor="qa.member", is_disconnected=never))

    assert len(checker.payloads) == 2 and count_checks(client, ids) == 3
    assert get_state(client, ids)["check"] == {"seen": 3, "suspects": 0, "unseen": 0, "skipped": {}, "batches": []}  # 닫은 의심을 늦게 온 같은 결과가 열지 않았다
    assert get_pair_rows(client, ids)["b-p001"]["suspect"]["dismissed_by"]["login_id"] == "qa.member"


def test_a_batch_holds_twenty_pairs_or_four_thousand_characters(client: TestClient, checker: FakeChecker) -> None:
    def build(count: int, write: Callable[[int], str]) -> str:
        return "".join(f"{write(n)} {{#b-p{n:03d}}}\n\n" for n in range(1, count + 1))

    ids = make_pair_revision(client, build(25, lambda n: f"원료 {n}을 칭량한다."), build(25, lambda n: f"Weigh material {n}."))
    batches = get_state(client, ids)["check"]["batches"]
    assert [len(batch) for batch in batches] == [MAX_CHECK_PAIRS, 5] and batches[0][0] == "b-p001" and batches[1][-1] == "b-p025"

    ids = make_pair_revision(client, build(7, lambda n: "가" * 900 + str(n)), build(7, lambda n: "a" * 900 + str(n)))  # 한 짝이 1,802자 — 셋이면 4,000자를 넘는다
    assert [len(batch) for batch in get_state(client, ids)["check"]["batches"]] == [2, 2, 2, 1]
    assert MAX_CHECK_CHARS == 4_000


def test_the_state_of_a_big_document_reads_the_results_with_one_query(client: TestClient, checker: FakeChecker) -> None:
    total = 400
    ko = "".join(f"원료 {n}을 칭량한다. {{#b-p{n:04d}}}\n\n" for n in range(1, total + 1))
    en = "".join(f"Weigh material {n}. {{#b-p{n:04d}}}\n\n" for n in range(1, total + 1))
    ids = make_pair_revision(client, ko, en)
    statements: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        if "ai_pair_checks" in statement:
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        state = get_state(client, ids)
        rows = read_rows(client, ids)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)

    assert sum(map(len, state["check"]["batches"])) == total and len(rows) == total + 1
    assert len(statements) == 2  # 상태 하나 · 짝 보기 하나 — 행마다 묻지 않는다


# --- 로그 · 기록 --------------------------------------------------------------------------------------------------------------------


def test_the_log_and_the_usage_have_counts_and_codes_but_no_text(client: TestClient, checker: FakeChecker, caplog: pytest.LogCaptureFixture) -> None:
    checker.judge = lambda pair: {**HOURS, "note_en": "SECRET-NOTE"} if "30 hours" in pair["en"] else {"verdict": "ok"}
    ids = make_pair_revision(client, KO.replace("전원을 끈다", "비밀 문장"), EN)
    with caplog.at_level(logging.DEBUG):
        post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    shown = [record for record in caplog.records if record.name.startswith("app.")]  # 드라이버의 DEBUG 줄은 SQL 값을 싣는다 — 이 앱이 남긴 줄만
    dump = "\n".join(f"{record.getMessage()} {sorted(record.__dict__.items(), key=str)}" for record in shown)
    [record] = [record for record in caplog.records if record.name == "app.ai.pair_checks"]
    assert record.getMessage() == f"AI check revision={ids.revision_id} asked=3 stored=3 failed={{}}"
    for secret in ("SECRET-NOTE", "비밀 문장", "gw.example", "Weigh the material", "Purpose"):
        assert secret not in dump
    assert checker.systems and "Output a single JSON object" in checker.systems[0]


def test_the_fields_the_prompt_names_are_the_fields_that_are_sent(client: TestClient, checker: FakeChecker) -> None:
    prompt = llm.load_prompt("check")
    named = set(prompt.split("The data object has these fields:")[1].split("## How to answer")[0].replace("`", " ").split())
    ids = make_pair_revision(client)

    post_check(client, ids, ["b-h001"])

    payload = checker.payloads[0]
    assert {"doc_type", "pairs", "key", "kind", "en", "ko"} <= named
    assert set(payload) == {"task", "doc_type", "pairs"} and set(payload["pairs"][0]) == {"key", "kind", "en", "ko"}


def test_the_stored_line_names_the_model_and_the_prompt_version(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    post_check(client, ids, ["b-h001"])

    async def read() -> tuple[str, int]:
        async with SessionLocal() as session:
            row = (await session.scalars(select(AiPairCheck).where(AiPairCheck.document_id == ids.document_id))).one()
            return row.model, row.prompt_version

    assert run_async(client, read) == ("m1", llm.PROMPT_VERSIONS["check"])


def test_one_language_alone_cannot_be_checked(client: TestClient, checker: FakeChecker) -> None:
    ids = post_doc(client, "qa.member")
    save_text(client, ids, FRONT % "ko" + KO)

    response = post_check(client, ids, ["b-h001"])

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "pairs_need_two_langs")
    assert get_state(client, ids)["check"] == {"seen": 0, "suspects": 0, "unseen": 0, "skipped": {}, "batches": []}
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201


# --- 틀린 안심을 막는 것 ---------------------------------------------------------------------------------------------------------------


def test_a_verdict_one_key_early_is_not_stored_and_a_second_try_that_is_also_shifted_stores_nothing(client: TestClient, checker: FakeChecker) -> None:
    def shift(_call: int, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """첫 짝을 빠뜨리고 판정을 한 칸씩 앞 열쇠에 적는다 — 마지막 열쇠는 빠진다."""
        return [{**items[n + 1], "key": items[n]["key"]} for n in range(len(items) - 1)]

    checker.mix_up = shift
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.status_code == 200 and len(checker.payloads) == 2  # 밀린 답을 쓰지 않고 새 열쇠로 다시 물었다
    assert {item["reason"] for item in response.json()["failed"]} == {"no_reply"} and len(response.json()["failed"]) == 3
    assert count_checks(client, ids) == 0 and response.json()["state"]["check"]["unseen"] == 3
    assert [call.failed for call in run_async(client, read_calls)] == [{"mixed": 3}, {"mixed": 3}]


def test_a_shifted_first_answer_and_a_straight_second_one_are_used(client: TestClient, checker: FakeChecker) -> None:
    checker.mix_up = lambda call, items: [{**items[n + 1], "key": items[n]["key"]} for n in range(len(items) - 1)] if call == 1 else items
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.json()["failed"] == [] and response.json()["state"]["check"]["suspects"] == 1
    assert get_pair_rows(client, ids)["b-p001"]["suspect"]["en"] == "30 hours"


def test_a_pair_with_one_side_empty_is_asked_and_counted_when_nothing_can_be_asked(client: TestClient, checker: FakeChecker) -> None:
    ko = "원료를 칭량한다. {#b-p001}\n\n같다 {#b-p002}\n"
    en = "&nbsp; {#b-p001}\n\n같다 {#b-p002}\n"
    checker.judge = lambda pair: {"verdict": "missing", "en": "", "ko": "원료를 칭량한다", "note_en": "English says nothing.", "note_ko": "영어에 내용이 없습니다."}
    ids = make_pair_revision(client, ko, en)

    state = get_state(client, ids)["check"]
    post_check(client, ids, ["b-p001"])

    assert state == {"seen": 0, "suspects": 0, "unseen": 1, "skipped": {"same_text": 1}, "batches": [["b-p001"]]}
    assert get_pair_rows(client, ids)["b-p001"]["suspect"]["verdict"] == "missing"


def test_the_counts_do_not_depend_on_who_asks_and_empty_batches_still_say_why(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    reader = get_state(client, ids, "prod.member")["check"]
    run_async(client, lambda: set_state(ids, "frozen"))
    frozen = get_state(client, ids)["check"]

    assert reader["batches"] == [] and reader["unseen"] == 3  # 못 묻는 사람에게도 "안 본 짝이 있다"
    assert frozen["batches"] == [] and frozen["unseen"] == 3 and frozen["seen"] == 0  # 얼린 판은 "다 봤다"가 아니다


def test_a_revision_frozen_while_the_model_thinks_is_refused_after_the_answer_is_kept(client: TestClient, checker: FakeChecker) -> None:
    async def freeze(_call: int) -> None:
        await set_state(ids, "frozen")

    ids = make_pair_revision(client)
    checker.on_call = freeze

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "revision_not_draft")
    assert count_checks(client, ids) == 3  # 물은 글의 결과는 해시에 붙어 남는다


def test_a_batch_bigger_than_the_server_allows_is_split_and_a_pair_that_is_too_long_is_refused(client: TestClient, checker: FakeChecker) -> None:
    def build(count: int, size: int, lang: str) -> str:
        return "".join(f"{(chr(0xAC00) if lang == 'ko' else 'a') * size}{n} {{#b-p{n:03d}}}\n\n" for n in range(1, count + 1))

    ids = make_pair_revision(client, build(5, 1_200, "ko") + "가" * 8_000 + " {#b-p009}\n", build(5, 1_200, "en") + "a {#b-p009}\n")
    blocks = ["b-p001", "b-p002", "b-p003", "b-p004", "b-p005", "b-p009"]

    response = post_check(client, ids, blocks)  # 한 번에 보낸 다섯 짝은 2,400자씩 — 4,000자를 넘는다

    assert list_failed(response) == {"b-p009": "too_long"}
    assert [len(payload["pairs"]) for payload in checker.payloads] == [1, 1, 1, 1, 1]
    assert response.json()["state"]["check"]["skipped"] == {"too_long": 1}


def test_the_same_sentence_asked_by_two_requests_keeps_the_doubt_even_when_an_ok_comes_first(client: TestClient, checker: FakeChecker) -> None:
    ko = "원료를 30분 안에 칭량한다. {#b-p001}\n\n가나다 {#b-p002}\n\n원료를 30분 안에 칭량한다. {#b-p003}\n"
    en = "Weigh within 30 hours. {#b-p001}\n\nabc def {#b-p002}\n\nWeigh within 30 hours. {#b-p003}\n"
    ids = make_pair_revision(client, ko, en)

    async def never() -> bool:
        return False

    async def other_request_answers_ok_first(call: int) -> None:
        if call == 1:
            checker.judge = lambda pair: {"verdict": "ok"}
            await pair_checks.create_checks(revision_id=ids.revision_id, block_ids=["b-p003"], actor="qa.member", is_disconnected=never)
            checker.judge = judge_hours

    checker.on_call = other_request_answers_ok_first

    outcome = run_async(client, lambda: pair_checks.create_checks(revision_id=ids.revision_id, block_ids=["b-p001", "b-p002"], actor="qa.member", is_disconnected=never))

    assert dict(outcome.failed) == {} and {"b-p001", "b-p003"} <= outcome.rows  # 같은 글을 쓰는 다른 묶음의 행도 함께
    assert get_state(client, ids)["check"]["suspects"] == 2  # 의심이 ok에 막히지 않았다


def test_a_prompt_that_was_raised_asks_the_oks_again_and_overwrites_them_but_never_a_closed_doubt(client: TestClient, checker: FakeChecker, monkeypatch: pytest.MonkeyPatch) -> None:
    checker.judge = lambda pair: {"verdict": "ok"}
    ids = make_pair_revision(client)
    check_all(client, ids)
    assert get_state(client, ids)["check"]["unseen"] == 0
    monkeypatch.setitem(llm.PROMPT_VERSIONS, "check", llm.PROMPT_VERSIONS["check"] + 1)
    monkeypatch.setattr(settings, "ai_model", "m2")  # 모델 이름이 바뀐 것은 따지지 않는다

    assert get_state(client, ids)["check"] == {"seen": 0, "suspects": 0, "unseen": 3, "skipped": {}, "batches": [["b-h001", "b-p001", "b-p002"]]}
    checker.judge = judge_hours
    assert check_all(client, ids) == []

    state = get_state(client, ids)["check"]
    assert (state["seen"], state["suspects"], state["unseen"]) == (3, 1, 0) and len(checker.payloads) == 2
    close = find_suspect_id(client, ids)
    patch_check(client, close, True)
    monkeypatch.setitem(llm.PROMPT_VERSIONS, "check", llm.PROMPT_VERSIONS["check"] + 1)
    assert get_state(client, ids)["check"]["unseen"] == 2  # 옛 판의 의심은 그대로 본 것이다 — 다시 묻는 것은 ok뿐


def test_a_suspect_whose_text_has_changed_cannot_be_closed(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    check_id = find_suspect_id(client, ids)
    en = get_source(client, ids, "qa.member", "en")
    put_source(client, ids, "qa.member", en["source"].replace("30 hours", "31 hours"), base=en["version"], lang="en")

    response = patch_check(client, check_id, True)

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "pair_check_not_found")


def test_a_second_question_that_fails_leaves_the_pairs_unseen(client: TestClient, checker: FakeChecker) -> None:
    async def fail_the_second(call: int) -> None:
        if call >= 2:
            raise AiCallError("client_error")

    checker.mix_up = lambda call, items: [{**items[0], "key": "zz9"}]
    checker.on_call = fail_the_second
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.status_code == 200 and len(response.json()["failed"]) == 3 and count_checks(client, ids) == 0
    assert response.json()["state"]["check"]["unseen"] == 3


def test_a_note_with_half_an_emoji_does_not_break_the_answer(client: TestClient, checker: FakeChecker, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai.client import AiReply

    checker.judge = lambda pair: {**HOURS, "note_en": "limit differs HALF"} if "30 hours" in pair["en"] else {"verdict": "ok"}

    async def call(endpoint: Any, messages: Any, *, max_tokens: int, timeout: float) -> AiReply:
        reply = await checker(endpoint, messages, max_tokens=max_tokens, timeout=timeout)
        return AiReply(reply.content.replace("HALF", chr(92) + "ud83d"), reply.is_cut, 11, 7)  # JSON 이스케이프로 쓴 짝 없는 서로게이트

    monkeypatch.setattr(llm, "call_chat", call)
    ids = make_pair_revision(client)

    response = post_check(client, ids, ["b-h001", "b-p001", "b-p002"])

    assert response.status_code == 200 and get_pair_rows(client, ids)["b-p001"]["suspect"]["note_en"] == ""


def test_the_preview_and_the_views_read_only_what_they_use(client: TestClient, checker: FakeChecker) -> None:
    ids = make_pair_revision(client)
    check_all(client, ids)
    en = get_source(client, ids, "qa.member", "en")
    put_source(client, ids, "qa.member", en["source"].replace("Purpose", "Aim"), base=en["version"], lang="en")  # 옛 글의 ok 줄 하나가 남는다

    async def load() -> tuple[int, int, int]:
        async with SessionLocal() as session:
            everything = await load_verdicts(session, ids.document_id)
            opened = await load_verdicts(session, ids.document_id, only_open=True)
            current = await load_verdicts(session, ids.document_id, en_hashes=set())
            return len(everything), len(opened), len(current)

    assert run_async(client, load) == (3, 1, 0)  # 열린 의심은 하나, 해시를 안 주면 아무 줄도 안 읽는다
