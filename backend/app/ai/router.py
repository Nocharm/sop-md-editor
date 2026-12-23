"""AI API(6단계, 계약 docs/architecture/ai-api.md) — 상태 · 초안 만들기 · 초안 확인과 버리기 · 번역 확인과 "문제없음" · 점검 보고서의 도움. 읽기는 로그인한 누구나(D10), 쓰기는 access 판정대로."""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.drafts import create_drafts, settle_drafts
from app.ai.llm import AiBusy, AiDisconnected, AiOff, AiUnavailable
from app.ai.pair_checks import create_checks, set_dismissed
from app.ai.report_help import create_report_help
from app.ai.schemas import AiRunOut, AiStateOut, CheckIn, DismissedOut, DismissIn, DraftFailureOut, DraftIn, ReportHelpOut, SettledDraftsOut, SettleDraftsIn
from app.ai.views import build_state, load_answer, load_pair_view
from app.auth import get_current_user
from app.db import get_session
from app.documents.models import Lang
from app.documents.service import load_revision
from app.errors import raise_rule
from app.ids import PathId

router = APIRouter(prefix="/api", tags=["ai"])

CLIENT_CLOSED = 499  # 화면이 먼저 끊었다(nginx의 관례) — 받는 쪽이 없어 기록에만 남는다


@router.get("/ai/revisions/{revision_id}", response_model=AiStateOut)
async def get_ai_state(
    revision_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> AiStateOut:
    revision = await load_revision(session, revision_id)
    view = await load_pair_view(session, revision, login_id)
    return await run_in_threadpool(build_state, view)


@router.post("/ai/revisions/{revision_id}/draft", response_model=AiRunOut)
async def create_ai_drafts(revision_id: PathId, body: DraftIn, request: Request, login_id: str = Depends(get_current_user)) -> AiRunOut | Response:
    """한 묶음의 초안 — 세션을 의존성으로 받지 않는다(모델을 기다리는 동안 DB 연결을 잡지 않게)."""
    try:
        outcome = await create_drafts(
            revision_id=revision_id, lang=body.lang, block_ids=body.block_ids, run=body.run, actor=login_id, is_disconnected=request.is_disconnected
        )
    except AiOff:
        raise_rule(409, "ai_off")
    except AiBusy:
        raise_rule(503, "ai_busy")
    except AiUnavailable as exc:
        raise_rule(503, "ai_unavailable", reason=exc.reason)
    except AiDisconnected:
        return Response(status_code=CLIENT_CLOSED)
    rows, state = await load_answer(outcome.view, outcome.changed_rows)
    return AiRunOut(rows=rows, failed=[DraftFailureOut(block_id=block_id, reason=reason) for block_id, reason in outcome.failed.items()], state=state)


@router.post("/ai/revisions/{revision_id}/check", response_model=AiRunOut)
async def create_ai_checks(revision_id: PathId, body: CheckIn, request: Request, login_id: str = Depends(get_current_user)) -> AiRunOut | Response:
    """한 묶음의 번역 확인 — 세션을 의존성으로 받지 않는다(모델을 기다리는 동안 DB 연결을 잡지 않게). 원문은 읽기만 한다."""
    try:
        outcome = await create_checks(revision_id=revision_id, block_ids=body.block_ids, actor=login_id, is_disconnected=request.is_disconnected)
    except AiOff:
        raise_rule(409, "ai_off")
    except AiBusy:
        raise_rule(503, "ai_busy")
    except AiUnavailable as exc:
        raise_rule(503, "ai_unavailable", reason=exc.reason)
    except AiDisconnected:
        return Response(status_code=CLIENT_CLOSED)
    rows, state = await load_answer(outcome.view, outcome.rows)
    return AiRunOut(rows=rows, failed=[DraftFailureOut(block_id=block_id, reason=reason) for block_id, reason in outcome.failed.items()], state=state)


@router.post("/ai/revisions/{revision_id}/report", response_model=ReportHelpOut)
async def create_ai_report_help(revision_id: PathId, request: Request, login_id: str = Depends(get_current_user)) -> ReportHelpOut | Response:
    """점검 보고서의 요약 · 수정안 · 갈린 용어 — 제안만 하고 아무것도 쓰지 않는다."""
    try:
        return await create_report_help(revision_id=revision_id, actor=login_id, is_disconnected=request.is_disconnected)
    except AiOff:
        raise_rule(409, "ai_off")
    except AiBusy:
        raise_rule(503, "ai_busy")
    except AiUnavailable as exc:
        raise_rule(503, "ai_unavailable", reason=exc.reason)
    except AiDisconnected:
        return Response(status_code=CLIENT_CLOSED)


@router.patch("/ai/pair-checks/{check_id}", response_model=DismissedOut)
async def update_pair_check(check_id: PathId, body: DismissIn, login_id: str = Depends(get_current_user)) -> DismissedOut:
    """"문제없음"으로 닫기 · 되돌리기 — 모델을 부르지 않아 AI가 꺼져도 된다."""
    outcome = await set_dismissed(check_id=check_id, is_dismissed=body.dismissed, actor=login_id)
    rows, state = await load_answer(outcome.view, outcome.rows)
    return DismissedOut(rows=rows, state=state)


@router.post("/revisions/{revision_id}/sources/{lang}/drafts", response_model=SettledDraftsOut)
async def settle_ai_drafts(revision_id: PathId, lang: Lang, body: SettleDraftsIn, login_id: str = Depends(get_current_user)) -> SettledDraftsOut:
    """초안 확인 · 버리기 — 모델을 부르지 않아 AI가 꺼져도 된다."""
    outcome = await settle_drafts(
        revision_id=revision_id, lang=lang, action=body.action, picks={block.block_id: (block.hash, block.partner_hash) for block in body.blocks},
        actor=login_id,
    )
    rows, state = await load_answer(outcome.view, outcome.rows)
    return SettledDraftsOut(rows=rows, changed=list(outcome.changed), state=state)
