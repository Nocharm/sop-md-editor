"""HR 맞추기 — 피드 둘(직원 · 부서)을 받아 지키는 문을 보고 한 트랜잭션에 쓴다, 미리 보기, 로그인 때 그 사람만(설계 S5 · S6 · S7).

규칙(계산은 app/hr/plan.py): 사람은 지우지 않고 비활성으로, HR 부서는 피드에서 빠지면 지운다(문서의 dept_code는 그대로 — 고아 부서),
dev 행은 건드리지 않는다. 지키는 문 하나라도 걸리면 아무것도 바꾸지 않고 까닭과 함께 멈춘 회차를 남긴다.
같은 프로세스 안의 잠금 · 간격 · 하루 한 번 기록이다 — backend는 워커 하나(Dockerfile에 --workers 금지)라 그것으로 충분하다.
"""
# 출처: sop-archivist backend/app/hr/service.py (2026-12-22 복사 후 수정 — 부서를 같은 트랜잭션에, 조직 단계 없음)

import asyncio
import logging
import math
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.batch_runs import JOB_HR_SYNC, record_batch_run
from app.hr.client import (
    HR_SINGLE_TIMEOUT_SECONDS,
    WAIT_MARGIN_SECONDS,
    HrDepartmentRow,
    HrEmployeeRow,
    HrFeed,
    HrSourceError,
    fetch_all_employees,
    fetch_departments,
    fetch_employee_rows,
)
from app.hr.history import CHANGES_KEEP, prune_hr_sync_runs
from app.hr.orphans import count_orphan_documents, read_document_dept_counts
from app.hr.plan import (
    SOURCE_HR,
    DepartmentPlan,
    EmployeePlan,
    build_department_plan,
    build_employee_plan,
    diff_columns,
    find_abort_reason,
    is_storable_employee,
    pick_employee_row,
    read_employee_values,
)
from app.models import Department, Employee, HrSyncRun
from app.settings import settings

logger = logging.getLogger(__name__)

TRIGGER_SCHEDULE = "schedule"  # 매일 06:30 KST
TRIGGER_CATCH_UP = "catch_up"  # 기동 뒤 따라잡기(마지막 성공이 24시간보다 오래)
TRIGGER_MANUAL = "manual"  # 관리자 지금 맞추기
OUTCOME_SUCCESS = "success"
OUTCOME_FAILURE = "failure"

MANUAL_MIN_INTERVAL_SECONDS = 300  # 관리자 지금 맞추기는 마지막 시작(누가 시작했든) 뒤 5분 — 연타가 n8n · 사내 HR DB를 두드리지 않게
SINGLE_BACKOFF_SECONDS = 600  # 한 사람 맞추기가 HR 실패를 보면 10분 쉰다 — n8n이 죽었을 때 로그인마다 10초씩 늦지 않게
SINGLE_DAY_ENTRIES_MAX = 10_000  # 하루 한 번 기록의 상한(사람 수) — 넘으면 어제 것부터 비운다(전 직원 약 6,000명)
SAMPLE_MAX = 50  # 미리 보기 · 결과에 싣는 loginId · 부서 코드 표본 — 수는 따로 온다
SINGLE_DRAIN_SECONDS = HR_SINGLE_TIMEOUT_SECONDS + WAIT_MARGIN_SECONDS + 1.0  # 전부 맞추기가 도는 한 사람 맞추기를 기다리는 상한 — 묻기 기한 + 틈 + 쓰기 1초
SINGLE_DRAIN_POLL_SECONDS = 0.05


class HrSyncRunning(Exception):
    """다른 맞추기가 돌고 있다 — 겹쳐 돌면 같은 행을 두 번 쓰고 기록이 엇갈린다."""


class HrSyncTooSoon(Exception):
    """관리자 지금 맞추기가 너무 잦다 — seconds 뒤에 다시."""

    def __init__(self, seconds: int) -> None:
        super().__init__(seconds)
        self.seconds = seconds


