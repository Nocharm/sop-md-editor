"""검토 알림의 자리 — 차수 요청 메일을 부르는 고리. 메일 글을 짓고 보내는 일은 검토 메일(D39) 쪽이 채운다."""

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.review.models import ReviewRound, ReviewRoundReviewer


async def request_review_mail(session: AsyncSession, review_round: ReviewRound, reviewers: Sequence[ReviewRoundReviewer]) -> None:
    """차수를 보낼 때(그 차수의 모두)와 열린 차수에 사람을 더할 때(더한 사람만) 부른다 — 부르는 쪽 트랜잭션 안이고 commit은 부르는 쪽이 한다.
    아직 아무것도 하지 않는다: 검토 메일이 사람마다 요청 한 통을 줄에 넣고 reviewer.requested_at을 채운다."""
