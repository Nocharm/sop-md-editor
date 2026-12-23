"""의견(D33~D37) — 달기 · 답글 · 고치기 · 지우기 · 거절 · 닫기 · 다시 열기 · 고침 제안 받기와 취소 · 다른 언어의 따라 고칠 것.
모두 판부터 잠그고(저장 · 얼림과 같은 차례) 그 아래에서 의견을 다시 읽어 판정한다. 할 수 있는지는 access 목록 하나로 보고, 거절 코드는 그 까닭이다.
받기 · 받기 취소만 원문을 쓴다 — 저장과 같은 잠금 · 가드 · 쓰기(documents.service)를 그대로 지난다. 원문을 해석하는 일은 스레드에서 한다."""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from os.path import commonprefix
from typing import Literal, NoReturn

from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import TextEdit
from app.documents.models import Lang, Revision, RevisionSource
from app.documents.service import add_snapshot, check_writable, load_source, lock_revision, lock_source, record_event, write_source
from app.errors import raise_rule
from app.pairs.partner import load_partner_side
from app.review.access import MessageAction, ReviewAction, ThreadAction, is_opening_message
from app.review.anchors import (
    Anchor,
    AppliedSuggestion,
    ApplyFailure,
    CarriedAnchor,
    SourceChange,
    apply_suggestion,
    build_anchor,
    can_revert,
    capture_selection,
    carry_anchor,
    is_same_suggestion,
    restore_anchor,
    revert_suggestion,
)
from app.review.blocks import ReviewSource, build_review_source
from app.review.context import ReviewContext, find_followed_ids, load_context, load_messages
from app.review.models import NoticeKind, ReviewMessage, ReviewThread, ThreadState
from app.review.notices import record_notice
from app.templates.service import load_rules
from app.text_input import MAX_SOURCE_CHARS

ANCHOR_FIELDS = tuple(field.name for field in fields(Anchor))  # 닻의 모든 칸 — review_threads에 같은 이름의 칸이 있다
APPLIED_FIELDS = tuple(field.name for field in fields(AppliedSuggestion))  # review_threads.applied의 칸 — 그 옆에 "covered"(그 제안에 덮인 다른 의견)가 있다


@dataclass(frozen=True)
class PickedText:
    """화면이 고른 글 — start는 화면이 본 블록 글 안의 UTF-16 자리, 고른 글이 비면 블록 전체."""

    block_id: str
    quote: str
    prefix: str
    suffix: str
    start: int


@dataclass(frozen=True)
class AppliedChange:
    """받기 · 받기 취소로 쓴 원문."""

    source: str  # 고치기 전 — edits의 기준
    edits: Sequence[TextEdit]
    version: int
    saved_at: datetime
    review: ReviewSource  # 고친 뒤 — 응답이 다시 해석하지 않게


@dataclass(frozen=True)
class _CarryQuery:
    """바뀐 글로 옮길 닻 하나 — 스레드로 넘긴다."""

    anchor: Anchor
    deleted: str  # 받은 제안이 글을 지웠으면 그 지운 글
    covered_at: int | None  # 취소하는 제안에 덮였던 닻이면 그때 적어 둔 자리


async def create_thread(
    session: AsyncSession,
    *,
    revision_id: int,
    actor: str,
    lang: Lang,
    kind: Literal["comment", "suggestion"],
    picked: PickedText | None,
    suggestion_text: str | None,
    body: str,
) -> int:
    """새 의견 · 고침 제안. picked가 없으면 문서 전체 의견이다. 화면이 보낸 자리는 찾는 데만 쓰고, 닻은 지금 저장된 원문에서 새로 만든다."""
    context = await load_context(session, await lock_revision(session, revision_id), actor)
    _ensure_can_comment(context, "suggest" if kind == "suggestion" else "comment")
    source = await load_source(session, revision_id, lang)
    anchor = Anchor() if picked is None else await run_in_threadpool(_capture_anchor, source.source, picked)
    if anchor is None:
        raise_rule(422, "review_anchor_not_found")
    thread = _build_thread(context, lang=lang, kind=kind, anchor=anchor, actor=actor)
    thread.suggestion_text = suggestion_text
    session.add(thread)
    await session.flush()
    message = await _add_message(session, thread, actor, body)
    await _notify(session, context, thread, actor=actor, kinds=_list_new_comment_receivers(context, lang), message=message)
    await session.commit()
    return thread.id