@dataclass(frozen=True)
class HrSyncCounts:
    """맞추기 한 번의 수 — 멈춘 회차는 받은 · 건너뛴 · 여러 번 온 · 관리 수만 있고 바꾼 수는 0이다."""

    scanned: int
    skipped: int
    duplicates: int
    managed: int
    created: int
    updated: int
    deactivated: int
    reactivated: int
    departments_scanned: int
    departments_skipped: int
    departments_created: int
    departments_updated: int
    departments_deleted: int


@dataclass(frozen=True)
class HrSyncSamples:
    """누가 · 어느 부서가 — 저마다 처음 SAMPLE_MAX개(수는 counts가 참). 멈춘 회차면 비어 있다."""

    create_login_ids: list[str] = field(default_factory=list)
    deactivate_login_ids: list[str] = field(default_factory=list)
    reactivate_login_ids: list[str] = field(default_factory=list)
    delete_dept_codes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class HrSyncSummary:
    trigger: str
    ran_at: datetime
    aborted_reason: str | None  # 지키는 문의 까닭 — None이면 적용했다
    counts: HrSyncCounts
    samples: HrSyncSamples = field(default_factory=HrSyncSamples)


@dataclass(frozen=True)
class HrSyncPreview:
    """적용했다면의 수와 표본 — would_abort가 있으면 실제 맞추기는 그 까닭으로 멈춘다."""

    counts: HrSyncCounts
    would_abort: str | None
    samples: HrSyncSamples
    orphan_documents_after: int  # 적용했다면 없는 부서를 가리킬 문서 수(지금 고아 포함)


@dataclass
class _SyncState:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_full_start: float | None = None  # time.monotonic() — 마지막 전부 맞추기 시작(성공 · 실패 · 멈춤 모두)
    single_synced_on: dict[str, date] = field(default_factory=dict)  # loginId → 마지막으로 HR에 물은 KST 날짜
    single_in_flight: set[str] = field(default_factory=set)
    single_backoff_until: float = 0.0  # time.monotonic()
    full_synced_on: date | None = None  # 마지막으로 성공한 전부 맞추기의 KST 날짜 — 그날은 HR 행이 있는 사람을 로그인 때 다시 묻지 않는다


_state = _SyncState()


def reset_sync_state() -> None:
    """잠금 · 간격 · 하루 한 번 기록을 처음으로 — 시험이 회차마다 부른다."""
    global _state
    _state = _SyncState()


def _build_counts(employee_plan: EmployeePlan, department_plan: DepartmentPlan, *, applied: bool) -> HrSyncCounts:
    return HrSyncCounts(
        scanned=employee_plan.scanned,
        skipped=employee_plan.skipped,
        duplicates=len(employee_plan.duplicates),
        managed=employee_plan.managed,
        created=len(employee_plan.creates) if applied else 0,
        updated=employee_plan.updated if applied else 0,
        deactivated=len(employee_plan.deactivated) if applied else 0,
        reactivated=len(employee_plan.reactivated) if applied else 0,
        departments_scanned=department_plan.scanned,
        departments_skipped=department_plan.skipped,
        departments_created=len(department_plan.creates) if applied else 0,
        departments_updated=len(department_plan.updates) if applied else 0,
        departments_deleted=len(department_plan.deletes) if applied else 0,
    )


