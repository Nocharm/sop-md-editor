"""AI 초안 만들기(D75 · D77 · D79)와 확인 · 버리기(D74).

만들기의 차례: **읽기(짧은 세션) → 모델 부르기(세션 없음 — 한 번에 40초씩 걸린다) → 쓰기.** 쓰기는 만들기 · 확인 · 버리기가 한 길이다(_write): **해석 · 확인은 잠그기 전에** 하고, 잠근 뒤에는
두 원문의 version만 대조한다. 그사이 누가 저장했으면 잠금을 놓고 새 글에 다시 맞추어 글이 달라진 블록만 changed로 뺀다. 저장과 같은 길(documents.service의 잠금 · 가드 · write_source)이고,
저장 기록 ai_draft(바꾸기 전 글)를 한 번 돌리기(run)의 첫 쓰기 앞과 **버릴 때마다** 남긴다 — 버린 초안에는 사람이 고친 글이 들었을 수 있다. 확인 · 버리기는 모델을 부르지 않아 AI가 꺼져도 된다.
로그에는 판 id · 언어 · 수 · 까닭 코드만."""

import logging
import time
from collections import Counter, OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.ai.insert import Draft, discard_drafts, plan_insert
from app.ai.llm import AiBusy, AiDisconnected, AiOff, AiUnavailable, ask_model, load_prompt
from app.ai.payloads import PayloadContext, Piece, build_context, build_translate_payload, draw_keys, read_sections
from app.ai.replies import SOFT_PROBLEMS, UNANSWERED, DraftFailure, Problem, check_reply, clean_reply, is_unchanged, read_items
from app.ai.targets import DraftTarget, pack
from app.ai.usage import note_failures
from app.ai.views import PairView, load_pair_view
from app.clock import now
from app.db import SessionLocal
from app.dialect import apply_edits, build_confirm_edits
from app.documents.models import Lang, Revision
from app.documents.service import add_snapshot, check_writable, load_revision, lock_source, write_source
from app.errors import raise_rule
from app.pairs.check import PairSide, build_pair_side
from app.pairs.partner import keep_side, load_versions
from app.text_input import MAX_SOURCE_CHARS

logger = logging.getLogger(__name__)

RUN_LIMIT_SECONDS = llm.REQUEST_LIMIT_SECONDS  # 요청 하나가 모델을 기다리는 전체 상한 — 큰 블록을 나눠 묻고 다시 물어도 nginx의 270초 안에 원문까지 쓴다
MIN_ASK_SECONDS = 15.0  # 이만큼도 남지 않았으면 더 묻지 않는다 — 답이 오기 전에 끊길 물음은 GPU만 쓴다
MAX_WRITE_TRIES = 5  # 계획을 세우는 사이(긴 문서에서 1초 안팎) 다른 저장이 끼었을 때 다시 하는 횟수 — 자동 저장은 몇 초에 한 번이라 거듭 끼는 일은 드물고, 다 쓰면 changed로 돌려준다
MAX_KEPT_RUNS = 256  # 기억할 돌리기 수 — 단일 워커의 메모리라 재시작하면 잊고, 그때는 저장 기록이 하나 더 남을 뿐이다

Seen = tuple[str, str | None]  # 화면에서 나란히 읽은 두 글의 해시 — (이쪽, 다른 언어. 그 언어에 없는 블록이면 None)

_written_runs: OrderedDict[tuple[int, str, str], None] = OrderedDict()  # (원문 id, 누른 사람, run) — 저장 기록을 이미 남긴 돌리기


@dataclass(frozen=True)
class DraftOutcome:
    view: PairView  # 쓴 뒤의 두 언어
    changed_rows: frozenset[str]  # 화면이 바꿔 끼울 행
    failed: Mapping[str, DraftFailure]


@dataclass(frozen=True)
class SettleOutcome:
    view: PairView
    rows: frozenset[str]
    changed: tuple[str, ...]  # 화면이 본 뒤로 바뀌어 건너뛴 블록