async def add_reply(session: AsyncSession, *, thread_id: int, actor: str, body: str) -> None:
    """답글 — 거절했거나 닫은 의견이면 다시 연다(이의가 묻히지 않게). 받은 의견은 받은 채로 둔다."""
    context, thread = await _lock_thread(session, thread_id, actor)
    _ensure_action(context, thread, "reply")
    if thread.state in ("rejected", "resolved"):
        _mark_open(thread)
    message = await _add_message(session, thread, actor, body)
    await _notify(session, context, thread, actor=actor, kinds=await _list_followers(session, context, thread), message=message)
    await session.commit()


async def update_message(session: AsyncSession, *, message_id: int, actor: str, body: str, suggestion_text: str | None) -> int:
    """자기 글 고치기 — 제안의 본문이면 제안 글도. 그 의견의 id를 돌려준다."""
    thread, messages, message = await _lock_message(session, message_id, actor, "edit")
    is_suggestion = thread.kind == "suggestion" and is_opening_message(thread, messages, message)
    if not body and not is_suggestion:
        _refuse_body("body", "must not be blank")
    if suggestion_text is not None:
        if not is_suggestion:
            _refuse_body("suggestion_text", "only the first message of a suggestion carries one")
        if is_same_suggestion(thread.quote, suggestion_text):
            _refuse_body("suggestion_text", "must differ from the selected text")
    suggestion = thread.suggestion_text if suggestion_text is None else suggestion_text
    if (body, suggestion) != (message.body, thread.suggestion_text):  # 그대로 저장했으면 "고침"이라 적지 않는다
        message.body, message.edited_at, thread.suggestion_text = body, now(), suggestion
        await session.commit()
    return thread.id


async def delete_message(session: AsyncSession, *, message_id: int, actor: str) -> int | None:
    """자기 글 지우기 — 본문을 지우면 의견째 사라지고 None, 답글이면 그 의견의 id."""
    thread, messages, message = await _lock_message(session, message_id, actor, "delete")
    is_opening = is_opening_message(thread, messages, message)
    await session.delete(thread if is_opening else message)
    await session.commit()
    return None if is_opening else thread.id


async def reject_thread(session: AsyncSession, *, thread_id: int, actor: str, body: str) -> None:
    """제안 거절 — 까닭(body)이 있으면 답글로 함께 남긴다."""
    context, thread = await _lock_thread(session, thread_id, actor)
    _ensure_action(context, thread, "reject")
    await _close_thread(session, context, thread, "rejected", actor, body)
    await session.commit()


async def resolve_thread(session: AsyncSession, *, thread_id: int, actor: str, applied: bool, body: str) -> None:
    """닫기 — applied는 "반영함": 원문을 손으로 고쳤다는 뜻이라 다른 언어에 따라 고칠 것이 생긴다."""
    context, thread = await _lock_thread(session, thread_id, actor)
    _ensure_action(context, thread, "resolve")
    await _close_thread(session, context, thread, "resolved", actor, body)
    thread.is_applied = applied
    if applied:
        await _open_follow_up(session, context, thread, actor)
    await session.commit()


async def reopen_thread(session: AsyncSession, *, thread_id: int, actor: str) -> None:
    """다시 열기 — 받은 의견은 받은 글이 원문에서 사라졌을 때만(저장 기록으로 되돌렸거나 손으로 고쳤다). 그대로 있으면 받기 취소로 연다."""
    context, thread = await _lock_thread(session, thread_id, actor)
    applied, is_revertable = read_applied(thread), False
    if applied is not None:
        source = await load_source(session, thread.revision_id, thread.lang)
        is_revertable = await run_in_threadpool(_can_revert, source.source, applied)
    _ensure_action(context, thread, "reopen", is_revertable=is_revertable)
    _mark_open(thread)
    if applied is not None:
        await _undo_follow_ups(session, context, thread, actor)
    await _notify(session, context, thread, actor=actor, kinds={thread.created_by: "reopened"})
    await session.commit()


