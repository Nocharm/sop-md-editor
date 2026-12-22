"""Directory tests — dev seed, employee search, department list."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.dev_users import DEV_DEPARTMENTS
from app.models import Department
from tests.documents import run_async


def test_directory_search(client: TestClient) -> None:
    ids = {e["login_id"] for e in client.get("/api/directory/employees", params={"q": "QA"}).json()}

    assert {"qa.lead", "qa.member"} <= ids and "dev.admin" not in ids


def test_directory_search_matches_korean_name_case_insensitively(client: TestClient) -> None:
    by_korean = client.get("/api/directory/employees", params={"q": "생산"}).json()
    by_lower = client.get("/api/directory/employees", params={"q": "prod.MEMBER"}).json()

    assert [e["login_id"] for e in by_korean] == ["prod.member"]
    assert [e["login_id"] for e in by_lower] == ["prod.member"]


def test_directory_search_treats_percent_as_a_letter(client: TestClient) -> None:
    assert client.get("/api/directory/employees", params={"q": "%"}).json() == []


def test_directory_limit_is_bounded(client: TestClient) -> None:
    assert client.get("/api/directory/employees", params={"limit": 2}).json().__len__() == 2
    assert client.get("/api/directory/employees", params={"limit": 0}).status_code == 422
    assert client.get("/api/directory/employees", params={"limit": 51}).status_code == 422


def test_directory_departments(client: TestClient) -> None:
    rows = client.get("/api/directory/departments").json()

    assert {"dept_code": "TEAM-QA1", "name": "QA Team 1", "name_ko": "품질보증1팀"} in rows
    assert set(rows[0]) == {"dept_code", "name", "name_ko"}


def test_dev_seed_departments_are_dev_rows(client: TestClient) -> None:
    async def read_sources() -> dict[str, str]:
        async with SessionLocal() as session:
            codes = [dept.dept_code for dept in DEV_DEPARTMENTS]
            return dict((await session.execute(select(Department.dept_code, Department.source).where(Department.dept_code.in_(codes)))).tuples().all())

    sources = run_async(client, read_sources)

    assert sources == {dept.dept_code: "dev" for dept in DEV_DEPARTMENTS}  # HR 동기화가 건드리지 않는 행


def test_directory_requires_a_user_in_keycloak_mode(client: TestClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.settings import settings

    monkeypatch.setattr(settings, "auth_mode", "keycloak")

    assert client.get("/api/directory/employees").status_code == 401