async def create_drafts(
    *, revision_id: int, lang: Lang, block_ids: Sequence[str], run: str, actor: str, is_disconnected: Callable[[], Awaitable[bool]]
) -> DraftOutcome:
    """한 묶음의 초안을 받아 원문에 넣는다. AiOff · AiBusy · AiUnavailable · AiDisconnected는 그대로 올리고 그때 원문은 그대로다."""
    async with SessionLocal() as session:
        view = await _load_writable_view(session, await load_revision(session, revision_id), lang, actor)
    if not llm.is_ai_on():
        raise AiOff
    targets = await run_in_threadpool(view.get_targets, lang)
    failed: dict[str, DraftFailure] = {}
    for block_id in block_ids:
        if block_id not in targets:  # 대상은 늘 서버가 지금 글로 다시 고른다 — 화면이 묶음을 받은 뒤에 사람이 옮겼거나 지웠다
            failed[block_id] = "changed"
        elif targets[block_id].is_too_long:
            failed[block_id] = "too_long"
    asked = set(block_ids) - failed.keys()
    picked = [target for block_id, target in targets.items() if block_id in asked]
    drafts, refused = await _ask_drafts(view, lang, picked, actor, is_disconnected)
    failed.update(refused)
    if drafts:
        if await is_disconnected():  # 답을 받은 뒤에 떠났다 — 보는 사람이 없는 원문을 바꾸지 않는다
            raise AiDisconnected
        view, plan = await _write(
            revision_id, lang, actor, [draft.block_id for draft in drafts], lambda latest: _plan_drafts(latest, lang, drafts), run=run
        )
        inserted, failed = plan.done, {**failed, **plan.lost}
    else:
        inserted = ()
        async with SessionLocal() as session:  # 모델을 기다리는 사이 나란히 보낸 묶음이 들어갔을 수 있다 — 남은 수와 행은 지금 글로
            view = await _load_writable_view(session, await load_revision(session, revision_id), lang, actor)
    counts = dict(Counter(failed.values()))
    logger.info(
        "AI drafts revision=%d lang=%s asked=%d inserted=%d failed=%s", revision_id, lang, len(picked), len(inserted), counts,
        extra={"revision_id": revision_id, "lang": lang, "asked": len(picked), "inserted": len(inserted), "failed": counts},
    )
    stale = {block_id for block_id, reason in failed.items() if reason == "changed"}  # 화면이 든 행이 낡았다
    return DraftOutcome(view, frozenset({*inserted, *stale}), failed)


async def settle_drafts(
    *, revision_id: int, lang: Lang, action: Literal["confirm", "discard"], picks: Mapping[str, Seen], actor: str
) -> SettleOutcome:
    """확인(표시를 지운다) · 버리기(다른 언어의 사본으로) — picks는 표지마다 화면에서 본 두 글의 해시. 어느 쪽이든 다른 글이면 그 블록은 건너뛴다."""
    view, plan = await _write(
        revision_id, lang, actor, picks, lambda latest: _plan_settle(latest, lang, action, picks), keeps_before=action == "discard"
    )
    return SettleOutcome(view, frozenset(picks), tuple(plan.lost))


async def _load_writable_view(session: AsyncSession, revision: Revision, lang: Lang, actor: str) -> PairView:
    """두 언어가 있고, 초안 판이고, 그 언어의 작성자일 때만."""
    view = await load_pair_view(session, revision, actor)
    if view is None:
        raise_rule(409, "pairs_need_two_langs")
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    if lang not in view.access.draft_langs:
        raise_rule(403, "not_author")
    return view


# --- 모델에 묻기 -------------------------------------------------------------------------------------------------------------------