async def accept_suggestion(session: AsyncSession, *, thread_id: int, actor: str, base_version: int, suggestion_text: str) -> AppliedChange:
    """제안 받기(D35) — 저장과 같은 잠금 · 가드를 지난 뒤, 지금 원문에서 고른 글을 다시 찾아 제안 글로 바꾼다. 바꾸기 전 글은 review 기록으로 남는다.
    suggestion_text는 작성자가 화면에서 본 제안 글 — 검토자는 답을 받기 전까지 제안을 고칠 수 있어, 본 것과 다르면 넣지 않고 다시 읽게 한다."""
    context, revision, source, thread = await _lock_for_writing(session, thread_id, actor, base_version)
    _ensure_action(context, thread, "accept")
    if thread.suggestion_text != suggestion_text:
        raise_rule(409, "review_suggestion_changed")
    before, change = await run_in_threadpool(_try_accept, source.source, read_anchor(thread), suggestion_text)
    if isinstance(change, str):
        raise_rule(409, "review_cannot_apply", reason=change)
    if change.applied is None:
        raise RuntimeError(f"accepted change of review thread {thread.id} has no applied record")
    result = await _write_change(session, revision, source, actor, before, change)
    covered = await _carry_anchors(session, thread, before, change, covered={})
    _mark_closed(thread, "accepted", actor)
    thread.applied = {**asdict(change.applied), "covered": covered}
    await _open_follow_up(session, context, thread, actor)
    await record_event(session, revision.id, "review_accept", actor, {"thread_id": thread.id, "lang": thread.lang, "version": result.version})
    await _notify(session, context, thread, actor=actor, kinds={thread.created_by: "accepted"})
    await session.commit()
    return result


async def unaccept_suggestion(session: AsyncSession, *, thread_id: int, actor: str, base_version: int) -> AppliedChange:
    """받기 취소 — 넣은 글이 그 자리에 그대로일 때만 바꾸기 전 원문으로 되돌리고 의견을 다시 연다."""
    context, revision, source, thread = await _lock_for_writing(session, thread_id, actor, base_version)
    _ensure_action(context, thread, "unaccept")
    applied = read_applied(thread)
    if thread.applied is None or applied is None:
        raise RuntimeError(f"accepted review thread {thread.id} has no applied record")
    before, change = await run_in_threadpool(_try_revert, source.source, applied)
    if change is None:
        raise_rule(409, "review_unaccept_changed")
    result = await _write_change(session, revision, source, actor, before, change)
    await _carry_anchors(session, thread, before, change, covered=thread.applied["covered"])
    _mark_open(thread)
    # 되돌린 글에서 닻을 새로 만든다 — 받아 둔 사이 옆 글이 바뀌었으면 처음 닻의 문맥으로는 못 찾을 수 있다
    start = change.target[0] + applied.replaced.index(thread.quote)  # 지운 제안이면 고른 글 옆의 빈칸도 함께 지웠다
    _write_anchor(thread, build_anchor(change.block, start, start + len(thread.quote)))
    await _undo_follow_ups(session, context, thread, actor, can_drop=True)
    await record_event(session, revision.id, "review_unaccept", actor, {"thread_id": thread.id, "lang": thread.lang, "version": result.version})
    await _notify(session, context, thread, actor=actor, kinds={thread.created_by: "reopened"})
    await session.commit()
    return result


async def load_thread(session: AsyncSession, thread_id: int) -> ReviewThread:
    """의견의 지금 상태 — 쓰기는 판을 잠근 뒤에 부른다. 잠금을 기다리는 사이 남이 닫거나 지웠을 수 있다."""
    thread = await session.get(ReviewThread, thread_id, populate_existing=True)
    if thread is None:
        _refuse_missing_thread()
    return thread


def read_anchor(thread: ReviewThread) -> Anchor:
    """지금 원문에서 찾을 닻 — 받은 제안이면 넣은 글의 것."""
    applied = read_applied(thread)
    return applied.anchor if applied is not None else Anchor(**{name: getattr(thread, name) for name in ANCHOR_FIELDS})


def read_applied(thread: ReviewThread) -> AppliedSuggestion | None:
    stored = thread.applied
    if stored is None:
        return None
    kept = {name: stored[name] for name in APPLIED_FIELDS if name in stored}  # 나중에 더한 칸은 앞서 받은 의견에 없다 — 기본값으로
    return AppliedSuggestion(**{**kept, "anchor": Anchor(**stored["anchor"])})


