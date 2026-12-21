"""Employee and department reads — search for the people picker, department list."""
# 출처: sop-archivist backend/app/routers/directory.py (2026-12-21 복사 후 수정)

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Department, Employee


async def find_employees(session: AsyncSession, q: str, limit: int) -> list[Employee]:
    """재직자 검색 — login_id · name · korean_name에 대소문자 없이 포함(비우면 전체)."""
    stmt = select(Employee).where(Employee.active.is_(True))
    needle = q.strip()
    if needle:
        # autoescape: q의 % _ 를 패턴이 아닌 글자로 취급한다
        stmt = stmt.where(
            Employee.login_id.icontains(needle, autoescape=True)
            | Employee.name.icontains(needle, autoescape=True)
            | Employee.korean_name.icontains(needle, autoescape=True)
        )
    return list((await session.scalars(stmt.order_by(Employee.login_id).limit(limit))).all())


async def get_active_employee(session: AsyncSession, login_id: str) -> Employee | None:
    employee = await session.get(Employee, login_id)
    return employee if employee is not None and employee.active else None


async def list_departments(session: AsyncSession) -> list[Department]:
    return list((await session.scalars(select(Department).order_by(Department.dept_code))).all())
