"""요청이 세어지는 길 — 성공한 답만, 인증이 정한 사람으로, 표에는 고리와 앱을 내릴 때 쓴다. 못 써도 요청은 그대로다."""

import asyncio
import logging
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import main
from app.settings import settings
from app.usage import counter as usage_counter
from app.usage.counter import run_usage_round, write_uses
from tests.documents import SRC, as_user, get_source, post_doc, put_source, run_async
from tests.imports import build_korean_docx, read_import
from tests.review import REVIEWER as DEV_REVIEWER
from tests.review import comment, make_review
from tests.usage import FakeClock, read_rows

AUTHOR = "qa.member"


def write_and_read(client: TestClient) -> dict[tuple[date, str, str], int]:
    run_async(client, write_uses)
    return read_rows(client)


def test_saving_the_text_is_writing_and_a_refused_save_is_nothing(client: TestClient, usage_clock: FakeClock) -> None:
    ids = post_doc(client, AUTHOR)
    today = usage_clock.at.date()
    for turn in range(3):  # 자동 저장 셋 — 이어서 쓴 것이다
        assert put_source(client, ids, AUTHOR, SRC + f"{turn}번째\n", base=turn + 1).status_code == 200
        usage_clock.move(seconds=5)
    assert put_source(client, ids, DEV_REVIEWER, SRC, base=4).status_code == 403
    assert put_source(client, ids, AUTHOR, SRC, base=1).status_code == 409
    assert put_source(client, ids, AUTHOR, "x" * 500_001, base=4).status_code == 422
    get_source(client, ids, AUTHOR)  # 읽기는 세지 않는다
    assert write_and_read(client) == {(today, AUTHOR, "write"): 1}

    usage_clock.move(minutes=11)
    assert put_source(client, ids, AUTHOR, SRC, base=4).status_code == 200
    assert write_and_read(client) == {(today, AUTHOR, "write"): 2}  # 있던 줄에 더한다


def test_each_kind_of_work_is_counted_as_its_own_feature(client: TestClient, usage_clock: FakeClock) -> None:
    ids = make_review(client)
    comment(client, ids, "5분이 맞나요?")
    assert client.get("/api/me", headers=as_user("qa.lead")).status_code == 200
    assert client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user("qa.lead")).status_code == 200
    graph = {"direction": "TD", "boxes": [{"id": "n1", "kind": "process", "text": "칭량"}], "arrows": []}
    assert client.post("/api/dialect/flowcharts/draw", json={"graph": graph}, headers=as_user("qa.lead")).status_code == 200
    read_import(client, build_korean_docx("첫 문단이다."))
    assert client.post(f"/api/ai/revisions/{ids.revision_id}/report", headers=as_user(AUTHOR)).status_code == 409  # 꺼져 있다 — 도움을 받지 못했다

    today = usage_clock.at.date()
    found = write_and_read(client)
    assert {key[1:] for key in found if key[1] == "qa.lead"} == {("qa.lead", "open"), ("qa.lead", "pdf"), ("qa.lead", "flow")}
    assert found[today, DEV_REVIEWER, "comment"] == found[today, AUTHOR, "write"] == 1
    assert [key[2] for key in found if key[2] in ("word", "suggest")] == ["word"]


def test_the_person_is_the_one_the_sign_in_found(client: TestClient, usage_clock: FakeClock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "keycloak")
    assert client.get("/api/me", headers=as_user("qa.member")).status_code == 401  # 토큰 없이 이름만 댄 요청
    monkeypatch.setattr(settings, "auth_mode", "dev")
    assert client.get("/api/me", headers=as_user("x" * 101)).status_code == 200  # 표의 폭을 넘는 이름은 줄째 거절되니 세지 않는다
    assert client.get("/api/health").status_code == 200
    assert write_and_read(client) == {}


def test_a_failed_write_is_tried_again_and_no_request_notices(client: TestClient, usage_clock: FakeClock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def refuse(_dialect: str) -> None:
        raise RuntimeError("secret detail")

    assert client.get("/api/me", headers=as_user(AUTHOR)).status_code == 200
    with monkeypatch.context() as broken:
        broken.setattr(usage_counter, "build_upsert", refuse)
        with caplog.at_level(logging.WARNING, logger=usage_counter.__name__):
            run_async(client, run_usage_round)
    assert "usage write failed: RuntimeError" in caplog.text and "secret detail" not in caplog.text and AUTHOR not in caplog.text
    assert read_rows(client) == {}

    usage_clock.move(minutes=11)
    assert client.get("/api/me", headers=as_user(AUTHOR)).status_code == 200
    assert write_and_read(client) == {(usage_clock.at.date(), AUTHOR, "open"): 2}


def test_the_loop_writes_and_stopping_the_app_writes_the_rest(client: TestClient, usage_clock: FakeClock, monkeypatch: pytest.MonkeyPatch) -> None:
    rounds: list[int] = []

    async def write_round() -> None:
        rounds.append(len(rounds))
        await run_usage_round()

    monkeypatch.setattr(usage_counter, "WRITE_EVERY_SECONDS", 0)
    monkeypatch.setattr(usage_counter, "run_usage_round", write_round)

    async def run_loop() -> None:
        task = asyncio.create_task(usage_counter.run_usage_loop())
        while len(rounds) < 3:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert client.get("/api/me", headers=as_user(AUTHOR)).status_code == 200
    run_async(client, run_loop)
    assert list(read_rows(client).values()) == [1]

    monkeypatch.setattr(usage_counter, "WRITE_EVERY_SECONDS", 3600)
    with TestClient(main.app) as app_client:
        assert app_client.get("/api/me", headers=as_user("qa.lead")).status_code == 200
    assert read_rows(client)[usage_clock.at.date(), "qa.lead", "open"] == 1