EMPTY_COUNTS = HrSyncCounts(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def _build_samples(employee_plan: EmployeePlan, department_plan: DepartmentPlan) -> HrSyncSamples:
    return HrSyncSamples(
        create_login_ids=sorted(employee_plan.creates)[:SAMPLE_MAX],
        deactivate_login_ids=employee_plan.deactivated[:SAMPLE_MAX],
        reactivate_login_ids=employee_plan.reactivated[:SAMPLE_MAX],
        delete_dept_codes=department_plan.deletes[:SAMPLE_MAX],
    )


def _build_changes(plan: EmployeePlan) -> list[dict[str, str]]:
    """바뀐 사람 표본 — 만든 · 비활성 · 되살린 · 여러 번 온 차례로 처음 CHANGES_KEEP개(loginId만, 이름은 싣지 않는다)."""
    changes = [{"login_id": login_id, "change": "created"} for login_id in sorted(plan.creates)]
    changes += [{"login_id": login_id, "change": "deactivated"} for login_id in plan.deactivated]
    changes += [{"login_id": login_id, "change": "reactivated"} for login_id in plan.reactivated]
    changes += [{"login_id": login_id, "change": "duplicate"} for login_id in plan.duplicates]
    return changes[:CHANGES_KEEP]


def _format_batch_detail(counts: HrSyncCounts) -> str:
    """batch_job_runs 성공 줄의 요약 — 수만."""
    return (
        f"employees created {counts.created}, updated {counts.updated}, deactivated {counts.deactivated},"
        f" reactivated {counts.reactivated}; departments created {counts.departments_created},"
        f" updated {counts.departments_updated}, deleted {counts.departments_deleted}"
    )


async def _record_run(
    session: AsyncSession,
    summary: HrSyncSummary,
    outcome: str,
    detail: str | None,
    changes: list[dict[str, str]] | None,
) -> None:
    """회차 한 줄 + batch_job_runs 결과 줄 + 200번 넘는 옛 회차 지우기 — commit은 부르는 쪽(맞추기의 변경과 한 트랜잭션)."""
    counts = summary.counts
    session.add(HrSyncRun(
        ran_at=summary.ran_at, trigger=summary.trigger, outcome=outcome, detail=detail, changes=changes,
        scanned=counts.scanned, created=counts.created, updated=counts.updated, deactivated=counts.deactivated,
        reactivated=counts.reactivated, skipped=counts.skipped, duplicates=counts.duplicates, managed=counts.managed,
        departments_scanned=counts.departments_scanned, departments_created=counts.departments_created,
        departments_updated=counts.departments_updated, departments_deleted=counts.departments_deleted,
        departments_skipped=counts.departments_skipped,
    ))
    await record_batch_run(session, JOB_HR_SYNC, outcome, detail if outcome == OUTCOME_FAILURE else _format_batch_detail(counts))
    await session.flush()
    await prune_hr_sync_runs(session)


async def _record_failure(session: AsyncSession, trigger: str, ran_at: datetime, detail: str) -> None:
    """원천 실패 · 뜻밖의 오류 — 바뀐 것 없이 까닭만 남긴다. 반쯤 쓴 변경은 먼저 버린다."""
    await session.rollback()
    await _record_run(session, HrSyncSummary(trigger, ran_at, detail, EMPTY_COUNTS), OUTCOME_FAILURE, detail, None)
    await session.commit()


async def _fetch_feeds() -> tuple[HrFeed[HrEmployeeRow], HrFeed[HrDepartmentRow]]:
    """작은 부서 피드를 먼저 — 그게 실패하면 수 MB 직원 피드를 받지 않는다. DB 연결은 쥐지 않는다."""
    departments = await fetch_departments()
    employees = await fetch_all_employees()
    return employees, departments


async def _load_employees(session: AsyncSession) -> dict[str, Employee]:
    return {employee.login_id: employee for employee in await session.scalars(select(Employee))}


async def _load_departments(session: AsyncSession) -> dict[str, Department]:
    return {department.dept_code: department for department in await session.scalars(select(Department))}


async def _apply_plans(
    session: AsyncSession,
    employees: Mapping[str, Employee],
    departments: Mapping[str, Department],
    employee_plan: EmployeePlan,
    department_plan: DepartmentPlan,
) -> None:
    for login_id, values in employee_plan.creates.items():
        session.add(Employee(login_id=login_id, source=SOURCE_HR, **values))
    for login_id, changes in employee_plan.updates.items():
        for column, value in changes.items():
            setattr(employees[login_id], column, value)
    for dept_code, values in department_plan.creates.items():
        session.add(Department(dept_code=dept_code, source=SOURCE_HR, **values))
    for dept_code, changes in department_plan.updates.items():
        for column, value in changes.items():
            setattr(departments[dept_code], column, value)
    for dept_code in department_plan.deletes:
        await session.delete(departments[dept_code])


async def _sync_feeds(
    session: AsyncSession,
    trigger: str,
    ran_at: datetime,
    employee_feed: HrFeed[HrEmployeeRow],
    department_feed: HrFeed[HrDepartmentRow],
) -> HrSyncSummary:
    employees = await _load_employees(session)
    departments = await _load_departments(session)
    employee_plan = build_employee_plan(employee_feed, employees)
    department_plan = build_department_plan(department_feed, departments)
    reason = find_abort_reason(employee_feed, department_feed, employee_plan, department_plan, settings.hr_sync_delete_cap_pct)
    if reason is not None:
        summary = HrSyncSummary(trigger, ran_at, reason, _build_counts(employee_plan, department_plan, applied=False))
        await _record_run(session, summary, OUTCOME_FAILURE, reason, None)
        await session.commit()
        return summary
    await _apply_plans(session, employees, departments, employee_plan, department_plan)
    summary = HrSyncSummary(trigger, ran_at, None, _build_counts(employee_plan, department_plan, applied=True), _build_samples(employee_plan, department_plan))
    await _record_run(session, summary, OUTCOME_SUCCESS, None, _build_changes(employee_plan))
    await session.commit()
    return summary


async def _wait_for_single_syncs(state: _SyncState) -> None:
    """잠금을 쥔 전부 맞추기가 행을 불러오기 전에 — 이미 HR에 묻고 있는 한 사람 맞추기가 끝나길 기다린다(상한 SINGLE_DRAIN_SECONDS).

    새 한 사람 맞추기는 잠금을 보고 시작하지 않으니(sync_one의 잠금 검사와 in-flight 표시 사이에 await가 없다) 기다림은 줄기만 한다.
    기다리지 않으면 새 사람의 INSERT가 우리 불러오기와 flush 사이에 커밋되어 같은 사람을 또 넣다 IntegrityError로 회차 전체가
    실패한다(반대 차례는 sync_one이 받는다). INSERT를 충돌에 안전하게 하는 길은 sqlite · Postgres 방언이 갈려 기다리기가 더 단순하다.
    상한을 넘기면 그대로 간다 — 그래도 겹치면 internal_error 회차로 남고 다음 회차가 맞춘다.
    """
    deadline = time.monotonic() + SINGLE_DRAIN_SECONDS
    while state.single_in_flight and time.monotonic() < deadline:
        await asyncio.sleep(SINGLE_DRAIN_POLL_SECONDS)


async def run_full_sync(session: AsyncSession, trigger: str) -> HrSyncSummary:
    """전부 맞추기 한 번 — 멈춤(지키는 문)은 aborted_reason이 있는 요약으로 돌려준다(바뀐 것 없음, 회차는 남는다).

    HrSyncRunning: 다른 맞추기가 도는 중. HrSyncTooSoon: 관리자 지금 맞추기가 마지막 시작 뒤 5분 안(밤 · 따라잡기는 막지 않는다).
    HrSourceError: HR 원천 실패 — 회차를 'source_failed: <까닭>'으로 남기고 다시 올린다.
    """
    state = _state
    if state.lock.locked():
        raise HrSyncRunning
    async with state.lock:
        started = time.monotonic()
        if trigger == TRIGGER_MANUAL and state.last_full_start is not None:
            remaining = MANUAL_MIN_INTERVAL_SECONDS - (started - state.last_full_start)
            if remaining > 0:
                raise HrSyncTooSoon(math.ceil(remaining))
        state.last_full_start = started
        ran_at = clock.now()
        try:
            employee_feed, department_feed = await _fetch_feeds()
        except HrSourceError as exc:
            await _record_failure(session, trigger, ran_at, f"source_failed: {exc.reason}")
            raise
        await _wait_for_single_syncs(state)
        try:
            summary = await _sync_feeds(session, trigger, ran_at, employee_feed, department_feed)
        except Exception as exc:
            await _record_failure(session, trigger, ran_at, f"internal_error: {type(exc).__name__}")
            raise
        if summary.aborted_reason is None:
            state.full_synced_on = ran_at.date()  # 그날 로그인 맞추기가 HR 행이 있는 사람을 다시 묻지 않게(설계 S8 "오늘 아직 안 맞췄으면")
        return summary


async def build_sync_preview(session: AsyncSession) -> HrSyncPreview:
    """맞추기를 적용했다면 — 쓰지 않고 기록 · 간격도 남기지 않는다. HrSourceError는 그대로 올린다."""
    employee_feed, department_feed = await _fetch_feeds()
    employees = await _load_employees(session)
    departments = await _load_departments(session)
    employee_plan = build_employee_plan(employee_feed, employees)
    department_plan = build_department_plan(department_feed, departments)
    reason = find_abort_reason(employee_feed, department_feed, employee_plan, department_plan, settings.hr_sync_delete_cap_pct)
    codes_after = (set(departments) - set(department_plan.deletes)) | set(department_plan.creates)
    orphan_documents_after = count_orphan_documents(await read_document_dept_counts(session), codes_after)
    return HrSyncPreview(
        counts=_build_counts(employee_plan, department_plan, applied=True),
        would_abort=reason,
        samples=_build_samples(employee_plan, department_plan),
        orphan_documents_after=orphan_documents_after,
    )


def _mark_synced_today(state: _SyncState, login_id: str, today: date) -> None:
    if len(state.single_synced_on) >= SINGLE_DAY_ENTRIES_MAX:
        state.single_synced_on = {key: day for key, day in state.single_synced_on.items() if day == today}
        if len(state.single_synced_on) >= SINGLE_DAY_ENTRIES_MAX:
            state.single_synced_on.clear()
    state.single_synced_on[login_id] = today


async def sync_one(session: AsyncSession, login_id: str) -> bool:
    """로그인 때 그 사람만 HR에 묻는다 — KST 하루 한 번, 바꿨으면 True(설계 S8).

    묻지 않는 때: HR 미설정 · 오늘 이미 물음 · 같은 사람을 묻는 중 · 전부 맞추기 중 · HR 실패 뒤 10분 · 오늘 전부 맞추기가 성공했고
    HR 행이 있음(그 사람은 그 회차가 맞췄다 — 같이 쓰는 n8n을 사람마다 또 부르지 않게, HR 행이 없는 사람은 묻는다).
    HR에 없으면 그대로 둔다(떠난 사람 처리는 전부 맞추기가). dev 행 · 담을 수 없는 칸은 건드리지 않는다.
    HrSourceError는 올린다(부르는 쪽이 까닭만 남기고 응답은 그대로) — 그 날은 표시하지 않아 쉬는 시간 뒤 다시 묻는다.
    세션은 부르는 쪽 것이다 — 오늘 맞춘 행을 읽고 나서 묻게 되면 롤백해 HR을 기다리는 동안 DB 연결을 놓는다.
    """
    state = _state
    today = clock.now().date()
    if (
        not settings.is_hr_configured()
        or state.single_synced_on.get(login_id) == today
        or login_id in state.single_in_flight
        or state.lock.locked()
        or time.monotonic() < state.single_backoff_until
    ):
        return False
    state.single_in_flight.add(login_id)
    try:
        if state.full_synced_on == today:
            stored = await session.get(Employee, login_id)
            if stored is not None and stored.source == SOURCE_HR:
                _mark_synced_today(state, login_id, today)
                return False
            await session.rollback()
        try:
            rows = await fetch_employee_rows(login_id)
        except HrSourceError:
            state.single_backoff_until = time.monotonic() + SINGLE_BACKOFF_SECONDS
            raise
        _mark_synced_today(state, login_id, today)
        row = pick_employee_row(rows)
        if row is None or not is_storable_employee(row):
            return False
        values = read_employee_values(row)
        current = await session.get(Employee, login_id)
        if current is None:
            session.add(Employee(login_id=login_id, source=SOURCE_HR, **values))
        elif current.source != SOURCE_HR:
            return False
        else:
            changes = diff_columns(current, values)
            if not changes:
                return False
            for column, value in changes.items():
                setattr(current, column, value)
        try:
            await session.commit()
        except IntegrityError:  # 같은 순간 전부 맞추기가 같은 사람을 넣었다 — 그쪽 값이 남는다
            await session.rollback()
            logger.warning("HR single sync lost a race: IntegrityError", extra={"error": "IntegrityError"})
            return False
        return True
    finally:
        state.single_in_flight.discard(login_id)
