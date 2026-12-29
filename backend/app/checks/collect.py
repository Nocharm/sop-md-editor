"""검사 모음 — 방언 · 템플릿 · 아이콘 · 그림 · 글꼴 검사를 한 목록으로, 그리고 한 원문의 미리보기 결과(HTML + 검사 + 블록 + 번호)."""

import re
from collections.abc import Iterator, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.checks.targets import LinkTarget, list_targets
from app.dialect import (
    ICON_KEY_PATTERN,
    BlockRef,
    DocTree,
    IconView,
    Issue,
    ParsedDocument,
    TextEdit,
    TextPlace,
    build_doc_tree,
    check_dialect,
    get_min_share,
    iter_nodes,
    list_text_places,
    parse_document,
    render_html,
)
from app.dialect.numbers import NumberedLine, number_clauses
from app.documents import service as documents
from app.documents.models import Revision
from app.media.assets import load_asset_ids
from app.media.icons import load_icon_views
from app.pairs import PairSide, check_pairs
from app.pairs.partner import load_partner_side
from app.pairs.verdict_store import load_verdicts
from app.pairs.verdicts import HashKey, PairVerdict, list_suspect_issues
from app.pdf.flowchart_print import check_flowchart_print
from app.pdf.glyphs import check_glyphs
from app.templates.rules import RuleSet, check_template, list_guides
from app.templates.service import load_rules

_ICON_RE = re.compile(r":icon\[(" + ICON_KEY_PATTERN + r")\]")


@dataclass(frozen=True)
class _Spot:
    node: Mapping[str, Any]
    line: int
    block_id: str | None


def check_icons(tree: DocTree, icons: Mapping[str, IconView], source: str) -> list[Issue]:
    """사전에 없음 · 임시 · 합쳐짐 — 키마다 이슈 하나, 줄은 그 키가 처음 나온 자리."""
    first: dict[str, _Spot] = {}
    for spot in _iter_spots(tree["blocks"]):
        if spot.node["t"] == "icon":
            first.setdefault(spot.node["key"], spot)
    issues: list[Issue] = []
    for key, spot in first.items():
        view = icons.get(key)
        if view is None:
            issues.append(Issue("icon_unknown", "block", spot.line, {"key": key}, spot.block_id))
        elif view.status == "provisional":
            issues.append(Issue("icon_provisional", "warn", spot.line, {"key": key}, spot.block_id))
        elif view.status == "merged":
            issues.append(
                Issue("icon_merged", "warn", spot.line, {"key": key, "into": view.resolved_key}, spot.block_id, _replace_icon(source, key, view.resolved_key))
            )
    return issues


def check_assets(tree: DocTree, asset_ids: AbstractSet[str]) -> list[Issue]:
    """올리지 않은 그림 — 같은 그림이 한 블록에 여럿이어도 하나. 앱 그림이 아닌 주소는 방언 검사(image_not_asset)가 맡는다."""
    issues: list[Issue] = []
    seen: set[tuple[str, int]] = set()
    for spot in _iter_spots(tree["blocks"]):
        asset = spot.node.get("asset")
        if spot.node["t"] in ("img", "figure") and asset is not None and asset not in asset_ids and (asset, spot.line) not in seen:
            seen.add((asset, spot.line))
            issues.append(Issue("asset_missing", "block", spot.line, {"asset": asset}, spot.block_id))
    return issues


def collect_checks(
    parsed: ParsedDocument,
    tree: DocTree,
    *,
    lang: str,
    kind: str,
    rules: RuleSet,
    icons: Mapping[str, IconView],
    asset_ids: AbstractSet[str],
    partner: PairSide | None = None,
    verdicts: Mapping[HashKey, PairVerdict] | None = None,
) -> list[Issue]:
    """verdicts — 저장된 번역 확인 결과(D81). 친 글의 해시로 짝을 지어 보니 글을 고치면 그 의심은 사라진다."""
    issues = [
        *check_dialect(parsed),
        *check_template(parsed, rules, lang=lang, kind=kind),
        *check_icons(tree, icons, parsed.source),
        *check_assets(tree, asset_ids),
        *check_glyphs(tree),
        *check_flowchart_print(tree),
    ]
    if partner is not None:
        mine = PairSide(lang, parsed, tree)
        issues.extend(check_pairs(mine, partner))
        if verdicts:
            issues.extend(list_suspect_issues(mine, partner, verdicts))
    return sorted(issues, key=lambda issue: (issue.line, issue.severity != "block", issue.code))