@dataclass
class _Asker:
    """한 요청의 물음들 — 전체 기한 하나를 나눠 쓴다. 첫 물음이 안 되면 까닭을 그대로 올리고(화면이 멈추고 보인다), 이어지는 물음이 안 되면 거기까지 받은 것만 쓴다."""

    context: PayloadContext
    actor: str
    is_disconnected: Callable[[], Awaitable[bool]]
    deadline: float = field(default_factory=lambda: time.monotonic() + RUN_LIMIT_SECONDS)
    is_first: bool = True
    stopped: AiBusy | AiUnavailable | None = None  # 이어지는 물음이 안 된 까닭 — 자리가 끝내 나지 않았거나 모델이 답하지 않았다
    is_out_of_time: bool = False  # 모델은 답하는데 나눠 쓰는 기한이 먼저 찼다 — 답을 못 받은 조각이 있다

    async def ask(self, pieces: Sequence[Piece], *, is_retry: bool = False) -> None:
        """조각을 한 번에 물을 만큼씩 차례로 — 답과 까닭은 조각에 적힌다."""
        for batch in pack(pieces, lambda piece: piece.size):
            if self.stopped is not None or not await self._ask_batch(batch, is_retry=is_retry):
                return

    async def _ask_batch(self, batch: Sequence[Piece], *, is_retry: bool) -> bool:
        keyed = dict(zip(draw_keys(len(batch)), batch, strict=True))
        payload = await run_in_threadpool(build_translate_payload, self.context, keyed, is_retry=is_retry)
        while self.is_first or self._has_time():
            try:
                reply = await ask_model(
                    feature="draft", login_id=self.actor, system=load_prompt("translate"), task="translate", payload=payload, pieces=len(batch),
                    is_disconnected=self.is_disconnected, limit_seconds=self.deadline - time.monotonic(),
                )
            except (AiBusy, AiUnavailable) as exc:
                if self.is_first:
                    raise
                if isinstance(exc, AiUnavailable) and exc.reason == "timeout" and not self._has_time():
                    break  # 모델이 멈춘 것이 아니다 — 앞의 물음들이 기한을 거의 다 썼다
                self.stopped = exc
                if isinstance(exc, AiBusy):  # 차례를 기다리다 넘쳤다(30초) — 여기서 끝내면 이미 받은 답을 버리니 다시 줄을 선다
                    continue
                return False
            self.is_first, self.stopped = False, None
            await note_failures(reply.call_id, await run_in_threadpool(_take_replies, keyed, reply.data, self.context.mine.lang))
            return True
        self.is_out_of_time = self.stopped is None
        return False

    def _has_time(self) -> bool:
        return self.deadline - time.monotonic() >= MIN_ASK_SECONDS


async def _ask_drafts(
    view: PairView, lang: Lang, targets: Sequence[DraftTarget], actor: str, is_disconnected: Callable[[], Awaitable[bool]]
) -> tuple[list[Draft], dict[str, DraftFailure]]:
    """대상 블록 → 넣을 초안과 못 만든 까닭. 걸린 조각만 까닭과 함께 한 번 더 묻고(D77), 블록은 조각이 다 모였을 때만 쓴다. 장 이름 · 옮길 글자가 없는 블록은 묻지 않는다."""
    pieces = await run_in_threadpool(_list_pieces, view.get_other(lang), targets)
    asker = None
    if pieces:
        context = await run_in_threadpool(build_context, view.get_side(lang), view.get_other(lang), doc_type=view.doc_type, rules=view.rules)
        asker = _Asker(context, actor, is_disconnected)
        await asker.ask(pieces)
        _mark_unchanged_blocks(pieces)
        await asker.ask([piece for piece in pieces if piece.problem is not None], is_retry=True)
        _mark_unchanged_blocks(pieces)
    drafts: list[Draft] = []
    failed: dict[str, DraftFailure] = {}
    for target in targets:
        found = [piece for piece in pieces if piece.block_id == target.block_id]
        problem = next((piece.problem for piece in found if piece.problem is not None and piece.problem not in SOFT_PROBLEMS), None)
        if problem is None:
            drafts.append(Draft(target, {piece.number: piece.text or "" for piece in found}, is_ai=bool(found)))
        elif problem in UNANSWERED:  # 나눠 물었는데 한 요청 안에 다 모이지 않았으면 too_long — 이 모델의 빠르기로는 다시 눌러도 같다
            failed[target.block_id] = "too_long" if target.is_split and asker is not None and asker.is_out_of_time else "no_reply"
        else:
            failed[target.block_id] = problem  # type: ignore[assignment]  # SOFT_PROBLEMS · UNANSWERED를 뺀 Problem은 모두 DraftFailure다
    if asker is not None and asker.stopped is not None and not any(draft.is_ai for draft in drafts):
        raise asker.stopped  # 넣을 초안이 하나도 없다 — "모델이 빠뜨렸다"가 아니라 모델이 답하지 않았거나 자리가 없던 것이다
    return drafts, failed


