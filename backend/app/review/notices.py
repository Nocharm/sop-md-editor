"""검토 알림 — 묶음 메일로 보낼 줄 쌓기와, 차수 요청 메일을 부르는 고리. 메일 글을 짓고 보내는 일은 검토 메일(D39) 쪽이 한다."""

from collections.abc import Collection, Mapping, Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.practice import is_practice_revision
from app.review.mail_jobs import queue_changed_due_mails, queue_review_requests
from app.review.models import NoticeKind, ReviewMessage, ReviewNotice, ReviewRound, ReviewRoundReviewer, ReviewThread
from app.settings import settings


async def record_notice(
    session: AsyncSession, thread: ReviewThread, *, actor: str, kinds: Mapping[str, NoticeKind], message: ReviewMessage | None = None
) -> None:
    """한 일에 받는 사람마다 한 줄 — kinds는 받는 사람(로그인 id) → 종류라, 답글과 함께 거절해도 같은 사람에게 두 줄이 되지 않는다. 한 사람 자신은 뺀다.
    메일이 꺼져 있으면 쌓지 않는다 — 켜는 날 묵은 알림이 한꺼번에 나가지 않게. 연습 문서의 일도 쌓지 않는다. commit은 부르는 쪽이 한다."""
    if not settings.is_mail_configured() or await is_practice_revision(session, thread.revision_id):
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


async def notify_due_changed(session: AsyncSession, review_round: ReviewRound, *, skip: Collection[str]) -> None:
    """열린 차수의 마감을 바꿨을 때 부른다 — 새 마감의 알림 때가 이미 지났으면 안 끝낸 검토자에게 바로(skip은 방금 요청 메일을 받은 사람). commit은 부르는 쪽."""
    await queue_changed_due_mails(session, review_round, skip=skip)


async def move_author_notices(session: AsyncSession, *, revision_id: int, lang: str, previous: str, new_author: str) -> None:
    """작성자를 넘기면 그 언어의 아직 안 보낸 새 의견 · 따라 고칠 것 알림도 새 작성자에게 간다(앞 작성자는 더 받을 일이 없다).
    새 작성자 자신이 한 일이면 자기 알림이라 지운다. commit은 부르는 쪽."""
    thread_ids = select(ReviewThread.id).where(ReviewThread.revision_id == revision_id, ReviewThread.lang == lang)
    pending = (
        ReviewNotice.revision_id == revision_id,
        ReviewNotice.to_login == previous,
        ReviewNotice.sent_at.is_(None),
        ReviewNotice.kind.in_(("new", "follow_up")),
        ReviewNotice.thread_id.in_(thread_ids),
    )
    await session.execute(delete(ReviewNotice).where(*pending, ReviewNotice.actor == new_author))
    await session.execute(update(ReviewNotice).where(*pending).values(to_login=new_author))
