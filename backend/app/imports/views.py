"""들여오기 응답 만들기 — 읽어 둔 것은 지금의 고름을 얹어 만들어질 모습으로(원문마다 줄 · 검사 수), 만든 것은 남은 보고로. 미리보기는 문서 미리보기와 같은 함수다.

다시 들여오는 읽기(revision_id가 있는 read)는 그 판의 지금 원문까지 얹은 모습으로 — 적용과 같은 `reimport.build_outcome`이라 본 것이 들어간다.
"""

from collections.abc import Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import asdict, dataclass

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.checks.collect import SourceContext, collect_checks
from app.checks.router import PreviewOut, build_preview_out
from app.clock import as_kst
from app.dialect import IconView, parse_document
from app.documents.models import Document, Lang, Revision, RevisionSource
from app.documents.schemas import SourceMetaOut
from app.errors import raise_rule
from app.imports.compose import ASSET_REF_RE, Composed, Draft, IconPlan, ReportLine
from app.imports.models import IS_CURRENT, WordImport
from app.imports.reimport import Outcome, Target, build_outcome, has_shared_lang, list_added_langs, list_picture_files, load_target
from app.imports.report import locate_report, track_report
from app.imports.schemas import (
    CheckCountOut,
    HeadChangeOut,
    HeadValueOut,
    ImportImageOut,
    ImportOut,
    ReimportTargetOut,
    ReportItemOut,
    SameFileOut,
    UnknownIconOut,
)
from app.imports.service import HEAD_NAMES, compose_draft, load_open_draft, read_head
from app.imports.summary import build_print_out
from app.media.icons import load_icon_views
from app.pairs import PairSide, build_pair_side
from app.templates.rules import RuleSet, parse_rules
from app.templates.service import get_active_rule_set

IMAGE_CODES = frozenset({"image_cropped", "image_turned", "image_unusable", "marks_on_picture_lost"})  # 그림에 걸린 보고 — 그 블록의 그림도 목록에 싣는다


@dataclass(frozen=True)
class _Plan:
    """만들거나(새 문서) 적용하면(다시 들여오기) 생길 것과 그때의 검사 조건."""

    sources: Mapping[str, str]  # 이번 Word로 만들어지는 언어의 원문
    others: Mapping[str, PairSide]  # 이번 Word에 없어 그대로 두는 언어의 지금 원문 — 다시 들여올 때만
    report: Sequence[ReportLine]  # 자리를 달기 전
    kind: str
    rules: RuleSet
    asset_ids: AbstractSet[str]
    reimport: tuple[Target, Outcome] | None


@dataclass(frozen=True)
class _Made:
    """만들어질 원문 하나하나의 해석과 검사 수(그대로 두는 언어의 것까지)."""

    sides: Mapping[str, PairSide]
    checks: Mapping[str, CheckCountOut]


async def load_import_out(session: AsyncSession, row: WordImport) -> ImportOut:
    draft = await load_open_draft(session, row)  # 맨 먼저 — 그 사이 문서가 됐으면 row가 바뀐다
    document_id = await session.scalar(select(Revision.document_id).where(Revision.id == row.revision_id)) if row.revision_id is not None else None
    base = {
        "id": row.id,
        "file_name": row.file_name,
        "size": row.size,
        "layout": row.layout,
        "is_layout_pinned": row.is_layout_pinned,
        "head": _build_head(row),
        "same_file": await _load_same_files(session, row, document_id),
        "print": build_print_out(row),
        "counts": row.counts,
    }
    if draft is None:
        has_file = bool(await session.scalar(select(WordImport.data.is_not(None)).where(WordImport.id == row.id)))
        report = [ReportItemOut(**item) for item in await _load_tracked_report(session, row)]
        return ImportOut(
            **base, state="created", langs=list(base["head"]), report=report, icons=[], images=[], images_pending=0, checks={},
            document_id=document_id, revision_id=row.revision_id, has_file=has_file, target=None,
        )  # fmt: skip
    composed = await compose_draft(session, draft)
    plan = await _load_plan(session, row, draft, composed)
    made = await run_in_threadpool(_check_sources, plan, await _load_context(session, plan, composed, "en"))
    report = locate_report(plan.report, {lang: made.sides[lang].parsed for lang in plan.sources})
    flagged = _find_flagged(draft, report, {lang: made.sides[lang] for lang in plan.sources}) | composed.redrawn
    return ImportOut(
        **base,
        state="read",
        langs=list(plan.sources),
        report=[ReportItemOut(**item) for item in report],
        icons=[
            UnknownIconOut(
                sha256=icon.sha256, count=icon.count, url=_build_url(row.id, icon.picture.asset_id), choice=icon.choice, from_alias=icon.from_alias
            )
            for icon in composed.icons
        ],
        images=[
            ImportImageOut(asset_id=name, kind=picture.kind, needs_png=name in composed.unconverted, width_mm=picture.width_mm, url=_build_url(row.id, name))
            for name, picture in draft.pictures.items()
            if name in composed.unconverted or name in flagged
        ],
        images_pending=len(composed.pending),
        checks=made.checks,
        document_id=None,
        revision_id=None,
        has_file=True,
        target=_build_target_out(*plan.reimport) if plan.reimport is not None else None,
    )