def _list_pieces(other: PairSide, targets: Sequence[DraftTarget]) -> list[Piece]:
    sections = read_sections(other)
    return [Piece(target.block_id, number, target.segments[number], sections[target.block_id]) for target in targets for number in target.asked]


def _take_replies(keyed: Mapping[str, Piece], data: Mapping[str, Any], to_lang: str) -> dict[str, int]:
    """답을 조각에 적고 까닭별 수를 돌려준다(사용량 기록 — 글 없이 수만). **답이 뒤섞인 듯하면 하나도 쓰지 않는다**(mixed — 모두 다시 묻는다): 열쇠가 어긋났거나, 빠진 것이 있는데 다른
    조각의 글도 원문과 안 맞는다 — 하나를 빠뜨리고 글을 한 칸씩 밀어 적으면 이렇게 보이고, 숫자 없는 조각들은 저마다 멀쩡해 보인다. 둘째 답이 더 나쁘면(숫자만 달랐던 첫 답 뒤에 못
    쓸 답) 첫 답을 둔다."""
    replies = read_items(data, keyed.keys())
    results: dict[str, tuple[str | None, Problem | None]] = {}
    for key, piece in keyed.items():
        text = clean_reply(replies[key], piece.segment) if replies is not None and key in replies else None
        results[key] = text, check_reply(piece.segment, text, to_lang)
    found = {problem for _, problem in results.values() if problem is not None}
    if replies is None or ("no_reply" in found and len(found) > 1):
        results = dict.fromkeys(keyed, (None, "mixed"))
    for key, (text, problem) in results.items():
        piece = keyed[key]
        if problem is None or problem in SOFT_PROBLEMS or piece.problem not in SOFT_PROBLEMS:
            piece.text, piece.problem = text, problem
    return dict(Counter(problem for _, problem in results.values() if problem is not None))


def _mark_unchanged_blocks(pieces: Sequence[Piece]) -> None:
    """물은 조각이 모두 그대로 돌아온 블록은 옮긴 것이 아니다(same) — 조각 하나만 보면 제품 이름처럼 그대로가 맞는 글일 수 있다."""
    by_block: dict[str, list[Piece]] = {}
    for piece in pieces:
        by_block.setdefault(piece.block_id, []).append(piece)
    for found in by_block.values():
        if all(piece.problem is None and is_unchanged(piece.segment, piece.text or "") for piece in found):
            for piece in found:
                piece.problem = "same"


# --- 원문에 쓰기 -------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Plan:
    """잠그기 전에 세운 것."""

    side: PairSide  # 쓸 글 — 쓸 것이 없으면 계획에 쓴 그 글 그대로
    done: tuple[str, ...] = ()
    lost: Mapping[str, DraftFailure] = field(default_factory=dict)  # 하지 못한 블록과 까닭


