"""GET /api/admin/overview — 관리 첫 화면의 칸마다 상태 한 줄(설계 S19). 사실은 칸마다의 관리 API가 낸 것을 그대로 모으고, 볼 것이 있는지(attention)와 그 까닭만 여기서 정한다. 시스템 관리자만."""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.ai.admin_router import get_ai_admin
from app.db import get_session
from app.equis.admin_router import get_equis_admin
from app.hr.orphans import list_orphan_departments
from app.hr.router import get_hr_sync_status
from app.mail.models import MailOutbox
from app.media.models import Icon
from app.models import Department, Employee
from app.routers.admin_jobs import list_backups
from app.settings import settings
from app.sysadmin import require_sysadmin
from app.templates.router import DocKindOut
from app.templates.service import list_kinds
from app.usage.stats import read_week

router = APIRouter(prefix="/api/admin", tags=["admin-overview"])

AreaState = Literal["ok", "attention", "off"]  # off — 이 서버에서 켜지 않은 것(설정이 없다)
MAIL_DAYS = 7
BACKUP_IS_OLD_AFTER = timedelta(hours=30)  # 하루 한 번 뜨는 것이라 하루 반나절이 지나면 한 번을 거른 것이다


class UsageAreaOut(BaseModel):
    state: AreaState = "ok"
    people: int  # 최근 7일에 쓴 사람
    change: int | None  # 그 앞 7일과의 차이 — 견줄 기록이 없으면 null
    daily: list[int]  # 최근 14일 동안 날마다 쓴 사람, 오래된 날부터


class IconsAreaOut(BaseModel):
    state: AreaState
    provisional: int
    official: int


class TemplatesAreaOut(BaseModel):
    state: AreaState = "ok"
    kinds: list[DocKindOut]


class BackupsAreaOut(BaseModel):
    state: AreaState
    reason: Literal["failed", "stale", "old"] | None  # stale — 백업 컨테이너가 멈췄다
    last_at: datetime | None
    last_size: int | None


class DirectoryAreaOut(BaseModel):
    state: AreaState
    reason: Literal["failed", "orphans"] | None
    employees: int
    departments: int
    orphans: int  # 부서 표에 없는 부서를 쓰는 문서 수
    last_success_at: datetime | None


class MailAreaOut(BaseModel):
    state: AreaState
    sent: int  # 최근 MAIL_DAYS일
    failed: int


class AiAreaOut(BaseModel):
    state: AreaState
    reason: Literal["settings", "failed"] | None
    calls: int  # 최근 30일
    last_ok_at: datetime | None


class EquisAreaOut(BaseModel):
    state: AreaState
    reason: Literal["settings", "failed"] | None
    found: int
    last_success_at: datetime | None


class AdminOverviewOut(BaseModel):
    at: datetime
    usage: UsageAreaOut
    icons: IconsAreaOut
    templates: TemplatesAreaOut
    backups: BackupsAreaOut
    directory: DirectoryAreaOut
    mail: MailAreaOut
    ai: AiAreaOut
    equis: EquisAreaOut


@router.get("/overview", response_model=AdminOverviewOut)
async def get_overview(login_id: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> AdminOverviewOut:
    return AdminOverviewOut(
        at=clock.now(),
        usage=await _read_usage(session),
        icons=await _read_icons(session),
        templates=TemplatesAreaOut(kinds=[DocKindOut(kind=kind, version=version) for kind, version in await list_kinds(session)]),
        backups=await _read_backups(session),
        directory=await _read_directory(session),
        mail=await _read_mail(session),
        ai=await _read_ai(login_id),
        equis=await _read_equis(session),
    )


async def _read_usage(session: AsyncSession) -> UsageAreaOut:
    week = await read_week(session)
    return UsageAreaOut(people=week.people, change=week.change, daily=week.daily)


async def _read_icons(session: AsyncSession) -> IconsAreaOut:
    counts = dict((await session.execute(select(Icon.status, func.count()).group_by(Icon.status))).tuples().all())
    provisional = counts.get("provisional", 0)
    return IconsAreaOut(state="attention" if provisional else "ok", provisional=provisional, official=counts.get("official", 0))


async def _read_backups(session: AsyncSession) -> BackupsAreaOut:
    found = await list_backups(session)
    last = found.files[0] if found.files else None
    reason = None
    if found.state == "stale":
        reason = "stale"
    elif found.failed is not None:
        reason = "failed"
    elif found.state == "ready" and (last is None or clock.now() - last.modified_at > BACKUP_IS_OLD_AFTER):
        reason = "old"
    state = "off" if found.state in ("off", "no_sidecar") else "attention" if reason else "ok"
    return BackupsAreaOut(state=state, reason=reason if state == "attention" else None, last_at=last.modified_at if last else None, last_size=last.size if last else None)


async def _read_directory(session: AsyncSession) -> DirectoryAreaOut:
    status = await get_hr_sync_status(session)
    employees = await session.scalar(select(func.count()).select_from(Employee).where(Employee.active.is_(True)))
    departments = await session.scalar(select(func.count()).select_from(Department))
    orphans = sum(len(orphan.documents) for orphan in await list_orphan_departments(session))
    reason = "failed" if status.last_failure is not None else "orphans" if orphans else None
    state = "attention" if reason else "ok" if status.configured else "off"
    return DirectoryAreaOut(state=state, reason=reason, employees=employees or 0, departments=departments or 0, orphans=orphans, last_success_at=status.last_success_at)


async def _read_mail(session: AsyncSession) -> MailAreaOut:
    query = select(MailOutbox.state, func.count()).where(MailOutbox.created_at >= clock.now() - timedelta(days=MAIL_DAYS)).group_by(MailOutbox.state)
    counts = dict((await session.execute(query)).tuples().all())
    failed = counts.get("failed", 0)
    state = "off" if not settings.is_mail_configured() else "attention" if failed else "ok"
    return MailAreaOut(state=state, sent=counts.get("sent", 0), failed=failed)


async def _read_ai(login_id: str) -> AiAreaOut:
    found = await get_ai_admin(login_id)
    oks = [model.last_ok_at for model in found.models if model.last_ok_at is not None]
    last_ok_at = max(oks, default=None)
    failures = [model.last_failed_at for model in found.models if model.last_failed_at is not None]
    is_failing = bool(failures) and (last_ok_at is None or max(failures) > last_ok_at)
    reason = "settings" if settings.ai_enabled and found.problems else "failed" if found.is_on and is_failing else None
    state = "attention" if reason else "ok" if found.is_on else "off"
    return AiAreaOut(state=state, reason=reason, calls=sum(use.calls for use in found.uses), last_ok_at=last_ok_at)


async def _read_equis(session: AsyncSession) -> EquisAreaOut:
    found = await get_equis_admin(session)
    reason = "settings" if found.problems else "failed" if found.is_enabled and found.last_failure is not None else None
    state = "attention" if reason else "ok" if found.is_enabled else "off"
    return EquisAreaOut(state=state, reason=reason, found=found.counts.found, last_success_at=found.last_success_at)
