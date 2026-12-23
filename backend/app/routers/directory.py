"""Directory read-only API — people and department pickers, open to every signed-in user."""
# 출처: sop-archivist backend/app/routers/directory.py (2026-12-21 복사 후 수정)

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.directory import find_employees, list_departments
from app.text_input import StoredText

router = APIRouter(prefix="/api/directory", tags=["directory"])

MAX_DIRECTORY_LIMIT = 200  # 한 번에 돌려주는 최대 인원 — 넘으면 422. 차수 창의 "부서에서 고르기"가 한 본부를 한 번에 펴게
MAX_QUERY_LENGTH = 200  # 가장 긴 검색 칸(이름 200자)보다 긴 부분 문자열은 일치할 수 없다


class EmployeeOut(BaseModel):
    login_id: str
    name: str
    korean_name: str
    department: str
    korean_dept: str


class DepartmentOut(BaseModel):
    dept_code: str
    name: str
    name_ko: str


@router.get("/employees", response_model=list[EmployeeOut])
async def search_employees(
    q: str = Query("", max_length=MAX_QUERY_LENGTH),
    dept_code: Annotated[StoredText | None, Query(max_length=100)] = None,
    limit: int = Query(20, ge=1, le=MAX_DIRECTORY_LIMIT),
    _: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[EmployeeOut]:
    """dept_code는 그 부서와 아래 부서 사람만(차수 창 "부서에서 고르기")."""
    rows = await find_employees(session, q, limit, dept_code)
    return [
        EmployeeOut(login_id=e.login_id, name=e.name, korean_name=e.korean_name, department=e.department, korean_dept=e.korean_dept)
        for e in rows
    ]


@router.get("/departments", response_model=list[DepartmentOut])
async def get_departments(
    _: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[DepartmentOut]:
    rows = await list_departments(session)
    return [DepartmentOut(dept_code=d.dept_code, name=d.name, name_ko=d.name_ko) for d in rows]
