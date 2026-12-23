"""관리자 HR 동기화 API — 상태 · 미리 보기 · 지금 맞추기 · 회차 기록 · 고아 부서. 전부 시스템 관리자만(설계 S7 · S8).

미리 보기 · 지금 맞추기만 HR 주소 · 키가 있어야 한다(없으면 503). 상태 · 기록 · 고아 부서는 우리 표만 읽어 설정 없이도 열린다.
"""
# 출처: sop-archivist backend/app/routers/admin.py hr-sync 라우트 (2026-12-22 복사 후 수정 — 부서 수 · 고아 부서)

from dataclasses import asdict
from datetime import datetime
from typing import NoReturn

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.batch_runs import JOB_HR_SYNC, read_job_status
from app.clock import as_kst
from app.db import get_session
from app.directory import count_directory
from app.errors import raise_rule
from app.hr.client import HrSourceError
from app.hr.history import HR_SYNC_HISTORY_KEEP, list_hr_sync_runs
from app.hr.orphans import list_orphan_departments
from app.hr.scheduler import get_next_run_at
from app.hr.service import TRIGGER_MANUAL, HrSyncCounts, HrSyncRunning, HrSyncTooSoon, build_sync_preview, run_full_sync
from app.models import HrSyncRun
from app.settings import settings
from app.sysadmin import require_sysadmin

router = APIRouter(prefix="/api/admin/hr-sync", tags=["admin-hr"], dependencies=[Depends(require_sysadmin)])


class HrSyncFailureOut(BaseModel):
    at: datetime
    detail: str | None


class HrSyncStatusOut(BaseModel):
    """configured: 주소 · 키가 있다(미리 보기 · 지금 맞추기가 열린다). enabled: 밤 · 로그인 자동 맞추기가 돈다(켬 + 설정).
    last_failure: 가장 최근 결과가 실패일 때만(백업 화면과 같은 판정)."""

    configured: bool
    enabled: bool
    next_run_at: datetime | None
    last_success_at: datetime | None
    last_failure: HrSyncFailureOut | None
    employees: int  # 지금 앱에 있는 재직자 — dev 시드도 든다
    departments: int


class HrSyncCountsOut(BaseModel):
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


class HrSyncChangesOut(HrSyncCountsOut):
    """수와, 누가 · 어느 부서가 바뀌는지의 표본(저마다 50개까지)."""

    create_login_ids: list[str]
    deactivate_login_ids: list[str]
    reactivate_login_ids: list[str]
    delete_dept_codes: list[str]


class HrSyncSummaryOut(HrSyncChangesOut):
    """aborted_reason이 있으면 지키는 문에 걸려 아무것도 바꾸지 않았다(바꾼 수는 0, 표본도 비어 있다)."""

    trigger: str
    ran_at: datetime
    aborted_reason: str | None


class HrSyncPreviewOut(HrSyncChangesOut):
    """적용했다면의 수 — would_abort가 있으면 지금 맞추기는 그 까닭으로 멈춘다."""

    would_abort: str | None
    orphan_documents_after: int


class HrSyncRunOut(HrSyncCountsOut):
    id: int
    ran_at: datetime
    trigger: str
    outcome: str
    detail: str | None


class OrphanDocumentOut(BaseModel):
    id: int
    title: str
    doc_no: str | None


class OrphanDepartmentOut(BaseModel):
    dept_code: str
    documents: list[OrphanDocumentOut]


def _require_configured() -> None:
    if not settings.is_hr_configured():
        raise_rule(503, "hr_not_configured")


def _raise_source_failed(exc: HrSourceError) -> NoReturn:
    raise_rule(502, "hr_source_failed", reason=exc.reason)


def _build_counts_out(counts: HrSyncCounts) -> dict[str, int]:
    return {name: getattr(counts, name) for name in HrSyncCountsOut.model_fields}


@router.get("", response_model=HrSyncStatusOut)
async def get_hr_sync_status(session: AsyncSession = Depends(get_session)) -> HrSyncStatusOut:
    status = await read_job_status(session, JOB_HR_SYNC)
    failure = status.last_failure
    employees, departments = await count_directory(session)
    return HrSyncStatusOut(
        configured=settings.is_hr_configured(),
        enabled=settings.is_hr_auto_sync_on(),
        next_run_at=get_next_run_at(),
        last_success_at=status.last_success_at,
        last_failure=None if failure is None else HrSyncFailureOut(at=failure.at, detail=failure.detail),
        employees=employees,
        departments=departments,
    )


@router.get("/preview", response_model=HrSyncPreviewOut)
async def get_hr_sync_preview(session: AsyncSession = Depends(get_session)) -> HrSyncPreviewOut:
    _require_configured()
    try:
        preview = await build_sync_preview(session)
    except HrSourceError as exc:
        _raise_source_failed(exc)
    return HrSyncPreviewOut(
        **_build_counts_out(preview.counts), **asdict(preview.samples), would_abort=preview.would_abort, orphan_documents_after=preview.orphan_documents_after
    )


@router.post("", response_model=HrSyncSummaryOut)
async def run_hr_sync_now(session: AsyncSession = Depends(get_session)) -> HrSyncSummaryOut:
    """지키는 문에 걸린 멈춤도 200(aborted_reason) — 실패가 아니라 결과다. 원천 실패만 502."""
    _require_configured()
    try:
        summary = await run_full_sync(session, TRIGGER_MANUAL)
    except HrSyncRunning:
        raise_rule(409, "hr_sync_running")
    except HrSyncTooSoon as exc:
        raise_rule(409, "hr_sync_too_soon", seconds=exc.seconds)
    except HrSourceError as exc:
        _raise_source_failed(exc)
    return HrSyncSummaryOut(
        **_build_counts_out(summary.counts), **asdict(summary.samples), trigger=summary.trigger, ran_at=summary.ran_at, aborted_reason=summary.aborted_reason
    )


def _build_run_out(row: HrSyncRun) -> HrSyncRunOut:
    return HrSyncRunOut(
        **{name: getattr(row, name) for name in HrSyncCountsOut.model_fields},
        id=row.id, ran_at=as_kst(row.ran_at), trigger=row.trigger, outcome=row.outcome, detail=row.detail,
    )


@router.get("/runs", response_model=list[HrSyncRunOut])
async def list_hr_sync_history(
    limit: int = Query(20, ge=1, le=HR_SYNC_HISTORY_KEEP), session: AsyncSession = Depends(get_session)
) -> list[HrSyncRunOut]:
    return [_build_run_out(row) for row in await list_hr_sync_runs(session, limit)]


@router.get("/orphans", response_model=list[OrphanDepartmentOut])
async def list_hr_orphan_departments(session: AsyncSession = Depends(get_session)) -> list[OrphanDepartmentOut]:
    return [
        OrphanDepartmentOut(
            dept_code=orphan.dept_code,
            documents=[OrphanDocumentOut(id=doc.id, title=doc.title, doc_no=doc.doc_no) for doc in orphan.documents],
        )
        for orphan in await list_orphan_departments(session)
    ]
