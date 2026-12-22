"""가짜 HR 웹훅(scripts/fake_hr_server.py) — 진짜 클라이언트로 받아 보고, 장면 · 키 · 모르는 요청을 본다."""

import asyncio
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.hr import client as hr_client
from app.hr import service
from app.hr.client import HrSourceError, fetch_all_employees, fetch_departments, fetch_employee_rows
from app.settings import settings
from scripts.fake_hr_server import DEFAULT_TOKEN, build_server
from tests.documents import run_async
from tests.hr import FakeHr

ServerFactory = Callable[[str], str]


@pytest.fixture
def fake_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[ServerFactory]:
    """장면을 받아 빈 포트에 가짜 HR을 띄우고 backend 설정을 그쪽으로 — 주소를 돌려준다."""
    servers = []

    def start(scenario: str) -> str:
        server = build_server(0, DEFAULT_TOKEN, scenario)
        server.RequestHandlerClass.log_message = lambda *_args: None  # type: ignore[method-assign]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servers.append(server)
        url = f"http://127.0.0.1:{server.server_port}/webhook/hr"
        monkeypatch.setattr(settings, "n8n_hr_url", url)
        monkeypatch.setattr(settings, "n8n_hr_token", DEFAULT_TOKEN)
        return url

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_normal_scenario_through_the_real_client(fake_server: ServerFactory) -> None:
    fake_server("normal")

    employees = asyncio.run(fetch_all_employees())
    departments = asyncio.run(fetch_departments())
    alpha = asyncio.run(fetch_employee_rows("hr.alpha"))

    assert (employees.count, len(employees.rows), employees.skipped) == (8, 8, 0)
    assert [row.status for row in employees.rows].count("inactive") == 1
    assert {row.login_id for row in employees.rows}.isdisjoint({"dev.admin", "qa.lead", "qa.member", "prod.member"})
    assert {(row.dept_code, row.parent_dept_code, row.level) for row in departments.rows} == {
        ("FAKE-HQ", None, 1), ("FAKE-QA", "FAKE-HQ", 2), ("FAKE-PRD", "FAKE-HQ", 2), ("FAKE-LAB", "FAKE-QA", 3),
    }
    assert [row.name for row in alpha] == ["Fake Alpha"]


@pytest.mark.parametrize(("scenario", "count", "rows"), [("empty", 0, 0), ("count-mismatch", 9, 8), ("mass-leave", 2, 2)])
def test_scenarios_bend_the_employee_list(fake_server: ServerFactory, scenario: str, count: int, rows: int) -> None:
    fake_server(scenario)

    feed = asyncio.run(fetch_all_employees())

    assert (feed.count, feed.received) == (count, rows)


def test_wrong_key_is_401(fake_server: ServerFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_server("normal")
    monkeypatch.setattr(settings, "n8n_hr_token", "wrong")

    with pytest.raises(HrSourceError) as caught:
        asyncio.run(fetch_departments())

    assert caught.value.reason == "HTTP 401"


def test_unknown_kind_is_400(fake_server: ServerFactory) -> None:
    url = fake_server("normal")
    request = urllib.request.Request(
        url, data=json.dumps({"kind": "orgLevels"}).encode(), method="POST", headers={"X-API-Key": DEFAULT_TOKEN}
    )

    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5)

    assert caught.value.code == 400
    caught.value.close()


def test_full_sync_against_the_fake_server(
    client: TestClient, hr: FakeHr, fake_server: ServerFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hr_client, "_urlopen", hr_client._OPENER.open)  # hr 고정물의 가짜 대신 진짜 HTTP
    fake_server("normal")

    async def work() -> service.HrSyncSummary:
        async with SessionLocal() as session:
            return await service.run_full_sync(session, "manual")

    summary = run_async(client, work)

    assert summary.aborted_reason is None
    assert (summary.counts.created, summary.counts.departments_created) == (8, 4)
