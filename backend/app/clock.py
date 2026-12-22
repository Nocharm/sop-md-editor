"""앱 공통 시계 — 모든 타임스탬프 기준시는 KST(UTC+9). 밤 작업의 다음 시각 · DB 시각의 KST 맞추기도 여기 한 곳."""
# 출처: sop-archivist backend/app/clock.py (2026-12-21 복사 후 수정)

from datetime import datetime, timedelta, timezone

# 한국 표준시 — tz-aware로 저장해 비교는 절대시각 기준 정확.
KST = timezone(timedelta(hours=9))


def now() -> datetime:
    """현재 시각(KST, tz-aware)."""
    return datetime.now(KST)


def get_seconds_until_kst(moment: datetime, hour: int, minute: int) -> float:
    """다음 KST hour:minute까지 초 — 지금이 딱 그 시각이면 내일(방금 돌았다). KST에는 서머타임이 없다."""
    local = moment.astimezone(KST)
    target = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= local:
        target += timedelta(days=1)
    return (target - local).total_seconds()


def as_kst(value: datetime) -> datetime:
    """sqlite는 시간대 없이 KST 벽시계로, Postgres는 UTC로 돌려준다 — 응답 · 비교는 늘 KST tz-aware."""
    return value.replace(tzinfo=KST) if value.tzinfo is None else value.astimezone(KST)
