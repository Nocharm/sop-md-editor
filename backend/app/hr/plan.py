"""HR 맞추기 계획 — 피드와 저장된 행에서 만들 · 고칠 · 비활성 · 되살릴 · 지울 것과 지키는 문을 계산한다(DB · 네트워크 없음).

사람은 지우지 않는다 — 피드에서 빠지거나 status가 재직이 아니면 active=false(옛 판의 작성자 이름이 남는다), 다시 오면 되살린다.
HR 부서(source=hr)는 피드에서 빠지면 지운다 — 문서의 dept_code는 그대로라 고아 부서로 보인다(app/hr/orphans.py, 사용자 결정 2026-12-22).
dev 행(source=dev)은 읽기만 하고 건드리지 않는다. 피드에 없거나 빈 칸은 저장된 값을 지킨다(설계 S6) — status가 없으면 재직 여부도 지키고,
부서의 상위 부서는 키가 없으면 지키고 null이면 꼭대기. 담을 수 없는 값(칸 길이 · 글자 · level 범위)이면 그 행을 자르지 않고 건너뛴다.
"""
# 출처: sop-archivist backend/app/hr/service.py 계산 부분 (2026-12-22 복사 후 수정 — 순수 계획으로 떼고 부서 지우기를 더함)

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import String

from app.hr.client import HrDepartmentRow, HrEmployeeRow, HrFeed
from app.models import Base, Department, Employee
from app.text_input import has_unstorable_char

SOURCE_HR = "hr"
ACTIVE_STATUS = "active"
MAX_DEPARTMENT_LEVEL = 2**31 - 1  # departments.level은 32비트 INTEGER — 넘는 값은 운영 Postgres가 flush에서 DataError로 맞추기 전체를 깨뜨린다(sqlite는 받아 준다)

# 직원 칸 ← 피드 칸(HrEmployeeRow 속성). 칸이 None(피드에 없거나 빈 칸)이면 저장된 값을 지킨다
EMPLOYEE_FIELDS: tuple[tuple[str, str], ...] = (
    ("name", "name"),
    ("korean_name", "name_ko"),
    ("department", "department"),
    ("korean_dept", "department_ko"),
    ("dept_code", "dept_code"),
)
# 부서 칸 ← 피드 칸(HrDepartmentRow 속성) — 위와 같은 규칙. 상위 부서는 여기 없다(read_department_values)
DEPARTMENT_FIELDS: tuple[tuple[str, str], ...] = (
    ("name", "name"),
    ("name_ko", "name_ko"),
    ("level", "level"),
)


def _read_string_limits(model: type[Base], columns: Sequence[str]) -> dict[str, int]:
    """칸 길이 한도는 모델에서 읽는다 — 운영 Postgres는 넘는 글을 거절해 맞추기 전체가 실패한다(sqlite는 받아 준다)."""
    limits = {}
    for column in columns:
        column_type = model.__table__.c[column].type
        if isinstance(column_type, String) and column_type.length is not None:
            limits[column] = column_type.length
    return limits


_EMPLOYEE_LIMITS = _read_string_limits(Employee, ["login_id", *(column for column, _ in EMPLOYEE_FIELDS)])
_DEPARTMENT_LIMITS = _read_string_limits(Department, ["dept_code", "parent_dept_code", *(column for column, _ in DEPARTMENT_FIELDS)])


def is_active_status(status: str | None) -> bool:
    """status가 없으면 재직(같은 loginId 고르기), 있으면 대소문자 없이 "active"일 때만 — "Active"로 바뀐 피드가 모두를 떠난 사람으로 만들지 않게."""
    return (status or ACTIVE_STATUS).lower() == ACTIVE_STATUS


