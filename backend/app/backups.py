"""DB 백업 목록 · 받기 · 지금 백업 요청 — db-backup 사이드카가 쓰는 폴더를 읽기만 하고, 요청은 batch_job_runs 줄로 남긴다.

사이드카(scripts/db-backup.sh)와 계약: 덤프 이름 꼴(PREFIX), 5초마다 갱신하는 표지 파일(ALIVE_FILE), ('db_backup', 'requested') 줄 —
사이드카가 집으며 'running'으로 바꾸고 덤프가 끝나면 지운다. backend는 폴더를 읽기 전용으로 붙인다(compose).
출처: sop-archivist backend/app/backups.py (2026-12-22 복사 후 수정)
"""

import os
import re
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.models import BatchJobRun

JOB_DB_BACKUP = "db_backup"
# 목록 · 받기에 내보내는 이름 — 사이드카 PREFIX와 같다. 늘 fullmatch로 쓴다($는 끝 줄바꿈 앞도 맞는다). pre-restore-* · *.tmp · .alive는 밖. 경로 구분자가 못 들어가 받기가 폴더를 벗어나지 않는다
BACKUP_NAME_RE = re.compile(r"^sop-md-editor_\d{8}-\d{6}\.dump$")
# 사이드카가 5초마다 .alive를 갱신한다 — 이만큼(초) 그대로면 멈춘 것으로 본다. 덤프 실패 뒤 60초 쉬는 동안도 이보다 짧다
STALE_AFTER_SECONDS = 120
ALIVE_FILE = ".alive-sop-md-editor"  # 앱 이름을 붙인다 — 한 NAS 폴더를 두 앱이 나눠도 서로의 표지를 보지 않게
REQUESTED = "requested"  # batch_job_runs.outcome — 지금 백업 요청, 사이드카가 집기 전
RUNNING = "running"  # 사이드카가 집어 덤프를 뜨는 동안 — 끝나면(성공 · 실패) 사이드카가 지운다
PENDING_OUTCOMES = (REQUESTED, RUNNING)  # 실행 결과가 아니라 batch-runs 목록에서 뺀다

BackupState = Literal["off", "no_sidecar", "stale", "ready"]
PendingStage = Literal["waiting", "running"]


@dataclass(frozen=True)
class PendingRequest:
    stage: PendingStage
    since: datetime  # 요청한 시각 — 사이드카가 집어도 그대로


@dataclass(frozen=True)
class BackupFailure:
    at: datetime
    detail: str | None


@dataclass(frozen=True)
class BackupFile:
    name: str
    size: int
    modified_at: datetime


def read_backup_state(backup_dir: str, now_ts: float) -> BackupState:
    """설정이 없으면 off, 사이드카 표지가 없으면 no_sidecar(개발 스택 · 로컬), 오래됐으면 stale, 아니면 ready."""
    if not backup_dir:
        return "off"
    alive = Path(backup_dir) / ALIVE_FILE
    try:
        age = now_ts - alive.stat().st_mtime
    except FileNotFoundError:
        return "no_sidecar"
    except OSError:
        # 폴더를 못 읽음(권한이 0700으로 되돌려짐 등) — 서버를 보라는 안내가 맞다
        return "stale"
    return "stale" if age > STALE_AFTER_SECONDS else "ready"


def list_backup_files(backup_dir: str) -> list[BackupFile]:
    """정해진 이름 꼴의 덤프만, 최신 먼저(이름이 시각이라 이름 차례)."""
    if not backup_dir:
        return []
    try:
        paths = list(Path(backup_dir).iterdir())
    except OSError:  # 없음 · 못 읽음 — 상태 안내가 따로 알린다
        return []
    files = []
    for path in paths:
        if not BACKUP_NAME_RE.fullmatch(path.name):
            continue
        try:
            info = os.lstat(path)  # 링크를 따라가지 않는다 — 폴더 밖 파일을 덤프로 내주지 않게
        except OSError:  # 보존 정리가 그사이 지웠다
            continue
        if not stat.S_ISREG(info.st_mode):
            continue
        files.append(BackupFile(path.name, info.st_size, datetime.fromtimestamp(info.st_mtime, tz=clock.KST)))
    return sorted(files, key=lambda item: item.name, reverse=True)


def find_backup_file(backup_dir: str, name: str) -> Path | None:
    if not backup_dir or not BACKUP_NAME_RE.fullmatch(name):
        return None
    path = Path(backup_dir) / name
    try:
        return path if stat.S_ISREG(os.lstat(path).st_mode) else None
    except OSError:
        return None


async def request_backup(session: AsyncSession, login_id: str) -> datetime:
    """('db_backup', 'requested') 한 줄 — 이미 기다리거나 뜨는 중이면 그 시각을 준다(두 번 눌러도 덤프 하나).

    고치지 않고 넣기만 한다: 사이드카가 같은 줄을 'running'으로 바꾸는 것과 겹쳐도 UPDATE가 0행으로 깨지지 않는다.
    """
    pending = await read_pending_request(session)
    if pending is not None:
        return pending.since
    now = clock.now()
    session.add(BatchJobRun(job=JOB_DB_BACKUP, outcome=REQUESTED, ran_at=now, detail=login_id))
    try:
        await session.commit()
    except IntegrityError:  # 거의 같은 때 누른 다른 사람이 먼저 넣었다
        await session.rollback()
        pending = await read_pending_request(session)
        return now if pending is None else pending.since
    return now


async def read_pending_request(session: AsyncSession) -> PendingRequest | None:
    """뜨는 중(running)이 기다림(requested)보다 먼저 — 둘 다 있으면 지금 뜨는 것을 알린다."""
    rows = {
        row.outcome: row
        for row in await session.scalars(
            select(BatchJobRun).where(BatchJobRun.job == JOB_DB_BACKUP, BatchJobRun.outcome.in_(PENDING_OUTCOMES))
        )
    }
    if RUNNING in rows:
        return PendingRequest("running", as_kst(rows[RUNNING].ran_at))
    if REQUESTED in rows:
        return PendingRequest("waiting", as_kst(rows[REQUESTED].ran_at))
    return None


async def read_last_failure(session: AsyncSession) -> BackupFailure | None:
    """가장 최근 결과가 실패일 때만 — 성공이 그 뒤에 있으면 알리지 않는다."""
    rows = {
        row.outcome: row
        for row in await session.scalars(
            select(BatchJobRun).where(BatchJobRun.job == JOB_DB_BACKUP, BatchJobRun.outcome.in_(("success", "failure")))
        )
    }
    failure = rows.get("failure")
    success = rows.get("success")
    if failure is None or (success is not None and as_kst(success.ran_at) >= as_kst(failure.ran_at)):
        return None
    return BackupFailure(as_kst(failure.ran_at), failure.detail)


def as_kst(value: datetime) -> datetime:
    """sqlite는 시간대 없이 KST 벽시계로, Postgres는 UTC로 돌려준다 — 응답은 늘 KST tz-aware."""
    return value.replace(tzinfo=clock.KST) if value.tzinfo is None else value.astimezone(clock.KST)


def read_age_seconds(since: datetime, now: datetime) -> int:
    """요청 뒤 지난 초 — 서버 시계로 재서 PC 시계가 틀려도 기다림 경고가 맞다."""
    return max(0, int((now - as_kst(since)).total_seconds()))
