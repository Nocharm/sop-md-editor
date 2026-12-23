"""관리자 EQUIS API — 켜짐 · 설정 문제 · 마지막 성공과 실패 · 상태마다의 수, 그리고 지금 한 번 조회하는 시험. 전부 시스템 관리자만. 주소 · 표 이름은 싣지 않는다."""

import time

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.equis.rules import read_number
from app.equis.schemas import EquisAdminOut, EquisCountsOut, EquisFailureOut, EquisTestIn, EquisTestOut
from app.equis.service import find_newest_number, lookup_now, read_status
from app.errors import raise_rule
from app.settings import settings
from app.sysadmin import require_sysadmin

router = APIRouter(prefix="/api/admin/equis", tags=["admin-equis"], dependencies=[Depends(require_sysadmin)])


@router.get("", response_model=EquisAdminOut)
async def get_equis_admin(session: AsyncSession = Depends(get_session)) -> EquisAdminOut:
    status = await read_status(session)
    failure = status.last_failure
    return EquisAdminOut(
        is_enabled=settings.is_equis_configured(),
        missing=settings.list_missing_equis_settings(),
        problems=settings.list_equis_problems(),
        last_success_at=status.last_success_at,
        last_failure=None if failure is None else EquisFailureOut(at=failure.at, reason=failure.reason),
        counts=EquisCountsOut(**status.counts),
    )


@router.post("/test", response_model=EquisTestOut)
async def test_equis(body: EquisTestIn | None = None, session: AsyncSession = Depends(get_session)) -> EquisTestOut:
    """지금 한 번 조회한다 — 실패는 오류가 아니라 ok=false와 까닭으로(관리자가 까닭을 보려고 누른다). 결과는 여느 조회처럼 남아 위의 상태에도 보인다."""
    if not settings.is_equis_configured():
        raise_rule(503, "equis_not_configured")
    written = (body.number or "").strip() if body is not None else ""
    number = read_number(written) if written else await find_newest_number(session)
    if number is None and written:
        raise_rule(422, "equis_number_invalid")
    if number is None:
        raise_rule(422, "equis_no_number")
    await session.rollback()  # 웹훅을 기다리는 동안 DB 연결을 쥐지 않는다
    started = time.monotonic()
    lookup = await lookup_now(number, fresh=True)
    return EquisTestOut(ok=lookup.state != "unavailable", reason=lookup.failure, ms=round((time.monotonic() - started) * 1000), state=lookup.state)