def read_present_values(row: object, fields: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """피드에 있는 칸만 {DB 칸: 값} — None은 "저장된 값을 지킨다"라 넣지 않는다."""
    return {column: getattr(row, attr) for column, attr in fields if getattr(row, attr) is not None}


def read_employee_values(row: HrEmployeeRow) -> dict[str, Any]:
    """새 직원 행 · 고칠 칸의 재료 — 피드에 있는 칸 + status가 있을 때만 재직 여부. status가 없으면 있는 행은 저장된
    재직 여부를 지키고(status가 빠진 피드가 떠난 사람을 모두 되살리지 않게 — 그 수는 어느 지키는 문도 세지 않는다), 새 행은 모델 기본값(재직)."""
    values = read_present_values(row, EMPLOYEE_FIELDS)
    if row.status is not None:
        values["active"] = is_active_status(row.status)
    return values


def read_department_values(row: HrDepartmentRow) -> dict[str, Any]:
    """새 부서 행 · 고칠 칸의 재료 — 피드에 있는 칸 + 피드가 말한 상위 부서. parentDeptCode는 키가 없으면 지키고,
    null이면 HR에서 "꼭대기"라는 뜻이라 그대로 쓴다(꼭대기로 옮긴 부서가 옛 상위 아래에 남지 않게 — sop-archivist와 같다)."""
    values = read_present_values(row, DEPARTMENT_FIELDS)
    if row.has_parent_field:
        values["parent_dept_code"] = row.parent_dept_code
    return values


def diff_columns(current: object, values: Mapping[str, Any]) -> dict[str, Any]:
    return {column: value for column, value in values.items() if getattr(current, column) != value}


def _is_storable(values: Mapping[str, Any], limits: Mapping[str, int]) -> bool:
    """글 칸이 길이 한도 안이고 DB에 담을 수 있는 글자뿐이다 — 아니면 그 행을 자르지 않고 건너뛴다."""
    for column, value in values.items():
        if not isinstance(value, str):
            continue
        if has_unstorable_char(value) or (column in limits and len(value) > limits[column]):
            return False
    return True


def is_storable_employee(row: HrEmployeeRow) -> bool:
    return _is_storable({"login_id": row.login_id, **read_present_values(row, EMPLOYEE_FIELDS)}, _EMPLOYEE_LIMITS)


def is_storable_department(row: HrDepartmentRow) -> bool:
    """글 칸은 직원과 같은 규칙, level은 0 ~ MAX_DEPARTMENT_LEVEL — 밖이면 그 행을 건너뛴다(부서는 지우지 않는다)."""
    if row.level is not None and not 0 <= row.level <= MAX_DEPARTMENT_LEVEL:
        return False
    return _is_storable({"dept_code": row.dept_code, **read_department_values(row)}, _DEPARTMENT_LIMITS)


def pick_employee_row(rows: Sequence[HrEmployeeRow]) -> HrEmployeeRow | None:
    """같은 loginId가 여럿이면 재직 행 — 재직 여부가 같으면 뒤의 행. 낡은 퇴직 행 하나가 재직자를 떠난 사람으로 만들지 않게."""
    chosen: HrEmployeeRow | None = None
    for row in rows:
        if chosen is None or not (is_active_status(chosen.status) and not is_active_status(row.status)):
            chosen = row
    return chosen


@dataclass
class EmployeePlan:
    scanned: int  # 받은 행(못 읽은 행 포함)
    skipped: int  # 못 읽은 행 · dev 행과 같은 loginId · 담을 수 없는 칸
    managed: int  # 맞추기 전 재직 관리 행(source=hr) — 지키는 문의 분모
    valid_rows: int  # 맞출 수 있는 사람 수 — 0이면 빈 피드
    creates: dict[str, dict[str, Any]] = field(default_factory=dict)  # login_id → 새 행 칸(status가 없으면 active 없이 — 모델 기본값 재직)
    updates: dict[str, dict[str, Any]] = field(default_factory=dict)  # login_id → 바뀌는 칸만(active 포함)
    updated: int = 0  # 칸(이름 · 부서)이 바뀐 사람 — 재직 여부만 바뀐 사람은 세지 않는다
    deactivated: list[str] = field(default_factory=list)
    reactivated: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)  # 여러 번 온 loginId


@dataclass
class DepartmentPlan:
    scanned: int
    skipped: int  # 못 읽은 행 · dev 부서와 같은 코드 · 담을 수 없는 칸 · 같은 코드의 앞 행
    managed: int  # 맞추기 전 관리 부서 행(source=hr) — 지키는 문의 분모
    valid_rows: int
    creates: dict[str, dict[str, Any]] = field(default_factory=dict)
    updates: dict[str, dict[str, Any]] = field(default_factory=dict)
    deletes: list[str] = field(default_factory=list)  # 피드에서 빠진 HR 부서