async def _write(
    revision_id: int,
    lang: Lang,
    actor: str,
    block_ids: Iterable[str],
    build_plan: Callable[[PairView], _Plan],
    *,
    run: str | None = None,
    keeps_before: bool = False,
) -> tuple[PairView, _Plan]:
    """(쓴 뒤의 두 언어, 한 것). 지금 글에 계획을 세우고(긴 문서에서 1초 안팎) 그 글이 그대로일 때만 쓴다 — 계획하는 동안 다른 저장을 막지 않는다. 저장이 거듭 끼면 아무것도 쓰지 않는다.
    keeps_before면 쓸 때마다, run이 있으면 그 돌리기의 첫 쓰기에만 바꾸기 전 글을 저장 기록으로 남긴다."""
    for _ in range(MAX_WRITE_TRIES):
        async with SessionLocal() as session:
            view = await _load_writable_view(session, await load_revision(session, revision_id), lang, actor)
        plan = await run_in_threadpool(build_plan, view)
        if plan.side is view.get_side(lang):
            return view, plan
        written = await _write_side(revision_id, view, lang, plan.side, actor, run=run, keeps_before=keeps_before)
        if written is not None:
            return written, plan
    return view, _Plan(view.get_side(lang), lost=dict.fromkeys(block_ids, "changed"))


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
        side = await run_in_threadpool(build_pair_side, lang, result.source)
    keep_side(source_id, result.version, side)
    return view.replace_side(lang, version=result.version, side=side)


def _plan_drafts(view: PairView, lang: Lang, drafts: Sequence[Draft]) -> _Plan:
    """초안을 지금 글에 얹어 본다 — 물은 뒤로 두 글 가운데 하나라도 바뀐 블록은 changed, 얹으면 다른 곳이 바뀌거나 새 막음이 생기는 블록은 shape."""
    mine, targets = view.get_side(lang), view.targets[lang]
    lost: dict[str, DraftFailure] = {}
    fresh: list[Draft] = []
    for draft in drafts:
        target = targets.get(draft.block_id)
        if target is None or target.fingerprint != draft.target.fingerprint:
            lost[draft.block_id] = "changed"
        else:
            fresh.append(replace(draft, target=target))
    plan = plan_insert(mine, view.get_other(lang), fresh)
    lost.update({**dict.fromkeys(plan.refused, "shape"), **dict.fromkeys(plan.undecided, "changed")})
    if len(plan.side.parsed.source) > max(MAX_SOURCE_CHARS, len(mine.parsed.source)):  # 넘겨 넣으면 그 뒤로 작성자가 저장하지 못한다
        return _Plan(mine, lost={**lost, **dict.fromkeys(plan.inserted, "too_long")})
    return _Plan(plan.side, plan.inserted, lost)


def _plan_settle(view: PairView, lang: Lang, action: Literal["confirm", "discard"], picks: Mapping[str, Seen]) -> _Plan:
    """확인하거나 버린 뒤의 글 — 화면에서 나란히 읽은 두 글이 아니면 changed(확인한 뒤에 원문이 달랐던 것을 알게 되면 늦다). 이미 확인한 블록을 또 확인하는 것은 된 것으로, 버리는 것은
    바뀐 것으로 본다(사람이 확인한 글을 버리지 않는다)."""
    mine, other = view.get_side(lang), view.get_other(lang)
    ready: list[str] = []
    changed: list[str] = []
    for block_id, seen in picks.items():
        block, partner = mine.blocks.get(block_id), other.blocks.get(block_id)
        is_same = block is not None and seen == (block.text_hash, partner.text_hash if partner is not None else None)
        if block is None or not is_same or (action == "discard" and not block.ref.is_draft):
            changed.append(block_id)
        elif block.ref.is_draft:
            ready.append(block_id)
    if not ready:
        side = mine
    elif action == "confirm":
        side = build_pair_side(lang, apply_edits(mine.parsed.source, build_confirm_edits(mine.parsed, set(ready))))
    else:
        side, kept = discard_drafts(mine, other, ready)
        changed += kept
    return _Plan(side, lost=dict.fromkeys(changed, "changed"))


def _keep_run(key: tuple[int, str, str]) -> None:
    _written_runs[key] = None
    _written_runs.move_to_end(key)
    while len(_written_runs) > MAX_KEPT_RUNS:
        _written_runs.popitem(last=False)