def is_too_long(before: int, after: int) -> bool:
    """고친 원문이 글자 수 한도를 넘는지 — 저장과 같은 한도라 넘겨 넣으면 그 뒤로는 작성자가 저장하지 못한다. 줄이는 고침은 언제나 된다."""
    return after > MAX_SOURCE_CHARS and after > before


def _write_anchor(thread: ReviewThread, anchor: Anchor) -> None:
    for name in ANCHOR_FIELDS:
        setattr(thread, name, getattr(anchor, name))


def _capture_anchor(source: str, picked: PickedText) -> Anchor | None:
    block = build_review_source(source).get_block(picked.block_id)
    if block is None:
        return None
    if not picked.quote:
        return Anchor(block.id)
    try:
        start = block.utf16.from_utf16(picked.start)
    except ValueError:  # 화면이 본 글보다 지금 글이 짧다 — 똑같은 글이 여럿이면 어느 것이었는지 알 수 없으니 다시 고르게 한다
        return None
    return capture_selection(block, Anchor(block.id, picked.quote, picked.prefix, picked.suffix, start))


def _build_thread(context: ReviewContext, *, lang: str, kind: str, anchor: Anchor, actor: str) -> ReviewThread:
    active = context.access.active
    thread = ReviewThread(revision_id=context.revision.id, lang=lang, kind=kind, state="open", created_by=actor, created_at=now())
    thread.round_id = active.round.id if active is not None and active.round.state == "open" else None
    _write_anchor(thread, anchor)
    return thread


async def _add_message(session: AsyncSession, thread: ReviewThread, actor: str, body: str) -> ReviewMessage:
    message = ReviewMessage(thread_id=thread.id, author=actor, body=body, created_at=now())
    session.add(message)
    await session.flush()
    return message


async def _close_thread(
    session: AsyncSession, context: ReviewContext, thread: ReviewThread, state: Literal["rejected", "resolved"], actor: str, body: str
) -> None:
    """까닭을 답글로 먼저 남기고 닫는다 — 의견을 단 사람에게는 닫았다는 알림 하나로, 다른 참여자에게는 답글로."""
    kinds: dict[str, NoticeKind] = {}
    message = None
    if body:
        message = await _add_message(session, thread, actor, body)
        kinds = await _list_followers(session, context, thread)
    _mark_closed(thread, state, actor)
    await _notify(session, context, thread, actor=actor, kinds={**kinds, thread.created_by: state}, message=message)


def _mark_closed(thread: ReviewThread, state: ThreadState, actor: str) -> None:
    thread.state, thread.closed_by, thread.closed_at = state, actor, now()


def _mark_open(thread: ReviewThread) -> None:
    thread.state, thread.closed_by, thread.closed_at = "open", None, None
    thread.is_applied, thread.applied = False, None


async def _open_follow_up(session: AsyncSession, context: ReviewContext, thread: ReviewThread, actor: str) -> None:
    """다른 언어에 따라 고칠 것(D37) — 받았거나 "반영함"으로 닫았을 때. 닫았다 다시 연 의견이면 전에 연 것이 남아 있을 수 있다: 그것이 이 고침의 할 일이고
    새로 만들지 않는다(되돌릴 일이었으면 따라 고칠 일로 바꾼다). 따라 고칠 것이 또 따라 고칠 것을 만들지는 않는다."""
    if thread.kind == "follow_up":
        return
    waiting = [pair for pair in await _load_follow_ups(session, thread) if pair.state == "open"]
    for pair in waiting:
        if pair.is_undone:
            await _turn_follow_up(session, context, pair, actor, undone_text=None)
    if not waiting:
        await _add_follow_up(session, context, thread, actor, is_undone=False)


