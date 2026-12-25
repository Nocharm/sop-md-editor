"""검토 응답 만들기(차수 쪽 — 의견은 thread_views) — 행을 계약 꼴로. 사람 칸은 직원 표를 한 번에 읽어 채우고(행마다 묻지 않는다), actions는 access 목록 그대로 싣는다."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import as_kst
from app.directory import PRACTICE_PARTNER, PRACTICE_PARTNER_KOREAN_NAME, PRACTICE_PARTNER_NAME, load_employees
from app.documents.models import Document, Revision, RevisionSource
from app.documents.practice import IS_REAL
from app.documents.schemas import DocumentRefOut
from app.documents.service import load_revision
from app.errors import raise_rule
from app.mail.addresses import build_app_link
from app.review.access import ReviewAccess, RoundMembers
from app.review.context import count_open_threads, load_context
from app.review.models import ReviewRound, ReviewRoundReviewer
from app.review.schemas import AssignedOut, AssignedRoundOut, OverviewOut, PersonOut, ReviewerOut, RoundOut
from app.settings import settings

People = Mapping[str, PersonOut]  # 로그인 id → 이름 · 부서


async def load_overview_out(session: AsyncSession, revision_id: int, login_id: str) -> OverviewOut:
    revision = await load_revision(session, revision_id)
    context = await load_context(session, revision, login_id)
    shown = [members for members in context.rounds if context.access.can_see_round(members.round)]
    people = await load_people(session, _list_round_logins(shown))
    counts = (await count_open_threads(session, [revision_id])).get(revision_id, {})
    return OverviewOut(
        rounds=[_build_round_out(members, context.access, people) for members in shown],
        actions=context.access.list_review_actions(),
        open_counts={lang: counts.get(lang, 0) for lang in context.authors},
        is_mail_on=settings.is_mail_configured(),
        review_url=build_app_link(f"/documents/{revision.document_id}/revisions/{revision_id}/review"),
    )


async def load_round_out(session: AsyncSession, round_id: int, login_id: str) -> RoundOut:
    """방금 쓴 차수 — 쓰기가 끝난 뒤 다시 읽어 판정(actions)까지 새로 낸다."""
    revision_id = await session.scalar(select(ReviewRound.revision_id).where(ReviewRound.id == round_id))
    context = await load_context(session, await load_revision(session, revision_id), login_id) if revision_id is not None else None
    members = context.find_round(round_id) if context is not None else None
    if context is None or members is None:  # 쓴 바로 뒤에 남이 초안을 버렸다
        raise_rule(404, "review_round_closed")
    return _build_round_out(members, context.access, await load_people(session, _list_round_logins([members])))


async def load_assigned_outs(session: AsyncSession, login_id: str) -> list[AssignedOut]:
    """나에게 열린 차수(홈 "검토 요청") — 안 끝낸 것 먼저, 마감이 가까운 차례. 검토자 연습의 차수는 뺀다."""
    query = (
        select(ReviewRoundReviewer.done_at, ReviewRound, Revision, Document)
        .join(ReviewRound, ReviewRound.id == ReviewRoundReviewer.round_id)
        .join(Revision, Revision.id == ReviewRound.revision_id)
        .join(Document, Document.id == Revision.document_id)
        .where(IS_REAL, ReviewRoundReviewer.login_id == login_id, ReviewRound.state == "open")
        .order_by(ReviewRoundReviewer.done_at.is_not(None), ReviewRound.due_on, ReviewRound.id)
    )
    rows = (await session.execute(query)).tuples().all()
    langs: dict[int, list[str]] = defaultdict(list)
    lang_query = (
        select(RevisionSource.revision_id, RevisionSource.lang)
        .where(RevisionSource.revision_id.in_([revision.id for _, _, revision, _ in rows]))
        .order_by(RevisionSource.lang)
    )
    for revision_id, lang in (await session.execute(lang_query)).tuples():
        langs[revision_id].append(lang)
    people = await load_people(session, [found.sent_by for _, found, _, _ in rows])
    return [
        AssignedOut(
            revision_id=revision.id,
            document=DocumentRefOut(id=document.id, doc_no=document.doc_no, title=document.title, kind=document.kind),
            seq=revision.seq,
            rev=revision.rev_label,
            langs=langs[revision.id],
            round=AssignedRoundOut(id=found.id, no=found.no, due_on=found.due_on, sent_at=as_kst(found.sent_at)),
            requested_by=people[found.sent_by],
            done_at=read_time(done_at),
        )
        for done_at, found, revision, document in rows
    ]


def _build_round_out(members: RoundMembers, access: ReviewAccess, people: People) -> RoundOut:
    row = members.round
    return RoundOut(
        id=row.id,
        no=row.no,
        state=row.state,
        due_on=row.due_on,
        message=row.message,
        reviewers=[
            ReviewerOut(person=people[item.login_id], requested_at=read_time(item.requested_at), done_at=read_time(item.done_at))
            for item in members.reviewers
        ],
        created_by=people[row.created_by],
        created_at=as_kst(row.created_at),
        sent_by=people[row.sent_by] if row.sent_by else None,
        sent_at=read_time(row.sent_at),
        closed_by=people[row.closed_by] if row.closed_by else None,
        closed_at=read_time(row.closed_at),
        closed_reason=row.closed_reason,
        actions=access.list_round_actions(members),
    )


def _list_round_logins(rounds: Iterable[RoundMembers]) -> list[str | None]:
    return [
        login_id
        for members in rounds
        for login_id in (members.round.created_by, members.round.sent_by, members.round.closed_by, *(item.login_id for item in members.reviewers))
    ]


async def load_people(session: AsyncSession, login_ids: Iterable[str | None]) -> People:
    """물은 사람 모두 — 직원 행이 없으면(HR 동기화 전에 들어온 사람) 로그인 id만. 연습 문서의 상대에게는 정해 둔 이름을 준다."""
    wanted = {login_id for login_id in login_ids if login_id}
    employees = await load_employees(session, wanted)
    people = {
        login_id: PersonOut(
            login_id=login_id, name=row.name, korean_name=row.korean_name, department=row.department, korean_dept=row.korean_dept
        )
        if (row := employees.get(login_id))
        else PersonOut(login_id=login_id)
        for login_id in wanted
    }
    if PRACTICE_PARTNER in wanted:
        people[PRACTICE_PARTNER] = PersonOut(login_id=PRACTICE_PARTNER, name=PRACTICE_PARTNER_NAME, korean_name=PRACTICE_PARTNER_KOREAN_NAME)
    return people


def read_time(value: datetime | None) -> datetime | None:
    return as_kst(value) if value is not None else None
