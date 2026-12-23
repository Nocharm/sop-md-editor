"""HR 맞추기 기록(hr_sync_runs) — 한 번에 한 줄 쓰기 · 최근 200번만 남기기 · 최근 것부터 읽기.

"""
# 출처: sop-archivist backend/app/hr/history.py (2026-12-22 복사 후 수정 — commit은 부르는 쪽)

from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import HrSyncRun

HR_SYNC_HISTORY_KEEP = 200  # 남기는 회차 — 밤마다 한 번이면 반년 남짓, 관리자 지금 맞추기가 섞여도 몇 달
CHANGES_KEEP = 500  # 한 회차에 남기는 바뀐 사람 표본 — 첫 맞추기(수천 명 새로)에서 한 줄이 커지지 않게, 수는 칸이 참


async def prune_hr_sync_runs(session: AsyncSession) -> None:
    """최근 HR_SYNC_HISTORY_KEEP번만 남긴다 — 새 줄을 flush한 뒤 같은 트랜잭션에서 부른다."""
    cutoff = await session.scalar(
        select(HrSyncRun.id).order_by(HrSyncRun.id.desc()).offset(HR_SYNC_HISTORY_KEEP - 1).limit(1)
    )
    if cutoff is not None:
        await session.execute(delete(HrSyncRun).where(HrSyncRun.id < cutoff))


async def find_last_applied_run(session: AsyncSession) -> HrSyncRun | None:
    """마지막으로 적용한 회차 — 멈추거나 실패한 회차는 아무것도 바꾸지 않았다."""
    return await session.scalar(select(HrSyncRun).where(HrSyncRun.outcome == "success").order_by(HrSyncRun.id.desc()).limit(1))


async def list_hr_sync_runs(session: AsyncSession, limit: int) -> Sequence[HrSyncRun]:
    """최근 회차부터 — id 차례(같은 초에 둘이 돌아도 차례가 흔들리지 않게)."""
    return (await session.scalars(select(HrSyncRun).order_by(HrSyncRun.id.desc()).limit(limit))).all()