async def _undo_follow_ups(session: AsyncSession, context: ReviewContext, thread: ReviewThread, actor: str, *, can_drop: bool = False) -> None:
    """받은 고침이 없던 일이 됐다 — 열린 짝은 되돌릴 일로 바꾸고, 그쪽이 이미 따라 고쳤으면 되돌릴 일을 새로 연다. can_drop(받기 취소)이면 아무도 글을 달지
    않은 짝은 지운다."""
    pairs = await _load_follow_ups(session, thread)
    messages = await load_messages(session, [pair.id for pair in pairs])
    waiting = [pair for pair in pairs if pair.state == "open"]
    dropped = [pair for pair in waiting if can_drop and pair.id not in messages]
    for pair in waiting:
        if pair in dropped:
            await session.delete(pair)
        else:
            await _turn_follow_up(session, context, pair, actor, undone_text=thread.suggestion_text)
    followed = next((pair for pair in reversed(pairs) if pair.is_applied), None)  # 그쪽 원문이 마지막으로 따라온 것 — 고침이거나, 되돌림이거나
    if len(dropped) == len(waiting) and followed is not None and not followed.is_undone:
        await _add_follow_up(session, context, thread, actor, is_undone=True)


async def _turn_follow_up(session: AsyncSession, context: ReviewContext, pair: ReviewThread, actor: str, *, undone_text: str | None) -> None:
    """열린 짝의 뜻을 바꾼다 — undone_text(받았다가 취소한 제안 글)가 있으면 되돌릴 일, 없으면 다시 따라 고칠 일. 그쪽 작성자에게 새 할 일처럼 알린다."""
    pair.is_undone, pair.suggestion_text = undone_text is not None, undone_text
    await _notify(session, context, pair, actor=actor, kinds={context.authors[pair.lang]: "follow_up"})


async def _load_follow_ups(session: AsyncSession, thread: ReviewThread) -> Sequence[ReviewThread]:
    query = select(ReviewThread).where(ReviewThread.origin_thread_id == thread.id).order_by(ReviewThread.id)
    return (await session.scalars(query.execution_options(populate_existing=True))).all()


async def _add_follow_up(session: AsyncSession, context: ReviewContext, thread: ReviewThread, actor: str, *, is_undone: bool) -> None:
    """같은 표지의 블록 전체에, 그 블록이 없으면 문서 전체에. 글은 화면이 원래 의견으로 짓는다 — 되돌릴 일이면 취소한 제안 글을 함께 남긴다(다시 열린 제안은
    검토자가 고칠 수 있다)."""
    rules = await load_rules(session, context.revision.rule_set_id)
    partner = await load_partner_side(session, context.revision.id, thread.lang, steps=rules.numbering_steps)  # 미리보기의 짝 검사가 이미 해석해 둔 것을 쓴다
    if partner is None:
        return
    has_block = thread.block_id is not None and any(block.id == thread.block_id for block in partner.parsed.blocks)
    follow_up = _build_thread(context, lang=partner.lang, kind="follow_up", anchor=Anchor(thread.block_id if has_block else None), actor=actor)
    follow_up.origin_thread_id, follow_up.is_undone = thread.id, is_undone
    follow_up.suggestion_text = thread.suggestion_text if is_undone else None
    session.add(follow_up)
    await session.flush()
    await _notify(session, context, follow_up, actor=actor, kinds={context.authors[partner.lang]: "follow_up"})


async def _carry_anchors(
    session: AsyncSession, thread: ReviewThread, before: ReviewSource, change: SourceChange, *, covered: Mapping[str, int]
) -> dict[str, int]:
    """같은 블록에 달린 다른 의견의 닻을 바뀐 글로 옮긴다 — 한 문단의 제안 여럿을 하나씩 받는 동안 나머지가 낡지 않게. 이 고침에 덮인 의견을 {의견 id: 자리}로
    돌려주고, 받기를 취소할 때 그것을 covered로 받아 제자리로 되돌린다."""
    query = select(ReviewThread).where(
        ReviewThread.revision_id == thread.revision_id,
        ReviewThread.lang == thread.lang,
        ReviewThread.block_id == thread.block_id,
        ReviewThread.id != thread.id,
    )
    others = [other for other in await session.scalars(query.execution_options(populate_existing=True)) if other.quote]  # 블록 전체 의견은 옮길 자리가 없다
    queries = [_read_carry_query(other, covered.get(str(other.id))) for other in others]
    found: dict[str, int] = {}
    for other, carried in zip(others, await run_in_threadpool(_carry_all, before, change, queries), strict=True):
        if carried.covered_at is not None:
            found[str(other.id)] = carried.covered_at
        if other.applied is None:
            _write_anchor(other, carried.anchor)
        else:
            other.applied = {**other.applied, "anchor": asdict(carried.anchor)}
    return found


