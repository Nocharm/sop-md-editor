"""HR 밤 맞추기 — 매일 06:30 KST, 기동 때 마지막 성공이 24시간보다 오래면 5분 뒤 한 번 따라잡는다(설계 S7).

시각: 같은 서버에서 bpm이 03:30 · 04:00, sop-archivist가 05:00 백업 · 05:30 HR(같은 n8n)을 돌린다 — 겹치지 않게 이 앱의
06:00 백업 뒤 06:30. lifespan이 HR_SYNC_ENABLED와 주소 · 키가 함께일 때만 띄우고 내릴 때 끊는다.
"""
# 출처: sop-archivist backend/app/hr/scheduler.py (2026-12-22 복사 후 수정 — 시각 06:30, 트리거 이름)

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from app import clock
from app.batch_runs import JOB_HR_SYNC, read_job_status
from app.db import SessionLocal
from app.hr.client import HrSourceError
from app.hr.service import TRIGGER_CATCH_UP, TRIGGER_SCHEDULE, HrSyncRunning, run_full_sync
from app.settings import settings

logger = logging.getLogger(__name__)

HR_SYNC_HOUR_KST = 6
HR_SYNC_MINUTE_KST = 30
CATCH_UP_GRACE_SECONDS = 300.0  # 기동 뒤 따라잡기까지 — 배포 직후 DB · n8n이 자리 잡을 틈
CATCH_UP_AFTER = timedelta(hours=24)  # 마지막 성공이 이보다 오래면 따라잡는다(밤 하나를 놓쳤다)


@dataclass(frozen=True)
class FirstRun:
    delay_seconds: float
    trigger: str


_next_run_at: datetime | None = None  # 돌고 있는 고리가 잡아 둔 다음 시각 — 관리 화면이 읽는다


def get_first_run(last_success_at: datetime | None, moment: datetime) -> FirstRun:
    """기동 뒤 첫 회차 — 마지막 성공이 24시간보다 오래면 5분 뒤 따라잡기(다음 06:30이 더 가까우면 그때), 아니면 다음 06:30.

    한 번도 성공하지 않았으면 다음 06:30 — 첫 전부 맞추기는 관리자가 미리 보기를 본 뒤 지금 맞추기로 한다(docs/deploy/setup-once.md).
    """
    until_next = clock.get_seconds_until_kst(moment, HR_SYNC_HOUR_KST, HR_SYNC_MINUTE_KST)
    if last_success_at is not None and moment - last_success_at > CATCH_UP_AFTER and CATCH_UP_GRACE_SECONDS < until_next:
        return FirstRun(CATCH_UP_GRACE_SECONDS, TRIGGER_CATCH_UP)
    return FirstRun(until_next, TRIGGER_SCHEDULE)


def get_next_run_at() -> datetime | None:
    """관리 화면의 다음 밤 맞추기 — 자동이 꺼져 있으면 None. 고리가 아직 시각을 잡지 않았으면 다음 06:30."""
    if not settings.is_hr_auto_sync_on():
        return None
    if _next_run_at is not None:
        return _next_run_at
    moment = clock.now()
    return moment + timedelta(seconds=clock.get_seconds_until_kst(moment, HR_SYNC_HOUR_KST, HR_SYNC_MINUTE_KST))


async def _read_last_success_at() -> datetime | None:
    try:
        async with SessionLocal() as session:
            return (await read_job_status(session, JOB_HR_SYNC)).last_success_at
    except Exception as exc:  # noqa: BLE001 -- 못 읽어도 고리는 돈다(따라잡기 없이 다음 06:30부터)
        logger.warning("HR sync schedule cannot read the last run: %s", type(exc).__name__, extra={"error": type(exc).__name__})
        return None


async def run_scheduled_sync(trigger: str) -> None:
    """밤 · 따라잡기 한 번 — 실패해도 고리는 다음 밤으로 간다(회차는 run_full_sync가 남겼다). 로그는 수 · 까닭 · 예외 이름만."""
    try:
        async with SessionLocal() as session:
            summary = await run_full_sync(session, trigger)
    except HrSyncRunning:
        logger.info("HR sync skipped: another sync is running", extra={"trigger": trigger})
    except HrSourceError as exc:
        logger.warning("HR sync failed: %s", exc.reason, extra={"trigger": trigger, "reason": exc.reason})
    except Exception as exc:  # noqa: BLE001 -- 뜻밖의 오류 하나가 밤 맞추기 고리를 죽이지 않게(까닭은 회차에 남았다)
        logger.warning("HR sync failed: %s", type(exc).__name__, extra={"trigger": trigger, "error": type(exc).__name__})
    else:
        if summary.aborted_reason is not None:
            logger.warning("HR sync aborted: %s", summary.aborted_reason, extra={"trigger": trigger, "reason": summary.aborted_reason})
        else:
            counts = summary.counts
            logger.info(
                "HR sync done: created=%d updated=%d deactivated=%d reactivated=%d departments_deleted=%d",
                counts.created, counts.updated, counts.deactivated, counts.reactivated, counts.departments_deleted,
                extra={"trigger": trigger},
            )


async def run_hr_sync_loop() -> None:
    """lifespan이 띄우는 고리 — 끊기(CancelledError)로만 끝난다."""
    global _next_run_at
    first = get_first_run(await _read_last_success_at(), clock.now())
    delay, trigger = first.delay_seconds, first.trigger
    try:
        while True:
            _next_run_at = clock.now() + timedelta(seconds=delay)
            await asyncio.sleep(delay)
            await run_scheduled_sync(trigger)
            delay = clock.get_seconds_until_kst(clock.now(), HR_SYNC_HOUR_KST, HR_SYNC_MINUTE_KST)
            trigger = TRIGGER_SCHEDULE
    finally:
        _next_run_at = None
