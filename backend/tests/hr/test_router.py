"""관리자 HR 동기화 API — 권한 · 설정 없음 · 원천 실패 · 겹침 · 너무 잦음 · 멈춤 요약 · 기록 · 상태의 응답 꼴."""

import email.message
import urllib.error

import pytest
from fastapi.testclient import TestClient

from app.hr import service
from app.settings import settings
from tests.documents import run_async
from tests.hr import HR_URL, FakeHr, department_row, employee_row

ADMIN = {"X-Dev-User": "dev.admin"}
MEMBER = {"X-Dev-User": "qa.member"}
ROUTES = [
    ("GET", "/api/admin/hr-sync"),
    ("GET", "/api/admin/hr-sync/preview"),
    ("POST", "/api/admin/hr-sync"),
    ("GET", "/api/admin/hr-sync/runs"),
    ("GET", "/api/admin/hr-sync/orphans"),
]
COUNT_FIELDS = {
    "scanned", "skipped", "duplicates", "managed", "created", "updated", "deactivated", "reactivated",
    "departments_scanned", "departments_skipped", "departments_created", "departments_updated", "departments_deleted",
}
SAMPLE_FIELDS = {"create_login_ids", "deactivate_login_ids", "reactivate_login_ids", "delete_dept_codes"}


def fill_feed(hr: FakeHr) -> None:
    hr.employees = [employee_row(f"hr.r{index}") for index in range(5)]
    hr.departments = [department_row(f"HR-R-{index}") for index in range(5)]


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_is_for_sysadmins_only(client: TestClient, sysadmin: None, hr: FakeHr, method: str, path: str) -> None:
    response = client.request(method, path, headers=MEMBER)

    assert response.status_code == 403 and response.json()["detail"]["code"] == "not_admin"
    assert hr.requests == []


