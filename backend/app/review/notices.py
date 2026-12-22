"""검토 알림 — 묶음 메일로 보낼 줄 쌓기와, 차수 요청 메일을 부르는 고리. 메일 글을 짓고 보내는 일은 검토 메일(D39) 쪽이 한다."""

from collections.abc import Mapping, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.review.mail_jobs import queue_review_requests
from app.review.models import NoticeKind, ReviewMessage, ReviewNotice, ReviewRound, ReviewRoundReviewer, ReviewThread
from app.settings import settings


async def record_notice(
    session: AsyncSession, thread: ReviewThread, *, actor: str, kinds: Mapping[str, NoticeKind], message: ReviewMessage | None = None
) -> None:
    """한 일에 받는 사람마다 한 줄 — kinds는 받는 사람(로그인 id) → 종류라, 답글과 함께 거절해도 같은 사람에게 두 줄이 되지 않는다. 한 사람 자신은 뺀다.
    메일이 꺼져 있으면 쌓지 않는다 — 켜는 날 묵은 알림이 한꺼번에 나가지 않게. commit은 부르는 쪽이 한다."""
    if not settings.is_mail_configured():
        return
    session.add_all(
        ReviewNotice(
            revision_id=thread.revision_id,
            thread_id=thread.id,
            message_id=message.id if message is not None else None,
            to_login=login_id,
            kind=kind,
            actor=actor,
        )
        for login_id, kind in kinds.items()
        if login_id != actor
    )


async def request_review_mail(session: AsyncSession, review_round: ReviewRound, reviewers: Sequence[ReviewRoundReviewer], *, actor: str) -> None:
    """차수를 보낼 때(그 차수의 모두)와 열린 차수에 사람을 더할 때(더한 사람만) 부른다 — 부르는 쪽 트랜잭션 안이고 commit은 부르는 쪽이 한다.
    사람마다 요청 한 통을 줄에 넣고(actor가 부탁한 사람), 줄이 쌓인 사람만 reviewer.requested_at을 채운다(app/review/mail_jobs.py)."""
    await queue_review_requests(session, review_round, reviewers, asker_login=actor)
