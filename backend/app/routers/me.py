"""GET /api/me — who is logged in (identity from the employees table, refreshed from HR once a KST day in keycloak mode) and what they chose in the settings; PATCH /api/me/preferences changes that (docs/architecture/me-api.md)."""
# 출처: sop-archivist backend/app/routers/me.py (2026-12-21 복사 후 수정 — 권한 · 접속 기록을 뺐다, 2026-12-22 HR 한 사람 맞추기, 2026-12-24 설정)

import logging
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.directory import get_active_employee
from app.equis.views import build_home_url
from app.hr.client import HrSourceError
from app.hr.service import sync_one
from app.preferences import Preferences, load_preferences, update_preferences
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
    korean_dept: str
    is_sysadmin: bool
    auth_mode: Literal["keycloak", "dev"]
    is_equis_on: bool  # EQUIS 조회가 켜졌나 — 꺼진 서버에서는 화면이 조회 단추를 내지 않는다
    equis_url: str | None  # EQUIS 첫 화면
    preferences: Preferences


@router.get("/api/me", response_model=MeOut)
async def get_me(
    login_id: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    # 로그인 때 그 사람만 HR에서 — keycloak + 자동 맞추기가 켜졌을 때만(dev 모드는 가짜 사용자라 HR에 묻지 않는다).
    # HR이 무엇으로 실패해도 로그인은 막지 않는다 — 저장된 행(없으면 빈 이름)으로 답하고 까닭만 남긴다
    if settings.resolved_auth_mode() == "keycloak" and settings.is_hr_auto_sync_on():
        try:
            await sync_one(session, login_id)
        except HrSourceError as exc:
            logger.warning("HR single sync failed: %s", exc.reason, extra={"reason": exc.reason})
        except Exception as exc:  # noqa: BLE001 -- 뜻밖의 오류도 로그인을 막지 않게. 예외 글에는 주소 · 행 값이 실릴 수 있어 클래스 이름만
            await session.rollback()  # 맞추기가 쓰다 깨진 트랜잭션을 버려야 아래에서 저장된 행을 읽는다
            logger.warning("HR single sync failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
    employee = await get_active_employee(session, login_id)
    return MeOut(
        login_id=login_id,
        name=employee.name if employee else "",
        korean_name=employee.korean_name if employee else "",
        department=employee.department if employee else "",
        korean_dept=employee.korean_dept if employee else "",
        is_sysadmin=is_sysadmin(login_id),
        auth_mode=settings.resolved_auth_mode(),
        is_equis_on=settings.is_equis_configured(),
        equis_url=build_home_url(),
        preferences=await load_preferences(session, login_id),
    )


@router.patch("/api/me/preferences", response_model=Preferences)
async def patch_preferences(
    changes: Preferences,
    login_id: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Preferences:
    """보낸 칸만 바꾸고 모두를 돌려준다."""
    return await update_preferences(session, login_id, changes.model_dump(exclude_unset=True))
