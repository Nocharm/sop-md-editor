"""가짜 EQUIS 웹훅(scripts/fake_equis_server.py) — 진짜 클라이언트로 받아 판정까지 보고, 장면을 돌리는 중에 바꾼다."""

import asyncio
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.equis import client as equis_client
from app.equis.client import EquisUnavailable, fetch_rows
from app.equis.rules import DocFacts, build_facts, match_rev
from app.settings import settings
from scripts.fake_equis_server import DEFAULT_PORT, MODES, build_answer, build_server
from tests.documents import as_user
from tests.equis import FakeEquis

Starter = Callable[[str], str]
KNOWN = {"SOP-IMP-0101": "4.0", "SOP-QA-0044": "3.0", "SOP-PR-0031": "2.0", "WI-QA-0203": "2.0", "SOP-QA-0012": "3.0"}


@pytest.fixture
def fake_server(webhook: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> Iterator[Starter]:
    """장면을 받아 빈 포트에 가짜 EQUIS를 띄우고 backend 설정을 그쪽으로 — 앞 주소를 돌려준다."""
    servers = []
    monkeypatch.setattr(equis_client, "_urlopen", equis_client._OPENER.open)  # 고정물의 가짜 대신 진짜 HTTP
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")  # 환경에 프록시가 있어도 거치지 않는다

    def start(mode: str = "normal") -> str:
        server = build_server(0, mode)
        server.RequestHandlerClass.log_message = lambda *_args: None  # type: ignore[method-assign]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servers.append(server)
        base = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setattr(settings, "n8n_query_url", f"{base}/webhook/query")
        return base

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def read_facts(number: str) -> DocFacts | None:
    rows = asyncio.run(fetch_rows(number))
    return build_facts(rows) if rows else None


def read_failure(number: str) -> str:
    with pytest.raises(EquisUnavailable) as caught:
        asyncio.run(fetch_rows(number))
    return caught.value.reason


def set_mode(base: str, mode: str, **extra: float) -> int:
    request = urllib.request.Request(f"{base}/_mode", json.dumps({"mode": mode, **extra}).encode(), method="POST")
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code


def test_the_documents_it_knows(fake_server: Starter) -> None:
    fake_server("normal")

    facts = {number: read_facts(number) for number in (*KNOWN, "WI-PR-0107", "SOP-PR-0058")}

    assert {number: found.current.version for number, found in facts.items() if found and found.current} == KNOWN
    assert facts["WI-PR-0107"] is None and facts["SOP-PR-0058"] is None
    tank, calibration = facts["SOP-IMP-0101"], facts["SOP-QA-0044"]
    assert tank is not None and tank.current is not None and tank.next_version is None  # 3.1은 밀려 남은 초안이다
    assert (tank.current.approved_on, tank.current.effective_on) == (date(2025, 2, 20), date(2025, 3, 2))
    assert calibration is not None and calibration.next_version is not None
    assert (calibration.next_version.version, calibration.next_version.status, calibration.next_version.effective_on) == ("4.0", "In Review", None)


def test_the_rows_have_the_traps_of_the_real_table() -> None:
    answer = build_answer({"kind": "table_preview", "limit": 500, "filters": [{"column": "DOC_DOCUMENT_NUMBER", "op": "eq", "value": "SOP-IMP-0101"}]}, "normal")

    assert answer is not None
    rows = answer["rows"]
    assert [row["DOC_VERSION"] for row in rows if row["LATEST_VERSION__V"]] == ["3.1", "4.0"]
    assert all(row["DOC_OWNER"] and row["DOC_AUTHOR"] for row in rows)
    assert [row["DOC_EFFECTIVE_DATE_KST"] for row in rows if row["DOC_DOCUMENT_STATUS"] == "Draft"] == ["2023-05-15T00:00:00.000Z"]


def test_approval_arrives_while_it_runs(fake_server: Starter) -> None:
    base = fake_server("normal")
    before = read_facts("SOP-IMP-0101")

    assert set_mode(base, "approved") == 200
    after = read_facts("SOP-IMP-0101")

    assert before is not None and match_rev(before, "5.0") is None
    found = match_rev(after, "5.0") if after else None
    assert found is not None and found.state == "current"
    assert (found.fact.status, found.fact.approved_on, found.fact.effective_on) == ("Effective", date(2026, 12, 23), date(2027, 1, 4))


def test_the_failing_scenes(fake_server: Starter, monkeypatch: pytest.MonkeyPatch) -> None:
    base = fake_server("down")
    assert read_failure("SOP-IMP-0101") == "HTTP 503"

    assert set_mode(base, "unfiltered") == 200
    assert read_failure("SOP-IMP-0101") == "not_filtered"
    assert read_failure("WI-PR-0107") == "not_filtered"  # 없는 번호라고 하지 않는다

    assert set_mode(base, "slow", seconds=1.5) == 200
    monkeypatch.setattr(equis_client, "EQUIS_TIMEOUT_SECONDS", 0.3)
    started = time.monotonic()
    assert read_failure("SOP-IMP-0101") == "TimeoutError" and time.monotonic() - started < 1.4

    assert set_mode(base, "bogus") == 400


def test_the_old_filter_fields_work_too_and_other_kinds_are_refused(fake_server: Starter) -> None:
    old = {"kind": "table_preview", "schema": "s", "table": "t", "limit": 500, "filter_column": "DOC_DOCUMENT_NUMBER", "filter_value": "SOP-QA-0012"}

    exact, contains = build_answer({**old, "filter_mode": "exact"}, "normal"), build_answer({**old, "filter_value": "SOP-QA", "filter_mode": "contains"}, "normal")

    assert exact is not None and [row["DOC_DOCUMENT_NUMBER"] for row in exact["rows"]] == ["SOP-QA-0012"] and "WHERE [DOC_DOCUMENT_NUMBER] = N'SOP-QA-0012'" in exact["query"]
    assert contains is not None and {row["DOC_DOCUMENT_NUMBER"] for row in contains["rows"]} == {"SOP-QA-0044", "SOP-QA-0012", "SOP-QA-0052"}
    assert build_answer({"kind": "query"}, "normal") is None and build_answer(["x"], "normal") is None


def test_the_api_through_the_fake_server(client: TestClient, equis: FakeEquis, fake_server: Starter) -> None:
    fake_server("approved")

    body = client.get("/api/equis/lookup", params={"number": "sop-imp-0101"}, headers=as_user("qa.member")).json()

    assert (body["state"], body["title"], body["department"]) == ("found", "합성 탱크 운전", "품질보증1팀")
    assert body["current"] == {"version": "5.0", "status": "Effective", "approved_on": "2026-12-23", "effective_on": "2027-01-04"}


def test_the_default_port_and_the_scenes() -> None:
    assert DEFAULT_PORT == 9790 and MODES == ("normal", "approved", "down", "slow", "unfiltered")
    with pytest.raises(ValueError, match="unknown mode"):
        build_server(0, "bogus")