async def _load_tracked_report(session: AsyncSession, row: WordImport) -> list[dict[str, object]]:
    """만든 뒤의 보고 — 줄은 지금 저장된 원문의 것이고, 그 뒤 고쳐졌거나 지워진 블록을 알린다. 며칠에 걸쳐 대조하는 확인 목록이 이것을 쓴다."""
    query = select(RevisionSource.lang, RevisionSource.source).where(RevisionSource.revision_id == row.revision_id)
    sources = dict((await session.execute(query)).tuples().all()) if row.revision_id is not None else {}
    return await run_in_threadpool(lambda: track_report(row.report, {lang: parse_document(text) for lang, text in sources.items()}))


async def load_import_preview(session: AsyncSession, row: WordImport, lang: Lang) -> PreviewOut:
    """만들어질 원문의 미리보기 — 문서 미리보기와 같은 꼴이고, 그림과 아직 등록하지 않은 아이콘은 data-asset-id로 이 들여오기의 그림 길을 가리킨다."""
    draft = await load_open_draft(session, row)
    if draft is None:
        raise_rule(409, "import_used")
    if lang not in draft.sources:
        raise_rule(404, "source_not_found")
    composed = await compose_draft(session, draft)
    plan = await _load_plan(session, row, draft, composed)
    ctx = await _load_context(session, plan, composed, lang)
    return await run_in_threadpool(_build_preview, plan, ctx)


async def _load_plan(session: AsyncSession, row: WordImport, draft: Draft, composed: Composed) -> _Plan:
    if row.revision_id is None:  # 새 문서 — 규칙은 읽은 종류의 활성 묶음
        kind = read_head(row, next(iter(composed.sources))).get("type", "")
        rule_set = await get_active_rule_set(session, kind)
        rules = parse_rules(rule_set.rules) if rule_set is not None else RuleSet(kind, (), "warn", (), "warn", "warn", "clause")
        return _Plan(composed.sources, {}, composed.report, kind, rules, frozenset(draft.pictures), None)
    target = await load_target(session, row)
    heads = {lang: read_head(row, lang) for lang in composed.sources}
    outcome = await run_in_threadpool(build_outcome, composed, target, heads, list_picture_files(draft))
    return _Plan(
        {lang: final.text for lang, final in outcome.finals.items()}, outcome.kept, outcome.report, target.document.kind, parse_rules(target.rule_set.rules),
        frozenset(draft.pictures) | target.asset_files.keys(), (target, outcome),
    )  # fmt: skip


def _build_target_out(target: Target, outcome: Outcome) -> ReimportTargetOut:
    return ReimportTargetOut(
        document_id=target.document.id,
        revision_id=target.revision.id,
        doc_no=target.document.doc_no,
        title=target.document.title,
        rev=target.revision.rev_label,
        mode=target.mode,
        refusal=target.refusal or (None if has_shared_lang(target, outcome.finals) else "import_no_shared_lang"),
        edited_revs=list(target.edited_revs),
        sources=[SourceMetaOut(**asdict(meta)) for meta in target.metas],
        added_langs=list_added_langs(target, outcome.finals),
        kept_langs=list(outcome.kept),
        broken_pairs=outcome.broken_pairs,
        head=[HeadChangeOut(lang=change.lang, name=change.name, current=change.current, word=change.word) for change in outcome.head_changes],
    )


