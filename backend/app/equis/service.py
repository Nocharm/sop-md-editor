"""EQUIS 조회 결과 — 받아 둔 것 읽기 · 사람이 기다리는 조회 · 답과 실패 적기 · 관리 화면의 상태.

묻는 길은 lookup_now 하나다(고리도 이것을 쓴다): 같은 번호를 이미 묻고 있으면 그 답을 함께 기다려 웹훅은 한 번만 부른다. 웹훅을 기다리는 동안 DB 연결을 쥐지 않는다.
문서의 저장 · 확정 · 발행은 받아 둔 줄만 읽는다(load_lookups) — EQUIS가 느리거나 죽어도 그대로다.
같은 프로세스 안의 기억(_running)이다 — backend는 워커 하나라 그것으로 충분하다.
"""

import asyncio
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.clock import as_kst
from app.db import SessionLocal
from app.documents.models import Document, Revision
from app.documents.practice import IS_REAL
from app.equis.client import EquisUnavailable, fetch_rows
from app.equis.models import EquisLookup
from app.equis.rules import DocFacts, build_facts, dump_facts, load_facts, read_number
from app.settings import settings

logger = logging.getLogger(__name__)

RECENT = timedelta(minutes=10)  # 이보다 새 결과는 다시 묻지 않는다(실패도 — 웹훅이 죽었을 때 화면을 열 때마다 10초씩 기다리지 않게). 사람이 다시 누르면 fresh로 묻는다

_running: dict[str, asyncio.Task[EquisLookup]] = {}  # 묻고 있는 번호


@dataclass(frozen=True)
class EquisFailure:
    at: datetime
    reason: str


@dataclass(frozen=True)
class EquisStatus:
    last_success_at: datetime | None
    last_failure: EquisFailure | None  # 가장 최근 결과가 실패일 때만 — 백업 · HR 화면과 같은 뜻
    counts: dict[str, int]


async def load_lookups(session: AsyncSession, doc_nos: Iterable[str | None]) -> dict[str, EquisLookup]:
    """문서 번호들의 받아 둔 결과 — 번호가 몇이든 질의 하나, 웹훅은 부르지 않는다. 열쇠는 다듬은 번호, 물은 적 없는 번호는 들지 않는다."""
    numbers = {number for doc_no in doc_nos if (number := read_number(doc_no))}
    if not numbers or not settings.is_equis_configured():
        return {}
    rows = await session.scalars(select(EquisLookup).where(EquisLookup.doc_number.in_(numbers)))
    return {row.doc_number: row for row in rows}


def read_asked_at(lookup: EquisLookup) -> datetime:
    """마지막으로 물은 때 — 답을 받았거나 실패한 때 가운데 늦은 것."""
    return max(as_kst(at) for at in (lookup.fetched_at, lookup.failed_at) if at is not None)


async def lookup_now(number: str, *, fresh: bool = False) -> EquisLookup:
    """다듬은 번호 하나의 결과 — RECENT 안의 것이 있으면 그것, 이미 묻고 있으면 그 답, 아니면 묻는다. fresh면 받아 둔 것을 보지 않는다. 실패도 예외가 아니라 결과다(unavailable)."""
    if not fresh:
        async with SessionLocal() as session:
            stored = await session.get(EquisLookup, number)
        if stored is not None and clock.now() - read_asked_at(stored) <= RECENT:
            return stored
    task = _running.get(number)
    if task is None:
        task = asyncio.create_task(_ask(number))
        _running[number] = task
        task.add_done_callback(lambda done: _forget_task(number, done))
    return await asyncio.shield(task)  # 기다리던 한 사람이 화면을 닫아도 함께 기다리는 사람의 조회는 끝까지 간다


def _forget_task(number: str, task: asyncio.Task[EquisLookup]) -> None:
    _running.pop(number, None)
    if not task.cancelled() and (error := task.exception()) is not None:  # 아무도 기다리지 않게 된 조회의 오류도 클래스 이름으로 남긴다
        logger.warning("EQUIS lookup could not be stored: %s", type(error).__name__, extra={"error": type(error).__name__})


async def _ask(number: str) -> EquisLookup:
    try:
        rows = await fetch_rows(number)
        facts = build_facts(rows) if rows else None
    except EquisUnavailable as exc:
        return await _store_failure(number, exc.reason)
    except Exception as exc:  # noqa: BLE001 -- 뜻밖의 답에 걸린 번호도 실패로 남겨야 한다. 안 남기면 늘 가장 오래된 것이 되어 고리의 맨 앞을 막는다
        return await _store_failure(number, type(exc).__name__)
    return await _store_answer(number, facts)


