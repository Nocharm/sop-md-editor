"""관리 첫 화면의 상태 — 관리자만, 칸마다 볼 것이 생기면 attention과 까닭, 켜지 않은 것은 off."""

import os
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import clock
from app.backups import ALIVE_FILE, JOB_DB_BACKUP
from app.ai.models import AiCall
from app.batch_runs import record_batch_run
from app.db import SessionLocal
from app.mail.models import MailOutbox
from app.models import BatchJobRun, HrSyncRun
from app.settings import settings
from tests.documents import as_user, run_async
from tests.equis import FakeEquis, make_document, make_effective, make_number, make_raw
from tests.equis.conftest import equis, equis_off, webhook  # noqa: F401 -- 고정물
from tests.media import post_icon
from tests.usage import FakeClock, add_use
from tests.usage.conftest import usage_clock  # noqa: F401 -- 고정물

ADMIN = as_user("dev.admin")


@pytest.fixture(autouse=True)
def clean_rows(client: TestClient, sysadmin: None) -> Iterator[None]:
    async def wipe() -> None:
        async with SessionLocal() as session:
            for table in (AiCall, BatchJobRun, HrSyncRun, MailOutbox):
                await session.execute(delete(table))
            await session.commit()

    run_async(client, wipe)
    yield
    run_async(client, wipe)


