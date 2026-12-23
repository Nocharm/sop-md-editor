"""최근 7일의 메일 — 보낸 수 · 실패한 수 · 날마다의 수와 마지막에 보낸 때. 메일 화면과 관리 첫 화면이 같은 것을 읽는다."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.clock import as_kst
from app.mail.models import MailOutbox

WEEK_DAYS = 7


@dataclass(frozen=True)
class MailWeek:
    """줄을 쌓은 날로 센다 — sent는 daily를 더한 것과 같다."""

    sent: int
    failed: int
    daily: list[int]  # 오래된 날부터, 마지막이 오늘
    last_sent_at: datetime | None  # 7일보다 앞의 것이라도


async def read_mail_week(session: AsyncSession) -> MailWeek:
    today = clock.now().date()
    days = [today - timedelta(days=back) for back in reversed(range(WEEK_DAYS))]
    since = datetime.combine(days[0], time.min, tzinfo=clock.KST)
    query = select(MailOutbox.state, MailOutbox.created_at).where(MailOutbox.created_at >= since, MailOutbox.state.in_(("sent", "failed")))
    rows = (await session.execute(query)).tuples().all()
    sent = Counter(as_kst(created_at).date() for state, created_at in rows if state == "sent")
    last_sent_at = await session.scalar(select(func.max(MailOutbox.sent_at)))
    return MailWeek(
        sent=sent.total(),
        failed=sum(state == "failed" for state, _ in rows),
        daily=[sent[day] for day in days],
        last_sent_at=None if last_sent_at is None else as_kst(last_sent_at),
    )
