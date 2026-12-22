"""얼림이 검토를 정리한다(D38) — documents.lifecycle이 부른다. 검토의 다른 모듈은 documents를 들이므로 순환 import가 없게 따로 둔다."""

from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.review.models import ReviewRound, ReviewThread


async def settle_review_on_freeze(session: AsyncSession, *, revision_id: int, actor: str, at: datetime) -> list[int]:
    """열린 차수는 frozen으로 닫고 초안 차수는 버린다. 의견은 그대로 두고 아직 열린 의견의 id를 돌려준다(얼림 사건에 남길 것) — 얼림을 막지
    않는다. commit은 부르는 쪽(얼림과 같은 트랜잭션)."""
    await session.execute(delete(ReviewRound).where(ReviewRound.revision_id == revision_id, ReviewRound.state == "draft"))
    await session.execute(
        update(ReviewRound)
        .where(ReviewRound.revision_id == revision_id, ReviewRound.state == "open")
        .values(state="closed", closed_by=actor, closed_at=at, closed_reason="frozen")
    )
    open_threads = select(ReviewThread.id).where(ReviewThread.revision_id == revision_id, ReviewThread.state == "open").order_by(ReviewThread.id)
    return list(await session.scalars(open_threads))
