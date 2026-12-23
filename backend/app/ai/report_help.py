"""점검 보고서의 AI 도움(설계 §15 S16) — 어디에 할 일이 있는지 한두 문장, 앱이 얹어 본 수정안, 두 가지로 옮긴 용어. **제안만 한다**: 원문도 결과도 쓰지 않고, 넣는 것은 사람이 조각 고치기로 한다.

차례: 읽기(짧은 세션) → 물음 둘을 차례로(세션 없음) → 답 보기(스레드). 한 사람의 한 번이 사내 모델의 자리를 하나만 쓰게 차례로 묻는다. 하나가 안 되면 그 까닭(failed)과 함께 나머지를 주고, 물은 것이 모두 안 됐을
때만 까닭을 올린다. 로그에는 판 id · 수 · 까닭 코드만."""

import logging
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from fastapi.concurrency import run_in_threadpool

from app.ai import llm
from app.ai.help_payloads import HelpContext, build_correct_payload, build_terms_payload, list_fix_asks, list_term_pairs, pick_term_pairs
from app.ai.help_replies import Fix, SplitTerm, read_summary, take_fixes, take_terms
from app.ai.llm import AiBusy, AiOff, AiUnavailable, LlmReply, ask_model, load_prompt
from app.ai.pair_checks import load_checkable_view
from app.ai.payloads import draw_keys
from app.ai.schemas import BothLangsOut, ReportFixOut, ReportHelpOut, ReportTermOut, TermPlaceOut
from app.ai.usage import note_failures
from app.ai.views import PairView
from app.checks.report import load_report
from app.checks.report_schemas import RevisionReportOut
from app.db import SessionLocal
from app.documents.service import load_revision
from app.pairs.rows import HeadingName, name_heading, read_places

logger = logging.getLogger(__name__)

TERMS_SHARE_SECONDS = 80.0  # 요청 하나의 240초 가운데 둘째 물음(용어)에 남겨 두는 시간 — 첫 물음이 늦어도 용어는 물을 수 있게
MIN_ASK_SECONDS = 15.0  # 이만큼도 남지 않았으면 묻지 않는다 — 답이 오기 전에 끊길 물음은 GPU만 쓴다


async def create_report_help(*, revision_id: int, actor: str, is_disconnected: Callable[[], Awaitable[bool]]) -> ReportHelpOut:
    """AiOff · AiBusy(첫 물음의 차례가 오지 않음) · AiDisconnected는 그대로, AiUnavailable은 물은 것이 모두 안 됐을 때만 올린다."""
    async with SessionLocal() as session:
        view = await load_checkable_view(session, await load_revision(session, revision_id), actor)
        if not llm.is_ai_on():
            raise AiOff
        report = await load_report(session, revision_id)
    context = await run_in_threadpool(_build_context, view)
    asker = _Asker(actor, is_disconnected)
    summary, fixes = await _ask_corrections(asker, report, context)
    terms = await _ask_terms(asker, context)
    if asker.failed is not None and not asker.has_answer:
        raise asker.failed
    failed = asker.failed.reason if asker.failed is not None else None
    logger.info(
        "AI report help revision=%d fixes=%d terms=%d failed=%s", revision_id, len(fixes), len(terms), failed,
        extra={"revision_id": revision_id, "fixes": len(fixes), "terms": len(terms), "failed": failed},
    )
    return ReportHelpOut(summary=summary, fixes=[_build_fix_out(fix) for fix in fixes], terms=[_build_term_out(term, context) for term in terms], failed=failed)


@dataclass
class _Asker:
    """한 요청의 물음들 — 전체 기한 하나를 나눠 쓴다."""

    actor: str
    is_disconnected: Callable[[], Awaitable[bool]]
    deadline: float = field(default_factory=lambda: time.monotonic() + llm.REQUEST_LIMIT_SECONDS)
    has_answer: bool = False
    failed: AiUnavailable | None = None  # 먼저 안 된 물음의 까닭

    async def ask(self, prompt: str, feature: str, payload: Mapping[str, Any], *, fields: Sequence[str], pieces: int, keeps_seconds: float = 0.0) -> LlmReply | None:
        """안 되면 까닭을 적어 두고 None. 첫 물음에 자리가 없으면 AiBusy를 올리고(화면이 잠시 뒤 다시 보낸다), 뒤의 물음은 받은 답을 버리지 않게 기한까지 다시 줄을 선다. keeps_seconds는 뒤의
        물음에 남겨 둘 시간."""
        while (left := self.deadline - time.monotonic() - keeps_seconds) >= MIN_ASK_SECONDS:
            try:
                reply = await ask_model(
                    feature=feature, login_id=self.actor, system=load_prompt(prompt), task=prompt, payload=payload, fields=fields, pieces=pieces,
                    is_disconnected=self.is_disconnected, limit_seconds=left,
                )
            except AiBusy:
                if not self.has_answer and self.failed is None:
                    raise
                continue
            except AiUnavailable as exc:
                self.failed = self.failed or exc
                return None
            self.has_answer = True
            return reply
        self.failed = self.failed or AiUnavailable("timeout", "timeout")
        return None


