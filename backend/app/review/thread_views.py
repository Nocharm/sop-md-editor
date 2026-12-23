"""의견 응답 만들기 — 닻을 지금 저장된 원문에서 풀어 화면 자리(UTF-16)로 바꾸고, 글 · 사람 · 판정(actions)을 붙인다.
원문은 언어마다 한 번만 해석하고(스레드에서) 의견이 몇이든 그것으로 푼다. 글 · 원래 의견 · 사람도 질의 하나씩이다."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import as_kst
from app.dialect import to_utf16_edits
from app.documents.models import RevisionSource
from app.documents.schemas import TextEditOut
from app.documents.service import PRINT_LANGS, load_revision
from app.review.anchors import Anchor, AppliedSuggestion, ApplyFailure, ResolvedAnchor, build_suggestion_edits, can_revert, resolve_anchor
from app.review.blocks import ReviewSource, build_review_source
from app.review.context import ReviewContext, find_followed_ids, load_context, load_messages
from app.review.models import ReviewMessage, ReviewThread
from app.review.schemas import AppliedOut, MessageOut, ThreadAnchorOut, ThreadOriginOut, ThreadOut, ThreadsOut
from app.review.stored_anchors import read_anchor, read_applied
from app.review.threads import AppliedChange, is_too_long, load_thread
from app.review.views import People, load_people, read_time

_STATE_ORDER = {"general": 0, "ok": 1, "stale": 2}  # 문서 전체는 맨 앞, 낡은 것은 맨 뒤


@dataclass(frozen=True)
class _Query:
    """스레드로 넘길 것 — ORM 행은 만든 이벤트 루프에서만 읽는다."""

    anchor: Anchor
    suggestion: str | None  # 열린 제안만 — 서버가 넣을 수 있는지 본다
    applied: AppliedSuggestion | None  # 받은 제안만 — 받은 글이 그대로 있는지 본다


@dataclass(frozen=True)
class _Placed:
    anchor: ThreadAnchorOut
    apply_blocked: ApplyFailure | None
    is_revertable: bool


async def load_threads_out(session: AsyncSession, revision_id: int, login_id: str, lang: str | None) -> ThreadsOut:
    """원문 차례 — 언어(영어 → 한국어)마다 문서 전체 의견, 블록 줄과 글 자리 차례, 낡은 것."""
    context = await load_context(session, await load_revision(session, revision_id), login_id)
    langs = [found for found in PRINT_LANGS if found in context.authors and lang in (None, found)]
    query = select(ReviewThread).where(ReviewThread.revision_id == revision_id, ReviewThread.lang.in_(langs)).order_by(ReviewThread.id)
    threads = (await session.scalars(query.execution_options(populate_existing=True))).all()
    source_query = select(RevisionSource.lang, RevisionSource.version, RevisionSource.source).where(
        RevisionSource.revision_id == revision_id, RevisionSource.lang.in_(langs)
    )
    sources = {row.lang: row for row in await session.execute(source_query)}
    outs = await _build_thread_outs(session, context, threads, {name: row.source for name, row in sources.items()})
    return ThreadsOut(versions={name: sources[name].version for name in langs}, threads=sorted(outs, key=_get_document_order))


async def load_thread_out(session: AsyncSession, thread_id: int, login_id: str, *, review: ReviewSource | None = None) -> ThreadOut:
    """방금 쓴 의견 하나 — review는 이미 해석해 둔 지금 원문(받기)이 있을 때."""
    thread = await load_thread(session, thread_id)
    context = await load_context(session, await load_revision(session, thread.revision_id), login_id)
    source: str | ReviewSource | None = review
    if source is None:
        query = select(RevisionSource.source).where(RevisionSource.revision_id == thread.revision_id, RevisionSource.lang == thread.lang)
        source = (await session.execute(query)).scalar_one()
    [out] = await _build_thread_outs(session, context, [thread], {thread.lang: source})
    return out


async def load_applied_out(session: AsyncSession, thread_id: int, login_id: str, change: AppliedChange) -> AppliedOut:
    edits = to_utf16_edits(change.source, change.edits)
    return AppliedOut(
        thread=await load_thread_out(session, thread_id, login_id, review=change.review),
        version=change.version,
        edits=[TextEditOut(start=edit.start, end=edit.end, text=edit.text) for edit in edits],
        saved_at=change.saved_at,
    )


async def _build_thread_outs(
    session: AsyncSession, context: ReviewContext, threads: Sequence[ReviewThread], sources: Mapping[str, str | ReviewSource]
) -> list[ThreadOut]:
    placed: dict[int, _Placed] = {}
    for lang, source in sources.items():
        queries = {thread.id: _read_query(thread) for thread in threads if thread.lang == lang}
        if queries:
            placed.update(await run_in_threadpool(_place_threads, source, queries))
    messages = await load_messages(session, [thread.id for thread in threads])
    followed = await find_followed_ids(session, context.revision.id)
    origins = await _load_origins(session, threads)
    people = await load_people(session, _list_logins(threads, messages.values()))
    round_numbers = {members.round.id: members.round.no for members in context.rounds}
    return [
        _build_thread_out(
            context,
            thread,
            placed[thread.id],
            messages.get(thread.id, []),
            people,
            round_no=round_numbers.get(thread.round_id) if thread.round_id is not None else None,
            origin=origins.get(thread.origin_thread_id) if thread.origin_thread_id is not None else None,
            has_follow_up=thread.id in followed,
        )
        for thread in threads
    ]


def _build_thread_out(
    context: ReviewContext,
    thread: ReviewThread,
    placed: _Placed,
    messages: Sequence[ReviewMessage],
    people: People,
    *,
    round_no: int | None,
    origin: ReviewThread | None,
    has_follow_up: bool,
) -> ThreadOut:
    access = context.access
    return ThreadOut(
        id=thread.id,
        revision_id=thread.revision_id,
        lang=thread.lang,
        kind=thread.kind,
        state=thread.state,
        round_no=round_no,
        anchor=placed.anchor,
        quote=thread.quote,
        suggestion_text=thread.suggestion_text if thread.kind == "suggestion" else None,
        apply_blocked=placed.apply_blocked,
        is_applied=thread.is_applied,
        origin=_build_origin_out(thread, origin) if origin is not None else None,
        created_by=people[thread.created_by],
        created_at=as_kst(thread.created_at),
        closed_by=people[thread.closed_by] if thread.closed_by else None,
        closed_at=read_time(thread.closed_at),
        messages=[
            MessageOut(
                id=message.id,
                author=people[message.author],
                body=message.body,
                created_at=as_kst(message.created_at),
                edited_at=read_time(message.edited_at),
                actions=access.list_message_actions(thread, messages, message, has_follow_up=has_follow_up),
            )
            for message in messages
        ],
        actions=access.list_thread_actions(thread, is_applicable=placed.apply_blocked is None, is_revertable=placed.is_revertable),
    )


def _build_origin_out(follow_up: ReviewThread, origin: ReviewThread) -> ThreadOriginOut:
    """받은 제안이면 넣은 글까지(취소했으면 넣었던 글), "반영함"으로 닫은 의견이면 고른 글만 — 손으로 고친 글은 제안과 다를 수 있다."""
    suggestion = origin.suggestion_text if origin.state == "accepted" else None
    return ThreadOriginOut(
        thread_id=origin.id,
        lang=origin.lang,
        quote=origin.quote,
        suggestion_text=follow_up.suggestion_text if follow_up.is_undone else suggestion,
        is_undone=follow_up.is_undone,
    )


def _read_query(thread: ReviewThread) -> _Query:
    is_open_suggestion = thread.kind == "suggestion" and thread.state == "open"
    return _Query(read_anchor(thread), thread.suggestion_text if is_open_suggestion else None, read_applied(thread))


def _place_threads(source: str | ReviewSource, queries: Mapping[int, _Query]) -> dict[int, _Placed]:
    review = build_review_source(source) if isinstance(source, str) else source
    return {thread_id: _place_thread(review, query) for thread_id, query in queries.items()}


def _place_thread(review: ReviewSource, query: _Query) -> _Placed:
    resolved = resolve_anchor(review, query.anchor)
    blocked = _find_apply_failure(review, resolved, query.suggestion) if query.suggestion is not None else None
    is_revertable = query.applied is not None and can_revert(review, query.applied)
    if is_revertable and resolved.state == "stale":  # 글로 보이던 흐름도가 그림이 됐다 — 받은 글은 울타리에 그대로 있지만 그림의 글이 아니라, 흐름도 전체를 가리킨다
        resolved = resolve_anchor(review, Anchor(query.anchor.block_id))
    return _Placed(_build_anchor_out(review, query.anchor, resolved), blocked, is_revertable)


def _find_apply_failure(review: ReviewSource, resolved: ResolvedAnchor, suggestion: str) -> ApplyFailure | None:
    """받을 수 없는 까닭 — 넣어 보지는 않는다(의견마다 다시 해석하면 목록이 느리다). 드물게 받을 때 거절될 수 있다."""
    if resolved.state != "ok":
        return "stale"
    edits = build_suggestion_edits(resolved, suggestion)
    if edits is None:
        return "markup"
    length = len(review.parsed.source)
    return "too_long" if is_too_long(length, length + sum(len(edit.text) - (edit.end - edit.start) for edit in edits)) else None


def _build_anchor_out(review: ReviewSource, anchor: Anchor, resolved: ResolvedAnchor) -> ThreadAnchorOut:
    block = resolved.block
    text_start, text_end = map(block.utf16.to_utf16, resolved.text_range) if block is not None and resolved.text_range is not None else (None, None)
    source_from, source_to = map(review.utf16.to_utf16, resolved.source_range) if resolved.source_range is not None else (None, None)
    return ThreadAnchorOut(
        state=resolved.state,
        reason=resolved.reason,
        block_id=anchor.block_id,
        block_line=block.line if block is not None else None,
        text_start=text_start,
        text_end=text_end,
        source_from=source_from,
        source_to=source_to,
    )


async def _load_origins(session: AsyncSession, threads: Iterable[ReviewThread]) -> dict[int, ReviewThread]:
    """따라 고칠 것의 원래 의견 — 다른 언어의 것이라 목록에 없을 수 있다."""
    wanted = {thread.origin_thread_id for thread in threads if thread.origin_thread_id is not None}
    if not wanted:
        return {}
    return {origin.id: origin for origin in await session.scalars(select(ReviewThread).where(ReviewThread.id.in_(wanted)))}


def _list_logins(threads: Iterable[ReviewThread], messages: Iterable[Sequence[ReviewMessage]]) -> list[str | None]:
    return [
        *(login_id for thread in threads for login_id in (thread.created_by, thread.closed_by)),
        *(message.author for group in messages for message in group),
    ]


def _get_document_order(thread: ThreadOut) -> tuple[int, int, float, int, int]:
    anchor = thread.anchor
    line = anchor.block_line if anchor.block_line is not None else float("inf")  # 블록이 사라진 의견은 그 언어의 맨 끝
    return PRINT_LANGS.index(thread.lang), _STATE_ORDER[anchor.state], line, anchor.text_start or 0, thread.id
