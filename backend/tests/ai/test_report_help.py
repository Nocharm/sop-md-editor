"""The help of the check report through the API (S16) — two questions to the company model, one after the other: the summary with corrections the app has tried, and terms with two names. Nothing is ever
written; one question may fail and the rest is still there."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.ai import llm, report_help
from app.ai.client import AiCallError, AiEndpoint, AiReply
from app.ai.llm import AiBusy, AiDisconnected
from app.db import engine
from app.settings import settings
from tests.ai import DATA_RE, read_calls
from tests.ai.test_drafts import get_pair_rows, make_revision, read_body, save_as, set_state
from tests.ai.test_fake_server import Starter, fake_ai
from tests.ai.test_help_payloads import EN, KO
from tests.documents import DocIds, as_user, get_source, list_snapshots, post_doc, run_async
from tests.documents.test_lifecycle import make_translated_pair, read_code

__all__ = ["fake_ai"]  # 고정물을 들인다

TERM_KO = KO.replace("세척한다. {#b-p004}", "배지를 버린다. {#b-p004}")
TERM_EN = EN + "\n## Cleaning {#b-h022}\n\nDiscard the media. {#b-p004}\n"
SUMMARY = {"ko": "2장 절차에 할 일이 몰려 있습니다.", "en": "Most of the work is in chapter 2, Procedures."}
RIGHT = {"b-p002": "Install the filter within 20 minutes.", "b-t001": "24 hours"}


@dataclass
class FakeHelper:
    """call_chat 자리의 모델 — 숫자가 틀린 조각을 알고, 배지가 두 이름인 것을 안다. on_call은 답하기 전에 그 물음의 task로 불린다."""

    on_call: Callable[[str], Awaitable[None]] | None = None
    change: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None  # 답을 망친다 — (task, 바른 답)
    payloads: list[dict[str, Any]] = field(default_factory=list)

    async def __call__(self, _endpoint: AiEndpoint, messages: list[dict[str, str]], *, max_tokens: int, timeout: float) -> AiReply:
        found = DATA_RE.search(messages[1]["content"])
        assert found is not None
        payload = json.loads(found.group(2))
        self.payloads.append(payload)
        if self.on_call is not None:
            await self.on_call(payload["task"])
        answer = {"items": [{"ko": "배지", "en": ["media", "medium"]}]} if payload["task"] == "terms" else {"summary": SUMMARY, "items": [self.correct(item) for item in payload["items"]]}
        return AiReply(json.dumps(self.change(payload["task"], answer) if self.change is not None else answer, ensure_ascii=False), False, 11, 7)

    def correct(self, item: dict[str, Any]) -> dict[str, Any]:
        text = next((text for text in RIGHT.values() if text.split()[-1] == item["en"].split()[-1] or "24" in text and "24" in item["en"]), "")
        return {"key": item["key"], "side": "en" if text else "none", "text": text, "note_ko": "표에도 그렇게 적혀 있습니다.", "note_en": "The table says so too."}

    @property
    def tasks(self) -> list[str]:
        return [payload["task"] for payload in self.payloads]


@pytest.fixture
def helper(monkeypatch: pytest.MonkeyPatch) -> FakeHelper:
    fake = FakeHelper()
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "ai_base_url", "http://gw.example/v1")
    monkeypatch.setattr(settings, "ai_model", "m1")
    monkeypatch.setattr(llm, "RETRY_PAUSE_SECONDS", 0.01)
    monkeypatch.setattr(llm, "call_chat", fake)
    return fake


def ask_help(client: TestClient, ids: DocIds, login_id: str = "qa.member") -> httpx2.Response:
    return client.post(f"/api/ai/revisions/{ids.revision_id}/report", headers=as_user(login_id))


def read_help(client: TestClient, ids: DocIds) -> dict[str, Any]:
    response = ask_help(client, ids)
    assert response.status_code == 200, response.text
    return response.json()


def fail_on(task: str, code: str) -> Callable[[str], Awaitable[None]]:
    async def fail(asked: str) -> None:
        if asked == task:
            raise AiCallError(code)

    return fail


# --- 답 ------------------------------------------------------------------------------------------------------------------------------


def test_the_help_says_where_the_work_is_what_to_change_and_which_terms_are_split(client: TestClient, helper: FakeHelper) -> None:
    ids = make_revision(client, TERM_KO, TERM_EN)

    found = read_help(client, ids)

    assert helper.tasks == ["correct", "terms"] and found["failed"] is None and found["summary"] == SUMMARY
    row = get_pair_rows(client, ids)["b-p002"]
    assert found["fixes"][0] == {
        "block_id": "b-p002", "lang": "en", "hash": row["en"]["hash"], "partner_hash": row["ko"]["hash"], "note": {"ko": "표에도 그렇게 적혀 있습니다.", "en": "The table says so too."},
        "before": ["Install the filter within 30 minutes."], "texts": ["Install the filter within 20 minutes."],
    }
    assert [(fix["block_id"], fix["texts"][-1]) for fix in found["fixes"]] == [("b-p002", RIGHT["b-p002"]), ("b-t001", RIGHT["b-t001"])]
    assert found["terms"] == [{"ko": "배지", "en": ["Medium", "media"], "places": [{"block_id": "b-t001", "en": "Medium", "number": "2.1"}, {"block_id": "b-p004", "en": "media", "number": "2.2"}]}]


def test_a_correction_goes_in_the_way_it_came(client: TestClient, helper: FakeHelper) -> None:
    ids = make_revision(client, KO, EN)

    for fix in read_help(client, ids)["fixes"]:
        body = {"hash": fix["hash"], "partner_hash": fix["partner_hash"], "texts": fix["texts"], "confirm": False}
        answer = client.put(f"/api/revisions/{ids.revision_id}/sources/{fix['lang']}/blocks/{fix['block_id']}/pieces", headers=as_user("qa.member"), json=body)
        assert answer.status_code == 200 and answer.json()["changed"] == [] and answer.json()["rows"][0]["issues"] == []

    assert read_body(client, ids) == EN.replace("30 minutes", "20 minutes").replace("24 minutes", "24 hours")


def test_asking_for_help_writes_nothing(client: TestClient, helper: FakeHelper) -> None:
    ids = make_revision(client, KO, EN)
    before = [(get_source(client, ids, "qa.member", lang)["version"], list_snapshots(client, ids, lang)) for lang in ("en", "ko")], get_pair_rows(client, ids)

    read_help(client, ids)

    assert ([(get_source(client, ids, "qa.member", lang)["version"], list_snapshots(client, ids, lang)) for lang in ("en", "ko")], get_pair_rows(client, ids)) == before


def test_a_revision_with_nothing_left_is_not_asked_about(client: TestClient, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, _ = make_translated_pair(client)
    real = report_help.load_report

    async def load_clean(*args: Any) -> Any:
        return (await real(*args)).model_copy(update={"groups": []})

    monkeypatch.setattr(report_help, "load_report", load_clean)
    found = read_help(client, ids)

    assert found["summary"] is None and found["fixes"] == [] and found["failed"] is None and "correct" not in helper.tasks


def test_no_database_connection_is_held_while_the_model_thinks(client: TestClient, helper: FakeHelper) -> None:
    ids = make_revision(client, KO, EN)
    held: list[int] = []

    async def count(_task: str) -> None:
        held.append(engine.pool.checkedout())  # type: ignore[attr-defined]  # sqlite 파일은 QueuePool이다

    helper.on_call = count
    read_help(client, ids)

    assert held == [0, 0]


# --- 하나가 안 되면 --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("code", "reason"), [("timeout", "timeout"), ("connection", "refused"), ("client_error", "refused"), ("bad_reply", "bad_reply")])
def test_one_question_that_fails_leaves_the_other_answer(client: TestClient, helper: FakeHelper, code: str, reason: str) -> None:
    ids = make_revision(client, TERM_KO, TERM_EN)

    helper.on_call = fail_on("correct", code)
    terms_only = read_help(client, ids)
    llm.reset_state()
    helper.on_call = fail_on("terms", code)
    fixes_only = read_help(client, ids)

    assert (terms_only["summary"], terms_only["fixes"], len(terms_only["terms"]), terms_only["failed"]) == (None, [], 1, reason)
    assert (fixes_only["summary"], len(fixes_only["fixes"]), fixes_only["terms"], fixes_only["failed"]) == (SUMMARY, 2, [], reason)


def test_when_every_question_fails_the_reason_is_told(client: TestClient, helper: FakeHelper) -> None:
    ids = make_revision(client, KO, EN)

    async def fail(_task: str) -> None:
        raise AiCallError("client_error")

    helper.on_call = fail
    response = ask_help(client, ids)

    assert read_code(response) == (503, "ai_unavailable") and response.json()["detail"]["reason"] == "refused"


def test_an_answer_whose_keys_are_mixed_up_is_told_and_the_summary_stays(client: TestClient, helper: FakeHelper) -> None:
    helper.change = lambda task, answer: answer if task == "terms" else {**answer, "items": [{**item, "key": "zz9"} for item in answer["items"]]}
    ids = make_revision(client, KO, EN)

    found = read_help(client, ids)

    assert (found["summary"], found["fixes"], found["failed"]) == (SUMMARY, [], "bad_reply")
    assert [call.failed for call in run_async(client, read_calls)] == [{"mixed": 2}, {"unsupported": 1}]


def test_the_first_question_does_not_use_up_the_time_of_the_second(client: TestClient, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch) -> None:
    real, limits = report_help.ask_model, []

    async def ask(**kwargs: Any) -> Any:
        limits.append(kwargs["limit_seconds"])
        return await real(**kwargs)

    monkeypatch.setattr(report_help, "ask_model", ask)
    read_help(client, make_revision(client, KO, EN))

    assert limits[0] <= llm.REQUEST_LIMIT_SECONDS - report_help.TERMS_SHARE_SECONDS < limits[1] <= llm.REQUEST_LIMIT_SECONDS


def test_a_request_out_of_time_does_not_start_another_question(client: TestClient, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch) -> None:
    async def use_up(task: str) -> None:
        monkeypatch.setattr(report_help, "MIN_ASK_SECONDS", 1_000.0)

    helper.on_call = use_up
    found = read_help(client, make_revision(client, KO, EN))

    assert helper.tasks == ["correct"] and len(found["fixes"]) == 2 and found["failed"] == "timeout"


def test_no_free_slot_for_the_first_question_is_busy(client: TestClient, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch) -> None:
    async def busy(**_kwargs: Any) -> Any:
        raise AiBusy

    monkeypatch.setattr(report_help, "ask_model", busy)

    assert read_code(ask_help(client, make_revision(client, KO, EN))) == (503, "ai_busy")


def test_the_second_question_waits_in_line_again_rather_than_lose_the_first_answer(client: TestClient, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch) -> None:
    real, tries = report_help.ask_model, []

    async def busy_once(**kwargs: Any) -> Any:
        tries.append(kwargs["task"])
        if tries.count("terms") == 1:
            raise AiBusy
        return await real(**kwargs)

    monkeypatch.setattr(report_help, "ask_model", busy_once)
    found = read_help(client, make_revision(client, TERM_KO, TERM_EN))

    assert tries == ["correct", "terms", "terms"] and len(found["fixes"]) == 2 and len(found["terms"]) == 1 and found["failed"] is None


# --- 누가 언제 -------------------------------------------------------------------------------------------------------------------------


def test_who_may_ask_is_who_may_check_the_translation(client: TestClient, helper: FakeHelper, sysadmin: None) -> None:
    ids, single = make_revision(client, KO, EN, second_author="qa.lead"), post_doc(client, "qa.member")

    assert [ask_help(client, ids, login_id).status_code for login_id in ("qa.member", "qa.lead", "dev.admin")] == [200, 200, 200]
    assert read_code(ask_help(client, ids, "prod.member")) == (403, "not_allowed")
    assert read_code(ask_help(client, single)) == (409, "pairs_need_two_langs")
    assert read_code(ask_help(client, DocIds(0, 999999))) == (404, "revision_not_found")
    run_async(client, lambda: set_state(ids, "frozen"))
    assert read_code(ask_help(client, ids)) == (409, "revision_not_draft")


def test_a_server_without_ai_says_so(client: TestClient) -> None:
    assert read_code(ask_help(client, make_revision(client, KO, EN))) == (409, "ai_off")


def test_a_screen_that_left_stops_the_questions(client: TestClient, helper: FakeHelper) -> None:
    ids = make_revision(client, KO, EN)

    async def leave() -> bool:
        return bool(helper.payloads)

    async def ask() -> str:
        try:
            await report_help.create_report_help(revision_id=ids.revision_id, actor="qa.member", is_disconnected=leave)
        except AiDisconnected:
            return "left"
        return "answered"

    async def think(_task: str) -> None:
        await asyncio.sleep(2)

    helper.on_call = think

    assert run_async(client, ask) == "left" and helper.tasks == ["correct"]


def test_a_text_that_changed_while_the_model_was_thinking_is_not_written_over(client: TestClient, helper: FakeHelper) -> None:
    ids = make_revision(client, KO, EN)

    async def edit_meanwhile(task: str) -> None:
        if task == "correct":
            await save_as(ids, "en", lambda source: source.replace("within 30 minutes", "in 30 minutes"))

    helper.on_call = edit_meanwhile
    fix = read_help(client, ids)["fixes"][0]
    body = {"hash": fix["hash"], "partner_hash": fix["partner_hash"], "texts": fix["texts"], "confirm": False}
    answer = client.put(f"/api/revisions/{ids.revision_id}/sources/en/blocks/b-p002/pieces", headers=as_user("qa.member"), json=body)

    assert answer.json()["changed"] == ["b-p002"] and "in 30 minutes" in read_body(client, ids)


# --- 기록 ----------------------------------------------------------------------------------------------------------------------------


def test_the_usage_and_the_log_have_counts_and_no_text(client: TestClient, helper: FakeHelper, caplog: pytest.LogCaptureFixture) -> None:
    helper.change = lambda task, answer: answer if task == "terms" else {"summary": {"ko": "9장", "en": "9"}, "items": answer["items"][:1]}
    ids = make_revision(client, TERM_KO, TERM_EN)
    with caplog.at_level(logging.INFO):
        read_help(client, ids)

    calls = run_async(client, read_calls)
    assert [(call.feature, call.login_id, call.code, call.pieces) for call in calls] == [("report", "qa.member", "ok", 2), ("report_terms", "qa.member", "ok", len(helper.payloads[1]["pairs"]))]
    assert [call.failed for call in calls] == [{"no_reply": 1, "unsupported": 1}, None]
    written = caplog.text + repr([record.__dict__ for record in caplog.records if record.name.startswith("app")])
    assert not any(word in written for word in ("필터", "filter", "Install", "배지", "9장"))
    assert f"AI report help revision={ids.revision_id} fixes=1 terms=1 failed=None" in caplog.text


def test_the_fake_server_plays_both_parts(client: TestClient, fake_ai: Starter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "ai_base_url", f"{fake_ai('normal')}/v1")
    monkeypatch.setattr(settings, "ai_model", "fake")

    found, missing = read_help(client, make_revision(client, TERM_KO, TERM_EN)), read_help(client, make_revision(client, KO, EN))

    assert [(fix["block_id"], fix["texts"][-1]) for fix in found["fixes"]] == [("b-p002", RIGHT["b-p002"]), ("b-t001", RIGHT["b-t001"])]
    assert [term["ko"] for term in found["terms"]] == ["배지"] and found["failed"] is None
    assert missing["summary"] == {"ko": "2장 절차에 할 일이 가장 많습니다.", "en": "Most of the work is in chapter 2, Procedures."}  # the chapter with a clause nobody translated
