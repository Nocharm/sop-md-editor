"""앱 공통 시계 — 모든 타임스탬프 기준시는 KST(UTC+9)."""
# 출처: sop-archivist backend/app/clock.py (2026-12-21 복사 후 수정)

from datetime import datetime, timedelta, timezone

# 한국 표준시 — tz-aware로 저장해 비교는 절대시각 기준 정확.
KST = timezone(timedelta(hours=9))


def now() -> datetime:
    """현재 시각(KST, tz-aware)."""
    return datetime.now(KST)
