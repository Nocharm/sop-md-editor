"""사용량 시험 도우미 — usage_days에 줄을 넣고, 문서의 때를 옮기고, 대시보드를 읽는다. 사람과 부서는 이 시험만의 것이다 — 같은 작업자의 DB에 앞 시험의 문서가 남아 있다."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.db import SessionLocal
from app.documents.models import Document, Revision, RevisionEvent, RevisionSource
from app.models import Department, Employee
from app.usage.models import UsageDay
from tests.documents import DocIds, as_user, post_doc, run_async

ADMIN = as_user("dev.admin")
WRITER, REVIEWER, OUTSIDER = "use.writer", "use.reviewer", "use.outsider"  # USE-TEAM · USE-DIV · USE-OTHER 사람
DEPARTMENTS = (("USE-DIV", None, "Usage Division", "사용본부"), ("USE-TEAM", "USE-DIV", "Usage Team", "사용팀"), ("USE-OTHER", None, "Other Team", "다른팀"))
PEOPLE = ((WRITER, "Usage Writer", "쓰는이", "USE-TEAM"), (REVIEWER, "Usage Reviewer", "보는이", "USE-DIV"), (OUTSIDER, "Usage Outsider", "남의팀", "USE-OTHER"))


@dataclass
class FakeClock:
    """app.clock.now를 갈음하는 멈춘 시계."""

    at: datetime

    def __call__(self) -> datetime:
        return self.at

    def move(self, **delta: float) -> None:
        self.at += timedelta(**delta)


async def clear_usage() -> None:
    async with SessionLocal() as session:
        await session.execute(delete(UsageDay))
        await session.commit()


async def add_people() -> None:
    async with SessionLocal() as session:
        session.add_all(Department(dept_code=code, parent_dept_code=parent, name=name, name_ko=name_ko, source="dev") for code, parent, name, name_ko in DEPARTMENTS)
        names = {code: (name, name_ko) for code, _, name, name_ko in DEPARTMENTS}
        session.add_all(
            Employee(login_id=login_id, name=name, korean_name=korean_name, dept_code=code, department=names[code][0], korean_dept=names[code][1], source="dev")
            for login_id, name, korean_name, code in PEOPLE
        )
        await session.commit()


async def remove_people() -> None:
    codes, login_ids = [code for code, *_ in DEPARTMENTS], [login_id for login_id, *_ in PEOPLE]
    async with SessionLocal() as session:
        # 부서만 지우면 고아 부서의 문서로 남아 다른 시험에 보인다
        await session.execute(delete(Document).where(Document.dept_code.in_(codes) | Document.created_by.in_(login_ids)))
        await session.execute(delete(Employee).where(Employee.dept_code.in_(codes)))
        await session.execute(delete(Department).where(Department.dept_code.in_(codes)))
        await session.commit()


def add_use(client: TestClient, login_id: str, feature: str, at: datetime, uses: int = 1) -> None:
    async def work() -> None:
        async with SessionLocal() as session:
            session.add(UsageDay(day=at.date(), login_id=login_id, feature=feature, uses=uses, last_at=at))
            await session.commit()

    run_async(client, work)


def read_rows(client: TestClient) -> dict[tuple[date, str, str], int]:
    async def work() -> dict[tuple[date, str, str], int]:
        async with SessionLocal() as session:
            return {(row.day, row.login_id, row.feature): row.uses for row in await session.scalars(select(UsageDay))}

    return run_async(client, work)


def make_document(client: TestClient, at: datetime, login_id: str = WRITER, dept_code: str = "USE-TEAM") -> DocIds:
    """그때 만들고 그 뒤로 아무도 손대지 않은 초안."""
    ids = post_doc(client, login_id, dept_code=dept_code)

    async def work() -> None:
        async with SessionLocal() as session:
            await session.execute(update(Document).where(Document.id == ids.document_id).values(created_at=at))
            await session.execute(update(RevisionSource).where(RevisionSource.revision_id == ids.revision_id).values(updated_at=at))
            await session.execute(update(RevisionEvent).where(RevisionEvent.revision_id == ids.revision_id).values(at=at))
            await session.commit()

    run_async(client, work)
    return ids


def set_revision(client: TestClient, ids: DocIds, **values: Any) -> None:
    async def work() -> None:
        async with SessionLocal() as session:
            await session.execute(update(Revision).where(Revision.id == ids.revision_id).values(**values))
            await session.commit()

    run_async(client, work)


def read_usage(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/admin/usage", params=params, headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


def list_logins(usage: dict[str, Any]) -> list[str]:
    return [each["person"]["login_id"] for each in usage["persons"]]