def _read_carry_query(thread: ReviewThread, covered_at: int | None) -> _CarryQuery:
    applied = read_applied(thread)
    return _CarryQuery(read_anchor(thread), applied.replaced if applied is not None else "", covered_at)


async def _write_change(
    session: AsyncSession, revision: Revision, source: RevisionSource, actor: str, before: ReviewSource, change: SourceChange
) -> AppliedChange:
    """바꾸기 전 글을 review 기록으로 남기고 저장 차례를 지난다. 화면은 보낸 version의 글에 edits를 얹어 새 저장 글을 얻는다."""
    at = now()
    old, new = before.parsed.source, change.review.parsed.source
    if is_too_long(len(old), len(new)):
        raise_rule(409, "review_cannot_apply", reason="too_long")
    add_snapshot(session, source, reason="review", actor=actor, at=at)
    result = await write_source(session, revision=revision, source=source, actor=actor, text=new, base_version=source.version, at=at)
    if result.source == new:
        return AppliedChange(old, change.edits, result.version, at, change.review)
    # 표지가 없던 블록에 저장이 표지를 달았다(늘 저장을 거친 원문이면 없는 일) — 두 글의 다른 데를 한 덩이로 낸다
    review = await run_in_threadpool(build_review_source, result.source)
    return AppliedChange(old, [_build_single_edit(old, result.source)], result.version, at, review)


def _build_single_edit(old: str, new: str) -> TextEdit:
    head = len(commonprefix([old, new]))
    tail = len(commonprefix([old[head:][::-1], new[head:][::-1]]))
    return TextEdit(head, len(old) - tail, new[head : len(new) - tail])


def _carry_all(before: ReviewSource, change: SourceChange, queries: Sequence[_CarryQuery]) -> list[CarriedAnchor]:
    return [
        carry_anchor(before, change, query.anchor, deleted=query.deleted)
        if query.covered_at is None
        else CarriedAnchor(restore_anchor(change, query.anchor, query.covered_at, deleted=query.deleted))
        for query in queries
    ]


def _try_accept(source: str, anchor: Anchor, suggestion: str) -> tuple[ReviewSource, SourceChange | ApplyFailure]:
    review = build_review_source(source)
    return review, apply_suggestion(review, anchor, suggestion)


def _try_revert(source: str, applied: AppliedSuggestion) -> tuple[ReviewSource, SourceChange | None]:
    review = build_review_source(source)
    return review, revert_suggestion(review, applied)


def _can_revert(source: str, applied: AppliedSuggestion) -> bool:
    return can_revert(build_review_source(source), applied)


async def _notify(
    session: AsyncSession,
    context: ReviewContext,
    thread: ReviewThread,
    *,
    actor: str,
    kinds: Mapping[str, NoticeKind],
    message: ReviewMessage | None = None,
) -> None:
    """알림은 지금 참여자에게만 — 의견을 남긴 뒤 차수에서 빠진 사람은 그 의견의 뒷일을 더 듣지 않는다."""
    present = {login_id: kind for login_id, kind in kinds.items() if context.is_participant(login_id)}
    await record_notice(session, thread, actor=actor, kinds=present, message=message)


def _list_new_comment_receivers(context: ReviewContext, lang: str) -> dict[str, NoticeKind]:
    """검토자의 의견은 그 언어 원문의 작성자에게, 작성자의 의견은 그 차수의 검토자들에게도 — 다른 언어의 작성자가 단 의견은 둘 다에게 간다."""
    kinds: dict[str, NoticeKind] = {context.authors[lang]: "new"}
    active = context.access.active
    if context.access.is_author and active is not None:
        kinds.update({reviewer.login_id: "new" for reviewer in active.reviewers})
    return kinds


async def _list_followers(session: AsyncSession, context: ReviewContext, thread: ReviewThread) -> dict[str, NoticeKind]:
    """답글을 받을 사람 — 의견을 단 사람 · 글을 쓴 사람들 · 그 언어의 작성자."""
    writers = await session.scalars(select(ReviewMessage.author).where(ReviewMessage.thread_id == thread.id).distinct())
    return dict.fromkeys((thread.created_by, *writers, context.authors[thread.lang]), "reply")


