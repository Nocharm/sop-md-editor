"""검토 API(D31~D41) — 꼴 · 거절 코드는 docs/architecture/review-api.md. 읽기는 로그인한 누구나(D10), 쓰기는 access 판정대로."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.ids import PathId
from app.review import rounds, views
from app.review.schemas import AssignedOut, CreateRoundIn, OverviewOut, RoundDoneIn, RoundOut, UpdateRoundIn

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
