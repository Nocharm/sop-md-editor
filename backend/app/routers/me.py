"""GET /api/me — who is logged in (identity from the employees table, empty before the first sync)."""
# 출처: sop-archivist backend/app/routers/me.py (2026-12-21 복사 후 수정 — 권한 · 접속 기록 · HR을 뺐다)

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.directory import get_active_employee
from app.settings import settings
from app.sysadmin import is_sysadmin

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
    employee = await get_active_employee(session, login_id)
    return MeOut(
        login_id=login_id,
        name=employee.name if employee else "",
        korean_name=employee.korean_name if employee else "",
        department=employee.department if employee else "",
        is_sysadmin=is_sysadmin(login_id),
        auth_mode=settings.resolved_auth_mode(),
    )
