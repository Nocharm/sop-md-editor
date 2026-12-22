"""HR 동기화 시험 도우미 — HTTP 경계(client._urlopen)만 가짜로 바꾸고 나머지는 진짜 길로 돈다."""

import io
import json
import threading
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, func, select

from app.db import SessionLocal
from app.models import BatchJobRun, Department, Employee, HrSyncRun

HR_URL = "http://hr.test/webhook/hr"  # 가짜 주소 — 요청은 _urlopen 가짜가 받는다
HR_TOKEN = "test-hr-token"


def employee_row(login_id: str, status: str | None = "active", **fields: Any) -> dict[str, Any]:
    """웹훅 직원 행 — 이름 · 부서는 loginId에서 지어 붙인다(합성)."""
    row: dict[str, Any] = {
        "loginId": login_id,
        "status": status,
        "name": f"Name {login_id}",
        "nameKo": f"이름 {login_id}",
        "deptCode": "HR-T-QA",
        "department": "Test QA",
        "departmentKo": "시험 품질",
    }
    row.update(fields)
    return row


def department_row(dept_code: str, **fields: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"deptCode": dept_code, "name": f"Dept {dept_code}", "nameKo": f"부서 {dept_code}", "parentDeptCode": None, "level": 1}
    row.update(fields)
    return row


class FakeResponse:
    """urlopen 응답 흉내 — with 문 · headers.get · read1(n)(클라이언트는 recv 한 번씩 읽는다 — read(n)는 두지 않는다)."""

    def __init__(self, body: bytes, content_length: str | None = None) -> None:
        self._stream = io.BytesIO(body)
        self.headers = {} if content_length is None else {"Content-Length": content_length}

    def read1(self, size: int = -1) -> bytes:
        return self._stream.read1(size)

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stream.close()


def answer(rows: list[Any], count: Any = None) -> FakeResponse:
    """웹훅 응답 {count, rows} — count를 주지 않으면 행 수."""
    return FakeResponse(json.dumps({"count": len(rows) if count is None else count, "rows": rows}).encode())


@dataclass
class FakeHr:
    """가짜 웹훅 — 요청 몸의 kind로 답한다. 시험이 행 · count · 오류를 바꾼다."""

    employees: list[dict[str, Any]] = field(default_factory=list)
    departments: list[dict[str, Any]] = field(default_factory=list)
    employee_count: Any = None  # None이면 행 수(머리가 맞다)
    department_count: Any = None
    error: BaseException | None = None  # 있으면 모든 요청에서 던진다
    gate: threading.Event | None = None  # 있으면 열릴 때까지 답하지 않는다(맞추기 도중을 잡는 시험)
    single_gate: threading.Event | None = None  # 있으면 한 사람 묻기(loginId)만 열릴 때까지 답하지 않는다
    requests: list[urllib.request.Request] = field(default_factory=list)

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.data) for request in self.requests]  # type: ignore[arg-type]

    def __call__(self, request: urllib.request.Request, timeout: float) -> FakeResponse:
        self.requests.append(request)
        body = json.loads(request.data)  # type: ignore[arg-type]
        if self.gate is not None:
            self.gate.wait(5)
        if self.single_gate is not None and "loginId" in body:
            self.single_gate.wait(5)
        if self.error is not None:
            raise self.error
        if body.get("kind") == "departments":
            return answer(self.departments, self.department_count)
        if "loginId" in body:
            return answer([row for row in self.employees if row.get("loginId") == body["loginId"]])
        return answer(self.employees, self.employee_count)


async def clear_hr_rows() -> None:
    """HR이 만든 직원 · 부서와 맞추기 기록을 지운다 — dev 시드 행과 문서는 그대로."""
    async with SessionLocal() as session:
        await session.execute(delete(Employee).where(Employee.source == "hr"))
        await session.execute(delete(Department).where(Department.source == "hr"))
        await session.execute(delete(HrSyncRun))
        await session.execute(delete(BatchJobRun).where(BatchJobRun.job == "hr_sync"))
        await session.commit()


async def read_employee(login_id: str) -> Employee | None:
    async with SessionLocal() as session:
        return await session.get(Employee, login_id)


async def read_department(dept_code: str) -> Department | None:
    async with SessionLocal() as session:
        return await session.get(Department, dept_code)


async def read_runs() -> list[HrSyncRun]:
    async with SessionLocal() as session:
        return list((await session.scalars(select(HrSyncRun).order_by(HrSyncRun.id))).all())


async def read_batch_rows() -> dict[str, BatchJobRun]:
    async with SessionLocal() as session:
        rows = await session.scalars(select(BatchJobRun).where(BatchJobRun.job == "hr_sync"))
        return {row.outcome: row for row in rows}


async def read_directory_snapshot() -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """직원 · 부서 행 전부(칸 값) — 바뀐 것이 없는지 비교한다."""
    async with SessionLocal() as session:
        employees = (await session.execute(
            select(Employee.login_id, Employee.name, Employee.korean_name, Employee.department, Employee.korean_dept,
                   Employee.dept_code, Employee.active, Employee.source).order_by(Employee.login_id)
        )).tuples().all()
        departments = (await session.execute(
            select(Department.dept_code, Department.name, Department.name_ko, Department.parent_dept_code,
                   Department.level, Department.source).order_by(Department.dept_code)
        )).tuples().all()
        return list(employees), list(departments)


async def count_runs() -> int:
    async with SessionLocal() as session:
        return int(await session.scalar(select(func.count()).select_from(HrSyncRun)) or 0)