async def _ask_corrections(asker: _Asker, report: RevisionReportOut, context: HelpContext) -> tuple[BothLangsOut | None, list[Fix]]:
    """요약과 수정안 — 남은 것이 하나도 없으면 묻지 않는다."""
    if not report.groups:
        return None, []
    asks = await run_in_threadpool(list_fix_asks, report, context)
    keyed = dict(zip(draw_keys(len(asks)), asks, strict=True))
    payload = await run_in_threadpool(build_correct_payload, report, context, keyed)
    reply = await asker.ask("correct", "report", payload, fields=("summary", "items"), pieces=len(asks), keeps_seconds=TERMS_SHARE_SECONDS)
    if reply is None:
        return None, []
    summary = await run_in_threadpool(read_summary, reply.data, payload)
    fixes, reasons = await run_in_threadpool(take_fixes, reply.data, keyed, context.sides)
    await note_failures(reply.call_id, reasons if summary is not None else {**reasons, "unsupported": 1})
    if fixes is None:  # 답은 왔는데 짜임이 망가졌다 — 고칠 것이 없는 것처럼 보이지 않게
        asker.failed = AiUnavailable("bad_reply", "bad_reply")
    return BothLangsOut(ko=summary[0], en=summary[1]) if summary is not None else None, fixes or []


async def _ask_terms(asker: _Asker, context: HelpContext) -> list[SplitTerm]:
    pairs = await run_in_threadpool(list_term_pairs, context.sides)
    picked = await run_in_threadpool(pick_term_pairs, pairs)
    if len(picked) < 2:  # 용어가 두 가지로 옮겨지려면 짝이 둘은 있어야 한다
        return []
    reply = await asker.ask("terms", "report_terms", build_terms_payload(context, picked), fields=("items",), pieces=len(picked))
    if reply is None:
        return []
    terms, reasons = await run_in_threadpool(take_terms, reply.data, pairs)
    await note_failures(reply.call_id, reasons)
    return terms


def _build_context(view: PairView) -> HelpContext:
    sides = {lang: stored.side for lang, stored in view.stored.items()}
    places = read_places(sides)
    headings = {heading: name_heading(sides, heading, created_lang=view.created_lang) for heading in {place.heading for place in places.values()}}
    return HelpContext(
        sides=sides,
        doc_type=view.doc_type,
        chapters={block_id: place.chapter for block_id, place in places.items()},
        clauses={block_id: _format_clause(headings[place.heading]) for block_id, place in places.items()},
        numbers={block_id: headings[place.heading].number for block_id, place in places.items()},
    )


def _format_clause(name: HeadingName) -> str:
    """"5.1.2 필터 설치 / Filter installation" — 모델이 요약에서 조항을 부를 수 있게."""
    return f"{name.number} {' / '.join(name.names[lang] for lang in ('ko', 'en') if name.names.get(lang))}".strip()


def _build_fix_out(fix: Fix) -> ReportFixOut:
    return ReportFixOut(
        block_id=fix.block_id, lang=fix.lang, hash=fix.text_hash, partner_hash=fix.partner_hash, note=BothLangsOut(ko=fix.note_ko, en=fix.note_en),
        before=list(fix.before), texts=list(fix.texts),
    )


def _build_term_out(term: SplitTerm, context: HelpContext) -> ReportTermOut:
    places = [TermPlaceOut(block_id=place.block_id, en=place.en, number=context.numbers.get(place.block_id, "")) for place in term.places]
    return ReportTermOut(ko=term.ko, en=list(term.en), places=places)
