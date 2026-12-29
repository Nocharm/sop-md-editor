"""GET /api/admin/versions — 관리 화면의 버전 기록(설계 §15 S41, 계약 docs/architecture/versions-api.md). 시스템 관리자만."""

from datetime import date, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.sysadmin import require_sysadmin
from app.versions import ChangeKind, list_versions

router = APIRouter(prefix="/api/admin/versions", tags=["admin-versions"], dependencies=[Depends(require_sysadmin)])


class ChangeOut(BaseModel):
    kind: ChangeKind
    text: str
    text_ko: str


class VersionOut(BaseModel):
    version: str
    date: date
    title: str
    title_ko: str
    changes: list[ChangeOut]
    started_at: datetime | None
    shipped_with: str | None


class VersionsOut(BaseModel):
    current: str
    versions: list[VersionOut]


@router.get("", response_model=VersionsOut)
async def get_versions(session: AsyncSession = Depends(get_session)) -> VersionsOut:
    entries = await list_versions(session)
    versions = [
        VersionOut(
            version=entry.release.version,
            date=entry.release.date,
            title=entry.release.title,
            title_ko=entry.release.title_ko,
            changes=[ChangeOut(kind=change.kind, text=change.text, text_ko=change.text_ko) for change in entry.release.changes],
            started_at=entry.started_at,
            shipped_with=entry.shipped_with,
        )
        for entry in entries
    ]
    return VersionsOut(current=versions[0].version, versions=versions)
