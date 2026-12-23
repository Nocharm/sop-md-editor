"""짝 보기에서 고친 글을 원문에 쓰는 한 길 — AI 초안 만들기 · 확인 · 버리기(drafts.py)와 조각 고치기(pairs/pieces.py)가 함께 쓴다. **해석 · 확인은 잠그기 전에** 하고, 잠근 뒤에는 두 원문의
version만 대조한다. 그사이 누가 저장했으면 잠금을 놓고 새 글에 다시 맞춘다. 저장과 같은 길(documents.service의 잠금 · 가드 · write_source)이라 저장 기록 · 목록 사본도 저장과 같다."""

from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.replies import DraftFailure
from app.ai.views import PairView, load_pair_view
from app.clock import now
from app.db import SessionLocal
from app.documents.models import Lang, Revision
from app.documents.service import add_snapshot, check_writable, load_revision, lock_source, write_source
from app.errors import raise_rule
from app.pairs.check import PairSide
from app.pairs.partner import keep_side, load_versions

MAX_WRITE_TRIES = 5  # 계획을 세우는 사이(긴 문서에서 1초 안팎) 다른 저장이 끼었을 때 다시 하는 횟수 — 자동 저장은 몇 초에 한 번이라 거듭 끼는 일은 드물고, 다 쓰면 changed로 돌려준다
MAX_KEPT_RUNS = 256  # 기억할 돌리기 수 — 단일 워커의 메모리라 재시작하면 잊고, 그때는 저장 기록이 하나 더 남을 뿐이다

Seen = tuple[str, str | None]  # 화면에서 나란히 읽은 두 글의 해시 — (이쪽, 다른 언어. 그 언어에 없는 블록이면 None)

_written_runs: OrderedDict[tuple[int, str, str], None] = OrderedDict()  # (원문 id, 누른 사람, run) — 저장 기록을 이미 남긴 돌리기


@dataclass(frozen=True)
class WritePlan:
    """잠그기 전에 세운 것."""

    side: PairSide  # 쓸 글 — 쓸 것이 없으면 계획에 쓴 그 글 그대로
    done: tuple[str, ...] = ()
    lost: Mapping[str, DraftFailure] = field(default_factory=dict)  # 하지 못한 블록과 까닭


async def load_writable_view(session: AsyncSession, revision: Revision, lang: Lang, actor: str) -> PairView:
    """두 언어가 있고, 초안 판이고, 그 언어의 작성자일 때만."""
    view = await load_pair_view(session, revision, actor)
    if view is None:
        raise_rule(409, "pairs_need_two_langs")
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    if lang not in view.access.draft_langs:
        raise_rule(403, "not_author")
    return view


def is_as_seen(view: PairView, lang: str, block_id: str, seen: Seen) -> bool:
    """화면에서 나란히 읽은 두 글이 지금도 그 글인가 — 이쪽에서 사라진 블록도, 다른 언어의 글만 바뀐 것도 아니다. 확인한 뒤에 원문이 달랐던 것을 알게 되면 늦다."""
    block, partner = view.get_side(lang).blocks.get(block_id), view.get_other(lang).blocks.get(block_id)
    return block is not None and seen == (block.text_hash, partner.text_hash if partner is not None else None)


async def write_plan(
    revision_id: int,
    lang: Lang,
    actor: str,
    block_ids: Iterable[str],
    build_plan: Callable[[PairView], WritePlan],
    *,
    run: str | None = None,
    keeps_before: bool = False,
) -> tuple[PairView, WritePlan]:
    """(쓴 뒤의 두 언어, 한 것). 지금 글에 계획을 세우고(긴 문서에서 1초 안팎) 그 글이 그대로일 때만 쓴다 — 계획하는 동안 다른 저장을 막지 않는다. 저장이 거듭 끼면 아무것도 쓰지 않는다.
    keeps_before면 쓸 때마다, run이 있으면 그 돌리기의 첫 쓰기에만 바꾸기 전 글을 저장 기록으로 남긴다. 둘 다 없으면 사람이 친 저장과 같다(자동 저장 기록)."""
    for _ in range(MAX_WRITE_TRIES):
        async with SessionLocal() as session:
            view = await load_writable_view(session, await load_revision(session, revision_id), lang, actor)
        plan = await run_in_threadpool(build_plan, view)
        if plan.side is view.get_side(lang):
            return view, plan
        written = await _write_side(revision_id, view, lang, plan.side, actor, run=run, keeps_before=keeps_before)
        if written is not None:
            return written, plan
    return view, WritePlan(view.get_side(lang), lost=dict.fromkeys(block_ids, "changed"))


async def _write_side(
    revision_id: int, view: PairView, lang: Lang, side: PairSide, actor: str, *, run: str | None, keeps_before: bool
) -> PairView | None:
    """저장과 같은 길로 — 잠근 채 하는 일은 저장과 같다. 두 원문 가운데 하나라도 view와 다르면 None. 바꾸기 전 글을 남길 때는 열려 있던 자동 저장 기록도 덮지 않는다."""
    source_id, base = view.versions[lang]
    key = None if run is None else (source_id, actor, run)
    async with SessionLocal() as session:
        revision, row = await lock_source(session, revision_id, lang)
        try:
            check_writable(revision, row, actor, base)  # 기다리는 사이 얼렸거나 작성자가 바뀌었을 수 있다
            if await load_versions(session, revision_id) != view.versions:
                return None
            at = now()
            is_kept = keeps_before or (key is not None and key not in _written_runs)
            if is_kept:
                add_snapshot(session, row, reason="ai_draft", actor=actor, at=at)
            result = await write_source(
                session, revision=revision, source=row, actor=actor, text=side.parsed.source, base_version=base, at=at, keeps_autosave=is_kept
            )
        except HTTPException as exc:
            if isinstance(exc.detail, dict) and exc.detail.get("code") == "version_conflict":
                return None
            raise
        await session.commit()
    if key is not None:
        _keep_run(key)
    if result.source != side.parsed.source:  # 표지가 없던 블록에 저장이 표지를 달았다(늘 저장을 거친 원문이면 없는 일)
        side = await run_in_threadpool(side.reparse, result.source)
    keep_side(source_id, result.version, side)
    return view.replace_side(lang, version=result.version, side=side)


def _keep_run(key: tuple[int, str, str]) -> None:
    _written_runs[key] = None
    _written_runs.move_to_end(key)
    while len(_written_runs) > MAX_KEPT_RUNS:
        _written_runs.popitem(last=False)