def build_employee_plan(feed: HrFeed[HrEmployeeRow], stored: Mapping[str, Employee]) -> EmployeePlan:
    """직원 계획 — 피드에 있는 관리 행(칸이 너무 길어 건너뛴 행 포함)은 떠난 사람으로 보지 않는다."""
    rows_by_id: dict[str, list[HrEmployeeRow]] = {}
    present: set[str] = set()
    skipped = feed.skipped
    for row in feed.rows:
        current = stored.get(row.login_id)
        if current is not None and current.source != SOURCE_HR:
            skipped += 1  # dev 행 — 읽기 · 쓰기 모두 건드리지 않는다
            continue
        present.add(row.login_id)
        if not is_storable_employee(row):
            skipped += 1
            continue
        rows_by_id.setdefault(row.login_id, []).append(row)
    managed_ids = sorted(login_id for login_id, employee in stored.items() if employee.source == SOURCE_HR and employee.active)
    plan = EmployeePlan(scanned=feed.received, skipped=skipped, managed=len(managed_ids), valid_rows=len(rows_by_id))
    plan.duplicates = sorted(login_id for login_id, rows in rows_by_id.items() if len(rows) > 1)
    for login_id, rows in rows_by_id.items():
        row = pick_employee_row(rows)
        if row is None:
            continue
        values = read_employee_values(row)
        current = stored.get(login_id)
        if current is None:
            plan.creates[login_id] = values
            continue
        changes = diff_columns(current, values)
        if any(column != "active" for column in changes):
            plan.updated += 1
        if "active" in changes:
            (plan.reactivated if values["active"] else plan.deactivated).append(login_id)
        if changes:
            plan.updates[login_id] = changes
    for login_id in managed_ids:
        if login_id not in present:
            plan.updates[login_id] = {"active": False}
            plan.deactivated.append(login_id)
    plan.deactivated.sort()
    plan.reactivated.sort()
    return plan


def build_department_plan(feed: HrFeed[HrDepartmentRow], stored: Mapping[str, Department]) -> DepartmentPlan:
    """부서 계획 — 같은 코드가 또 오면 뒤의 행, 피드에서 빠진 HR 부서는 지운다(되살리기는 없다 — 다시 오면 새로 만든다)."""
    chosen: dict[str, HrDepartmentRow] = {}
    present: set[str] = set()
    skipped = feed.skipped
    for row in feed.rows:
        current = stored.get(row.dept_code)
        if current is not None and current.source != SOURCE_HR:
            skipped += 1
            continue
        present.add(row.dept_code)
        if not is_storable_department(row):
            skipped += 1
            continue
        if row.dept_code in chosen:
            skipped += 1
        chosen[row.dept_code] = row
    managed_codes = sorted(code for code, department in stored.items() if department.source == SOURCE_HR)
    plan = DepartmentPlan(scanned=feed.received, skipped=skipped, managed=len(managed_codes), valid_rows=len(chosen))
    for code, row in chosen.items():
        values = read_department_values(row)
        current = stored.get(code)
        if current is None:
            plan.creates[code] = values
            continue
        changes = diff_columns(current, values)
        if changes:
            plan.updates[code] = changes
    plan.deletes = [code for code in managed_codes if code not in present]
    return plan


def is_over_cap(changed: int, managed: int, cap_pct: int) -> bool:
    """상한은 넘을 때만 막는다(정확히 cap%는 통과). 0 = 문 끔, 관리 행이 없으면(첫 맞추기) 걸 것이 없다."""
    return cap_pct > 0 and managed > 0 and changed * 100 > cap_pct * managed


def find_abort_reason(
    employees: HrFeed[HrEmployeeRow],
    departments: HrFeed[HrDepartmentRow],
    employee_plan: EmployeePlan,
    department_plan: DepartmentPlan,
    cap_pct: int,
) -> str | None:
    """지키는 문 — 하나라도 걸리면 '<코드>[: <수>]'(화면이 코드로 문구를 고른다), 아니면 None. 차례: 개수 → 빈 피드 → 상한."""
    for label, feed in (("employees", employees), ("departments", departments)):
        if feed.count is not None and feed.count != feed.received:
            return f"{label}_count_mismatch: header {feed.count}, rows {feed.received}"
    if employee_plan.valid_rows == 0:
        return "employees_empty"
    if department_plan.valid_rows == 0:
        return "departments_empty"
    if is_over_cap(len(employee_plan.deactivated), employee_plan.managed, cap_pct):
        return (
            f"employees_deactivate_cap: {len(employee_plan.deactivated)} of {employee_plan.managed}"
            f" active managed employees (cap {cap_pct}%)"
        )
    if is_over_cap(len(department_plan.deletes), department_plan.managed, cap_pct):
        return (
            f"departments_delete_cap: {len(department_plan.deletes)} of {department_plan.managed}"
            f" managed departments (cap {cap_pct}%)"
        )
    return None