def read_overview(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/admin/overview", headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


async def _add(*rows: object) -> None:
    async with SessionLocal() as session:
        session.add_all(rows)
        await session.commit()


def test_only_an_administrator_sees_it(client: TestClient) -> None:
    assert client.get("/api/admin/overview", headers=as_user("qa.member")).status_code == 403


def test_a_server_with_nothing_switched_on_has_nothing_to_look_at(client: TestClient, equis_off: None, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811 -- 고정물
    monkeypatch.setattr(settings, "app_backup_dir", "")
    overview = read_overview(client)
    areas = ("templates", "backups", "mail", "ai", "equis")
    assert {area: overview[area]["state"] for area in areas} == {"templates": "ok", "backups": "off", "mail": "off", "ai": "off", "equis": "off"}
    assert overview["directory"]["reason"] in (None, "orphans")  # 부서를 잃은 문서는 같은 작업자의 앞 시험이 남긴 것일 수 있다
    saved = client.get("/api/admin/templates", headers=ADMIN).json()  # 버전도 같은 작업자의 앞 시험이 올려 두었을 수 있다
    assert {(each["kind"], each["version"]) for each in overview["templates"]["kinds"]} == {(kind, max(each["version"] for each in saved if each["kind"] == kind)) for kind in {each["kind"] for each in saved}}


def test_usage_is_the_people_of_the_last_week_against_the_week_before(client: TestClient, usage_clock: FakeClock) -> None:  # noqa: F811 -- 고정물
    assert read_overview(client)["usage"] == {"state": "ok", "people": 0, "change": None, "daily": [0] * 14}
    for login_id, days_ago in (("a", 0), ("b", 0), ("a", 3), ("a", 8)):
        add_use(client, login_id, "open", usage_clock.at - timedelta(days=days_ago))
    assert read_overview(client)["usage"] == {"state": "ok", "people": 2, "change": None, "daily": [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 2]}
    add_use(client, "c", "open", usage_clock.at - timedelta(days=13))
    assert read_overview(client)["usage"]["change"] == 0


def test_a_provisional_icon_waits_for_a_decision(client: TestClient) -> None:
    before = read_overview(client)["icons"]  # 같은 작업자의 DB에 앞 시험의 아이콘이 남아 있을 수 있다
    assert post_icon(client, "overview-gloves").status_code == 201
    waiting = read_overview(client)["icons"]
    assert (waiting["state"], waiting["provisional"], waiting["official"]) == ("attention", before["provisional"] + 1, before["official"])
    assert client.post("/api/admin/icons/overview-gloves/promote", headers=ADMIN).status_code == 200
    decided = read_overview(client)["icons"]
    assert (decided["state"], decided["provisional"], decided["official"]) == (before["state"], before["provisional"], before["official"] + 1)


def test_the_icons_shown_start_with_those_that_wait(client: TestClient) -> None:
    for key in ("0-overview-a", "0-overview-b", "0-overview-c", "0-overview-old"):
        assert post_icon(client, key, lang_names=("이름", "Name")).status_code == 201
    for path, body in (("0-overview-a/promote", None), ("0-overview-old/merge", {"into": "0-overview-a"})):
        assert client.post(f"/api/admin/icons/{path}", json=body, headers=ADMIN).status_code == 200
    samples = read_overview(client)["icons"]["samples"]
    assert len(samples) <= 5 and [each["key"] for each in samples][:2] == ["0-overview-b", "0-overview-c"]
    assert samples[0] == {"key": "0-overview-b", "name_ko": "이름", "name_en": "Name", "status": "provisional"}
    assert "merged" not in {each["status"] for each in samples}


@pytest.mark.parametrize(("alive_age", "dump_age", "is_failed", "expected"), [(0, 3600, False, ("ok", None)), (600, 3600, False, ("attention", "stale")), (0, 40 * 3600, False, ("attention", "old")), (0, 3600, True, ("attention", "failed")), (None, 3600, False, ("off", None))])  # fmt: skip
def test_backups_are_looked_at_when_one_was_missed(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, alive_age: float | None, dump_age: float, is_failed: bool, expected: tuple[str, str | None]
) -> None:
    monkeypatch.setattr(settings, "app_backup_dir", str(tmp_path))
    dump = tmp_path / "sop-md-editor_20261223-060001.dump"
    dump.write_bytes(b"x" * 10)
    os.utime(dump, (time.time() - dump_age,) * 2)
    if alive_age is not None:
        (tmp_path / ALIVE_FILE).touch()
        os.utime(tmp_path / ALIVE_FILE, (time.time() - alive_age,) * 2)

    async def fail() -> None:
        async with SessionLocal() as session:
            await record_batch_run(session, JOB_DB_BACKUP, "failure", "pg_dump")
            await session.commit()

    if is_failed:
        run_async(client, fail)
    backups = read_overview(client)["backups"]
    assert ((backups["state"], backups["reason"]), backups["last_size"]) == (expected, 10)
    assert backups["days"] == client.get("/api/admin/backups", headers=ADMIN).json()["days"] and len(backups["days"]) == 14


def test_mail_counts_the_last_week_and_points_to_failures(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type(settings), "is_mail_configured", lambda _self: True)

    def make_mail(state: str, days_ago: int = 0) -> MailOutbox:
        return MailOutbox(kind="test", to_login="qa.member", subject="s", body="b", state=state, created_at=clock.now() - timedelta(days=days_ago))

    run_async(client, lambda: _add(make_mail("sent"), make_mail("sent", 6), make_mail("failed", 9)))
    assert read_overview(client)["mail"] == {"state": "ok", "sent": 2, "failed": 0, "daily": [1, 0, 0, 0, 0, 0, 1]}
    run_async(client, lambda: _add(make_mail("failed")))
    assert read_overview(client)["mail"] == {"state": "attention", "sent": 2, "failed": 1, "daily": [1, 0, 0, 0, 0, 0, 1]}


def test_the_directory_tells_what_the_last_applied_sync_changed(client: TestClient) -> None:
    before = read_overview(client)["directory"]
    status = client.get("/api/admin/hr-sync", headers=ADMIN).json()
    assert (before["changes"], before["employees"], before["departments"]) == (None, status["employees"], status["departments"])
    run_async(client, lambda: _add(HrSyncRun(trigger="schedule", outcome="success", created=3, reactivated=1, updated=5, deactivated=2), HrSyncRun(trigger="manual", outcome="failure", detail="employees_empty")))
    assert read_overview(client)["directory"]["changes"] == {"added": 4, "updated": 5, "left": 2}  # 멈춘 회차는 아무것도 바꾸지 않았다


def test_translation_shows_the_model_that_answered_last(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in (("ai_enabled", True), ("ai_endpoints", '[{"name": "one", "base_url": "http://127.0.0.1:1/v1", "model": "model-a"}, {"name": "two", "base_url": "http://127.0.0.1:2/v1", "model": "model-b"}]')):
        monkeypatch.setattr(settings, name, value)

    def make_call(model: str, code: str, ms: int, days_ago: int) -> AiCall:
        return AiCall(login_id="a", feature="draft", model=model, code=code, duration_ms=ms, created_at=clock.now() - timedelta(days=days_ago))

    untouched = read_overview(client)["ai"]
    assert (untouched["state"], untouched["model"], untouched["median_ms"], untouched["daily"]) == ("ok", "model-a", None, [0] * 7)
    run_async(client, lambda: _add(make_call("model-a", "ok", 100, 2), make_call("model-b", "ok", 400, 1), make_call("model-a", "timeout", 9000, 1)))
    shown = read_overview(client)["ai"]
    assert (shown["model"], shown["median_ms"], shown["daily"], shown["calls"]) == ("model-b", 400, [0, 0, 0, 0, 1, 2, 0], 3)


def test_equis_is_looked_at_while_its_last_answer_is_a_failure(client: TestClient, equis: FakeEquis) -> None:  # noqa: F811 -- 고정물
    number = make_number()
    make_document(client, number)
    before = read_overview(client)["equis"]
    equis.rows = [make_effective(number), make_raw(number, "5.0", "In Review")]
    assert client.get("/api/equis/lookup", params={"number": number, "fresh": "true"}, headers=ADMIN).json()["state"] == "found"
    found = read_overview(client)["equis"]
    assert (found["state"], found["reason"]) == ("ok", None)
    assert [found[name] - before[name] for name in ("current", "in_progress", "not_found")] == [1, 1, 0]
    equis.error = ConnectionRefusedError()
    client.get("/api/equis/lookup", params={"number": number, "fresh": "true"}, headers=ADMIN)
    assert (read_overview(client)["equis"]["state"], read_overview(client)["equis"]["reason"]) == ("attention", "failed")