@pytest.mark.parametrize(("method", "path"), [("GET", "/api/admin/hr-sync/preview"), ("POST", "/api/admin/hr-sync")])
def test_preview_and_sync_need_the_webhook(
    client: TestClient, sysadmin: None, hr: FakeHr, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    monkeypatch.setattr(settings, "n8n_hr_token", "")

    response = client.request(method, path, headers=ADMIN)

    assert response.status_code == 503 and response.json()["detail"] == {"code": "hr_not_configured"}


def test_status_without_the_webhook(client: TestClient, sysadmin: None, hr: FakeHr, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "n8n_hr_url", "")
    monkeypatch.setattr(settings, "hr_sync_enabled", True)

    body = client.get("/api/admin/hr-sync", headers=ADMIN).json()

    employees, departments = body.pop("employees"), body.pop("departments")
    assert body == {"configured": False, "enabled": False, "next_run_at": None, "last_success_at": None, "last_failure": None}
    assert employees > 0 and departments > 0  # dev 시드


def test_status_counts_the_people_in_the_app_without_those_who_left(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    before = client.get("/api/admin/hr-sync", headers=ADMIN).json()
    fill_feed(hr)
    hr.employees[4]["status"] = "terminated"
    client.post("/api/admin/hr-sync", headers=ADMIN)

    after = client.get("/api/admin/hr-sync", headers=ADMIN).json()

    assert (after["employees"] - before["employees"], after["departments"] - before["departments"]) == (4, 5)


@pytest.mark.parametrize(("method", "path"), [("GET", "/api/admin/hr-sync/preview"), ("POST", "/api/admin/hr-sync")])
def test_source_failure_is_502_with_the_reason_only(client: TestClient, sysadmin: None, hr: FakeHr, method: str, path: str) -> None:
    hr.error = urllib.error.HTTPError(HR_URL, 500, "boom", email.message.Message(), None)

    response = client.request(method, path, headers=ADMIN)

    assert response.status_code == 502
    assert response.json()["detail"] == {"code": "hr_source_failed", "reason": "HTTP 500"}


def test_sync_now_returns_the_summary(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    fill_feed(hr)

    response = client.post("/api/admin/hr-sync", headers=ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == COUNT_FIELDS | SAMPLE_FIELDS | {"trigger", "ran_at", "aborted_reason"}
    assert (body["trigger"], body["aborted_reason"], body["created"], body["departments_created"]) == ("manual", None, 5, 5)
    assert body["create_login_ids"] == [f"hr.r{index}" for index in range(5)]
    assert body["ran_at"].endswith("+09:00")


def test_a_stopped_sync_is_200_with_the_reason(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    fill_feed(hr)
    hr.employees = []

    response = client.post("/api/admin/hr-sync", headers=ADMIN)

    assert response.status_code == 200
    assert (response.json()["aborted_reason"], response.json()["created"]) == ("employees_empty", 0)


def test_sync_now_too_soon_is_409_with_seconds(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    fill_feed(hr)
    client.post("/api/admin/hr-sync", headers=ADMIN)

    response = client.post("/api/admin/hr-sync", headers=ADMIN)

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "hr_sync_too_soon" and 0 < detail["seconds"] <= 300


def test_sync_now_while_one_runs_is_409(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    fill_feed(hr)
    lock = service._state.lock
    run_async(client, lock.acquire)
    try:
        response = client.post("/api/admin/hr-sync", headers=ADMIN)
    finally:
        client.portal.call(lock.release)  # type: ignore[union-attr]  # 잠금은 앱 루프의 것 — 그 루프에서 푼다

    assert response.status_code == 409 and response.json()["detail"] == {"code": "hr_sync_running"}
    assert hr.requests == []


def test_preview_shape(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    fill_feed(hr)

    response = client.get("/api/admin/hr-sync/preview", headers=ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == COUNT_FIELDS | SAMPLE_FIELDS | {"would_abort", "orphan_documents_after"}
    assert (body["created"], body["create_login_ids"][:2], body["would_abort"]) == (5, ["hr.r0", "hr.r1"], None)
    assert isinstance(body["orphan_documents_after"], int)


def test_runs_are_newest_first_and_limited(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    fill_feed(hr)
    client.post("/api/admin/hr-sync", headers=ADMIN)
    service._state.last_full_start = None
    hr.employees = []
    client.post("/api/admin/hr-sync", headers=ADMIN)

    runs = client.get("/api/admin/hr-sync/runs", headers=ADMIN).json()
    one = client.get("/api/admin/hr-sync/runs", params={"limit": 1}, headers=ADMIN).json()

    assert [(run["outcome"], run["detail"]) for run in runs] == [("failure", "employees_empty"), ("success", None)]
    assert set(runs[0]) == COUNT_FIELDS | {"id", "ran_at", "trigger", "outcome", "detail"}
    assert runs[0]["id"] > runs[1]["id"] and runs[0]["ran_at"].endswith("+09:00")
    assert [run["id"] for run in one] == [runs[0]["id"]]
    for limit in (0, 201):
        assert client.get("/api/admin/hr-sync/runs", params={"limit": limit}, headers=ADMIN).status_code == 422


def test_status_reports_the_last_success_and_a_newer_failure(
    client: TestClient, sysadmin: None, hr: FakeHr, monkeypatch: pytest.MonkeyPatch
) -> None:
    fill_feed(hr)
    client.post("/api/admin/hr-sync", headers=ADMIN)
    ok = client.get("/api/admin/hr-sync", headers=ADMIN).json()
    service._state.last_full_start = None
    hr.departments = []
    client.post("/api/admin/hr-sync", headers=ADMIN)
    monkeypatch.setattr(settings, "hr_sync_enabled", True)

    failed = client.get("/api/admin/hr-sync", headers=ADMIN).json()

    assert (ok["configured"], ok["enabled"], ok["next_run_at"], ok["last_failure"]) == (True, False, None, None)
    assert ok["last_success_at"].endswith("+09:00")
    assert failed["enabled"] is True and failed["next_run_at"].endswith("+09:00")
    assert failed["last_success_at"] == ok["last_success_at"]
    assert failed["last_failure"]["detail"] == "departments_empty" and failed["last_failure"]["at"].endswith("+09:00")
