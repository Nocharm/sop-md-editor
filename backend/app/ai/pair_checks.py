"""AI 번역 확인(D80 · D81 · D84) — 안 본 짝을 모델에 묻고 결과를 두 글의 해시에 붙여 저장하며, 사람이 "문제없음"으로 닫고 되돌린다.

차례: **읽기(짧은 세션) → 모델 부르기(세션 없음 — DB 연결도 행도 잡지 않는다) → 쓰기(짧은 세션, 한 번)**. 쓰기는 ON CONFLICT DO NOTHING이라 같은 짝을 두 사람이 동시에 물어도 줄이 겹치지 않고,
먼저 쓴 줄(이미 닫힌 의심까지)을 덮지 않는다. 열쇠가 글의 해시라 모델을 기다리는 사이 글이 바뀌어도 틀린 결과가 붙을 길이 없다 — 바뀐 글은 다른 열쇠이고 "안 본 짝"으로 남는다.
원문은 읽기만 하고 쓰지 않는다. 로그에는 판 id · 수 · 까닭 코드만."""

import logging
import time
from typing import Any
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.ai.check_replies import ReadVerdict, find_shifted, read_check_items, read_verdict
from app.ai.llm import AiBusy, AiOff, AiUnavailable, ask_model, load_prompt
from app.ai.models import AiPairCheck
from app.ai.payloads import draw_keys
from app.ai.replies import DraftFailure
from app.ai.targets import MAX_CHECK_CHARS, MAX_CHECK_PAIRS, pack
from app.ai.usage import note_failures
from app.ai.views import PairView, load_pair_view
from app.clock import now
from app.db import SessionLocal
from app.documents.models import Document, Revision
from app.documents.service import load_revision
from app.errors import raise_rule
from app.pairs.verdicts import CheckPair, HashKey, find_exclusion

logger = logging.getLogger(__name__)

MIN_ASK_SECONDS = 15.0  # 이만큼도 남지 않았으면 다시 묻지 않는다 — 답이 오기 전에 끊길 물음은 GPU만 쓴다
MAX_ASKS = 2  # 답의 짜임이 망가졌을 때 모두 다시 묻는 횟수 한 번을 더한 수


@dataclass(frozen=True)
class CheckOutcome:
    view: PairView  # 쓴 뒤의 두 언어와 결과
    rows: frozenset[str]  # 화면이 바꿔 끼울 행
    failed: Mapping[str, DraftFailure]


@dataclass(frozen=True)
class DismissOutcome:
    view: PairView
    rows: frozenset[str]


async def create_checks(
    *, revision_id: int, block_ids: Sequence[str], actor: str, is_disconnected: Callable[[], Awaitable[bool]]
) -> CheckOutcome:
    """한 묶음의 번역 확인. AiOff · AiBusy · AiUnavailable · AiDisconnected는 그대로 올리고 그때는 아무것도 쓰지 않는다. 화면이 보낸 묶음의 크기를 믿지 않는다 — 짝 하나의 상한(too_long)은
    서버가 대상에서 빼고, 묶음의 상한(4,000자 · 20짝)을 넘으면 나눠 차례로 묻는다(첫 물음이 안 되면 까닭을 올리고, 뒤의 물음이 안 되면 받은 것까지만 쓴다)."""
    async with SessionLocal() as session:
        view = await _load_checkable_view(session, await load_revision(session, revision_id), actor)
    if not llm.is_ai_on():
        raise AiOff
    pairs, unseen = await run_in_threadpool(lambda: (view.check_pairs, {pair.key for pair in view.check_counts.unseen}))
    failed: dict[str, DraftFailure] = {}
    groups: dict[HashKey, list[CheckPair]] = {}  # 같은 글의 짝은 한 번만 묻는다
    for block_id in dict.fromkeys(block_ids):
        pair = pairs.get(block_id)
        if pair is None:  # 묶음을 받은 뒤에 글이 바뀌었거나 이제 물을 짝이 아니다
            reason = find_exclusion(view.get_side("en").blocks.get(block_id), view.get_side("ko").blocks.get(block_id))
            failed[block_id] = "too_long" if reason == "too_long" else "changed"
        elif pair.key in unseen:  # 이미 본 짝(다른 창이 먼저)은 묻지 않고 행만 새로
            groups.setdefault(pair.key, []).append(pair)
    answered: dict[HashKey, ReadVerdict] = {}
    deadline = time.monotonic() + llm.REQUEST_LIMIT_SECONDS
    for at, batch in enumerate(pack((group[0] for group in groups.values()), lambda pair: (pair.chars, 1), max_chars=MAX_CHECK_CHARS, max_pieces=MAX_CHECK_PAIRS)):
        try:
            found, model = await _ask_pairs(view, batch, actor, is_disconnected, deadline)
        except (AiBusy, AiUnavailable):
            if at == 0:
                raise
            break  # 앞의 물음에서 받은 것은 이미 썼다
        await _write_verdicts(view.document_id, {key: (read, groups[key][0]) for key, read in found.items()}, model)
        answered.update(found)
    for key, group in groups.items():
        if key not in answered:  # 답에 없는 짝은 안 본 채로 — 다시 누르면 다시 묻는다
            failed.update(dict.fromkeys((pair.block_id for pair in group), "no_reply"))
    async with SessionLocal() as session:  # 묻는 사이 얼렸으면 이 답의 상태를 "다 봤다"로 내지 않는다
        view = await _load_checkable_view(session, await load_revision(session, revision_id), actor)
    asked = frozenset(groups)
    rows = frozenset(block_ids) | {block_id for block_id, pair in view.check_pairs.items() if pair.key in asked}  # 같은 글을 쓰는 다른 묶음의 행도 바뀐다
    counts = dict(Counter(failed.values()))
    logger.info(
        "AI check revision=%d asked=%d stored=%d failed=%s", revision_id, len(groups), len(answered), counts,
        extra={"revision_id": revision_id, "asked": len(groups), "stored": len(answered), "failed": counts},
    )
    return CheckOutcome(view, rows, failed)


