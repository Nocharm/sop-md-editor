"""로그인 때 그 사람만 HR에서(GET /api/me) — keycloak + 자동 맞추기일 때 KST 하루 한 번, HR이 실패해도 200, dev 모드는 묻지 않는다."""

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import SessionLocal
from app.main import app
from app.models import Employee
from app.routers import me as me_router
from app.settings import settings
from tests.documents import run_async
from tests.hr import HR_URL, FakeHr, employee_row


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


def test_any_hr_failure_still_answers(
    client: TestClient, hr: FakeHr, keycloak_user: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(settings, "hr_sync_enabled", True)
    hr.error = RuntimeError("boom " + HR_URL)  # HrSourceError 밖의 뜻밖의 오류

    with caplog.at_level(logging.WARNING, logger=me_router.__name__):
        response = client.get("/api/me")

    assert response.status_code == 200 and response.json()["name"] == ""
    assert "RuntimeError" in caplog.text and HR_URL not in caplog.text  # 클래스 이름만 — 예외 글에는 주소가 실릴 수 있다


def test_a_malformed_webhook_url_still_answers(
    client: TestClient, hr: FakeHr, keycloak_user: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "hr_sync_enabled", True)
    monkeypatch.setattr(settings, "n8n_hr_url", "http://[bad/webhook")  # urlsplit이 ValueError를 내는 오타

    response = client.get("/api/me")

    assert response.status_code == 200
    assert hr.requests == []


def test_a_write_that_breaks_during_the_lookup_still_answers_from_the_stored_row(
    client: TestClient, hr: FakeHr, keycloak_user: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def add_stored_person() -> None:
        async with SessionLocal() as session:
            session.add(Employee(login_id=keycloak_user, name="Stored Name", source="hr"))
            await session.commit()

    async def breaking_sync_one(session: AsyncSession, login_id: str) -> bool:
        session.add(Employee(login_id=login_id, source="hr"))  # 같은 키를 또 넣어 flush가 깨진다(운영 Postgres의 DataError 같은 것)
        await session.flush()
        return True

    monkeypatch.setattr(settings, "hr_sync_enabled", True)
    run_async(client, add_stored_person)
    monkeypatch.setattr(me_router, "sync_one", breaking_sync_one)

    response = client.get("/api/me")

    # 깨진 트랜잭션을 버린 뒤 저장된 행으로 답한다 — 버리지 않으면 다음 읽기가 PendingRollbackError(500)
    assert (response.status_code, response.json()["name"]) == (200, "Stored Name")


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