async def _store_answer(number: str, facts: DocFacts | None) -> EquisLookup:
    async with SessionLocal() as session:
        lookup = await _get_or_add(session, number)
        lookup.state = "found" if facts else "not_found"
        lookup.facts = dump_facts(facts) if facts else None
        lookup.fetched_at, lookup.failed_at, lookup.failure = clock.now(), None, None
        await session.commit()
        return lookup


async def _store_failure(number: str, reason: str) -> EquisLookup:
    """상태와 까닭만 바꾼다 — 앞에 받은 사실과 받은 때는 그대로 두어 화면이 "언제 확인한 값"으로 보인다."""
    logger.warning("EQUIS lookup failed: %s", reason, extra={"reason": reason})
    async with SessionLocal() as session:
        lookup = await _get_or_add(session, number)
        lookup.state, lookup.failed_at, lookup.failure = "unavailable", clock.now(), reason[:100]
        await session.commit()
        return lookup


async def _get_or_add(session: AsyncSession, number: str) -> EquisLookup:
    lookup = await session.get(EquisLookup, number)
    if lookup is None:
        lookup = EquisLookup(doc_number=number)
        session.add(lookup)
    return lookup


async def stop_lookups() -> None:
    """앱을 내릴 때 — 묻고 있던 조회를 모두 끊는다(DB를 닫은 뒤에 쓰지 않게). 웹훅을 기다리던 스레드는 제 기한에 끝난다."""
    tasks = list(_running.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


# --- 문서들의 번호 ---


async def load_document_numbers(session: AsyncSession) -> dict[str, bool]:
    """문서들이 쓰는 번호 → 그 번호의 문서가 승인을 기다리는 중인가(마지막 판이 frozen). 물을 수 없는 번호와 연습 문서는 들지 않는다."""
    latest = select(Revision.document_id, func.max(Revision.seq).label("seq")).group_by(Revision.document_id).subquery()
    query = (
        select(Document.doc_no, Revision.state)
        .join(latest, latest.c.document_id == Document.id)
        .join(Revision, and_(Revision.document_id == Document.id, Revision.seq == latest.c.seq))
        .where(IS_REAL, Document.doc_no.is_not(None))
    )
    numbers: dict[str, bool] = {}
    for doc_no, state in (await session.execute(query)).tuples():
        if number := read_number(doc_no):
            numbers[number] = numbers.get(number, False) or state == "frozen"
    return numbers


async def find_newest_number(session: AsyncSession) -> str | None:
    """번호가 있는 가장 새 문서의 번호 — 관리자가 번호 없이 시험할 때."""
    doc_nos = await session.scalars(select(Document.doc_no).where(IS_REAL, Document.doc_no.is_not(None)).order_by(Document.id.desc()))
    return next((number for doc_no in doc_nos if (number := read_number(doc_no))), None)


async def read_status(session: AsyncSession) -> EquisStatus:
    """관리 화면의 상태 — 마지막 성공 · 실패와, 문서들이 쓰는 번호를 상태마다 센 수(물은 적 없으면 pending).

    찾은 것(found)은 다시 현행 · 진행 중 · 폐기로 센다 — 현행이 있으면서 다음 버전이 올라가는 문서는 둘 다에 든다."""
    counts = {"found": 0, "not_found": 0, "unavailable": 0, "pending": 0, "current": 0, "in_progress": 0, "retired": 0}
    rows = (await session.execute(select(EquisLookup.doc_number, EquisLookup.state, EquisLookup.facts))).tuples()
    lookups = {number: (state, facts) for number, state, facts in rows}
    for number in await load_document_numbers(session):
        state, stored = lookups.get(number, ("pending", None))
        counts[state] += 1
        facts = load_facts(stored) if state == "found" else None
        if facts is not None:
            counts["current"] += facts.current is not None and facts.retired is None
            counts["in_progress"] += facts.next_version is not None
            counts["retired"] += facts.retired is not None
    succeeded = await session.scalar(select(func.max(EquisLookup.fetched_at)))
    last_success_at = None if succeeded is None else as_kst(succeeded)
    failed = (await session.execute(
        select(EquisLookup.failed_at, EquisLookup.failure).where(EquisLookup.failed_at.is_not(None)).order_by(EquisLookup.failed_at.desc()).limit(1)
    )).first()
    failure = None if failed is None else EquisFailure(as_kst(failed.failed_at), failed.failure)
    if failure is not None and last_success_at is not None and last_success_at >= failure.at:
        failure = None
    return EquisStatus(last_success_at, failure, counts)
