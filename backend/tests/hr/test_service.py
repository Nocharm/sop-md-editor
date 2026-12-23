"""HR 전부 맞추기 · 미리 보기 · 한 사람 맞추기 — 진짜 DB 길, 웹훅만 가짜."""

import asyncio
import email.message
import threading
import time
import urllib.error
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.batch_runs import JOB_HR_SYNC, read_job_status
from app.db import SessionLocal
from app.hr import history, service
from app.hr.client import HrSourceError
from app.hr.service import HrSyncPreview, HrSyncRunning, HrSyncSamples, HrSyncSummary, HrSyncTooSoon
from app.models import Employee
from app.settings import settings
from tests.documents import run_async
from tests.hr import (
    HR_URL,
    FakeHr,
    department_row,
    employee_row,
    read_batch_rows,
    read_department,
    read_directory_snapshot,
    read_employee,
    read_runs,
)

FIVE_DEPARTMENTS = ["HR-T-HQ", "HR-T-QA", "HR-T-PRD", "HR-T-LAB", "HR-T-IT"]
FIVE_PEOPLE = ["hr.t1", "hr.t2", "hr.t3", "hr.t4", "hr.t5"]


def run_sync(client: TestClient, trigger: str = "schedule") -> HrSyncSummary:
    async def work() -> HrSyncSummary:
        async with SessionLocal() as session:
            return await service.run_full_sync(session, trigger)

    return run_async(client, work)


def run_preview(client: TestClient) -> HrSyncPreview:
    async def work() -> HrSyncPreview:
        async with SessionLocal() as session:
            return await service.build_sync_preview(session)

    return run_async(client, work)


def run_sync_one(client: TestClient, login_id: str) -> bool:
    async def work() -> bool:
        async with SessionLocal() as session:
            return await service.sync_one(session, login_id)

    return run_async(client, work)


def fill_feed(hr: FakeHr, people: list[str] = FIVE_PEOPLE, departments: list[str] = FIVE_DEPARTMENTS) -> None:
    hr.employees = [employee_row(login_id) for login_id in people]
    hr.departments = [department_row(code) for code in departments]


def wait_until(condition: Any, seconds: float = 5.0) -> None:
    """앱 루프에서 도는 일이 거기까지 갈 때까지 — 시험 스레드에서 기다린다."""
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert condition()


def drop_key(row: dict[str, Any], key: str) -> dict[str, Any]:
    """피드 행에서 칸 하나를 뺀다 — n8n 쪽 변경으로 칸이 빠지거나 이름이 바뀐 피드."""
    return {name: value for name, value in row.items() if name != key}


def test_first_sync_creates_people_and_departments(client: TestClient, hr: FakeHr) -> None:
    hr.departments = [department_row("HR-T-HQ"), department_row("HR-T-QA", parentDeptCode="HR-T-HQ", level=2, name="QA", nameKo="품질")]
    hr.employees = [
        employee_row("hr.a", name="Alpha", nameKo="알파", deptCode="HR-T-QA", department="QA", departmentKo="품질"),
        employee_row("hr.b", status="Inactive"),
    ]

    summary = run_sync(client)

    assert summary.aborted_reason is None
    assert (summary.counts.created, summary.counts.departments_created, summary.counts.scanned) == (2, 2, 2)
    alpha = run_async(client, lambda: read_employee("hr.a"))
    assert alpha is not None
    assert (alpha.name, alpha.korean_name, alpha.dept_code, alpha.department, alpha.korean_dept) == ("Alpha", "알파", "HR-T-QA", "QA", "품질")
    assert (alpha.active, alpha.source) == (True, "hr")
    bravo = run_async(client, lambda: read_employee("hr.b"))
    assert bravo is not None and bravo.active is False  # status는 대소문자 없이 — Inactive는 떠난 사람
    qa = run_async(client, lambda: read_department("HR-T-QA"))
    assert qa is not None and (qa.name, qa.name_ko, qa.parent_dept_code, qa.level, qa.source) == ("QA", "품질", "HR-T-HQ", 2, "hr")


