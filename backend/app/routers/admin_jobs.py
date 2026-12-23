"""관리자 배치 작업 API — 실행 기록(batch-runs)과 DB 백업(목록 · 받기 · 지금 백업). 전부 시스템 관리자만."""
# 출처: sop-archivist backend/app/routers/admin.py batch-runs · backups 라우트 (2026-12-22 복사 후 수정)

import asyncio
import time
from datetime import date, datetime

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.backups import (
    PENDING_OUTCOMES,
    BackupState,
    DayState,
    PendingStage,
    as_kst,
    find_backup_file,
    get_next_backup_at,
    list_backup_days,
    list_backup_files,
    read_age_seconds,
    read_backup_state,
    read_last_failure,
    read_pending_request,
    request_backup,
)
from app.db import get_session
from app.errors import raise_rule
from app.models import BatchJobRun
from app.settings import settings
from app.sysadmin import require_sysadmin

router = APIRouter(prefix="/api/admin", tags=["admin-jobs"], dependencies=[Depends(require_sysadmin)])


class BatchRunOut(BaseModel):
    job: str
    outcome: str
    ran_at: datetime
    detail: str | None


class BackupFileOut(BaseModel):
    name: str
    size: int
    modified_at: datetime


class BackupPendingOut(BaseModel):
    """지금 백업 요청 — waiting: 사이드카가 집기 전, running: 뜨는 중. age_seconds는 서버 시계로 잰 요청 뒤 초."""

    stage: PendingStage
    since: datetime
    age_seconds: int


class BackupFailedOut(BaseModel):
    at: datetime
    detail: str | None


class BackupDayOut(BaseModel):
    day: date
    state: DayState


class BackupListOut(BaseModel):
    """state가 ready일 때만 지금 백업을 받는다. failed: 가장 최근 결과가 실패일 때만."""

    state: BackupState
    files: list[BackupFileOut]
    days: list[BackupDayOut]  # 최근 14일, 오래된 날부터 — 덤프가 하나도 없으면 빈 목록
    next_at: datetime | None  # 자동으로 다음에 뜰 때 — ready가 아니면 null
    pending: BackupPendingOut | None
    failed: BackupFailedOut | None


class BackupRunOut(BaseModel):
    requested_at: datetime


@router.get("/batch-runs", response_model=list[BatchRunOut])
async def list_batch_runs(session: AsyncSession = Depends(get_session)) -> list[BatchRunOut]:
    # (job, outcome)이 기본 키라 줄마다 그 결과의 최신이다. 지금 백업 요청 · 뜨는 중 줄은 실행 결과가 아니라 뺀다
    rows = await session.scalars(
        select(BatchJobRun).where(BatchJobRun.outcome.notin_(PENDING_OUTCOMES)).order_by(BatchJobRun.job, BatchJobRun.outcome)
    )
    return [BatchRunOut(job=row.job, outcome=row.outcome, ran_at=as_kst(row.ran_at), detail=row.detail) for row in rows]


@router.get("/backups", response_model=BackupListOut)
async def list_backups(session: AsyncSession = Depends(get_session)) -> BackupListOut:
    folder = settings.app_backup_dir
    state = await asyncio.to_thread(read_backup_state, folder, time.time())
    files = await asyncio.to_thread(list_backup_files, folder)
    pending = await read_pending_request(session)
    failure = await read_last_failure(session)
    now = clock.now()
    return BackupListOut(
        state=state,
        files=[BackupFileOut(name=item.name, size=item.size, modified_at=item.modified_at) for item in files],
        days=[BackupDayOut(day=each.day, state=each.state) for each in list_backup_days(files, now)],
        next_at=get_next_backup_at(files, now) if state == "ready" else None,
        pending=None
        if pending is None
        else BackupPendingOut(stage=pending.stage, since=pending.since, age_seconds=read_age_seconds(pending.since, now)),
        failed=None if failure is None else BackupFailedOut(at=failure.at, detail=failure.detail),
    )


@router.post("/backups/run", status_code=202, response_model=BackupRunOut)
async def run_backup_now(login_id: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> BackupRunOut:
    # 사이드카가 없거나 멈췄으면 아무도 집지 않을 줄을 쌓지 않는다 — 화면은 같은 state로 단추를 이미 끈다
    state = await asyncio.to_thread(read_backup_state, settings.app_backup_dir, time.time())
    if state != "ready":
        raise_rule(409, "backup_unavailable", state=state)
    return BackupRunOut(requested_at=await request_backup(session, login_id))


@router.get("/backups/{name}")
async def download_backup(name: str) -> FileResponse:
    path = await asyncio.to_thread(find_backup_file, settings.app_backup_dir, name)
    if path is None:
        raise_rule(404, "backup_not_found")
    return FileResponse(path, filename=name, media_type="application/octet-stream")
