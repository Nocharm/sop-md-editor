"""검토 읽기 — 판의 원문 작성자와 차수를 읽어 한 사람의 판정(access)을 만들고, 열린 의견을 세고, 의견의 글을 모으고, 판 목록에 붙일 요약을 낸다."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Revision, RevisionSource
from app.documents.service import RevisionView
from app.review.access import ReviewAccess, RoundMembers, build_access
from app.review.models import ReviewMessage, ReviewRound, ReviewRoundReviewer, ReviewThread
from app.sysadmin import is_sysadmin


@dataclass(frozen=True)
class ReviewContext:
    """한 요청이 보는 판의 검토."""

    revision: Revision
    authors: Mapping[str, str]  # 판에 있는 언어마다 그 원문의 작성자
    rounds: tuple[RoundMembers, ...]  # 새 차수부터, 초안까지
    access: ReviewAccess

    def find_round(self, round_id: int) -> RoundMembers | None:
        return next((members for members in self.rounds if members.round.id == round_id), None)

    def is_participant(self, login_id: str) -> bool:
        """이 요청을 보낸 사람이 아닌 다른 사람의 판정 — 알림을 받을 사람인지."""
        return build_access(self.revision, self.authors, self.rounds, login_id=login_id, sysadmin=is_sysadmin(login_id)).is_participant


@dataclass(frozen=True)
class ReviewSummary:
    """RevisionOut.review의 재료."""

    round: ReviewRound | None  # 지금 차수 — 초안은 여닫을 수 있는 사람에게만
    open_counts: Mapping[str, int]  # 판에 있는 언어마다 열린 의견 수
    is_open: bool  # 열린 차수가 있다 — 누가 보든 같다
    closed_no: int | None  # 끝난 차수 가운데 가장 새 것


async def load_context(session: AsyncSession, revision: Revision, login_id: str) -> ReviewContext:
    """쓰기는 판을 잠근 뒤에 부른다 — 차수 · 검토자 행을 지금 값으로 다시 읽는다."""
    query = select(RevisionSource.lang, RevisionSource.author_login).where(RevisionSource.revision_id == revision.id).order_by(RevisionSource.lang)
    authors = dict((await session.execute(query)).tuples().all())
    rounds = await _load_rounds(session, revision.id)
    return ReviewContext(revision, authors, rounds, build_access(revision, authors, rounds, login_id=login_id, sysadmin=is_sysadmin(login_id)))


async def count_open_threads(session: AsyncSession, revision_ids: Sequence[int]) -> dict[int, dict[str, int]]:
    """판마다 언어마다 열린 의견 수(모든 종류) — 열린 의견이 없는 판 · 언어는 빠진다."""
    query = (
        select(ReviewThread.revision_id, ReviewThread.lang, func.count())
        .where(ReviewThread.revision_id.in_(revision_ids), ReviewThread.state == "open")
        .group_by(ReviewThread.revision_id, ReviewThread.lang)
    )
    counts: dict[int, dict[str, int]] = defaultdict(dict)
    for revision_id, lang, count in (await session.execute(query)).tuples():
        counts[revision_id][lang] = count
    return counts


async def load_messages(session: AsyncSession, thread_ids: Sequence[int]) -> dict[int, list[ReviewMessage]]:
    """의견마다 글 모두 — 쓴 차례. 글이 없는 의견(따라 고칠 것)은 빠진다."""
    query = select(ReviewMessage).where(ReviewMessage.thread_id.in_(thread_ids)).order_by(ReviewMessage.id)
    messages: dict[int, list[ReviewMessage]] = defaultdict(list)
    for message in await session.scalars(query.execution_options(populate_existing=True)):
        messages[message.thread_id].append(message)
    return messages


async def find_followed_ids(session: AsyncSession, revision_id: int) -> set[int]:
    """따라 고칠 것이 가리키는 의견들 — 본문을 지울 수 없다(access)."""
    query = select(ReviewThread.origin_thread_id).where(ReviewThread.revision_id == revision_id, ReviewThread.origin_thread_id.is_not(None))
    return {origin_id for origin_id in await session.scalars(query) if origin_id is not None}


async def load_review_summaries(session: AsyncSession, views: Sequence[RevisionView], *, login_id: str) -> dict[int, ReviewSummary]:
    """판이 몇이든 질의 둘 — 문서 화면이 판 목록을 그릴 때도 부른다."""
    revision_ids = [view.revision.id for view in views]
    query = select(ReviewRound).where(ReviewRound.revision_id.in_(revision_ids)).order_by(ReviewRound.no)
    active: dict[int, RoundMembers] = {}
    closed: dict[int, int] = {}
    for found in await session.scalars(query.execution_options(populate_existing=True)):
        if found.state == "closed":
            closed[found.revision_id] = found.no
        else:
            active[found.revision_id] = RoundMembers(found, ())
    counts = await count_open_threads(session, revision_ids)
    sysadmin = is_sysadmin(login_id)
    summaries: dict[int, ReviewSummary] = {}
    for view in views:
        authors = {meta.lang: meta.author_login for meta in view.sources}
        members = active.get(view.revision.id)
        access = build_access(view.revision, authors, [members] if members else [], login_id=login_id, sysadmin=sysadmin)
        shown = members.round if members is not None and access.can_see_round(members.round) else None
        summaries[view.revision.id] = ReviewSummary(
            round=shown,
            open_counts={lang: counts.get(view.revision.id, {}).get(lang, 0) for lang in authors},
            is_open=members is not None and members.round.state == "open",
            closed_no=closed.get(view.revision.id),
        )
    return summaries


async def _load_rounds(session: AsyncSession, revision_id: int) -> tuple[RoundMembers, ...]:
    fresh = {"populate_existing": True}
    rounds = (await session.scalars(select(ReviewRound).where(ReviewRound.revision_id == revision_id).order_by(ReviewRound.no.desc()).execution_options(**fresh))).all()
    query = (
        select(ReviewRoundReviewer)
        .join(ReviewRound, ReviewRound.id == ReviewRoundReviewer.round_id)
        .where(ReviewRound.revision_id == revision_id)
        .order_by(ReviewRoundReviewer.id)
    )
    reviewers: dict[int, list[ReviewRoundReviewer]] = defaultdict(list)
    for reviewer in await session.scalars(query.execution_options(**fresh)):
        reviewers[reviewer.round_id].append(reviewer)
    return tuple(RoundMembers(found, tuple(reviewers[found.id])) for found in rounds)