async def set_dismissed(*, check_id: int, is_dismissed: bool, actor: str) -> DismissOutcome:
    """의심을 "문제없음"으로 닫거나 되돌린다 — 문서의 마지막 판이 초안이고 이 사람이 그 판 원문의 작성자 중 하나(또는 관리자)일 때만. AI가 꺼져도 된다. 이미 닫힌 것을 또 닫아도
    처음 닫은 사람 · 때가 남는다(조건부 갱신 — 두 사람이 동시에 눌러도 한 줄)."""
    async with SessionLocal() as session:
        row = await session.get(AiPairCheck, check_id)
        if row is None or row.verdict == "ok":  # ok인 줄은 의심이 아니라 닫을 것이 없다
            raise_rule(404, "pair_check_not_found")
        key = (row.en_hash, row.ko_hash)
        latest = (await session.execute(select(Revision).where(Revision.document_id == row.document_id).order_by(Revision.seq.desc()).limit(1))).scalar_one()
        view = await _load_checkable_view(session, latest, actor)
        if not any(pair.key == key for pair in await run_in_threadpool(lambda: view.check_pairs.values())):  # 그사이 글이 바뀌어 이 의심은 이제 어느 짝에도 서 있지 않다
            raise_rule(404, "pair_check_not_found")
        if is_dismissed:
            values = update(AiPairCheck).where(AiPairCheck.id == check_id, AiPairCheck.dismissed_by.is_(None)).values(dismissed_by=actor, dismissed_at=now())
        else:
            values = update(AiPairCheck).where(AiPairCheck.id == check_id).values(dismissed_by=None, dismissed_at=None)
        await session.execute(values)
        await session.commit()
        view = await load_pair_view(session, latest, actor) or view
    rows = frozenset(block_id for block_id, pair in view.check_pairs.items() if pair.key == key)
    logger.info("AI check dismissed revision=%d dismissed=%s rows=%d", latest.id, is_dismissed, len(rows), extra={"revision_id": latest.id, "is_dismissed": is_dismissed})
    return DismissOutcome(view, rows)


async def _load_checkable_view(session: AsyncSession, revision: Revision, actor: str) -> PairView:
    """두 언어가 있고, 초안 판이고, 그 판 원문의 작성자 중 하나(또는 관리자)일 때만."""
    view = await load_pair_view(session, revision, actor)
    if view is None:
        raise_rule(409, "pairs_need_two_langs")
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    if not view.access.can_check:
        raise_rule(403, "not_allowed")
    return view


