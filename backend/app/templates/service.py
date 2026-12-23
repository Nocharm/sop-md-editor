"""템플릿 규칙 묶음 저장 · 읽기 — 판은 쌓기만 하고 고치지 않는다(활성 = 가장 큰 version)."""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import raise_rule
from app.templates.models import TemplateRuleSet
from app.templates.rules import RuleError, RuleSet, parse_rules, parse_skeleton

DEFAULTS_DIR = Path(__file__).resolve().parent / "defaults"


async def get_active_rule_set(session: AsyncSession, kind: str) -> TemplateRuleSet | None:
    query = select(TemplateRuleSet).where(TemplateRuleSet.kind == kind).order_by(TemplateRuleSet.version.desc()).limit(1)
    return (await session.execute(query)).scalar_one_or_none()


async def get_rule_set(session: AsyncSession, rule_set_id: int) -> TemplateRuleSet:
    found = await session.get(TemplateRuleSet, rule_set_id)
    if found is None:
        raise_rule(404, "template_not_found")
    return found


async def load_rules(session: AsyncSession, rule_set_id: int) -> RuleSet:
    """판이 쥔 규칙 묶음(revision.rule_set_id) — 옛 판은 옛 규칙이다. 그 판의 글을 그리거나 견주는 곳은 번호 세는 법(numbering_steps)을 여기서 얻는다."""
    return parse_rules((await get_rule_set(session, rule_set_id)).rules)


async def list_kinds(session: AsyncSession) -> list[tuple[str, int]]:
    query = select(TemplateRuleSet.kind, func.max(TemplateRuleSet.version)).group_by(TemplateRuleSet.kind).order_by(TemplateRuleSet.kind)
    return [(kind, version) for kind, version in (await session.execute(query)).all()]


async def list_rule_sets(session: AsyncSession) -> list[TemplateRuleSet]:
    query = select(TemplateRuleSet).order_by(TemplateRuleSet.kind, TemplateRuleSet.version.desc())
    return list((await session.execute(query)).scalars())


async def create_rule_set_version(
    session: AsyncSession, *, kind: str, rules: dict[str, Any], skeleton: dict[str, Any], actor: str
) -> TemplateRuleSet:
    """다음 판을 더한다(행이 없는 종류면 v1). 규칙이 틀리면 RuleError — 저장 전에 읽어 본다."""
    if parse_rules(rules).kind != kind:
        raise RuleError("kind", "must match the kind in the URL")
    clean_skeleton = parse_skeleton(skeleton)
    latest = (await session.execute(select(func.max(TemplateRuleSet.version)).where(TemplateRuleSet.kind == kind))).scalar_one()
    row = TemplateRuleSet(kind=kind, version=(latest or 0) + 1, rules=rules, skeleton=clean_skeleton, created_by=actor)
    session.add(row)
    await session.commit()
    return row


async def seed_default_rule_sets(session: AsyncSession) -> None:
    """기본 규칙(defaults/*.json)을 행이 없는 종류에만 v1로 — 관리자가 만든 판을 덮지 않는다."""
    for path in sorted(DEFAULTS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        kind = data["rules"]["kind"]
        if await get_active_rule_set(session, kind) is None:
            await create_rule_set_version(session, kind=kind, rules=data["rules"], skeleton=data["skeleton"], actor="seed")
