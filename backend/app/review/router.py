"""검토 API(D31~D41) — 꼴 · 거절 코드는 docs/architecture/review-api.md. 읽기는 로그인한 누구나(D10), 쓰기는 access 판정대로."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.documents.models import Lang
from app.ids import PathId
from app.review import rounds, thread_views, threads, views
from app.review.schemas import (
    AcceptIn,
    AppliedOut,
    AssignedOut,
    CreateRoundIn,
    CreateThreadIn,
    DeletedMessageOut,
    OverviewOut,
    RejectIn,
    ReplyIn,
    ResolveIn,
    RoundDoneIn,
    RoundOut,
    ThreadOut,
    ThreadsOut,
    UnacceptIn,
    UpdateMessageIn,
    UpdateRoundIn,
)

router = APIRouter(prefix="/api", tags=["review"])


@router.get("/revisions/{revision_id}/review", response_model=OverviewOut)
async def get_review(
    revision_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> OverviewOut:
    return await views.load_overview_out(session, revision_id, login_id)


@router.get("/review/assigned", response_model=list[AssignedOut])
async def get_assigned(login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> list[AssignedOut]:
    return await views.load_assigned_outs(session, login_id)


@router.post("/revisions/{revision_id}/review/rounds", response_model=RoundOut, status_code=201)
async def create_round(
    revision_id: PathId, body: CreateRoundIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RoundOut:
    round_id = await rounds.create_round(
        session, revision_id=revision_id, actor=actor, reviewers=body.reviewers, due_on=body.due_on, message=body.message, send=body.send
    )
    return await views.load_round_out(session, round_id, actor)


@router.patch("/review/rounds/{round_id}", response_model=RoundOut)
async def update_round(
    round_id: PathId, body: UpdateRoundIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RoundOut:
    changes: rounds.RoundChanges = body.model_dump(exclude_unset=True)  # type: ignore[assignment]
    await rounds.update_round(session, round_id=round_id, actor=actor, changes=changes)
    return await views.load_round_out(session, round_id, actor)


@router.post("/review/rounds/{round_id}/send", response_model=RoundOut)
async def send_round(round_id: PathId, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> RoundOut:
    await rounds.send_round(session, round_id=round_id, actor=actor)
    return await views.load_round_out(session, round_id, actor)


@router.post("/review/rounds/{round_id}/close", response_model=RoundOut)
async def close_round(round_id: PathId, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> RoundOut:
    await rounds.close_round(session, round_id=round_id, actor=actor)
    return await views.load_round_out(session, round_id, actor)


@router.delete("/review/rounds/{round_id}", status_code=204, response_class=Response)
async def discard_round(round_id: PathId, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> None:
    await rounds.discard_round(session, round_id=round_id, actor=actor)


@router.post("/review/rounds/{round_id}/done", response_model=RoundOut)
async def set_round_done(
    round_id: PathId, body: RoundDoneIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RoundOut:
    await rounds.set_round_done(session, round_id=round_id, actor=actor, done=body.done)
    return await views.load_round_out(session, round_id, actor)


@router.get("/revisions/{revision_id}/review/threads", response_model=ThreadsOut)
async def get_threads(
    revision_id: PathId, lang: Lang | None = None, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ThreadsOut:
    """닻은 읽을 때마다 지금 저장된 원문에서 다시 찾는다 — 못 찾으면 낡음이다(D34)."""
    return await thread_views.load_threads_out(session, revision_id, login_id, lang)


@router.post("/revisions/{revision_id}/review/threads", response_model=ThreadOut, status_code=201)
async def create_thread(
    revision_id: PathId, body: CreateThreadIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ThreadOut:
    thread_id = await threads.create_thread(
        session,
        revision_id=revision_id,
        actor=actor,
        lang=body.lang,
        kind=body.kind,
        picked=threads.PickedText(**body.anchor.model_dump()) if body.anchor is not None else None,
        suggestion_text=body.suggestion_text,
        body=body.body,
    )
    return await thread_views.load_thread_out(session, thread_id, actor)


@router.post("/review/threads/{thread_id}/messages", response_model=ThreadOut, status_code=201)
async def add_reply(
    thread_id: PathId, body: ReplyIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ThreadOut:
    await threads.add_reply(session, thread_id=thread_id, actor=actor, body=body.body)
    return await thread_views.load_thread_out(session, thread_id, actor)


@router.patch("/review/messages/{message_id}", response_model=ThreadOut)
async def update_message(
    message_id: PathId, body: UpdateMessageIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ThreadOut:
    thread_id = await threads.update_message(session, message_id=message_id, actor=actor, body=body.body, suggestion_text=body.suggestion_text)
    return await thread_views.load_thread_out(session, thread_id, actor)


@router.delete("/review/messages/{message_id}", response_model=DeletedMessageOut)
async def delete_message(
    message_id: PathId, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> DeletedMessageOut:
    thread_id = await threads.delete_message(session, message_id=message_id, actor=actor)
    return DeletedMessageOut(thread=await thread_views.load_thread_out(session, thread_id, actor) if thread_id is not None else None)


@router.post("/review/threads/{thread_id}/accept", response_model=AppliedOut)
async def accept_suggestion(
    thread_id: PathId, body: AcceptIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> AppliedOut:
    change = await threads.accept_suggestion(
        session, thread_id=thread_id, actor=actor, base_version=body.version, suggestion_text=body.suggestion_text
    )
    return await thread_views.load_applied_out(session, thread_id, actor, change)


@router.post("/review/threads/{thread_id}/unaccept", response_model=AppliedOut)
async def unaccept_suggestion(
    thread_id: PathId, body: UnacceptIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> AppliedOut:
    change = await threads.unaccept_suggestion(session, thread_id=thread_id, actor=actor, base_version=body.version)
    return await thread_views.load_applied_out(session, thread_id, actor, change)


@router.post("/review/threads/{thread_id}/reject", response_model=ThreadOut)
async def reject_thread(
    thread_id: PathId, body: RejectIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ThreadOut:
    await threads.reject_thread(session, thread_id=thread_id, actor=actor, body=body.body)
    return await thread_views.load_thread_out(session, thread_id, actor)


@router.post("/review/threads/{thread_id}/resolve", response_model=ThreadOut)
async def resolve_thread(
    thread_id: PathId, body: ResolveIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ThreadOut:
    await threads.resolve_thread(session, thread_id=thread_id, actor=actor, applied=body.applied, body=body.body)
    return await thread_views.load_thread_out(session, thread_id, actor)


@router.post("/review/threads/{thread_id}/reopen", response_model=ThreadOut)
async def reopen_thread(thread_id: PathId, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> ThreadOut:
    await threads.reopen_thread(session, thread_id=thread_id, actor=actor)
    return await thread_views.load_thread_out(session, thread_id, actor)
