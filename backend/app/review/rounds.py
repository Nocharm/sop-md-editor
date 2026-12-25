"""검토 차수(D32) — 만들기(초안 또는 바로 보내기) · 고치기 · 보내기 · 닫기 · 버리기 · 검토 끝.
모두 판부터 잠그고(저장 · 얼림과 같은 차례) 그 아래에서 차수를 다시 읽어 판정한다. 할 수 있는지는 access 목록 하나로 보고, 거절 코드는 그 까닭이다."""

from collections.abc import Sequence
from datetime import date
from typing import NoReturn, TypedDict

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.directory import load_employees
from app.documents.practice import is_practice_revision
from app.documents.service import lock_revision, record_event
from app.errors import raise_rule
from app.review.access import RoundAction, RoundMembers
from app.review.context import ReviewContext, load_context
from app.review.models import ReviewRound, ReviewRoundReviewer
from app.review.notices import notify_due_changed, request_review_mail


class RoundChanges(TypedDict, total=False):
    """고칠 것만 — 없는 칸은 그대로 둔다. reviewers는 전체 목록이다."""

    reviewers: list[str]
    due_on: date | None
    message: str


async def create_round(
    session: AsyncSession, *, revision_id: int, actor: str, reviewers: Sequence[str], due_on: date | None, message: str, send: bool
) -> int:
    """새 차수 — send가 거짓이면 초안(검토자 · 마감일이 비어도 된다). 번호는 판마다 이어지고 버린 초안의 번호는 다시 쓴다."""
    context = await load_context(session, await lock_revision(session, revision_id), actor)
    if "open_round" not in context.access.list_review_actions():
        _refuse_new_round(context)
    if send:
        _check_ready(reviewers, due_on)
    await _check_reviewers(session, context, reviewers)
    row = ReviewRound(
        revision_id=revision_id,
        no=context.rounds[0].round.no + 1 if context.rounds else 1,
        state="draft",
        due_on=due_on,
        message=message,
        created_by=actor,
        created_at=now(),
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:  # FOR UPDATE가 없는 sqlite에서 동시에 연 쪽 — 부분 유일 색인이 막는다
        await session.rollback()
        raise_rule(409, "review_round_active")
    members = _add_reviewers(session, row, reviewers, actor)
    if send:
        await _open_round(session, row, members, actor)
    await session.commit()
    return row.id


async def update_round(session: AsyncSession, *, round_id: int, actor: str, changes: RoundChanges) -> None:
    """검토자 · 마감일 · 메일 글을 고친다. 그대로 두는 검토자와 마감일은 다시 따지지 않는다 — 마감이 지났거나 그 사이 떠난 사람이 있어도 다른 것을
    고칠 수 있게. 열린 차수는 검토자 · 마감일을 비울 수 없고, 더한 사람에게 요청 메일이 간다(뺀 사람의 의견은 남는다)."""
    context, members = await _lock_round(session, round_id, actor)
    _ensure_action(context, members, "edit")
    row = members.round
    due_on = changes.get("due_on", row.due_on)
    previous_due_on = row.due_on
    message = changes.get("message", row.message)
    wanted = changes.get("reviewers", [reviewer.login_id for reviewer in members.reviewers])
    added = [login_id for login_id in wanted if members.find_reviewer(login_id) is None]
    removed = [reviewer for reviewer in members.reviewers if reviewer.login_id not in wanted]
    if row.state == "open":
        _check_ready(wanted, due_on, previous_due_on=row.due_on)
    await _check_reviewers(session, context, added)
    is_changed = bool(added or removed) or due_on != row.due_on or message != row.message
    for reviewer in removed:
        await session.delete(reviewer)
    row.due_on, row.message = due_on, message
    new_members = _add_reviewers(session, row, added, actor)
    if row.state == "open" and is_changed:
        await session.flush()
        if new_members:
            await request_review_mail(session, row, new_members, actor=actor)
        if due_on != previous_due_on:
            await notify_due_changed(session, row, skip=added)
        await _record_round_event(session, row, actor, "edited")
    await session.commit()


async def send_round(session: AsyncSession, *, round_id: int, actor: str) -> None:
    """초안을 보낸다 — 넣어 둔 사이 떠났거나 이 판의 작성자가 된 사람이 있을 수 있어 검토자를 모두 다시 본다."""
    context, members = await _lock_round(session, round_id, actor)
    _ensure_action(context, members, "send")
    logins = [reviewer.login_id for reviewer in members.reviewers]
    _check_ready(logins, members.round.due_on)
    await _check_reviewers(session, context, logins)
    await _open_round(session, members.round, members.reviewers, actor)
    await session.commit()


async def close_round(session: AsyncSession, *, round_id: int, actor: str) -> None:
    context, members = await _lock_round(session, round_id, actor)
    _ensure_action(context, members, "close")
    row = members.round
    row.state, row.closed_by, row.closed_at, row.closed_reason = "closed", actor, now(), "closed"
    await _record_round_event(session, row, actor, "closed")
    await session.commit()


async def discard_round(session: AsyncSession, *, round_id: int, actor: str) -> None:
    """초안을 버린다 — 아무에게도 알리지 않은 것이라 행째 지우고 사건도 남기지 않는다."""
    context, members = await _lock_round(session, round_id, actor)
    _ensure_action(context, members, "discard")
    await session.delete(members.round)
    await session.commit()


async def set_round_done(session: AsyncSession, *, round_id: int, actor: str, done: bool) -> None:
    """검토자 자신의 "검토 끝" · 끝 취소. 이미 그 상태면 그대로 둔다(두 번 눌러도 처음 누른 때가 남는다)."""
    context, members = await _lock_round(session, round_id, actor)
    reviewer = members.find_reviewer(actor)
    if reviewer is None or not {"done", "undo_done"} & set(context.access.list_round_actions(members)):
        _refuse_round_action(context, members, "done")
    reviewer.done_at = (reviewer.done_at or now()) if done else None
    await session.commit()


async def _lock_round(session: AsyncSession, round_id: int, actor: str) -> tuple[ReviewContext, RoundMembers]:
    """차수의 판을 잠근 뒤 차수를 다시 찾는다 — 잠금을 기다리는 사이 남이 닫거나 버렸을 수 있다."""
    revision_id = await session.scalar(select(ReviewRound.revision_id).where(ReviewRound.id == round_id))
    if revision_id is not None:
        context = await load_context(session, await lock_revision(session, revision_id), actor)
        members = context.find_round(round_id)
        if members is not None and context.access.can_see_round(members.round):
            return context, members
    raise_rule(404, "review_round_closed")  # 없는 차수(버린 초안)와 볼 수 없는 초안 — 초안이 있다는 것도 알리지 않는다. 화면에는 닫힌 차수와 같은 말이면 된다


def _ensure_action(context: ReviewContext, members: RoundMembers, action: RoundAction) -> None:
    if action not in context.access.list_round_actions(members):
        _refuse_round_action(context, members, action)


def _refuse_round_action(context: ReviewContext, members: RoundMembers, action: RoundAction) -> NoReturn:
    """목록에 없는 까닭을 코드로 — 판 → 사람 → 차수 상태 차례."""
    if not context.access.is_draft:
        raise_rule(409, "revision_not_draft")
    if action == "done":
        if members.find_reviewer(context.access.login_id) is None:
            raise_rule(403, "review_not_participant")
    elif not context.access.is_manager:
        raise_rule(403, "not_allowed")
    if action in ("send", "discard"):
        raise_rule(409, "review_round_not_draft")
    raise_rule(409, "review_round_closed")


def _refuse_new_round(context: ReviewContext) -> NoReturn:
    if not context.access.is_draft:
        raise_rule(409, "revision_not_draft")
    if not context.access.is_manager:
        raise_rule(403, "not_allowed")
    raise_rule(409, "review_round_active")


def _check_ready(reviewers: Sequence[str], due_on: date | None, *, previous_due_on: date | None = None) -> None:
    """보낼 수 있는 차수인지 — 검토자가 있고 마감일이 오늘(KST)이나 그 뒤. 이미 보낸 마감일을 그대로 두면 지난 날이어도 된다."""
    if not reviewers:
        raise_rule(422, "review_no_reviewers")
    if due_on is None:
        raise_rule(422, "review_due_required")
    if due_on != previous_due_on and due_on < now().date():
        raise_rule(422, "review_due_past")


async def _check_reviewers(session: AsyncSession, context: ReviewContext, login_ids: Sequence[str]) -> None:
    """재직자이고 이 판의 작성자가 아니다. 연습 문서에는 아무도 더할 수 없다 — 연습이 동료의 할 일과 메일이 되지 않게."""
    if login_ids and await is_practice_revision(session, context.revision.id):
        raise_rule(409, "practice_only")
    employees = await load_employees(session, login_ids)
    for login_id in login_ids:
        employee = employees.get(login_id)
        if employee is None:
            raise_rule(422, "review_reviewer_invalid", login_id=login_id, reason="unknown")
        if not employee.active:
            raise_rule(422, "review_reviewer_invalid", login_id=login_id, reason="inactive")
        if login_id in context.authors.values():
            raise_rule(422, "review_reviewer_invalid", login_id=login_id, reason="author")


def _add_reviewers(session: AsyncSession, row: ReviewRound, login_ids: Sequence[str], actor: str) -> list[ReviewRoundReviewer]:
    members = [ReviewRoundReviewer(round_id=row.id, login_id=login_id, added_by=actor) for login_id in login_ids]
    session.add_all(members)
    return members


async def _open_round(session: AsyncSession, row: ReviewRound, reviewers: Sequence[ReviewRoundReviewer], actor: str) -> None:
    row.state, row.sent_by, row.sent_at = "open", actor, now()
    await session.flush()
    await request_review_mail(session, row, reviewers, actor=actor)
    await _record_round_event(session, row, actor, "sent")


async def _record_round_event(session: AsyncSession, row: ReviewRound, actor: str, action: str) -> None:
    """초안의 일은 남기지 않는다 — 판 기록은 누구나 읽는데 초안 차수는 여닫는 사람만 본다."""
    await record_event(session, row.revision_id, "review_round", actor, {"round_no": row.no, "action": action})