async def _lock_thread(session: AsyncSession, thread_id: int, actor: str) -> tuple[ReviewContext, ReviewThread]:
    revision_id = await session.scalar(select(ReviewThread.revision_id).where(ReviewThread.id == thread_id))
    if revision_id is None:
        _refuse_missing_thread()
    context = await load_context(session, await lock_revision(session, revision_id), actor)
    return context, await load_thread(session, thread_id)


async def _lock_for_writing(
    session: AsyncSession, thread_id: int, actor: str, base_version: int
) -> tuple[ReviewContext, Revision, RevisionSource, ReviewThread]:
    """원문을 쓰는 일 — 저장과 같은 잠금(판 → 원문)과 가드(draft · 작성자 · version)를 지난다."""
    found = (await session.execute(select(ReviewThread.revision_id, ReviewThread.lang).where(ReviewThread.id == thread_id))).one_or_none()
    if found is None:
        _refuse_missing_thread()
    revision, source = await lock_source(session, found.revision_id, found.lang)
    check_writable(revision, source, actor, base_version)
    return await load_context(session, revision, actor), revision, source, await load_thread(session, thread_id)


async def _lock_message(
    session: AsyncSession, message_id: int, actor: str, action: MessageAction
) -> tuple[ReviewThread, list[ReviewMessage], ReviewMessage]:
    """자기 글을 고치거나 지울 수 있는지까지 본다 — 그 의견의 글 모두와 함께 돌려준다."""
    thread_id = await session.scalar(select(ReviewMessage.thread_id).where(ReviewMessage.id == message_id))
    if thread_id is None:
        raise_rule(404, "review_message_locked")
    context, thread = await _lock_thread(session, thread_id, actor)
    messages = (await load_messages(session, [thread_id])).get(thread_id, [])
    message = next((item for item in messages if item.id == message_id), None)
    if message is None:
        raise_rule(404, "review_message_locked")
    has_follow_up = thread_id in await find_followed_ids(session, thread.revision_id)
    if action not in context.access.list_message_actions(thread, messages, message, has_follow_up=has_follow_up):
        if not context.access.is_draft:
            raise_rule(409, "revision_not_draft")
        if not context.access.is_participant:
            raise_rule(403, "review_not_participant")
        raise_rule(409, "review_message_locked")
    return thread, messages, message


def _ensure_can_comment(context: ReviewContext, action: ReviewAction) -> None:
    """새 의견 · 고침 제안 — 판이 초안이고 차수가 열려 있을 때 그 차수의 검토자와 작성자(의견만)."""
    access = context.access
    if action in access.list_review_actions():
        return
    if not access.is_draft:
        raise_rule(409, "revision_not_draft")
    if access.active is None or access.active.round.state != "open":
        raise_rule(409, "review_round_closed")
    raise_rule(403, "review_not_participant")


def _ensure_action(context: ReviewContext, thread: ReviewThread, action: ThreadAction, *, is_revertable: bool = True) -> None:
    """목록에 없으면 그 까닭을 코드로 — 판 → 사람 → 의견의 종류 · 상태 차례."""
    access = context.access
    if action in access.list_thread_actions(thread, is_revertable=is_revertable):
        return
    if not access.is_draft:
        raise_rule(409, "revision_not_draft")
    if action == "reply":
        raise_rule(403, "review_not_participant")
    if not access.is_manager or (action in ("accept", "reject") and thread.kind != "suggestion"):
        raise_rule(403, "not_allowed")
    raise_rule(409, "review_thread_closed")


def _refuse_missing_thread() -> NoReturn:
    raise_rule(404, "review_thread_closed")  # 그사이 지운 의견 — 화면에는 이미 처리된 의견과 같은 말이면 된다


def _refuse_body(field: str, message: str) -> NoReturn:
    """행을 봐야 아는 본문의 잘못 — 스키마가 거른 것과 같은 꼴(요청 검증 422)로 낸다."""
    raise RequestValidationError([{"type": "value_error", "loc": ("body", field), "msg": message}])
