"""EQUIS 조회 API와 관리자 API — 응답 꼴 · 켜지지 않음 · 번호 꼴 · 실패는 200 · 권한 · 상태 · 지금 한 번 시험."""

from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.equis import admin_router
from app.settings import settings
from tests.documents import as_user, run_async
from tests.equis import DOC_URL_BASE, FakeEquis, age_lookup, make_document, make_effective, make_number, make_raw

ADMIN = as_user("dev.admin")
MEMBER = as_user("qa.member")
INFO_FIELDS = {"number", "state", "title", "department", "current", "next", "retired", "url", "checked_at", "next_rev"}


def get_info(client: TestClient, number: str, **params: str) -> httpx2.Response:
    return client.get("/api/equis/lookup", params={"number": number, **params}, headers=MEMBER)


def read_code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


# --- GET /api/equis/lookup ---


def test_a_known_number_answers_with_versions_and_dates(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    equis.rows = [make_effective(number, "4.0"), make_raw(number, "5.0", "In Review", DOC_EFFECTIVE_DATE_KST="2025-03-02")]

    response = get_info(client, f" {number.lower()} ")

    assert response.status_code == 200
    body = response.json()
    assert body.pop("checked_at").endswith("+09:00")
    assert body == {
        "number": number,
        "state": "found",
        "title": "Weighing of Raw Materials",
        "department": "QA Team 1",
        "current": {"version": "4.0", "status": "Effective", "approved_on": "2025-02-20", "effective_on": "2025-03-02"},
        "next": {"version": "5.0", "status": "In Review"},
        "retired": None,
        "url": f"{DOC_URL_BASE}/ui/#doc_info/900001",
        "next_rev": "5.0",
    }


def test_a_retired_document_says_when(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    equis.rows = [make_raw(number, "3.0", "Obsolete", DOC_OBSOLETE_DATE_KST="2018-11-21T00:00:00.000Z")]

    body = get_info(client, number).json()

    assert (body["current"], body["next"], body["retired"]) == (None, None, {"version": "3.0", "status": "Obsolete", "on": "2018-11-21"})


def test_an_unknown_number_is_not_found_and_not_an_error(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()

    response = get_info(client, number)

    assert response.status_code == 200 and set(response.json()) == INFO_FIELDS
    empty = {"title": "", "department": "", "current": None, "next": None, "retired": None, "url": None, "next_rev": "1.0"}  # 처음 만드는 문서
    assert {key: response.json()[key] for key in ("number", "state", *empty)} == {"number": number, "state": "not_found", **empty}


def test_an_unreachable_webhook_answers_with_what_we_had(client: TestClient, equis: FakeEquis) -> None:
    number, new = make_number(), make_number()
    equis.rows = [make_effective(number)]
    known = get_info(client, number).json()
    equis.error = ConnectionRefusedError()

    kept, first = get_info(client, number, fresh="true"), get_info(client, new)

    assert (kept.status_code, first.status_code) == (200, 200)
    assert kept.json() == {**known, "state": "unavailable"}  # checked_at은 보이는 값을 받은 때다
    assert (first.json()["state"], first.json()["current"], first.json()["checked_at"]) == ("unavailable", None, None)


def test_only_fresh_asks_again_within_ten_minutes(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()

    for fresh in ("false", "false", "true"):
        get_info(client, number, fresh=fresh)

    assert equis.numbers == [number, number]


def test_the_link_needs_its_base_only(client: TestClient, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    number = make_number()
    equis.rows = [make_effective(number, DOC_DOCUMENT_ID="9/../0?x=1#y")]

    escaped = get_info(client, number).json()["url"]
    monkeypatch.setattr(settings, "equis_doc_url_base", "")
    missing = get_info(client, number)

    assert escaped == f"{DOC_URL_BASE}/ui/#doc_info/9%2F..%2F0%3Fx%3D1%23y"
    assert missing.status_code == 200 and (missing.json()["state"], missing.json()["url"]) == ("found", None)


@pytest.mark.parametrize("number", ["", "  ", "문서-001", "SOP'; DROP TABLE X--", "A" * 101, "SOP" + chr(0)])
def test_a_text_that_is_not_a_number_is_422(client: TestClient, equis: FakeEquis, number: str) -> None:
    assert read_code(get_info(client, number)) == (422, "equis_number_invalid")
    assert equis.requests == []


def test_lookup_is_503_when_off(client: TestClient, equis: FakeEquis, equis_off: None) -> None:
    assert read_code(get_info(client, make_number())) == (503, "equis_not_configured")
    assert read_code(get_info(client, "문서-001")) == (503, "equis_not_configured")
    assert equis.requests == []


def test_lookup_needs_a_signed_in_user(client: TestClient, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "keycloak")

    assert get_info(client, make_number()).status_code == 401
    assert equis.requests == []


# --- 관리자 ---


def get_admin(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/admin/equis", headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(("method", "path"), [("GET", "/api/admin/equis"), ("POST", "/api/admin/equis/test")])
def test_admin_routes_are_for_sysadmins_only(client: TestClient, sysadmin: None, equis: FakeEquis, method: str, path: str) -> None:
    assert read_code(client.request(method, path, headers=MEMBER)) == (403, "not_admin")
    assert equis.requests == []


def test_the_admin_status_shape(client: TestClient, sysadmin: None, equis: FakeEquis) -> None:
    number = make_number()
    make_document(client, number)
    before = get_admin(client)
    get_info(client, number)

    after = get_admin(client)

    assert set(after) == {"is_enabled", "missing", "problems", "last_success_at", "last_failure", "counts"}
    assert (after["is_enabled"], after["missing"], after["problems"], after["last_failure"]) == (True, [], [], None)
    assert before["last_success_at"] is None and after["last_success_at"].endswith("+09:00")
    assert set(after["counts"]) == {"found", "not_found", "unavailable", "pending", "current", "in_progress", "retired"}
    assert (after["counts"]["not_found"] - before["counts"]["not_found"], after["counts"]["pending"] - before["counts"]["pending"]) == (1, -1)


def test_the_admin_status_names_settings_without_values(client: TestClient, sysadmin: None, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "n8n_query_url", "")
    monkeypatch.setattr(settings, "equis_edw_table", "no schema here")

    body = client.get("/api/admin/equis", headers=ADMIN)

    assert (body.json()["is_enabled"], body.json()["missing"], body.json()["problems"]) == (False, ["N8N_QUERY_URL"], ["bad_table"])
    assert "no schema" not in body.text and "equis.test" not in body.text


def test_one_live_query_reports_the_time_and_the_state(client: TestClient, sysadmin: None, equis: FakeEquis) -> None:
    known, unknown = make_number(), make_number()
    equis.rows = [make_effective(known)]

    def run_test(number: str) -> dict[str, Any]:
        response = client.post("/api/admin/equis/test", headers=ADMIN, json={"number": number})
        assert response.status_code == 200, response.text
        return response.json()

    found, again, missing = run_test(known), run_test(known.lower()), run_test(unknown)
    equis.error = ConnectionRefusedError()
    failed = run_test(known)

    assert [{key: value for key, value in result.items() if key != "ms"} for result in (found, again, missing, failed)] == [
        {"ok": True, "reason": None, "state": "found"},
        {"ok": True, "reason": None, "state": "found"},
        {"ok": True, "reason": None, "state": "not_found"},
        {"ok": False, "reason": "ConnectionRefusedError", "state": "unavailable"},
    ]
    assert all(isinstance(result["ms"], int) and result["ms"] >= 0 for result in (found, again, missing, failed))
    assert equis.numbers == [known, known, unknown, known, known]  # 받아 둔 것을 쓰지 않는다. 실패는 한 번 더
    assert get_admin(client)["last_failure"]["reason"] == "ConnectionRefusedError"


@pytest.mark.parametrize("body", [None, {}, {"number": None}, {"number": "  "}])
def test_without_a_number_the_newest_document_is_used(client: TestClient, sysadmin: None, equis: FakeEquis, body: dict[str, Any] | None) -> None:
    number = make_number()
    make_document(client, number)

    response = client.post("/api/admin/equis/test", headers=ADMIN, json=body)

    assert (response.status_code, response.json()["state"]) == (200, "not_found")
    assert equis.numbers == [number]


def test_the_test_refuses_what_it_cannot_ask(client: TestClient, sysadmin: None, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    async def find_nothing(_session: object) -> None:
        return None

    monkeypatch.setattr(admin_router, "find_newest_number", find_nothing)

    invalid = client.post("/api/admin/equis/test", headers=ADMIN, json={"number": "문서-001"})
    nothing = client.post("/api/admin/equis/test", headers=ADMIN)
    monkeypatch.setattr(settings, "n8n_query_url", "")
    off = client.post("/api/admin/equis/test", headers=ADMIN)

    assert [read_code(response) for response in (invalid, nothing, off)] == [(422, "equis_number_invalid"), (422, "equis_no_number"), (503, "equis_not_configured")]
    assert equis.requests == []


def test_an_old_result_is_asked_again(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    get_info(client, number)
    run_async(client, age_lookup(number, timedelta(minutes=11)))
    equis.rows = [make_effective(number)]

    assert get_info(client, number).json()["state"] == "found"
