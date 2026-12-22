"""HR 맞추기 계획(app/hr/plan.py) — 순수 계산만: 피드가 빠뜨린 칸 · 담을 수 없는 값. DB · 네트워크 없음."""

from typing import Any

import pytest

from app.hr.client import HrDepartmentRow, HrEmployeeRow, HrFeed, parse_department_row, parse_employee_row
from app.hr.plan import build_department_plan, build_employee_plan, is_storable_department, read_department_values
from app.models import Department, Employee


def make_feed(rows: list[Any]) -> HrFeed[Any]:
    return HrFeed(count=len(rows), received=len(rows), rows=rows, skipped=0)


def read_employee_row(row: dict[str, Any]) -> HrEmployeeRow:
    parsed = parse_employee_row(row)
    assert parsed is not None
    return parsed


def read_department_row(row: dict[str, Any]) -> HrDepartmentRow:
    parsed = parse_department_row(row)
    assert parsed is not None
    return parsed


def make_employee(login_id: str, *, active: bool) -> Employee:
    return Employee(
        login_id=login_id, name=f"Name {login_id}", korean_name="", department="", korean_dept="", dept_code=None,
        active=active, source="hr",
    )


def make_department(dept_code: str, parent: str | None) -> Department:
    return Department(dept_code=dept_code, parent_dept_code=parent, level=2, name=dept_code, name_ko=dept_code, source="hr")


def test_a_row_without_status_keeps_the_stored_active_flag() -> None:
    stored = {"left.1": make_employee("left.1", active=False), "here.1": make_employee("here.1", active=True)}
    feed = make_feed([read_employee_row({"loginId": "left.1", "name": "Name left.1"}), read_employee_row({"loginId": "here.1", "status": None})])

    plan = build_employee_plan(feed, stored)

    # status가 빠진 피드가 떠난 사람을 되살리지 않는다 — 없는 칸은 저장된 값을 지킨다(설계 S6)
    assert (plan.reactivated, plan.deactivated, plan.updates) == ([], [], {})


@pytest.mark.parametrize(
    ("level", "storable"),
    [(None, True), (0, True), (2**31 - 1, True), (2**31, False), (3_000_000_000, False), (-1, False)],
)
def test_department_level_must_fit_the_integer_column(level: int | None, storable: bool) -> None:
    assert is_storable_department(read_department_row({"deptCode": "D1", "level": level})) is storable


def test_a_level_that_does_not_fit_skips_the_row_and_keeps_the_department() -> None:
    stored = {"D1": make_department("D1", None)}
    feed = make_feed([read_department_row({"deptCode": "D1", "name": "Renamed", "level": 3_000_000_000})])

    plan = build_department_plan(feed, stored)

    assert (plan.skipped, plan.updates, plan.deletes) == (1, {}, [])  # 운영 Postgres가 flush에서 DataError로 맞추기 전체를 깨뜨리지 않게


@pytest.mark.parametrize(
    ("row", "values"),
    [
        ({"parentDeptCode": "D0"}, {"parent_dept_code": "D0"}),
        ({"parentDeptCode": None}, {"parent_dept_code": None}),  # null = 꼭대기
        ({"parentDeptCode": "  "}, {"parent_dept_code": None}),  # 빈 글도 꼭대기
        ({}, {}),  # 키 없음 = 저장된 상위 부서를 지킨다
        ({"parentDeptCode": 7}, {}),  # 글이 아닌 값 = 못 읽은 칸이라 지킨다
    ],
)
def test_parent_is_written_only_when_the_feed_has_the_key(row: dict[str, Any], values: dict[str, Any]) -> None:
    assert read_department_values(read_department_row({"deptCode": "D1", **row})) == values


def test_a_feed_without_the_parent_key_leaves_every_parent_alone() -> None:
    stored = {"D1": make_department("D1", "D0"), "D2": make_department("D2", "D0")}
    feed = make_feed([read_department_row({"deptCode": "D1", "name": "D1", "nameKo": "D1", "level": 2}), read_department_row({"deptCode": "D2", "parentDeptCode": None, "name": "D2", "nameKo": "D2", "level": 2})])

    plan = build_department_plan(feed, stored)

    assert plan.updates == {"D2": {"parent_dept_code": None}}
