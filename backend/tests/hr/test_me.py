"""로그인 때 그 사람만 HR에서(GET /api/me) — keycloak + 자동 맞추기일 때 KST 하루 한 번, HR이 실패해도 200, dev 모드는 묻지 않는다."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app
from app.settings import settings
from tests.hr import FakeHr, employee_row


@pytest.fixture
def keycloak_user(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """keycloak 모드의 로그인한 사람 — 토큰 검증은 tests/test_auth.py가 본다, 여기서는 신원만 정해 준다."""
    monkeypatch.setattr(settings, "auth_mode", "keycloak")
    app.dependency_overrides[get_current_user] = lambda: "hr.login"
    yield "hr.login"
    app.dependency_overrides.pop(get_current_user, None)


def test_keycloak_login_syncs_the_person_once_a_day(
    client: TestClient, hr: FakeHr, keycloak_user: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "hr_sync_enabled", True)
    hr.employees = [employee_row(keycloak_user, name="Login Person", department="Test QA")]

    first = client.get("/api/me").json()
    second = client.get("/api/me").json()

    assert (first["name"], first["department"], first["auth_mode"]) == ("Login Person", "Test QA", "keycloak")
    assert second == first
    assert hr.bodies == [{"kind": "employees", "loginId": keycloak_user}]


def test_hr_failure_still_answers(client: TestClient, hr: FakeHr, keycloak_user: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "hr_sync_enabled", True)
    hr.error = TimeoutError()

    response = client.get("/api/me")

    assert response.status_code == 200
    assert (response.json()["login_id"], response.json()["name"]) == (keycloak_user, "")


def test_keycloak_without_auto_sync_does_not_ask(client: TestClient, hr: FakeHr, keycloak_user: str) -> None:
    hr.employees = [employee_row(keycloak_user)]

    assert client.get("/api/me").status_code == 200
    assert hr.requests == []


def test_dev_mode_never_asks(client: TestClient, hr: FakeHr, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "hr_sync_enabled", True)
    hr.employees = [employee_row("qa.member", name="From HR")]

    body = client.get("/api/me", headers={"X-Dev-User": "qa.member"}).json()

    assert (body["name"], body["auth_mode"]) == ("QA Member", "dev")
    assert hr.requests == []
