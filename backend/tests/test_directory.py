"""Directory tests — dev seed, employee search (by department too), department list."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.dev_users import DEV_DEPARTMENTS
from app.models import Department, Employee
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
    assert client.get("/api/directory/employees", params={"limit": 200}).status_code == 200
    assert client.get("/api/directory/employees", params={"limit": 201}).status_code == 422


def search_department(client: TestClient, dept_code: str, q: str = "") -> list[str]:
    response = client.get("/api/directory/employees", params={"dept_code": dept_code, "q": q})
    assert response.status_code == 200, response.text
    return [employee["login_id"] for employee in response.json()]


def test_a_department_search_takes_the_departments_below(client: TestClient) -> None:
    assert search_department(client, "TEAM-QA1") == ["qa.member"]
    assert search_department(client, "DIV-QA") == ["qa.lead", "qa.member"]
    assert {"dev.admin", "prod.member", "qa.lead", "qa.member"} <= set(search_department(client, "CORP"))
    assert search_department(client, "CORP", "품질") == ["qa.lead", "qa.member"]
    assert search_department(client, "NO-SUCH") == []


@pytest.fixture
def looped_departments(client: TestClient) -> Iterator[None]:
    """서로를 상위로 가리키는 부서 셋 — HR 피드가 잘못 와도 찾기가 멈춰야 한다."""
    codes = ["LOOP-1", "LOOP-2", "LOOP-3"]

    async def add() -> None:
        async with SessionLocal() as session:
            for code, parent in zip(codes, codes[1:] + codes[:1], strict=True):
                session.add(Department(dept_code=code, parent_dept_code=parent, name=code, source="dev"))
            session.add(Employee(login_id="loop.person", name="Loop Person", dept_code="LOOP-2", source="dev"))
            await session.commit()

    async def remove() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(Employee).where(Employee.login_id == "loop.person"))
            await session.execute(delete(Department).where(Department.dept_code.in_(codes)))
            await session.commit()

    run_async(client, add)
    yield
    run_async(client, remove)


def test_a_department_search_stops_on_a_loop(client: TestClient, looped_departments: None) -> None:
    assert [search_department(client, code) for code in ("LOOP-1", "LOOP-2", "LOOP-3")] == [["loop.person"]] * 3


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