@dataclass(frozen=True)
class SourceContext:
    lang: str
    kind: str
    rules: RuleSet
    icons: Mapping[str, IconView]
    asset_ids: AbstractSet[str]
    partner: PairSide | None = None  # 다른 언어의 저장된 원문(D25) — 한 언어뿐이면 None
    verdicts: Mapping[HashKey, PairVerdict] | None = None  # 저장된 번역 확인 결과 — 짝(partner)이 있을 때만 읽는다


async def load_source_context(session: AsyncSession, revision: Revision, lang: str, *, with_partner: bool = True) -> SourceContext:
    """검사에 필요한 DB 쪽 값 — 규칙은 판이 쥔 묶음(옛 판은 옛 규칙). 얼림은 with_partner=False로 부르고 짝 검사를 잠근 채 읽은 글로 따로 돌린다."""
    document = await documents.load_document(session, revision.document_id)
    rules = await load_rules(session, revision.rule_set_id)
    return SourceContext(
        lang=lang,
        kind=document.kind,
        rules=rules,
        icons=await load_icon_views(session, lang),
        asset_ids=await load_asset_ids(session, document.id),
        partner=await load_partner_side(session, revision.id, lang, steps=rules.numbering_steps) if with_partner else None,
        verdicts=await load_verdicts(session, document.id, only_open=True) if with_partner else None,
    )


@dataclass(frozen=True)
class TableWidths:
    """표 하나의 열 폭 — 나무가 그린 그 값이다."""

    line: int  # 구분 줄
    shares: tuple[int, ...]  # 열마다 %
    is_auto: bool  # 폭을 적지 않아 내용에 맞춘 것
    min_share: int | None  # 열 하나를 좁힐 수 있는 끝 — None이면 열이 너무 많아 늘 고르게 나눈다


@dataclass(frozen=True)
class PreviewResult:
    source: str  # 줄바꿈을 "\n"으로 바꾼 글 — 검사 · 고침의 모든 위치가 이 글 기준
    html: str
    issues: list[Issue]
    blocks: tuple[BlockRef, ...]
    numbers: tuple[NumberedLine, ...]
    targets: list[LinkTarget]
    guides: list[tuple[int, str]]  # 빈 장의 제목 줄과 안내 글
    tables: list[TableWidths]  # 문서 차례
    texts: list[TextPlace]  # 그린 글자마다의 원문 자리 — 문서 차례


def preview_source(source: str, ctx: SourceContext) -> PreviewResult:
    parsed = parse_document(source)
    tree = build_doc_tree(parsed, steps=ctx.rules.numbering_steps)
    numbers = number_clauses(parsed, steps=ctx.rules.numbering_steps)
    issues = collect_checks(
        parsed, tree, lang=ctx.lang, kind=ctx.kind, rules=ctx.rules, icons=ctx.icons, asset_ids=ctx.asset_ids, partner=ctx.partner, verdicts=ctx.verdicts
    )
    html = render_html(tree, icons=ctx.icons, asset_ids=ctx.asset_ids)
    return PreviewResult(
        parsed.source,
        html,
        issues,
        parsed.blocks,
        numbers,
        list_targets(tree, numbers),
        list_guides(parsed, ctx.rules, ctx.lang),
        _list_table_widths(tree),
        list_text_places(parsed),
    )


def _list_table_widths(tree: DocTree) -> list[TableWidths]:
    """목록 · 인용 · 상자 안의 표까지. 구분 줄은 늘 머리 줄(표의 첫 줄) 바로 다음이다."""
    nodes = sorted(iter_nodes(tree, "table"), key=lambda node: node["line"])
    return [TableWidths(node["line"] + 1, tuple(node["shares"]), node["is_auto"], get_min_share(len(node["shares"]))) for node in nodes]


def _replace_icon(source: str, key: str, into: str) -> tuple[TextEdit, ...]:
    return tuple(TextEdit(found.start(1), found.end(1), into) for found in _ICON_RE.finditer(source) if found.group(1) == key)


def _iter_spots(blocks: list[Any]) -> Iterator[_Spot]:
    """나무에서 아이콘 · 그림 노드를 — 가장 가까운 블록의 줄과 표지 id를 달아 — 차례대로."""
    stack: list[tuple[Any, int, str | None]] = [(blocks, 0, None)]
    while stack:
        item, line, block_id = stack.pop()
        if isinstance(item, list):
            stack.extend((child, line, block_id) for child in reversed(item))
            continue
        line = item.get("line", line)
        block_id = item["id"] if "id" in item else block_id
        if item.get("t") in ("icon", "img", "figure"):
            yield _Spot(item, line, block_id)
        children = [value for key, value in item.items() if key in ("c", "blocks", "items", "rows", "cells") and isinstance(value, list)]
        stack.extend((child, line, block_id) for child in reversed(children))
