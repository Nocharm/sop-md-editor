"""Employee and department reads — search for the people picker (by department too), rows for a set of login ids, department list."""
# 출처: sop-archivist backend/app/routers/directory.py (2026-12-21 복사 후 수정)

from collections.abc import Collection, Iterable

from sqlalchemy import Select, String, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Department, Employee

# 연습 문서에서 상대(작성자 연습의 검토자 · 검토자 연습의 작성자)를 맡는 이름 — 직원이 아니다. ":"은 사내 계정과 메일 주소에 쓸 수 없는 글자라 진짜 사람과 겹치지 않고 메일도 가지 않는다
PRACTICE_PARTNER = "practice:partner"
PRACTICE_PARTNER_NAME = "Practice colleague"
PRACTICE_PARTNER_KOREAN_NAME = "연습 동료"


async def find_employees(session: AsyncSession, q: str, limit: int, dept_code: str | None = None) -> list[Employee]:
    """재직자 검색 — login_id · name · korean_name에 대소문자 없이 포함(비우면 전체). dept_code가 있으면 그 부서와 아래 부서 사람만."""
    stmt = select(Employee).where(Employee.active.is_(True))
    if dept_code is not None:
        stmt = stmt.where(Employee.dept_code.in_(select_department_tree(dept_code)))
    needle = q.strip()
    if needle:
        # autoescape: q의 % _ 를 패턴이 아닌 글자로 취급한다
        stmt = stmt.where(
            Employee.login_id.icontains(needle, autoescape=True)
            | Employee.name.icontains(needle, autoescape=True)
            | Employee.korean_name.icontains(needle, autoescape=True)
        )
    return list((await session.scalars(stmt.order_by(Employee.login_id).limit(limit))).all())


def select_department_tree(dept_code: str) -> Select[tuple[str]]:
    """그 부서와 아래 부서의 코드. UNION(ALL이 아니라)이 이미 본 코드를 버려, 상위 부서가 고리를 이뤄도 멈춘다."""
    tree = select(literal(dept_code, String).label("code")).cte("department_tree", recursive=True)
    children = select(Department.dept_code).join(tree, Department.parent_dept_code == tree.c.code)
    return select(tree.union(children).c.code)


def select_department_people(dept_code: str) -> Select[tuple[str]]:
    """그 부서와 아래 부서 사람들의 로그인 id — 떠난 사람도."""
    return select(Employee.login_id).where(Employee.dept_code.in_(select_department_tree(dept_code)))


async def load_employees(session: AsyncSession, login_ids: Collection[str]) -> dict[str, Employee]:
    """로그인 id들의 직원 행을 한 번에 — 떠난 사람도, 행이 없는 id는 빠진다."""
    if not login_ids:
        return {}
    rows = await session.scalars(select(Employee).where(Employee.login_id.in_(login_ids)))
    return {employee.login_id: employee for employee in rows}


async def get_active_employee(session: AsyncSession, login_id: str) -> Employee | None:
    employee = await session.get(Employee, login_id)
    return employee if employee is not None and employee.active else None


async def count_directory(session: AsyncSession) -> tuple[int, int]:
    """지금 앱에 있는 재직자 수와 부서 수."""
    employees = await session.scalar(select(func.count()).select_from(Employee).where(Employee.active.is_(True)))
    departments = await session.scalar(select(func.count()).select_from(Department))
    return employees or 0, departments or 0


async def list_departments(session: AsyncSession) -> list[Department]:
    return list((await session.scalars(select(Department).order_by(Department.dept_code))).all())


def format_person_name(employee: Employee | None) -> str:
    """사람 이름 한 칸 — 한국어 이름, 없으면 영어 이름. 직원 표에 없는 사람(HR 동기화 전)은 빈 글."""
    if employee is None:
        return ""
    return employee.korean_name or employee.name


def format_author_name(login_id: str, employee: Employee | None) -> str:
    """로그인 id를 아는 자리의 이름 한 칸 — 연습 문서의 상대는 직원 표에 없어 여기서 이름을 준다."""
    return PRACTICE_PARTNER_KOREAN_NAME if login_id == PRACTICE_PARTNER else format_person_name(employee)


async def load_person_names(session: AsyncSession, login_ids: Iterable[str]) -> dict[str, str]:
    """로그인 id → 이름 — 기록 · 아이콘 · 템플릿처럼 id가 여러 줄에 되풀이되는 목록. 직원 표에 없는 사람(HR 동기화 전 · 시드)은 들지 않는다."""
    wanted = set(login_ids)
    if not wanted:
        return {}
    employees = await session.scalars(select(Employee).where(Employee.login_id.in_(wanted)))
    names = {employee.login_id: name for employee in employees if (name := format_person_name(employee))}
    return {**names, PRACTICE_PARTNER: PRACTICE_PARTNER_KOREAN_NAME} if PRACTICE_PARTNER in wanted else names
