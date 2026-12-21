"""템플릿 API — 종류 목록 · 활성 규칙(모든 로그인 사용자), 판 목록 · 새 판(관리자)."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.errors import raise_rule
from app.sysadmin import require_sysadmin
from app.templates.models import TemplateRuleSet
from app.templates.rules import RuleError
from app.templates.service import create_rule_set_version, get_active_rule_set, list_kinds, list_rule_sets

router = APIRouter(prefix="/api", tags=["templates"])

KIND_PATTERN = r"^[A-Z][A-Z0-9]{0,19}$"  # 관리자가 종류를 더하는 길 — 표 칸(20자)과 같다


class DocKindOut(BaseModel):
    kind: str
    version: int


class RuleSetOut(BaseModel):
    id: int
    kind: str
    version: int
    rules: dict[str, Any]
    skeleton: dict[str, str]
    created_by: str
    created_at: datetime


class RuleSetIn(BaseModel):
    rules: dict[str, Any]
    skeleton: dict[str, Any]


def _to_out(row: TemplateRuleSet) -> RuleSetOut:
    return RuleSetOut(
        id=row.id, kind=row.kind, version=row.version, rules=row.rules, skeleton=row.skeleton, created_by=row.created_by, created_at=row.created_at
    )


@router.get("/doc-kinds", response_model=list[DocKindOut])
async def get_doc_kinds(_: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> list[DocKindOut]:
    return [DocKindOut(kind=kind, version=version) for kind, version in await list_kinds(session)]


@router.get("/templates/{kind}", response_model=RuleSetOut)
async def get_template(
    kind: str = Path(pattern=KIND_PATTERN), _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RuleSetOut:
    row = await get_active_rule_set(session, kind)
    if row is None:
        raise_rule(404, "template_not_found", kind=kind)
    return _to_out(row)


@router.get("/admin/templates", response_model=list[RuleSetOut])
async def get_admin_templates(_: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> list[RuleSetOut]:
    return [_to_out(row) for row in await list_rule_sets(session)]


@router.post("/admin/templates/{kind}/versions", response_model=RuleSetOut, status_code=201)
async def create_template_version(
    body: RuleSetIn,
    kind: str = Path(pattern=KIND_PATTERN),
    actor: str = Depends(require_sysadmin),
    session: AsyncSession = Depends(get_session),
) -> RuleSetOut:
    try:
        row = await create_rule_set_version(session, kind=kind, rules=body.rules, skeleton=body.skeleton, actor=actor)
    except RuleError as error:
        raise_rule(422, "rules_invalid", path=error.path, message=error.message)
    return _to_out(row)