def _build_preview(plan: _Plan, ctx: SourceContext) -> PreviewOut:
    other = next((side for lang, side in _iter_sides(plan) if lang != ctx.lang), None)
    return build_preview_out(plan.sources[ctx.lang], SourceContext(ctx.lang, ctx.kind, ctx.rules, ctx.icons, ctx.asset_ids, other))


def _iter_sides(plan: _Plan) -> Iterator[tuple[str, PairSide]]:
    """생길 판의 원문 모두 — 이번 Word의 것은 해석해서, 그대로 두는 것은 지금 해석 그대로."""
    yield from ((lang, build_pair_side(lang, source, steps=plan.rules.numbering_steps)) for lang, source in plan.sources.items())
    yield from plan.others.items()


async def _load_context(session: AsyncSession, plan: _Plan, composed: Composed, lang: str) -> SourceContext:
    """만들었을 때의 검사 조건 — 그림은 모두 올라간 것으로, 새로 만들 아이콘은 임시 아이콘으로 본다. lang은 아이콘 이름의 언어."""
    icons = {**await load_icon_views(session, lang), **{icon.new_key: _build_icon_view(icon) for icon in composed.icons if icon.new_key is not None}}
    return SourceContext(lang=lang, kind=plan.kind, rules=plan.rules, icons=icons, asset_ids=plan.asset_ids)


def _build_icon_view(icon: IconPlan) -> IconView:
    key = icon.new_key or ""
    return IconView(key=key, resolved_key=key, status="provisional", name=key, asset_id=icon.picture.asset_id)


def _check_sources(plan: _Plan, ctx: SourceContext) -> _Made:
    sides = dict(_iter_sides(plan))
    checks = {}
    for lang, side in sides.items():
        partner = next((other for name, other in sides.items() if name != lang), None)
        issues = collect_checks(
            side.parsed, side.tree, lang=lang, kind=ctx.kind, rules=ctx.rules, icons=ctx.icons, asset_ids=ctx.asset_ids, partner=partner
        )
        block = sum(issue.severity == "block" for issue in issues)
        checks[lang] = CheckCountOut(block=block, warn=len(issues) - block)
    return _Made(sides, checks)


def _find_flagged(draft: Draft, report: Sequence[Mapping[str, object]], sides: Mapping[str, PairSide]) -> set[str]:
    """보고에 걸린 그림 — 쓰지 못하는 그림과, 그림 보고가 가리키는 블록에 든 그림."""
    flagged = {name for name, picture in draft.pictures.items() if picture.is_given_up}
    places = {(item["lang"], item["block_id"]) for item in report if item["code"] in IMAGE_CODES}
    for lang, side in sides.items():
        for block in side.parsed.blocks:
            if (lang, block.id) in places:
                flagged.update(ASSET_REF_RE.findall("\n".join(side.parsed.lines[block.line_start : block.line_end])))
    return flagged


def _build_head(row: WordImport) -> dict[str, dict[str, HeadValueOut]]:
    head: dict[str, dict[str, HeadValueOut]] = {}
    for field in row.meta:
        if field["name"] in HEAD_NAMES:
            head.setdefault(field["lang"], {})[field["name"]] = HeadValueOut(value=field["value"], origin=field["origin"])
    return head


async def _load_same_files(session: AsyncSession, row: WordImport, document_id: int | None) -> list[SameFileOut]:
    """지금 글이 같은 파일에서 온 다른 문서 — 막지 않고 알린다(D65)."""
    query = (
        select(Document)
        .where(Document.id.in_(select(Revision.document_id).join(WordImport, WordImport.revision_id == Revision.id).where(WordImport.sha256 == row.sha256, IS_CURRENT)))
        .order_by(Document.id)
    )
    found = (await session.scalars(query)).all()
    return [
        SameFileOut(document_id=item.id, doc_no=item.doc_no, title=item.title, created_at=as_kst(item.created_at)) for item in found if item.id != document_id
    ]


def _build_url(import_id: int, asset_id: str) -> str:
    return f"/api/imports/{import_id}/images/{asset_id}"
