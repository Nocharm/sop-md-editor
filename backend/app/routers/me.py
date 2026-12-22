"""GET /api/me — who is logged in (identity from the employees table, refreshed from HR once a KST day in keycloak mode)."""
# 출처: sop-archivist backend/app/routers/me.py (2026-12-21 복사 후 수정 — 권한 · 접속 기록을 뺐다, 2026-12-22 HR 한 사람 맞추기)

import logging
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.directory import get_active_employee
from app.hr.client import HrSourceError
from app.hr.service import sync_one
from app.settings import settings
from app.sysadmin import is_sysadmin

logger = logging.getLogger(__name__)

router = APIRouter(tags=["me"])


class MeOut(BaseModel):
    login_id: str
    # employees 행이 없으면(첫 로그인 · HR 동기화 전) 신원 칸은 빈 문자열이다
    name: str
    korean_name: str
    department: str
    is_sysadmin: bool
    auth_mode: Literal["keycloak", "dev"]


@router.get("/api/me", response_model=MeOut)
async def get_me(
    login_id: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    # 로그인 때 그 사람만 HR에서 — keycloak + 자동 맞추기가 켜졌을 때만(dev 모드는 가짜 사용자라 HR에 묻지 않는다).
    # HR이 실패해도 로그인은 막지 않는다 — 저장된 행(없으면 빈 이름)으로 답하고 까닭만 남긴다
    if settings.resolved_auth_mode() == "keycloak" and settings.is_hr_auto_sync_on():
        try:
            await sync_one(session, login_id)
        except HrSourceError as exc:
            logger.warning("HR single sync failed: %s", exc.reason, extra={"reason": exc.reason})
    employee = await get_active_employee(session, login_id)
    return MeOut(
        login_id=login_id,
        name=employee.name if employee else "",
        korean_name=employee.korean_name if employee else "",
        department=employee.department if employee else "",
        is_sysadmin=is_sysadmin(login_id),
        auth_mode=settings.resolved_auth_mode(),
    )