async def _ask_pairs(
    view: PairView, pairs: Sequence[CheckPair], actor: str, is_disconnected: Callable[[], Awaitable[bool]], deadline: float
) -> tuple[dict[HashKey, ReadVerdict], str]:
    """묻고 답을 읽는다 — (열쇠 → 판정, 모델 이름). 답의 짜임이 망가졌으면(모르는 · 겹친 열쇠, 판정이 한 칸 밀린 듯한 답) 그 답을 하나도 쓰지 않고 새 열쇠로 모두 한 번 더 묻는다.
    그래도 그러면 모두 안 본 채로 둔다. 첫 물음이 안 되면 까닭을 그대로 올린다(다시 묻는 물음이 안 되면 안 본 채)."""
    for attempt in range(MAX_ASKS):
        keyed = dict(zip(draw_keys(len(pairs)), pairs, strict=True))
        payload = {"doc_type": view.doc_type, "pairs": [{"key": key, "kind": pair.kind, "en": pair.en, "ko": pair.ko} for key, pair in keyed.items()]}
        try:
            reply = await ask_model(
                feature="check", login_id=actor, system=load_prompt("check"), task="check", payload=payload, pieces=len(pairs),
                is_disconnected=is_disconnected, limit_seconds=deadline - time.monotonic(),
            )
        except (AiBusy, AiUnavailable):
            if attempt == 0:
                raise
            return {}, ""  # 다시 묻는 물음이 안 됐다 — 안 본 채로 남는다
        answered, reasons = await run_in_threadpool(_take_answers, reply.data, keyed)  # 긴 답의 정규식이 이벤트 루프를 붙들지 않게 스레드에서
        await note_failures(reply.call_id, reasons)
        if answered is not None:
            return answered, reply.model
        if attempt + 1 >= MAX_ASKS or deadline - time.monotonic() < MIN_ASK_SECONDS:
            return {}, reply.model
    return {}, ""


def _take_answers(data: Mapping[str, Any], keyed: Mapping[str, CheckPair]) -> tuple[dict[HashKey, ReadVerdict] | None, dict[str, int]]:
    """(짝 열쇠 → 판정, 못 쓴 까닭별 수). 답이 뒤섞였으면 판정은 None(모두 다시 묻는다) — 모르는 · 겹친 열쇠, 또는 말한 낱말이 제 짝에 없고 다른 짝에 있거나 빠진 열쇠가 있는 판정."""
    items = read_check_items(data, keyed.keys())
    if items is None or find_shifted(items, {key: (pair.en, pair.ko) for key, pair in keyed.items()}, has_missing=len(items) < len(keyed)):
        return None, {"mixed": len(keyed)}
    answered: dict[HashKey, ReadVerdict] = {}
    reasons: Counter[str] = Counter()
    for key, pair in keyed.items():
        read = read_verdict(items[key], pair.en, pair.ko) if key in items else None
        if read is None:
            reasons["no_reply" if key not in items else "bad_verdict"] += 1
        else:
            answered[pair.key] = read
    return answered, dict(reasons)


async def _write_verdicts(document_id: int, found: Mapping[HashKey, tuple[ReadVerdict, CheckPair]], model: str) -> None:
    """결과를 한 번에. 이미 있는 줄은 덮지 않는다(경합한 쪽 · 이미 닫힌 의심을 지키려고) — 단 저장된 줄이 ok인 때에 새 결과가 의심이면 그것으로, 새 결과가 더 새 프롬프트 판이면 그 판으로
    덮는다(같은 글을 동시에 묻다 ok가 먼저 와도 의심이 버려지지 않고, 프롬프트를 고친 뒤 다시 잴 수 있다). 닫은 의심은 ok가 아니라 되살아나지 않는다."""
    rows = [
        {
            "document_id": document_id, "en_hash": key[0], "ko_hash": key[1], "verdict": read.verdict, "en_word": read.en, "ko_word": read.ko,
            "note_en": read.note_en, "note_ko": read.note_ko, "model": model, "prompt_version": llm.PROMPT_VERSIONS["check"], "created_at": now(),
            "dismissed_by": None, "dismissed_at": None,
        }
        for key, (read, _pair) in found.items()
    ]
    if not rows:
        return
    async with SessionLocal() as session:
        if await session.scalar(select(func.count()).select_from(Document).where(Document.id == document_id)) == 0:  # 모델을 기다리는 사이 문서가 지워졌다
            return
        statement = _pick_insert(session)(AiPairCheck)
        excluded = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=["document_id", "en_hash", "ko_hash"],
            set_={name: excluded[name] for name in ("verdict", "en_word", "ko_word", "note_en", "note_ko", "model", "prompt_version", "created_at")},
            where=(AiPairCheck.verdict == "ok") & ((excluded.verdict != "ok") | (AiPairCheck.prompt_version < excluded.prompt_version)),
        )
        await session.execute(statement, rows)
        await session.commit()


def _pick_insert(session: AsyncSession) -> type[sqlite.Insert] | type[postgresql.Insert]:
    """방언의 INSERT — ON CONFLICT는 방언마다 제 insert에 있다(mail/outbox.py와 같은 길)."""
    name = session.get_bind().dialect.name
    if name == "postgresql":
        return postgresql.insert
    if name == "sqlite":
        return sqlite.insert
    raise RuntimeError(f"unsupported database dialect: {name}")