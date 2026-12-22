"""배치 작업 실행 기록(batch_job_runs) — (job, outcome)마다 마지막 한 줄 쓰기와 마지막 성공 · 실패 읽기.

백업 사이드카(scripts/db-backup.sh)는 같은 표에 psql로 직접 쓰고('db_backup'), backend는 HR 맞추기('hr_sync')를 쓴다.
"가장 최근 결과가 실패일 때만 실패를 알린다"는 판정은 여기 한 곳 — 백업 · HR 화면이 같이 부른다.
"""
# 출처: sop-archivist backend/app/batch_runs.py (2026-12-22 복사 후 수정 — commit은 부르는 쪽, 읽기 read_job_status를 더함)

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.clock import as_kst
from app.models import BatchJobRun

JOB_HR_SYNC = "hr_sync"
RESULT_OUTCOMES = ("success", "failure")  # 실행 결과 — 백업의 requested · running 줄은 결과가 아니다


@dataclass(frozen=True)
class JobFailure:
    at: datetime
    detail: str | None


@dataclass(frozen=True)
class JobStatus:
    last_success_at: datetime | None
    last_failure: JobFailure | None  # 가장 최근 결과가 실패일 때만 — 그 뒤에 성공했으면 None


async def record_batch_run(session: AsyncSession, job: str, outcome: str, detail: str | None) -> None:
    """(job, outcome) 한 줄을 지금 시각으로 넣거나 고친다 — commit은 부르는 쪽이 한다(맞추기의 변경과 한 트랜잭션)."""
    row = await session.get(BatchJobRun, (job, outcome))
    if row is None:
        session.add(BatchJobRun(job=job, outcome=outcome, ran_at=clock.now(), detail=detail))
    else:
        row.ran_at = clock.now()
        row.detail = detail


async def read_job_status(session: AsyncSession, job: str) -> JobStatus:
    rows = {
        row.outcome: row
        for row in await session.scalars(
            select(BatchJobRun).where(BatchJobRun.job == job, BatchJobRun.outcome.in_(RESULT_OUTCOMES))
        )
    }
    success, failure = rows.get("success"), rows.get("failure")
    last_success_at = None if success is None else as_kst(success.ran_at)
    if failure is None or (last_success_at is not None and last_success_at >= as_kst(failure.ran_at)):
        return JobStatus(last_success_at, None)
    return JobStatus(last_success_at, JobFailure(as_kst(failure.ran_at), failure.detail))
