"""GET /api/admin/usage — 사용량 대시보드(시스템 관리자만). 계약은 docs/architecture/usage-api.md."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BeforeValidator
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.sysadmin import require_sysadmin
from app.text_input import StoredText
from app.usage.schemas import UsageOut
from app.usage.stats import read_usage

router = APIRouter(prefix="/api/admin", tags=["admin-usage"])

Days = Annotated[Literal[7, 30, 90], BeforeValidator(int)]  # 질의는 글로 온다 — Literal은 "30"을 30으로 읽지 않는다


@router.get("/usage", response_model=UsageOut)
async def get_usage(
    days: Days = 30,
    dept: Annotated[StoredText | None, Query(max_length=100)] = None,
    _: str = Depends(require_sysadmin),
    session: AsyncSession = Depends(get_session),
) -> UsageOut:
    """dept는 그 부서와 아래 부서 — 모르는 코드면 아무도 없는 부서로 본다. 수는 고리가 표에 쓴 것까지라 1분쯤 늦다."""
    return await read_usage(session, days=days, dept_code=dept or None)