def test_changed_fields_are_updated_and_absent_ones_kept(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    hr.employees[0] = employee_row("hr.t1", name="New Name", nameKo=None, department="   ", deptCode=None)
    hr.departments[0] = department_row("HR-T-HQ", name="New HQ", nameKo=None, level=None)

    summary = run_sync(client)

    assert (summary.counts.updated, summary.counts.departments_updated) == (1, 1)
    person = run_async(client, lambda: read_employee("hr.t1"))
    assert person is not None
    assert (person.name, person.korean_name, person.department, person.dept_code) == ("New Name", "이름 hr.t1", "Test QA", "HR-T-QA")
    hq = run_async(client, lambda: read_department("HR-T-HQ"))
    assert hq is not None and (hq.name, hq.name_ko, hq.level) == ("New HQ", "부서 HR-T-HQ", 1)


def test_a_null_parent_moves_the_department_to_the_top(client: TestClient, hr: FakeHr) -> None:
    hr.departments = [department_row("HR-T-HQ"), department_row("HR-T-QA", parentDeptCode="HR-T-HQ", level=2)]
    hr.employees = [employee_row("hr.t1")]
    run_sync(client)
    hr.departments[1] = department_row("HR-T-QA", parentDeptCode=None, level=1, nameKo=None)

    summary = run_sync(client)

    assert summary.aborted_reason is None and summary.counts.departments_updated == 1
    qa = run_async(client, lambda: read_department("HR-T-QA"))
    # 키가 있고 null이면 HR에서 "꼭대기"라는 뜻 — 다른 칸처럼 저장된 값을 지키면 옛 상위 부서 아래에 남는다
    assert qa is not None and (qa.parent_dept_code, qa.level, qa.name_ko) == (None, 1, "부서 HR-T-QA")


def test_a_feed_without_the_parent_key_keeps_the_stored_parent(client: TestClient, hr: FakeHr) -> None:
    hr.departments = [department_row("HR-T-HQ"), department_row("HR-T-QA", parentDeptCode="HR-T-HQ", level=2)]
    hr.employees = [employee_row("hr.t1")]
    run_sync(client)
    hr.departments = [drop_key(row, "parentDeptCode") for row in hr.departments]

    summary = run_sync(client)

    assert (summary.aborted_reason, summary.counts.departments_updated) == (None, 0)
    qa = run_async(client, lambda: read_department("HR-T-QA"))
    # 키를 빠뜨린 피드 하나가 모든 부서를 꼭대기로 올리지 않는다 — 키가 없으면 지키고, null이면 꼭대기
    assert qa is not None and qa.parent_dept_code == "HR-T-HQ"


def test_people_who_leave_are_deactivated_never_deleted_and_come_back(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    hr.employees = hr.employees[1:]  # hr.t1이 빠진다 — 다섯 가운데 하나 = 상한 20%에 딱 맞다(넘지 않음)

    left = run_sync(client)

    assert (left.aborted_reason, left.counts.deactivated, left.counts.managed) == (None, 1, 5)
    person = run_async(client, lambda: read_employee("hr.t1"))
    assert person is not None and person.active is False

    hr.employees.append(employee_row("hr.t1"))
    back = run_sync(client)

    assert (back.counts.reactivated, back.counts.created, back.counts.updated) == (1, 0, 0)
    person = run_async(client, lambda: read_employee("hr.t1"))
    assert person is not None and person.active is True


def test_a_status_other_than_active_deactivates(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    hr.employees[2] = employee_row("hr.t3", status="retired")

    summary = run_sync(client)

    assert (summary.counts.deactivated, summary.counts.updated) == (1, 0)
    person = run_async(client, lambda: read_employee("hr.t3"))
    assert person is not None and person.active is False


def test_a_feed_without_status_keeps_who_has_left_and_adds_newcomers_as_active(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    hr.employees[2] = employee_row("hr.t3", status="inactive")
    run_sync(client)
    hr.employees = [drop_key(row, "status") for row in [*hr.employees, employee_row("hr.new")]]

    summary = run_sync(client)

    assert (summary.aborted_reason, summary.counts.reactivated, summary.counts.created) == (None, 0, 1)
    left = run_async(client, lambda: read_employee("hr.t3"))
    assert left is not None and left.active is False  # status가 빠진 피드가 떠난 사람을 되살리지 않는다
    newcomer = run_async(client, lambda: read_employee("hr.new"))
    assert newcomer is not None and newcomer.active is True  # 새 사람은 재직(모델 기본값)


def test_dev_rows_are_never_touched(client: TestClient, hr: FakeHr) -> None:
    before = run_async(client, read_directory_snapshot)
    dev_people = [row for row in before[0] if row[-1] == "dev"]
    dev_departments = [row for row in before[1] if row[-1] == "dev"]
    fill_feed(hr)
    hr.employees.append(employee_row("qa.member", name="Changed", status="inactive"))
    hr.departments.append(department_row("TEAM-QA1", name="Changed"))

    summary = run_sync(client)

    assert (summary.counts.skipped, summary.counts.departments_skipped) == (1, 1)
    after = run_async(client, read_directory_snapshot)
    assert [row for row in after[0] if row[-1] == "dev"] == dev_people
    assert [row for row in after[1] if row[-1] == "dev"] == dev_departments


def test_hr_departments_missing_from_the_feed_are_deleted_and_can_return(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    hr.departments = hr.departments[:-1]  # HR-T-IT가 빠진다

    gone = run_sync(client)

    assert (gone.aborted_reason, gone.counts.departments_deleted, gone.counts.departments_created) == (None, 1, 0)
    assert run_async(client, lambda: read_department("HR-T-IT")) is None

    hr.departments.append(department_row("HR-T-IT"))
    back = run_sync(client)

    assert (back.counts.departments_created, back.counts.departments_deleted) == (1, 0)  # 되살리기가 아니라 새로 만든다
    assert run_async(client, lambda: read_department("HR-T-IT")) is not None


def test_duplicate_login_ids_prefer_the_active_row(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    hr.employees += [employee_row("hr.dup", status="active", name="Active"), employee_row("hr.dup", status="inactive", name="Old")]

    summary = run_sync(client)

    assert summary.counts.duplicates == 1
    person = run_async(client, lambda: read_employee("hr.dup"))
    assert person is not None and (person.active, person.name) == (True, "Active")
    assert {"login_id": "hr.dup", "change": "duplicate"} in (run_async(client, read_runs)[-1].changes or [])


def test_values_that_do_not_fit_skip_the_row_without_truncating(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    hr.employees[0] = employee_row("hr.t1", name="x" * 201)
    hr.employees.append(employee_row("hr.new", nameKo="bad\x00name"))

    summary = run_sync(client)

    assert (summary.counts.skipped, summary.counts.created, summary.counts.deactivated) == (2, 0, 0)
    person = run_async(client, lambda: read_employee("hr.t1"))
    assert person is not None and (person.name, person.active) == ("Name hr.t1", True)  # 건너뛴 행도 떠난 사람이 아니다


def _cut_people(hr: FakeHr) -> None:
    hr.employees = hr.employees[:3]  # 다섯 가운데 둘 = 40%


def _cut_departments(hr: FakeHr) -> None:
    hr.departments = hr.departments[:3]


def _set(**fields: Any) -> Any:
    def apply(hr: FakeHr) -> None:
        for name, value in fields.items():
            setattr(hr, name, value)

    return apply


@pytest.mark.parametrize(
    ("break_feed", "reason"),
    [
        (_set(employee_count=7), "employees_count_mismatch: header 7, rows 6"),
        (_set(department_count=4), "departments_count_mismatch: header 4, rows 6"),
        (_set(employees=[]), "employees_empty"),
        (_set(departments=[]), "departments_empty"),
        (_set(employees=[{"name": "no login id"}], employee_count=1), "employees_empty"),
        (_cut_people, "employees_deactivate_cap: 2 of 5 active managed employees (cap 20%)"),
        (_cut_departments, "departments_delete_cap: 2 of 5 managed departments (cap 20%)"),
    ],
)
def test_each_guard_stops_the_whole_sync_and_records_why(client: TestClient, hr: FakeHr, break_feed: Any, reason: str) -> None:
    fill_feed(hr)
    run_sync(client)
    hr.employees.append(employee_row("hr.newcomer"))  # 멈추면 새 사람도 들어오지 않는다
    hr.departments.append(department_row("HR-T-NEW"))
    break_feed(hr)
    before = run_async(client, read_directory_snapshot)

    summary = run_sync(client)

    assert summary.aborted_reason == reason
    assert (summary.counts.created, summary.counts.deactivated, summary.counts.departments_deleted) == (0, 0, 0)
    assert run_async(client, read_directory_snapshot) == before
    last = run_async(client, read_runs)[-1]
    assert (last.outcome, last.detail, last.changes) == ("failure", reason, None)
    assert run_async(client, read_batch_rows)["failure"].detail == reason


def test_cap_zero_turns_the_guard_off(client: TestClient, hr: FakeHr, monkeypatch: pytest.MonkeyPatch) -> None:
    fill_feed(hr)
    run_sync(client)
    monkeypatch.setattr(settings, "hr_sync_delete_cap_pct", 0)
    hr.employees = hr.employees[:1]
    hr.departments = hr.departments[:1]

    summary = run_sync(client)

    assert (summary.aborted_reason, summary.counts.deactivated, summary.counts.departments_deleted) == (None, 4, 4)


def test_source_failure_changes_nothing_and_is_recorded(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    before = run_async(client, read_directory_snapshot)
    hr.error = urllib.error.HTTPError(HR_URL, 500, "boom", email.message.Message(), None)

    with pytest.raises(HrSourceError) as caught:
        run_sync(client)

    assert caught.value.reason == "HTTP 500"
    assert run_async(client, read_directory_snapshot) == before
    last = run_async(client, read_runs)[-1]
    assert (last.trigger, last.outcome, last.detail) == ("schedule", "failure", "source_failed: HTTP 500")


def test_success_writes_one_run_and_the_batch_row(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)

    summary = run_sync(client, "catch_up")

    runs = run_async(client, read_runs)
    assert [(run.trigger, run.outcome, run.created, run.departments_created) for run in runs] == [("catch_up", "success", 5, 5)]
    assert runs[0].changes is not None and {"login_id": "hr.t1", "change": "created"} in runs[0].changes
    batch = run_async(client, read_batch_rows)
    assert set(batch) == {"success"} and "employees created 5" in (batch["success"].detail or "")
    assert summary.ran_at.utcoffset() is not None


def test_last_failure_is_reported_only_when_newer_than_the_last_success(client: TestClient, hr: FakeHr) -> None:
    async def read_status() -> Any:
        async with SessionLocal() as session:
            return await read_job_status(session, JOB_HR_SYNC)

    fill_feed(hr)
    hr.employees = []
    run_sync(client)
    assert run_async(client, read_status).last_failure.detail == "employees_empty"

    fill_feed(hr)
    run_sync(client)
    status = run_async(client, read_status)
    assert status.last_failure is None and status.last_success_at is not None


def test_history_keeps_only_the_latest_runs(client: TestClient, hr: FakeHr, monkeypatch: pytest.MonkeyPatch) -> None:
    assert history.HR_SYNC_HISTORY_KEEP == 200
    monkeypatch.setattr(history, "HR_SYNC_HISTORY_KEEP", 3)
    fill_feed(hr)

    for _ in range(5):
        run_sync(client)

    runs = run_async(client, read_runs)
    assert len(runs) == 3
    assert [run.id for run in runs] == sorted(run.id for run in runs) and runs[0].id > 2


def test_a_second_sync_while_one_runs_is_refused(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    hr.gate = threading.Event()

    async def first_sync() -> HrSyncSummary:
        async with SessionLocal() as session:
            return await service.run_full_sync(session, "schedule")

    first = client.portal.start_task_soon(first_sync)  # type: ignore[union-attr]
    deadline = time.monotonic() + 5
    while not hr.requests and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        with pytest.raises(HrSyncRunning):
            run_sync(client, "manual")
    finally:
        hr.gate.set()

    assert first.result(timeout=10).aborted_reason is None


def test_a_full_sync_waits_for_a_login_lookup_already_asking(client: TestClient, hr: FakeHr, monkeypatch: pytest.MonkeyPatch) -> None:
    fill_feed(hr)
    hr.employees.append(employee_row("hr.race"))
    hr.single_gate = threading.Event()
    load_employees = service._load_employees

    async def load_then_let_the_login_finish(session: Any) -> dict[str, Employee]:
        employees = await load_employees(session)
        deadline = time.monotonic() + 5  # 기다리지 않는 맞추기에서는 여기서 한 사람이 같은 사람을 넣고 커밋한다
        while service._state.single_in_flight and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        return employees

    monkeypatch.setattr(service, "_load_employees", load_then_let_the_login_finish)

    async def login() -> bool:
        async with SessionLocal() as session:
            return await service.sync_one(session, "hr.race")

    async def full_sync() -> HrSyncSummary:
        async with SessionLocal() as session:
            return await service.run_full_sync(session, "schedule")

    single = client.portal.start_task_soon(login)  # type: ignore[union-attr]
    wait_until(lambda: len(hr.requests) == 1)  # 한 사람 맞추기가 HR에 묻는 중(잠금보다 먼저 시작했다)
    whole = client.portal.start_task_soon(full_sync)  # type: ignore[union-attr]
    wait_until(lambda: {"kind": "employees", "status": "all"} in hr.bodies)
    hr.single_gate.set()

    assert single.result(timeout=10) is True
    summary = whole.result(timeout=20)  # 기다리지 않으면 같은 PK INSERT로 IntegrityError — 회차 전체가 internal_error
    assert (summary.aborted_reason, summary.counts.created) == (None, 5)  # hr.race는 한 사람 맞추기가 넣었다


def test_after_todays_full_sync_people_with_an_hr_row_are_not_asked_at_login(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    asked = len(hr.requests)
    hr.employees.append(employee_row("hr.newcomer"))  # 밤 맞추기 뒤에 온 사람

    assert run_sync_one(client, "hr.t1") is False
    assert run_sync_one(client, "hr.newcomer") is True

    # 오늘 전부 맞추기가 본 사람은 같은 n8n을 다시 부르지 않는다(설계 S8 "오늘 아직 안 맞췄으면"), HR 행이 없는 사람은 묻는다
    assert hr.bodies[asked:] == [{"kind": "employees", "loginId": "hr.newcomer"}]
    service._state.full_synced_on = date(2026, 1, 1)  # 전부 맞추기가 어제였다면
    hr.employees[1] = employee_row("hr.t2", name="Renamed")
    assert run_sync_one(client, "hr.t2") is True


def test_a_stopped_full_sync_does_not_spare_the_login_lookup(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    service.reset_sync_state()  # 다음 날 · 새 프로세스처럼 — 오늘 맞춘 표시가 없다
    hr.departments = []
    assert run_sync(client).aborted_reason == "departments_empty"
    hr.employees[0] = employee_row("hr.t1", name="Renamed")

    assert run_sync_one(client, "hr.t1") is True  # 멈춘 회차는 오늘 맞춘 것이 아니다


def test_manual_sync_waits_five_minutes_after_the_last_start(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client, "manual")

    with pytest.raises(HrSyncTooSoon) as caught:
        run_sync(client, "manual")
    assert 0 < caught.value.seconds <= 300

    assert run_sync(client, "schedule").aborted_reason is None  # 밤 맞추기는 막지 않는다
    service._state.last_full_start = time.monotonic() - 301
    assert run_sync(client, "manual").aborted_reason is None


def test_preview_counts_without_writing(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    runs_before = len(run_async(client, read_runs))
    last_start = service._state.last_full_start
    hr.employees = hr.employees[1:] + [employee_row("hr.new1"), employee_row("hr.new2")]
    hr.departments = hr.departments[:-1] + [department_row("HR-T-NEW")]
    before = run_async(client, read_directory_snapshot)

    preview = run_preview(client)

    assert run_async(client, read_directory_snapshot) == before
    assert len(run_async(client, read_runs)) == runs_before
    assert preview.would_abort is None
    assert (preview.counts.created, preview.counts.deactivated, preview.counts.departments_created) == (2, 1, 1)
    assert (preview.samples.create_login_ids, preview.samples.deactivate_login_ids, preview.samples.delete_dept_codes) == (["hr.new1", "hr.new2"], ["hr.t1"], ["HR-T-IT"])
    assert service._state.last_full_start == last_start  # 미리 보기는 5분 간격을 세지 않는다
    assert run_sync(client).samples == preview.samples  # 맞춘 뒤에도 같은 사람을 알린다


def test_preview_tells_why_the_sync_would_stop(client: TestClient, hr: FakeHr) -> None:
    fill_feed(hr)
    run_sync(client)
    _cut_people(hr)

    preview = run_preview(client)

    assert preview.would_abort == "employees_deactivate_cap: 2 of 5 active managed employees (cap 20%)"
    assert preview.samples.deactivate_login_ids == ["hr.t4", "hr.t5"]
    assert run_sync(client).samples == HrSyncSamples()  # 멈춘 회차는 아무도 바꾸지 않았다


def test_preview_samples_are_capped(client: TestClient, hr: FakeHr, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "SAMPLE_MAX", 2)
    fill_feed(hr)

    preview = run_preview(client)

    assert preview.counts.created == 5 and preview.samples.create_login_ids == ["hr.t1", "hr.t2"]


def test_sync_one_creates_the_person_once_a_day(client: TestClient, hr: FakeHr) -> None:
    hr.employees = [employee_row("hr.solo", name="Solo")]

    assert run_sync_one(client, "hr.solo") is True
    assert run_sync_one(client, "hr.solo") is False

    assert len(hr.requests) == 1  # 같은 날 두 번째는 묻지 않는다
    assert hr.bodies == [{"kind": "employees", "loginId": "hr.solo"}]
    person = run_async(client, lambda: read_employee("hr.solo"))
    assert person is not None and (person.name, person.source, person.active) == ("Solo", "hr", True)

    service._state.single_synced_on["hr.solo"] = date(2026, 1, 1)  # 어제 물은 것으로
    hr.employees = [employee_row("hr.solo", name="Solo Renamed")]
    assert run_sync_one(client, "hr.solo") is True
    assert len(hr.requests) == 2


def test_sync_one_without_status_keeps_the_stored_active_flag(client: TestClient, hr: FakeHr) -> None:
    hr.employees = [employee_row("hr.solo", status="inactive")]
    run_sync_one(client, "hr.solo")
    service._state.single_synced_on["hr.solo"] = date(2026, 1, 1)  # 어제 물은 것으로
    hr.employees = [drop_key(employee_row("hr.solo", name="Solo Renamed"), "status"), drop_key(employee_row("hr.fresh"), "status")]

    assert run_sync_one(client, "hr.solo") is True
    assert run_sync_one(client, "hr.fresh") is True

    solo = run_async(client, lambda: read_employee("hr.solo"))
    assert solo is not None and (solo.name, solo.active) == ("Solo Renamed", False)
    fresh = run_async(client, lambda: read_employee("hr.fresh"))
    assert fresh is not None and fresh.active is True


def test_sync_one_leaves_unknown_and_dev_people_alone(client: TestClient, hr: FakeHr) -> None:
    hr.employees = [employee_row("qa.member", name="Changed")]
    before = run_async(client, read_directory_snapshot)

    assert run_sync_one(client, "nobody.here") is False
    assert run_sync_one(client, "qa.member") is False

    assert run_async(client, read_directory_snapshot) == before


def test_sync_one_rests_after_a_source_failure(client: TestClient, hr: FakeHr) -> None:
    hr.error = TimeoutError()

    with pytest.raises(HrSourceError):
        run_sync_one(client, "hr.solo")
    assert run_sync_one(client, "hr.solo") is False

    assert len(hr.requests) == 1  # 쉬는 동안은 묻지 않는다
